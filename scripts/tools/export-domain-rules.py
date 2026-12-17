#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from domain_publish_policy import GEO_CN, GEO_NOT_CN, PublishPolicy, load_publish_policy
from domain_rules import (
    GEOGRAPHIC_BASE_EXCLUDED_ATTRS, UNWANTED_DLC_ATTRS, DlcInclude, DlcRule,
    capability_supports_domain_rule, compact_domain_rules, has_suffix_ancestor,
    load_dlc_tree, parse_classical_domain_file, render_classical_domain_lines,
    render_mihomo_domain_entry, resolve_dlc_name,
)
from platform_capabilities import Capability, load_platform_capabilities

ROOT = Path(__file__).resolve().parents[2]
REGIONAL_ATTRS, PER_CATEGORY_CN_DERIVATIVES, ALWAYS_PUBLISHED = ("!cn", "cn"), {"apple", "google", "microsoft", "steam"}, {"cn", "private"}
PRESERVE_UNWANTED_LISTS = frozenset({"category-httpdns-cn"})
PLATFORMS = load_platform_capabilities(ROOT / "config" / "domain-platform-capabilities.json").platforms
EGERN_MAP = PLATFORMS["egern"].domain.rule_mappings
SINGBOX_MAP, MIHOMO_MAP = PLATFORMS["sing-box"].domain.rule_mappings, PLATFORMS["mihomo"].domain.rule_mappings

def _env_int(name: str, default: int) -> int:
    val = os.environ.get(name)
    if val is None: return default
    try: return int(val)
    except ValueError: raise SystemExit(f"invalid {name} environment value: {val!r}") from None

MIHOMO_MRS_SKIP_WARN_PERCENT = _env_int("MIHOMO_MRS_SKIP_WARN_PERCENT", 30)
SINGBOX_RULE_SET_VERSION = _env_int("SINGBOX_RULE_SET_VERSION", 4)

def _count_unsupported(rules: list[DlcRule], cap: Capability) -> dict[str, int]:
    skipped: dict[str, int] = {}
    for r in rules:
        if not capability_supports_domain_rule(cap, r.kind, r.value): skipped[r.kind] = skipped.get(r.kind, 0) + 1
    return skipped

def _add_batch_skips(totals: dict[str, dict[str, int]], affected: dict[str, set[str]], name: str, rules: list[DlcRule], plats: tuple[str, ...] | None = None) -> None:
    for pname in plats or tuple(PLATFORMS):
        if skipped := _count_unsupported(rules, PLATFORMS[pname].domain):
            affected.setdefault(pname, set()).add(name)
            b = totals.setdefault(pname, {})
            for k, c in skipped.items(): b[k] = b.get(k, 0) + c

def _print_batch_skips(totals: dict[str, dict[str, int]], affected: dict[str, set[str]]) -> None:
    for pname in sorted(totals):
        details = ", ".join(f"{k}={c}" for k, c in sorted(totals[pname].items()))
        print(f"domain batch summary: {pname} skips unsupported rules in {len(affected[pname])} list(s): {details}", file=sys.stderr)

def _collect_rules_and_attrs(rules: list[DlcRule]) -> tuple[list[DlcRule], dict[str, list[DlcRule]]]:
    unique, by_attr, seen, seen_attr = [], {}, set(), {}
    for r in rules:
        key = (r.kind, r.value)
        if key not in seen: seen.add(key); unique.append(r)
        for attr in r.attrs:
            aset = seen_attr.setdefault(attr, set())
            if key not in aset: aset.add(key); by_attr.setdefault(attr, []).append(r)
    return unique, by_attr

def _regional_suffix(name: str) -> str | None:
    return "cn" if name == "cn" else next((s for s in REGIONAL_ATTRS if name.endswith(f"-{s}")), None)

def _regional_base(name: str) -> str | None:
    s = _regional_suffix(name)
    return None if (not s or name == s) else name[: -(len(s) + 1)]

