#!/usr/bin/env python3
from __future__ import annotations

import argparse
import gzip
import json
import os
import socket
import sys
import tempfile
from pathlib import Path

from common_utils import atomic_write_text
from ip_rules import collapse_cidr_strings, intervals_to_cidrs, merge_intervals, parse_cidr_interval, parse_classical_ip_intervals, subtract_intervals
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


def extract_text_cidrs(input_file: Path, output_file: Path) -> None:
    v4, v6 = [], []
    for line_no, raw in enumerate(input_file.read_text(encoding="utf-8").splitlines(), start=1):
        if not (line := raw.split("#", 1)[0].strip()):
            continue
        try:
            ver, s, e, _ = parse_cidr_interval(line)
        except ValueError as exc:
            raise ValueError(f"{input_file}:{line_no} invalid CIDR entry: {line}") from exc
        (v4 if ver == 4 else v6).append((s, e))
    _write_lines(intervals_to_cidrs(merge_intervals(v4), 4) + intervals_to_cidrs(merge_intervals(v6), 6), output_file)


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
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    asn_get = asn_map.get
    for row_no, line in enumerate(raw.splitlines(), start=1):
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
    ex_v4, ex_v6, base_v4, base_v6 = [], [], [], []
    for snap in snapshot_files:
        v4, v6 = _scan_iptoasn(snap, excluded_map)["_"]
        ex_v4.extend(v4); ex_v6.extend(v6)
    for path in input_files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if cidr := line.strip():
                ver, s, e, _ = parse_cidr_interval(cidr)
                (base_v4 if ver == 4 else base_v6).append((s, e))
    rem_v4 = subtract_intervals(merge_intervals(base_v4), merge_intervals(ex_v4))
    rem_v6 = subtract_intervals(merge_intervals(base_v6), merge_intervals(ex_v6))
    _write_lines(intervals_to_cidrs(rem_v4, 4) + intervals_to_cidrs(rem_v6, 6), output_file)


def render_ip_output(mode: str, input_file: Path, output_file: Path, platform: str = "surge", append_no_resolve: bool = True) -> None:
    cidrs = collapse_cidr_strings(input_file.read_text(encoding="utf-8").splitlines())
    if mode == "classical":
        cap = PLATFORMS[platform].ip
        if cap.format != "classical" or cap.compiler != "none": raise ValueError(f"unsupported {platform} IP renderer implementation")
        m4, m6, sfx = cap.mapping_for("IP-CIDR"), cap.mapping_for("IP-CIDR6"), (",no-resolve" if platform == "surge" and append_no_resolve else "")
        _write_lines([f"{m6 if ':' in c else m4},{c}{sfx}" for c in cidrs], output_file)
    elif mode == "egern":
        cap = PLATFORMS["egern"].ip
        if cap.format != "yaml" or cap.compiler != "none": raise ValueError("unsupported egern IP renderer implementation")
        m4, m6, secs = cap.mapping_for("IP-CIDR"), cap.mapping_for("IP-CIDR6"), {}
        for c in cidrs: secs.setdefault(m6 if ":" in c else m4, []).append(c)
        chunks = [f"{t}:\n" + "\n".join(f"  - '{v}'" for v in vals) for t, vals in secs.items()]
        atomic_write_text(output_file, ("no_resolve: true\n\n" + "\n\n".join(chunks) + "\n") if chunks else "")
    else:
        cap = PLATFORMS["sing-box"].ip
        if cap.format != "binary" or cap.compiler != "sing-box" or {cap.mapping_for("IP-CIDR"), cap.mapping_for("IP-CIDR6")} != {"ip_cidr"}:
            raise ValueError("unsupported sing-box IP renderer implementation")
        if not cidrs: raise ValueError(f"no CIDR entries in sing-box JSON input: {input_file}")
        atomic_write_text(output_file, json.dumps({"version": SINGBOX_RULE_SET_VERSION, "rules": [{"ip_cidr": cidrs}]}, separators=(",", ":")))


