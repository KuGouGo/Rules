#!/usr/bin/env python3
from __future__ import annotations

import argparse
import gzip
import importlib.util
import json
import os
import socket
import sys
import tempfile
from pathlib import Path

from common_utils import atomic_write_text
from ip_rules import UPSTREAM_MIN_PREFIX, collapse_cidr_strings, intervals_to_cidrs, merge_intervals, parse_cidr_interval, parse_classical_ip_intervals, subtract_intervals
from platform_capabilities import load_platform_capabilities

PLATFORMS = load_platform_capabilities().platforms
_AF4, _AF6 = socket.AF_INET, socket.AF_INET6


def _singbox_version() -> int:
    raw = os.environ.get("SINGBOX_RULE_SET_VERSION")
    if raw is None: return 4
    try: return int(raw)
    except ValueError: raise SystemExit(f"invalid SINGBOX_RULE_SET_VERSION environment value: {raw!r}")


SINGBOX_RULE_SET_VERSION = _singbox_version()


def _write_lines(lines: list[str], output_file: Path) -> None:
    atomic_write_text(output_file, ("\n".join(lines) + "\n") if lines else "")


def _open_raw_stream(path: Path):
    return gzip.open(path, "rb") if path.suffix == ".gz" else path.open("rb")


def _load_discover_module():
    mod_path = Path(__file__).with_name("discover-asn-groups.py")
    spec = importlib.util.spec_from_file_location("discover_asn_groups", mod_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"unable to load discover module: {mod_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _read_cidr_files(paths: list[Path]) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    v4, v6 = [], []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if cidr := line.strip():
                ver, s, e, _ = parse_cidr_interval(cidr)
                (v4 if ver == 4 else v6).append((s, e))
    return v4, v6


def extract_text_cidrs(input_file: Path, output_file: Path) -> None:
    v4, v6 = [], []
    for line_no, raw in enumerate(input_file.read_text(encoding="utf-8").splitlines(), start=1):
        if not (line := raw.split("#", 1)[0].strip()):
            continue
        try:
            ver, s, e, _ = parse_cidr_interval(line, strict=True, min_prefix=UPSTREAM_MIN_PREFIX)
        except ValueError as exc:
            raise ValueError(f"{input_file}:{line_no} invalid CIDR entry: {line} ({exc})") from exc
        (v4 if ver == 4 else v6).append((s, e))
    _write_lines(intervals_to_cidrs(merge_intervals(v4), 4) + intervals_to_cidrs(merge_intervals(v6), 6), output_file)


def extract_google_ipranges_json(input_file: Path, output_file: Path) -> None:
    payload = json.loads(input_file.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("prefixes"), list):
        raise ValueError(f"{input_file}: google ipranges JSON must be an object containing a prefixes list")
    v4, v6 = [], []
    for idx, item in enumerate(payload["prefixes"], start=1):
        if not isinstance(item, dict):
            raise ValueError(f"{input_file}: prefixes[{idx}] must be an object")
        p4, p6 = item.get("ipv4Prefix"), item.get("ipv6Prefix")
        if bool(p4 is not None) == bool(p6 is not None):
            raise ValueError(f"{input_file}: prefixes[{idx}] must declare exactly one of ipv4Prefix or ipv6Prefix")
        raw = p4 if p4 is not None else p6
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"{input_file}: prefixes[{idx}] prefix must be a non-empty string")
        try:
            ver, s, e, _ = parse_cidr_interval(raw.strip(), strict=True, min_prefix=UPSTREAM_MIN_PREFIX)
        except ValueError as exc:
            raise ValueError(f"{input_file}: prefixes[{idx}] invalid CIDR entry: {raw!r} ({exc})") from exc
        expected_ver = 4 if p4 is not None else 6
        if ver != expected_ver:
            raise ValueError(f"{input_file}: prefixes[{idx}] expected IPv{expected_ver}, got {raw!r}")
        (v4 if ver == 4 else v6).append((s, e))
    _write_lines(intervals_to_cidrs(merge_intervals(v4), 4) + intervals_to_cidrs(merge_intervals(v6), 6), output_file)