def _classify_name(name: str) -> dict[str, str]:
    if name.count("@") == 1:
        base, _, attr = name.partition("@")
        if base and attr:
            bs = _regional_suffix(base)
            info = {"kind": "attr", "base": base, "attr": attr, "base_kind": "regional" if bs else "base"}
            if bs:
                info["base_region_suffix"] = bs
                if bb := _regional_base(base): info["base_region_base"] = bb
            return info
    if rs := _regional_suffix(name):
        info = {"kind": "regional", "region_suffix": rs}
        if rb := _regional_base(name): info["region_base"] = rb
        return info
    return {"kind": "base"}

def _parse_classical(input_file: Path) -> list[DlcRule]:
    parsed, errors = parse_classical_domain_file(input_file, require_canonical=True, allow_single_label_suffix=True)
    if errors: raise ValueError("\n".join(errors))
    return [DlcRule(r.kind, r.value, frozenset()) for r in parsed]

def _write_lines(lines: list[str], output_file: Path) -> None:
    if not lines: print(f"warning: skipping empty artifact output: {output_file}", file=sys.stderr); return
    output_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

def _egern_text(rules: list[DlcRule]) -> str:
    secs, seen = {v: [] for v in EGERN_MAP.values()}, {v: set() for v in EGERN_MAP.values()}
    for r in rules:
        if (t := EGERN_MAP.get(r.kind)) and r.value not in seen[t]: seen[t].add(r.value); secs[t].append(r.value)
    chunks = [f"{k}:\n" + "\n".join("  - '" + v.replace("'", "''") + "'" for v in secs[k]) for k in ("domain_set", "domain_suffix_set", "domain_keyword_set", "domain_regex_set") if secs[k]]
    return ("\n\n".join(chunks) + "\n") if chunks else ""

def _mihomo_lines(input_file: Path, rules: list[DlcRule], print_summary: bool = True) -> list[str]:
    cap = PLATFORMS["mihomo"].domain
    if print_summary and (skipped := _count_unsupported(rules, cap)):
        details = ", ".join(f"{k}={v}" for k, v in sorted(skipped.items()))
        pct = sum(skipped.values()) * 100 // len(rules) if rules else 0
        print(f"mihomo mrs summary: {input_file.name} skips unsupported rules: {details}", file=sys.stderr)
        if pct > MIHOMO_MRS_SKIP_WARN_PERCENT:
            print(f"mihomo mrs warning: {input_file.name} skips {pct}% unsupported rules (threshold {MIHOMO_MRS_SKIP_WARN_PERCENT}%)", file=sys.stderr)
    entries, seen = [], set()
    for r in rules:
        if (norm := render_mihomo_domain_entry(r.kind, r.value, MIHOMO_MAP, cap.unsupported_kinds)) is not None and norm not in seen:
            seen.add(norm); entries.append(norm)
    return entries

def _singbox_json_text(rules: list[DlcRule]) -> str:
    payload, unsup = {}, PLATFORMS["sing-box"].domain.unsupported_kinds
    for r in rules:
        if r.kind not in unsup:
            if (t := SINGBOX_MAP.get(r.kind)) is None: raise ValueError(f"unsupported sing-box domain mapping for {r.kind}")
            payload.setdefault(t, []).append(r.value)
    return json.dumps({"version": SINGBOX_RULE_SET_VERSION, "rules": [payload]}, ensure_ascii=False, separators=(",", ":"))

def _reachable(include_rules: dict[str, list[DlcInclude]], root: str) -> set[str]:
    seen, stack = set(), [root]
    while stack:
        if (n := stack.pop()) not in seen: seen.add(n); stack.extend(i.target for i in include_rules.get(n, ()))
    return seen