def run_batch_tasks(manifest_file: Path) -> None:
    tasks = json.loads(manifest_file.read_text(encoding="utf-8"))
    if not isinstance(tasks, list): raise ValueError("batch manifest must be a JSON array")
    staged: list[tuple[Path, Path]] = []
    try:
        for idx, task in enumerate(tasks, start=1):
            if not isinstance(task, dict): raise ValueError(f"batch task #{idx} must be an object")
            try: src_type, inp, out = str(task["source_type"]), Path(task["input_file"]), Path(task["output_file"])
            except KeyError as exc: raise ValueError(f"batch task #{idx} missing field: {exc.args[0]}") from exc
            if src_type != "text": raise ValueError(f"unsupported normalize source type: {src_type}")
            out.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=out.parent, prefix=f".{out.name}.batch.", suffix=".tmp")
            os.close(fd); staged.append((Path(tmp), out)); extract_text_cidrs(inp, Path(tmp))
        for sp, out in staged: os.replace(sp, out)
    finally:
        for sp, _ in staged: sp.unlink(missing_ok=True)


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, opts in (
        ("single", (("source_type", {"choices": ("text",)}), ("input_file", {}), ("output_file", {}))),
        ("batch", (("manifest_file", {}),)),
        ("generate-manifest", (("manifest_file", {}), ("triplets", {"nargs": "+"}))),
        ("merge", (("output_file", {}), ("input_files", {"nargs": "+"}))),
        ("iptoasn-tsv-multi", (("input_file", {}), ("output_template", {}), ("groups", {"nargs": "+"}))),
        ("exclude-asns", (("output_file", {}), ("--asns", {"required": True}), ("--snapshots", {"nargs": "+", "required": True}), ("--inputs", {"nargs": "+", "required": True}))),
        ("custom-source", (("input_file", {}), ("output_file", {}))),
        ("render-classical", (("platform", {"choices": ("surge",)}), ("input_file", {}), ("output_file", {}), ("--omit-no-resolve", {"action": "store_true"}))),
        ("render-egern", (("input_file", {}), ("output_file", {}))),
        ("singbox-json", (("input_file", {}), ("output_file", {}))),
    ):
        sp = sub.add_parser(name)
        for arg_name, kw in opts: sp.add_argument(arg_name, **kw)
    a = p.parse_args()
    try:
        if a.cmd == "single": extract_text_cidrs(Path(a.input_file), Path(a.output_file))
        elif a.cmd == "batch": run_batch_tasks(Path(a.manifest_file))
        elif a.cmd == "generate-manifest":
            if len(a.triplets) % 3 != 0: raise ValueError("normalize manifest generator expects triplets: source_type input_file output_file")
            tasks = [{"source_type": a.triplets[i], "input_file": a.triplets[i + 1], "output_file": a.triplets[i + 2]} for i in range(0, len(a.triplets), 3)]
            Path(a.manifest_file).write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        elif a.cmd == "merge":
            _write_lines(collapse_cidr_strings([ln for x in a.input_files for ln in Path(x).read_text(encoding="utf-8").splitlines()]), Path(a.output_file))
        elif a.cmd == "iptoasn-tsv-multi": extract_iptoasn_tsv_groups(Path(a.input_file), a.output_template, list(a.groups))
        elif a.cmd == "exclude-asns": exclude_asns_from_cidr_files(Path(a.output_file), a.asns, [Path(x) for x in a.snapshots], [Path(x) for x in a.inputs])
        elif a.cmd == "custom-source":
            rows, errors = parse_classical_ip_intervals(Path(a.input_file), require_canonical=True)
            if errors: raise ValueError("\n".join(errors))
            v4, v6 = [(s, e) for _, v, s, e, _, _ in rows if v == 4], [(s, e) for _, v, s, e, _, _ in rows if v == 6]
            _write_lines(intervals_to_cidrs(merge_intervals(v4), 4) + intervals_to_cidrs(merge_intervals(v6), 6), Path(a.output_file))
        elif a.cmd == "render-classical": render_ip_output("classical", Path(a.input_file), Path(a.output_file), a.platform, not a.omit_no_resolve)
        elif a.cmd == "render-egern": render_ip_output("egern", Path(a.input_file), Path(a.output_file))
        else: render_ip_output("singbox", Path(a.input_file), Path(a.output_file))
        return 0
    except Exception as exc:
        print(str(exc), file=sys.stderr); return 1


if __name__ == "__main__":
    raise SystemExit(main())