def subtract_cidr_files(output_file: Path, base_files: list[Path], exclude_files: list[Path]) -> None:
    base_v4, base_v6 = _read_cidr_files(base_files)
    ex_v4, ex_v6 = _read_cidr_files(exclude_files)
    rem_v4 = subtract_intervals(merge_intervals(base_v4), merge_intervals(ex_v4))
    rem_v6 = subtract_intervals(merge_intervals(base_v6), merge_intervals(ex_v6))
    if not rem_v4 and not rem_v6:
        raise ValueError(f"subtract produced no remaining CIDR prefixes for {output_file}")
    _write_lines(intervals_to_cidrs(rem_v4, 4) + intervals_to_cidrs(rem_v6, 6), output_file)


def _iptoasn_endpoint(raw: bytes, source: Path) -> tuple[int, int]:
    try:
        if b":" in raw: return 6, int.from_bytes(socket.inet_pton(_AF6, raw.decode("ascii")), "big")
        if b"." in raw: return 4, int.from_bytes(socket.inet_pton(_AF4, raw.decode("ascii")), "big")
        val = int(raw)
        if 0 <= val <= 0xFFFFFFFF: return 4, val
        raise ValueError("out of range")
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"{source} invalid iptoasn range endpoint: {raw.decode('utf-8', 'replace')}") from exc


def _scan_iptoasn(path: Path, asn_map: dict[bytes, str]) -> dict[str, tuple[list[tuple[int, int]], list[tuple[int, int]]]]:
    out: dict[str, tuple[list[tuple[int, int]], list[tuple[int, int]]]] = {n: ([], []) for n in set(asn_map.values())}
    asn_get = asn_map.get
    with _open_raw_stream(path) as fh:
        for row_no, raw_line in enumerate(fh, start=1):
            line = raw_line.rstrip(b"\r\n")
            parts = line.split(b"\t", 3)
            if len(parts) < 3:
                raise ValueError(f"{path}:{row_no} malformed iptoasn row: {line.decode('utf-8', 'replace').strip()!r}")
            if (group := asn_get(parts[2]) or asn_get(parts[2].strip())) is None:
                continue
            v1, s = _iptoasn_endpoint(parts[0].strip(), path)
            v2, e = _iptoasn_endpoint(parts[1].strip(), path)
            if v1 != v2 or s > e:
                raise ValueError(f"{path}:{row_no} mixed address family in range: {line.decode('utf-8', 'replace').strip()}")
            (out[group][0] if v1 == 4 else out[group][1]).append((s, e))
    return out


def extract_iptoasn_tsv_groups(input_file: Path, output_template: str, group_specs: list[str]) -> None:
    groups: dict[str, set[str]] = {}
    for spec in group_specs:
        name, sep, asns_text = spec.partition("=")
        asns = {x.strip() for x in asns_text.split(",") if x.strip()}
        if not sep or not name: raise ValueError(f"invalid ASN group spec (expected name=asn,asn,...): {spec!r}")
        if not asns: raise ValueError(f"ASN group {name!r} requires at least one ASN")
        if name in groups: raise ValueError(f"duplicate ASN group: {name}")
        groups[name] = asns
    found = _scan_iptoasn(input_file, {a.encode("ascii"): n for n, asns in groups.items() for a in asns})
    for name in sorted(groups):
        v4, v6 = found[name]
        _write_lines(intervals_to_cidrs(merge_intervals(v4), 4) + intervals_to_cidrs(merge_intervals(v6), 6), Path(output_template.replace("{name}", name)))