def _selected_names(all_names: set[str], include_rules: dict[str, list[DlcInclude]], policy: PublishPolicy | None) -> set[str]:
    if policy is None: return all_names
    if policy.geographic_roots - all_names: raise ValueError("publish policy geographic roots were removed or renamed upstream: " + ", ".join(sorted(policy.geographic_roots - all_names)))
    if missing := sorted((policy.geolocation_not_cn | policy.geolocation_cn) - all_names): raise ValueError("publish policy geographic lists were removed or renamed upstream: " + ", ".join(missing))
    not_cn_reach, cn_reach = _reachable(include_rules, GEO_NOT_CN), _reachable(include_rules, GEO_CN)
    if policy.geolocation_not_cn - not_cn_reach: raise ValueError("publish policy geographic lists changed classification and are no longer reachable from geolocation-!cn: " + ", ".join(sorted(policy.geolocation_not_cn - not_cn_reach)))
    if policy.geolocation_cn - cn_reach: raise ValueError("publish policy geographic lists changed classification and are no longer reachable from geolocation-cn: " + ", ".join(sorted(policy.geolocation_cn - cn_reach)))
    if bad_s := [f"{lbl}=" + ",".join(sorted(s)) for lbl, s in (("removed/renamed", policy.standalone - all_names), ("now-geolocation-!cn", policy.standalone & not_cn_reach), ("now-geolocation-cn", policy.standalone & cn_reach)) if s]:
        raise ValueError("publish policy standalone lists changed upstream classification: " + "; ".join(bad_s))
    return set(policy.standalone) | policy.geolocation_not_cn | set(policy.geolocation_cn) | (all_names & ALWAYS_PUBLISHED) | policy.geographic_roots

def _is_covered(kind: str, val: str, exact: set[tuple[str, str]], suffixes: set[str]) -> bool:
    return (kind, val) in exact or (kind in {"DOMAIN", "DOMAIN-SUFFIX"} and has_suffix_ancestor(val, suffixes, include_self=True))

def _index_rules(rules: list[DlcRule]) -> tuple[set[tuple[str, str]], set[str]]:
    return {(r.kind, r.value) for r in rules}, {r.value for r in rules if r.kind == "DOMAIN-SUFFIX"}