def exclude_asns_from_cidr_files(output_file: Path, asns_csv: str, snapshot_files: list[Path], input_files: list[Path]) -> None:
    excluded_map: dict[bytes, str] = {}
    for tok in asns_csv.split(","):
        if not (val := tok.strip()): continue
        if not val.isdigit() or int(val) <= 0: raise ValueError(f"invalid excluded ASN: {val!r}")
        excluded_map[str(int(val)).encode("ascii")] = "_"
    if not excluded_map: raise ValueError("exclude-asns requires at least one positive ASN")
    ex_v4, ex_v6 = [], []
    for snap in snapshot_files:
        v4, v6 = _scan_iptoasn(snap, excluded_map)["_"]
        ex_v4.extend(v4); ex_v6.extend(v6)
    base_v4, base_v6 = _read_cidr_files(input_files)
    rem_v4 = subtract_intervals(merge_intervals(base_v4), merge_intervals(ex_v4))
    rem_v6 = subtract_intervals(merge_intervals(base_v6), merge_intervals(ex_v6))
    _write_lines(intervals_to_cidrs(rem_v4, 4) + intervals_to_cidrs(rem_v6, 6), output_file)


def process_iptoasn(
    config_file: Path,
    snapshot_specs: list[str],
    non_official_cn: list[Path],
    official_cn: list[Path],
    cn_output: Path,
    effective_asn_output: Path,
    group_output_dir: Path,
) -> None:
    if not non_official_cn and not official_cn:
        raise ValueError("process-iptoasn requires at least one CN input file")
    discover_mod = _load_discover_module()
    compile_combined = discover_mod._compile_combined
    discover_group = discover_mod.discover_group

    cfg = json.loads(config_file.read_text(encoding="utf-8"))
    asn_groups: dict[str, list[int]] = cfg.get("asn_groups", {})
    discovery: dict[str, dict] = cfg.get("asn_discovery", {})
    ip_cfg: dict[str, dict] = cfg.get("ip", {})
    if unknown := sorted(set(discovery) - set(asn_groups)):
        raise ValueError(f"asn_discovery references unknown groups: {', '.join(unknown)}")
    for rules in discovery.values():
        compile_combined(rules["include"])
        compile_combined(rules.get("exclude", []))
    all_inc_rx = compile_combined([pat for rules in discovery.values() for pat in rules["include"]])
    search = all_inc_rx.search if all_inc_rx is not None else None

    excluded_asns: set[bytes] = set()
    for raw_asn in cfg.get("cn_exclude_registry_asns", []):
        if isinstance(raw_asn, bool) or not isinstance(raw_asn, int) or raw_asn <= 0:
            raise ValueError(f"invalid cn_exclude_registry_asns entry: {raw_asn!r}")
        excluded_asns.add(str(raw_asn).encode("ascii"))
    seed_asns: set[bytes] = {str(int(a)).encode("ascii") for vals in asn_groups.values() for a in vals}
    always_collect = excluded_asns | seed_asns

    parsed_snaps: list[tuple[str, Path, int, int, str | None, int | None]] = []
    seen_snaps: set[str] = set()
    for spec in snapshot_specs:
        name, sep, path_str = spec.partition("=")
        if not sep or not name or not path_str:
            raise ValueError(f"invalid snapshot spec (expected name=path): {spec!r}")
        if name in seen_snaps:
            raise ValueError(f"duplicate snapshot name: {name}")
        seen_snaps.add(name)
        src = ip_cfg.get(name)
        if not isinstance(src, dict) or not isinstance(src.get("health"), dict):
            raise ValueError(f"unknown iptoasn snapshot in config: {name}")
        health = src["health"]
        family = health.get("family")
        exp_ver = 4 if family == "ipv4" else (6 if family == "ipv6" else None)
        parsed_snaps.append((name, Path(path_str), int(health["min_entries"]), int(health["min_raw_bytes"]), family, exp_ver))

    desc_cache: dict[bytes, bool] = {}
    matched_asns: set[bytes] = set()
    uncollected_asns: set[bytes] = set()
    by_asn: dict[bytes, set[bytes]] = {}
    asn_intervals: dict[bytes, tuple[list[tuple[int, int]], list[tuple[int, int]]]] = {}

    for snap_name, snap_path, min_lines, min_bytes, family, exp_ver in parsed_snaps:
        raw_bytes = snap_path.stat().st_size
        lines = 0
        with _open_raw_stream(snap_path) as fh:
            for row_no, raw_line in enumerate(fh, start=1):
                lines = row_no
                line = raw_line.rstrip(b"\r\n")
                parts = line.split(b"\t", 4)
                if len(parts) < 3:
                    raise ValueError(f"{snap_path}:{row_no} malformed iptoasn row: {line.decode('utf-8', 'replace').strip()!r}")
                asn = parts[2].strip()
                hit = False
                if len(parts) >= 5 and asn != b"0" and search is not None:
                    desc = parts[4].strip()
                    cached = desc_cache.get(desc)
                    if cached is None:
                        cached = search(desc.decode("utf-8", "replace")) is not None
                        desc_cache[desc] = cached
                    hit = cached
                    if hit:
                        matched_asns.add(asn)
                    if (dset := by_asn.get(asn)) is None:
                        by_asn[asn] = {desc}
                    else:
                        dset.add(desc)
                if asn in always_collect or hit or asn in matched_asns:
                    v1, s = _iptoasn_endpoint(parts[0].strip(), snap_path)
                    v2, e = _iptoasn_endpoint(parts[1].strip(), snap_path)
                    if v1 != v2 or s > e:
                        raise ValueError(f"{snap_path}:{row_no} mixed address family in range: {line.decode('utf-8', 'replace').strip()}")
                    if exp_ver is not None and v1 != exp_ver:
                        raise ValueError(f"{snap_path}:{row_no} unexpected IPv{v1} range in {family} snapshot: {line.decode('utf-8', 'replace').strip()}")
                    pair = asn_intervals.get(asn)
                    if pair is None:
                        pair = ([], [])
                        asn_intervals[asn] = pair
                    pair[0 if v1 == 4 else 1].append((s, e))
                elif asn != b"0":
                    uncollected_asns.add(asn)
        print(f"iptoasn snapshot health gate: {snap_name} lines={lines}/{min_lines} bytes={raw_bytes}/{min_bytes}")
        if lines < min_lines or raw_bytes < min_bytes:
            raise ValueError(f"iptoasn snapshot health gate failed: {snap_name}")

    descriptions = {a.decode("ascii"): {d.decode("utf-8", "replace") for d in by_asn[a]} for a in matched_asns}
    groups = {
        g: ({"seed": sorted(s), "discovered": [], "effective": sorted(s)} if g not in discovery else discover_group(s, discovery[g], descriptions))
        for g, s in asn_groups.items()
    }
    need_rescan = {str(a).encode("ascii") for g in groups.values() for a in g["discovered"]} & uncollected_asns
    if need_rescan:
        for asn_b in need_rescan:
            asn_intervals[asn_b] = ([], [])
        for _, snap_path, _, _, family, exp_ver in parsed_snaps:
            with _open_raw_stream(snap_path) as fh:
                for row_no, raw_line in enumerate(fh, start=1):
                    line = raw_line.rstrip(b"\r\n")
                    parts = line.split(b"\t", 3)
                    asn = parts[2].strip()
                    if asn not in need_rescan:
                        continue
                    v1, s = _iptoasn_endpoint(parts[0].strip(), snap_path)
                    v2, e = _iptoasn_endpoint(parts[1].strip(), snap_path)
                    if v1 != v2 or s > e:
                        raise ValueError(f"{snap_path}:{row_no} mixed address family in range: {line.decode('utf-8', 'replace').strip()}")
                    if exp_ver is not None and v1 != exp_ver:
                        raise ValueError(f"{snap_path}:{row_no} unexpected IPv{v1} range in {family} snapshot: {line.decode('utf-8', 'replace').strip()}")
                    asn_intervals[asn][0 if v1 == 4 else 1].append((s, e))
    for g in sorted(groups):
        e = groups[g]
        print(f"asn groups effective: {g} seed={len(e['seed'])} discovered={len(e['discovered'])} effective={len(e['effective'])}")
    atomic_write_text(effective_asn_output, json.dumps({"groups": groups}, ensure_ascii=False, indent=2, sort_keys=True) + "\n")

    ex_v4, ex_v6 = [], []
    for asn_b in excluded_asns:
        if pair := asn_intervals.get(asn_b):
            ex_v4.extend(pair[0]); ex_v6.extend(pair[1])
    ex_v4_m, ex_v6_m = merge_intervals(ex_v4), merge_intervals(ex_v6)

    non_off_v4, non_off_v6 = _read_cidr_files(non_official_cn)
    filt_v4 = subtract_intervals(merge_intervals(non_off_v4), ex_v4_m)
    filt_v6 = subtract_intervals(merge_intervals(non_off_v6), ex_v6_m)
    off_v4, off_v6 = _read_cidr_files(official_cn)
    cn_v4 = merge_intervals(filt_v4 + off_v4)
    cn_v6 = merge_intervals(filt_v6 + off_v6)
    _write_lines(intervals_to_cidrs(cn_v4, 4) + intervals_to_cidrs(cn_v6, 6), cn_output)

    group_output_dir.mkdir(parents=True, exist_ok=True)
    for g in sorted(groups):
        eff = groups[g]["effective"]
        gv4, gv6 = [], []
        for asn_num in eff:
            if pair := asn_intervals.get(str(asn_num).encode("ascii")):
                gv4.extend(pair[0]); gv6.extend(pair[1])
        if not gv4 and not gv6:
            asns_str = " ".join(str(a) for a in eff)
            raise ValueError(f"iptoasn group {g} produced no prefixes (ASNs: {asns_str})")
        rem_v4 = subtract_intervals(merge_intervals(gv4), cn_v4)
        rem_v6 = subtract_intervals(merge_intervals(gv6), cn_v6)
        if not rem_v4 and not rem_v6:
            asns_str = " ".join(str(a) for a in eff)
            raise ValueError(f"iptoasn group {g} produced no prefixes after CN subtraction (ASNs: {asns_str})")
        _write_lines(intervals_to_cidrs(rem_v4, 4) + intervals_to_cidrs(rem_v6, 6), group_output_dir / f"{g}.cidr.txt")


def _write_classical_cidrs(cidrs: list[str], output_file: Path, platform: str, append_no_resolve: bool = True, policy_tag: str | None = None) -> None:
    cap = PLATFORMS[platform].ip
    if cap.format != "classical" or cap.compiler != "none":
        raise ValueError(f"unsupported {platform} IP renderer implementation")
    m4, m6 = cap.mapping_for("IP-CIDR"), cap.mapping_for("IP-CIDR6")
    if platform == "quanx":
        if not policy_tag:
            raise ValueError("render-classical for quanx requires --policy-tag")
        _write_lines([f"{m6 if ':' in c else m4},{c},{policy_tag}" for c in cidrs], output_file)
    else:
        sfx = ",no-resolve" if platform == "surge" and append_no_resolve else ""
        _write_lines([f"{m6 if ':' in c else m4},{c}{sfx}" for c in cidrs], output_file)


def _write_egern_cidrs(cidrs: list[str], output_file: Path) -> None:
    cap = PLATFORMS["egern"].ip
    if cap.format != "yaml" or cap.compiler != "none":
        raise ValueError("unsupported egern IP renderer implementation")
    m4, m6, secs = cap.mapping_for("IP-CIDR"), cap.mapping_for("IP-CIDR6"), {}
    for c in cidrs:
        secs.setdefault(m6 if ":" in c else m4, []).append(c)
    chunks = [f"{t}:\n" + "\n".join(f"  - '{v}'" for v in vals) for t, vals in secs.items()]
    atomic_write_text(output_file, ("no_resolve: true\n\n" + "\n\n".join(chunks) + "\n") if chunks else "")