def export_lists(data_dir: Path, output_dir: Path, publish_policy: Path | None = None) -> None:
    if not data_dir.is_dir(): raise ValueError(f"DLC data input must be a directory: {data_dir}")
    direct, includes, affiliated = load_dlc_tree(data_dir)
    if missing := sorted({i.target for incs in includes.values() for i in incs} - set(direct) - set(affiliated)):
        raise ValueError("missing included DLC rule sets: " + ", ".join(missing))
    cache: dict[str, list[DlcRule]] = {}
    resolve = lambda n: resolve_dlc_name(direct, includes, affiliated, n, set(), cache, strict=True)[0]
    all_raw = list(direct.values()) + list(affiliated.values())
    unwanted = [r for rs in all_raw for r in rs if not UNWANTED_DLC_ATTRS.isdisjoint(r.attrs)]
    if "category-ads-all" in direct or "category-ads-all" in affiliated: unwanted.extend(resolve("category-ads-all"))
    unw_exact, unw_sfx = _index_rules(unwanted)
    is_unwanted = lambda r: not UNWANTED_DLC_ATTRS.isdisjoint(r.attrs) or _is_covered(r.kind, r.value, unw_exact, unw_sfx)
    strip_unwanted = lambda rs: [r for r in rs if not is_unwanted(r)]
    filter_base = lambda n, rs: rs if not (ex := GEOGRAPHIC_BASE_EXCLUDED_ATTRS.get(n)) else [r for r in rs if ex.isdisjoint(r.attrs)]

    global_cn, global_not_cn = {}, {}
    for rs in all_raw:
        for r in rs:
            if r.attrs and not is_unwanted(r):
                if "cn" in r.attrs: global_cn.setdefault((r.kind, r.value), r)
                if "!cn" in r.attrs: global_not_cn.setdefault((r.kind, r.value), r)
    cn_exact, cn_sfx = _index_rules(filter_base("cn", strip_unwanted(resolve("cn"))))
    folded_cn = [r for r in global_cn.values() if not _is_covered(r.kind, r.value, cn_exact, cn_sfx)]
    folded_not_cn = list(global_not_cn.values())
    geo_cn_exact, geo_cn_raw_sfx = _index_rules(filter_base(GEO_CN, strip_unwanted(resolve(GEO_CN))))
    geo_cn_sfx = {s for s in geo_cn_raw_sfx if "." in s}

    output_dir.mkdir(parents=True, exist_ok=True)
    all_names = set(direct) | set(affiliated)
    policy = load_publish_policy(publish_policy) if publish_policy else None
    selected = _selected_names(all_names, includes, policy)
    if policy:
        for alias, target in policy.compatibility_replacements.items():
            if alias not in all_names or target not in all_names: raise ValueError(f"compatibility replacement references missing DLC list: {alias} -> {target}")
            if alias in selected or target not in selected: raise ValueError(f"compatibility replacement must omit the alias and publish its target: {alias} -> {target}")
            te, ts = _index_rules(_collect_rules_and_attrs(strip_unwanted(resolve(target)))[0])
            if uncov := [r for r in _collect_rules_and_attrs(strip_unwanted(resolve(alias)))[0] if not _is_covered(r.kind, r.value, te, ts)]:
                raise ValueError(f"compatibility replacement is no longer semantically safe: {alias} -> {target}; uncovered={len(uncov)} ({', '.join(f'{r.kind},{r.value}' for r in uncov[:5])})")
    renames = policy.output_renames if policy else {}
    if renames and (cols := sorted(set(renames.values()) & (selected - set(renames)))):
        raise ValueError("publish policy output_renames collides with selected lists: " + ", ".join(cols))

    skip_totals, skip_affected = {}, {}
    def write_set(out_name: str, rules: list[DlcRule]) -> None:
        compacted, _ = compact_domain_rules(rules)
        if not compacted: print(f"warning: skipping empty rule set: {out_name}", file=sys.stderr); return
        _add_batch_skips(skip_totals, skip_affected, out_name, compacted)
        (output_dir / f"{out_name}.list").write_text("\n".join(f"{r.kind},{r.value}" for r in compacted) + "\n", encoding="utf-8")

    for name in sorted(selected):
        pub_name = renames.get(name, name)
        raw_resolved = resolve(name)
        resolved = raw_resolved if name in PRESERVE_UNWANTED_LISTS else strip_unwanted(raw_resolved)
        if name == GEO_NOT_CN: resolved = resolved + folded_cn + folded_not_cn
        unique_rules, by_attr = _collect_rules_and_attrs(resolved)
        base_rules = filter_base(name, resolved)
        if name == GEO_NOT_CN: base_rules = [r for r in base_rules if not _is_covered(r.kind, r.value, geo_cn_exact, geo_cn_sfx)]
        write_set(pub_name, unique_rules if base_rules is resolved else _collect_rules_and_attrs(base_rules)[0])
        if name in PER_CATEGORY_CN_DERIVATIVES and by_attr.get("cn"): write_set(f"{pub_name}@cn", by_attr["cn"])
        if name == GEO_NOT_CN:
            for attr, arules in sorted(by_attr.items()):
                if attr in REGIONAL_ATTRS and _regional_suffix(name) != attr:
                    if attr == "cn": arules = [r for r in arules if not _is_covered(r.kind, r.value, cn_exact, cn_sfx)]
                    write_set(f"{pub_name}@{attr}", arules)
    _print_batch_skips(skip_totals, skip_affected)

def _reset_dirs(*dirs: Path) -> None:
    for d in dirs:
        try:
            if d.exists(): shutil.rmtree(d)
        except OSError as exc: raise SystemExit(f"failed to reset output directory {d}: {exc}") from exc
        d.mkdir(parents=True, exist_ok=True)