def _write_singbox_cidrs(cidrs: list[str], output_file: Path, source_label: Path) -> None:
    cap = PLATFORMS["sing-box"].ip
    if cap.format != "binary" or cap.compiler != "sing-box" or {cap.mapping_for("IP-CIDR"), cap.mapping_for("IP-CIDR6")} != {"ip_cidr"}:
        raise ValueError("unsupported sing-box IP renderer implementation")
    if not cidrs:
        raise ValueError(f"no CIDR entries in sing-box JSON input: {source_label}")
    atomic_write_text(output_file, json.dumps({"version": SINGBOX_RULE_SET_VERSION, "rules": [{"ip_cidr": cidrs}]}, separators=(",", ":")))


def _write_canonical_cidrs(cidrs: list[str], output_file: Path) -> None:
    _write_lines([f"{'IP-CIDR6' if ':' in c else 'IP-CIDR'},{c}" for c in cidrs], output_file)


def render_ip_output(
    mode: str,
    input_file: Path,
    output_file: Path,
    platform: str = "surge",
    append_no_resolve: bool = True,
    policy_tag: str | None = None,
) -> None:
    cidrs = collapse_cidr_strings(input_file.read_text(encoding="utf-8").splitlines())
    if mode == "classical":
        _write_classical_cidrs(cidrs, output_file, platform, append_no_resolve, policy_tag)
    elif mode == "egern":
        _write_egern_cidrs(cidrs, output_file)
    else:
        _write_singbox_cidrs(cidrs, output_file, input_file)


def render_ip_dir(
    plain_dir: Path,
    canonical_dir: Path,
    surge_dir: Path,
    quanx_dir: Path,
    egern_dir: Path,
    *,
    binary_input_dir: Path | None = None,
    names: list[str] | None = None,
    append_no_resolve: bool = True,
) -> None:
    if names:
        target_names = list(names)
    else:
        suffix = ".cidr.txt"
        target_names = sorted(p.name[:-len(suffix)] for p in plain_dir.glob(f"*{suffix}") if p.is_file())
    if not target_names:
        raise ValueError(f"no *.cidr.txt files found in {plain_dir}")
    for name in target_names:
        plain_file = plain_dir / f"{name}.cidr.txt"
        cidrs: list[str] = []
        for line_no, raw in enumerate(plain_file.read_text(encoding="utf-8").splitlines(), start=1):
            cidr = raw.strip()
            if not cidr:
                continue
            try:
                parse_cidr_interval(cidr)
            except ValueError as exc:
                raise ValueError(f"{plain_file}:{line_no} invalid CIDR entry: {cidr}") from exc
            cidrs.append(cidr)
        if not cidrs:
            raise ValueError(f"canonical IP rule source is empty: {plain_file}")
        _write_canonical_cidrs(cidrs, canonical_dir / f"{name}.list")
        _write_classical_cidrs(cidrs, surge_dir / f"{name}.list", "surge", append_no_resolve)
        _write_classical_cidrs(cidrs, quanx_dir / f"{name}.list", "quanx", policy_tag=name)
        _write_egern_cidrs(cidrs, egern_dir / f"{name}.yaml")
        if binary_input_dir is not None:
            _write_lines(cidrs, binary_input_dir / f"{name}.txt")
            _write_singbox_cidrs(cidrs, binary_input_dir / f"{name}.json", plain_file)


def build_custom_ip_dir(
    source_dir: Path,
    canonical_dir: Path,
    stage_ip_dir: Path,
    tmp_ip_dir: Path,
    *,
    binary_inputs: bool = False,
    append_no_resolve: bool = True,
) -> None:
    for src in sorted(source_dir.glob("*.list")):
        if not src.is_file():
            continue
        stem = src.stem
        rows, errors = parse_classical_ip_intervals(src, require_canonical=True)
        if errors:
            raise ValueError("\n".join(errors))
        v4 = [(s, e) for _, v, s, e, _, _ in rows if v == 4]
        v6 = [(s, e) for _, v, s, e, _, _ in rows if v == 6]
        cidrs_v4 = intervals_to_cidrs(merge_intervals(v4), 4)
        cidrs_v6 = intervals_to_cidrs(merge_intervals(v6), 6)
        cidrs = cidrs_v4 + cidrs_v6
        if not cidrs:
            raise ValueError(f"canonical IP rule source is empty: {src}")
        print(f"Building IP rules for {stem}: {len(cidrs)} CIDRs (IPv4={len(cidrs_v4)}, IPv6={len(cidrs_v6)})")
        _write_canonical_cidrs(cidrs, canonical_dir / f"{stem}.list")
        _write_classical_cidrs(cidrs, stage_ip_dir / "surge" / f"{stem}.list", "surge", append_no_resolve)
        _write_classical_cidrs(cidrs, stage_ip_dir / "quanx" / f"{stem}.list", "quanx", policy_tag=stem)
        _write_egern_cidrs(cidrs, stage_ip_dir / "egern" / f"{stem}.yaml")
        if binary_inputs:
            _write_lines(cidrs, tmp_ip_dir / f"{stem}.txt")
            _write_singbox_cidrs(cidrs, tmp_ip_dir / f"{stem}.json", src)