def write_domain_rule_manifest(rule_dir: Path, output_file: Path) -> None:
    files = sorted(rule_dir.glob("*.list"), key=lambda p: p.name)
    pairs: dict[str, set[str]] = {}
    for f in files:
        if (rs := _regional_suffix(f.stem)) and (rb := _regional_base(f.stem)): pairs.setdefault(rb, set()).add(rs)
    rp = {b: sorted(s) for b, s in sorted(pairs.items())}
    lists, by_kind, by_attr, by_rs = [], {}, {}, {}
    for f in files:
        c = _classify_name(f.stem)
        e: dict[str, object] = {"name": f.stem, "file": f.name, "rules": len(_parse_classical(f)), **c}
        if "region_base" in c: e["region_siblings"] = rp.get(c["region_base"], [])
        if "base_region_base" in c: e["base_region_siblings"] = rp.get(c["base_region_base"], [])
        lists.append(e)
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
        if "attr" in c: by_attr[c["attr"]] = by_attr.get(c["attr"], 0) + 1
        if "region_suffix" in c: by_rs[c["region_suffix"]] = by_rs.get(c["region_suffix"], 0) + 1
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps({"total": len(lists), "by_kind": dict(sorted(by_kind.items())), "by_attr": dict(sorted(by_attr.items())), "by_region_suffix": dict(sorted(by_rs.items())), "region_pairs": rp, "lists": lists}, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def export_custom_dir(
    source_dir: Path,
    canonical_dir: Path,
    stage_domain_dir: Path,
    tmp_domain_dir: Path,
    *,
    binary_inputs: bool = False,
) -> None:
    s_dir, q_dir, e_dir = stage_domain_dir / "surge", stage_domain_dir / "quanx", stage_domain_dir / "egern"
    for d in (canonical_dir, s_dir, q_dir, e_dir, tmp_domain_dir):
        d.mkdir(parents=True, exist_ok=True)
    s_cap, q_cap = PLATFORMS["surge"].domain, PLATFORMS["quanx"].domain
    for f in sorted(source_dir.glob("*.list"), key=lambda x: x.name):
        if not f.is_file():
            continue
        rules = _parse_classical(f)
        counts = {"DOMAIN": 0, "DOMAIN-SUFFIX": 0, "DOMAIN-KEYWORD": 0, "DOMAIN-REGEX": 0}
        for r in rules:
            counts[r.kind] = counts.get(r.kind, 0) + 1
        print(
            f"Building domain rules for {f.stem}: {len(rules)} rules "
            f"(DOMAIN={counts['DOMAIN']}, SUFFIX={counts['DOMAIN-SUFFIX']}, "
            f"KEYWORD={counts['DOMAIN-KEYWORD']}, REGEX={counts['DOMAIN-REGEX']})"
        )
        _write_lines([f"{r.kind},{r.value}" for r in rules], canonical_dir / f"{f.stem}.list")
        for plat, cap, out_path, tag in (
            ("surge", s_cap, s_dir / f"{f.stem}.list", None),
            ("quanx", q_cap, q_dir / f"{f.stem}.list", f.stem),
        ):
            if sk := _count_unsupported(rules, cap):
                details = ", ".join(f"{k}={v}" for k, v in sorted(sk.items()))
                print(f"domain summary: {f.stem} skips unsupported rules for {plat}: {details}", file=sys.stderr)
            _write_lines(render_classical_domain_lines(rules, cap.rule_mappings, cap.unsupported_kinds, tag), out_path)
        egern_out = e_dir / f"{f.stem}.yaml"
        if egern := _egern_text(rules):
            egern_out.write_text(egern, encoding="utf-8")
        else:
            print(f"warning: skipping empty artifact output: {egern_out}", file=sys.stderr)
        if binary_inputs:
            (tmp_domain_dir / f"{f.stem}.json").write_text(_singbox_json_text(rules), encoding="utf-8")
            mihomo_entries = _mihomo_lines(f, rules, print_summary=True)
            if mihomo_entries:
                (tmp_domain_dir / f"{f.stem}.mihomo.txt").write_text("\n".join(mihomo_entries) + "\n", encoding="utf-8")
            else:
                print(f"custom domain list {f.stem} has no DOMAIN/DOMAIN-SUFFIX entries; skip mihomo mrs", file=sys.stderr)


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, spec in (
        ("export", ("data_dir", "output_dir", "--publish-policy")), ("normalize-classical", ("input_file", "output_file")),
        ("surge-list", ("input_file", "output_file")), ("quanx-list", ("input_file", "output_file", "policy_tag")),
        ("egern-yaml", ("input_file", "output_file")), ("mihomo-text", ("input_file", "output_file")),
        ("singbox-json", ("input_file", "output_file")), ("text-platform-dirs", ("rule_dir", "surge_dir", "quanx_dir", "egern_dir")),
        ("binary-input-dir", ("rule_dir", "output_dir")), ("domain-rule-manifest", ("rule_dir", "output_file")),
    ):
        sp = sub.add_parser(name)
        for arg in spec: sp.add_argument(arg)
    sp_custom = sub.add_parser("custom-dir")
    for arg in ("source_dir", "canonical_dir", "stage_domain_dir", "tmp_domain_dir"):
        sp_custom.add_argument(arg)
    sp_custom.add_argument("--binary-inputs", action="store_true")
    a = p.parse_args()
    if trace := os.environ.get("RULES_TRACE_DOMAIN_CLI_FILE"):
        Path(trace).parent.mkdir(parents=True, exist_ok=True)
        with Path(trace).open("a", encoding="utf-8") as fh: fh.write(f"{a.cmd}\n")
    try:
        if a.cmd == "export": export_lists(Path(a.data_dir), Path(a.output_dir), Path(a.publish_policy) if a.publish_policy else None)
        elif a.cmd == "normalize-classical": _write_lines([f"{r.kind},{r.value}" for r in _parse_classical(Path(a.input_file))], Path(a.output_file))
        elif a.cmd in {"surge-list", "quanx-list"}:
            inp, plat = Path(a.input_file), "surge" if a.cmd == "surge-list" else "quanx"
            rules, cap = _parse_classical(inp), PLATFORMS[plat].domain
            if sk := _count_unsupported(rules, cap):
                details = ", ".join(f"{k}={v}" for k, v in sorted(sk.items()))
                print(f"domain summary: {inp.stem} skips unsupported rules for {plat}: {details}", file=sys.stderr)
            _write_lines(render_classical_domain_lines(rules, cap.rule_mappings, cap.unsupported_kinds, None if plat == "surge" else a.policy_tag), Path(a.output_file))
        elif a.cmd == "egern-yaml":
            out = Path(a.output_file)
            if egern := _egern_text(_parse_classical(Path(a.input_file))): out.write_text(egern, encoding="utf-8")
            else: print(f"warning: skipping empty artifact output: {out}", file=sys.stderr)
        elif a.cmd == "mihomo-text": inp = Path(a.input_file); _write_lines(_mihomo_lines(inp, _parse_classical(inp)), Path(a.output_file))
        elif a.cmd == "singbox-json": Path(a.output_file).write_text(_singbox_json_text(_parse_classical(Path(a.input_file))), encoding="utf-8")
        elif a.cmd == "text-platform-dirs":
            s_dir, q_dir, e_dir = Path(a.surge_dir), Path(a.quanx_dir), Path(a.egern_dir)
            _reset_dirs(s_dir, q_dir, e_dir)
            s_cap, q_cap = PLATFORMS["surge"].domain, PLATFORMS["quanx"].domain
            for f in sorted(Path(a.rule_dir).glob("*.list"), key=lambda x: x.name):
                rules = _parse_classical(f)
                _write_lines(render_classical_domain_lines(rules, s_cap.rule_mappings, s_cap.unsupported_kinds), s_dir / f"{f.stem}.list")
                _write_lines(render_classical_domain_lines(rules, q_cap.rule_mappings, q_cap.unsupported_kinds, f.stem), q_dir / f"{f.stem}.list")
                if egern := _egern_text(rules): (e_dir / f"{f.stem}.yaml").write_text(egern, encoding="utf-8")
        elif a.cmd == "binary-input-dir":
            out_dir = Path(a.output_dir); _reset_dirs(out_dir)
            for f in sorted(Path(a.rule_dir).glob("*.list"), key=lambda x: x.name):
                rules = _parse_classical(f)
                (out_dir / f"{f.stem}.json").write_text(_singbox_json_text(rules), encoding="utf-8")
                _write_lines(_mihomo_lines(f, rules, print_summary=False), out_dir / f"{f.stem}.mihomo.txt")
        elif a.cmd == "custom-dir":
            export_custom_dir(Path(a.source_dir), Path(a.canonical_dir), Path(a.stage_domain_dir), Path(a.tmp_domain_dir), binary_inputs=a.binary_inputs)
        else: write_domain_rule_manifest(Path(a.rule_dir), Path(a.output_file))
        return 0
    except Exception as exc:
        print(str(exc), file=sys.stderr); return 1

if __name__ == "__main__":
    raise SystemExit(main())