def run_batch_tasks(manifest_file: Path) -> None:
    tasks = json.loads(manifest_file.read_text(encoding="utf-8"))
    if not isinstance(tasks, list): raise ValueError("batch manifest must be a JSON array")
    staged: list[tuple[Path, Path]] = []
    try:
        for idx, task in enumerate(tasks, start=1):
            if not isinstance(task, dict): raise ValueError(f"batch task #{idx} must be an object")
            try: src_type, inp, out = str(task["source_type"]), Path(task["input_file"]), Path(task["output_file"])
            except KeyError as exc: raise ValueError(f"batch task #{idx} missing field: {exc.args[0]}") from exc
            if src_type not in {"text", "google-ipranges-json"}:
                raise ValueError(f"unsupported normalize source type: {src_type}")
            out.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=out.parent, prefix=f".{out.name}.batch.", suffix=".tmp")
            os.close(fd); staged.append((Path(tmp), out))
            if src_type == "google-ipranges-json":
                extract_google_ipranges_json(inp, Path(tmp))
            else:
                extract_text_cidrs(inp, Path(tmp))
        for sp, out in staged: os.replace(sp, out)
    finally:
        for sp, _ in staged: sp.unlink(missing_ok=True)


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, opts in (
        ("single", (("source_type", {"choices": ("text", "google-ipranges-json")}), ("input_file", {}), ("output_file", {}))),
        ("batch", (("manifest_file", {}),)),
        ("generate-manifest", (("manifest_file", {}), ("triplets", {"nargs": "+"}))),
        ("merge", (("output_file", {}), ("input_files", {"nargs": "+"}))),
        ("subtract", (("output_file", {}), ("--base", {"nargs": "+", "required": True}), ("--exclude", {"nargs": "+", "required": True}))),
        ("iptoasn-tsv-multi", (("input_file", {}), ("output_template", {}), ("groups", {"nargs": "+"}))),
        ("exclude-asns", (("output_file", {}), ("--asns", {"required": True}), ("--snapshots", {"nargs": "+", "required": True}), ("--inputs", {"nargs": "+", "required": True}))),
        ("process-iptoasn", (
            ("--config", {"required": True}),
            ("--snapshots", {"nargs": "+", "required": True}),
            ("--non-official-cn", {"nargs": "*", "default": []}),
            ("--official-cn", {"nargs": "*", "default": []}),
            ("--cn-output", {"required": True}),
            ("--effective-asn-output", {"required": True}),
            ("--group-output-dir", {"required": True}),
        )),
        ("custom-source", (("input_file", {}), ("output_file", {}))),
        ("render-classical", (("platform", {"choices": ("surge", "quanx")}), ("input_file", {}), ("output_file", {}), ("--omit-no-resolve", {"action": "store_true"}), ("--policy-tag", {"default": None}))),
        ("render-egern", (("input_file", {}), ("output_file", {}))),
        ("singbox-json", (("input_file", {}), ("output_file", {}))),
        ("render-dir", (
            ("plain_dir", {}),
            ("canonical_dir", {}),
            ("surge_dir", {}),
            ("quanx_dir", {}),
            ("egern_dir", {}),
            ("--binary-input-dir", {"default": None}),
            ("--names", {"nargs": "*", "default": None}),
            ("--omit-no-resolve", {"action": "store_true"}),
        )),
        ("custom-dir", (
            ("source_dir", {}),
            ("canonical_dir", {}),
            ("stage_ip_dir", {}),
            ("tmp_ip_dir", {}),
            ("--binary-inputs", {"action": "store_true"}),
            ("--omit-no-resolve", {"action": "store_true"}),
        )),
    ):
        sp = sub.add_parser(name)
        for arg_name, kw in opts: sp.add_argument(arg_name, **kw)
    a = p.parse_args()
    try:
        if a.cmd == "single":
            if a.source_type == "google-ipranges-json":
                extract_google_ipranges_json(Path(a.input_file), Path(a.output_file))
            else:
                extract_text_cidrs(Path(a.input_file), Path(a.output_file))
        elif a.cmd == "batch": run_batch_tasks(Path(a.manifest_file))
        elif a.cmd == "generate-manifest":
            if len(a.triplets) % 3 != 0: raise ValueError("normalize manifest generator expects triplets: source_type input_file output_file")
            tasks = [{"source_type": a.triplets[i], "input_file": a.triplets[i + 1], "output_file": a.triplets[i + 2]} for i in range(0, len(a.triplets), 3)]
            Path(a.manifest_file).write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        elif a.cmd == "merge":
            _write_lines(collapse_cidr_strings([ln for x in a.input_files for ln in Path(x).read_text(encoding="utf-8").splitlines()]), Path(a.output_file))
        elif a.cmd == "subtract":
            subtract_cidr_files(Path(a.output_file), [Path(x) for x in a.base], [Path(x) for x in a.exclude])
        elif a.cmd == "iptoasn-tsv-multi": extract_iptoasn_tsv_groups(Path(a.input_file), a.output_template, list(a.groups))
        elif a.cmd == "exclude-asns": exclude_asns_from_cidr_files(Path(a.output_file), a.asns, [Path(x) for x in a.snapshots], [Path(x) for x in a.inputs])
        elif a.cmd == "process-iptoasn":
            process_iptoasn(
                Path(a.config),
                list(a.snapshots),
                [Path(x) for x in a.non_official_cn],
                [Path(x) for x in a.official_cn],
                Path(a.cn_output),
                Path(a.effective_asn_output),
                Path(a.group_output_dir),
            )
        elif a.cmd == "custom-source":
            rows, errors = parse_classical_ip_intervals(Path(a.input_file), require_canonical=True)
            if errors: raise ValueError("\n".join(errors))
            v4, v6 = [(s, e) for _, v, s, e, _, _ in rows if v == 4], [(s, e) for _, v, s, e, _, _ in rows if v == 6]
            _write_lines(intervals_to_cidrs(merge_intervals(v4), 4) + intervals_to_cidrs(merge_intervals(v6), 6), Path(a.output_file))
        elif a.cmd == "render-classical":
            render_ip_output("classical", Path(a.input_file), Path(a.output_file), a.platform, not a.omit_no_resolve, a.policy_tag)
        elif a.cmd == "render-egern": render_ip_output("egern", Path(a.input_file), Path(a.output_file))
        elif a.cmd == "singbox-json": render_ip_output("singbox", Path(a.input_file), Path(a.output_file))
        elif a.cmd == "render-dir":
            render_ip_dir(
                Path(a.plain_dir),
                Path(a.canonical_dir),
                Path(a.surge_dir),
                Path(a.quanx_dir),
                Path(a.egern_dir),
                binary_input_dir=Path(a.binary_input_dir) if a.binary_input_dir else None,
                names=a.names,
                append_no_resolve=not a.omit_no_resolve,
            )
        elif a.cmd == "custom-dir":
            build_custom_ip_dir(
                Path(a.source_dir),
                Path(a.canonical_dir),
                Path(a.stage_ip_dir),
                Path(a.tmp_ip_dir),
                binary_inputs=a.binary_inputs,
                append_no_resolve=not a.omit_no_resolve,
            )
        return 0
    except Exception as exc:
        print(str(exc), file=sys.stderr); return 1


if __name__ == "__main__":
    raise SystemExit(main())
