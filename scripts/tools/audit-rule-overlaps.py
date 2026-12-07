#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from domain_rules import capability_supports_domain_rule, compact_domain_rules, parse_classical_domain_file
from ip_rules import intervals_to_cidrs, merge_intervals, parse_classical_ip_intervals
from platform_capabilities import load_platform_capabilities


def _count_pairs(owners: dict[object, list[str]]) -> dict[tuple[str, str], int]:
    pairs: dict[tuple[str, str], int] = defaultdict(int)
    for names in owners.values():
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                pairs[(a, b)] += 1
    return pairs


def domain_and_platform_audit(root: Path) -> tuple[dict, dict]:
    caps = load_platform_capabilities().platforms
    by_plat = {name: {"unsupported_rules": 0, "affected_lists": 0, "by_kind": {}} for name in caps}
    owners: dict[tuple[str, str], list[str]] = defaultdict(list)
    suffix_owners: dict[str, list[str]] = defaultdict(list)
    lists, rules_by_list, internal = {}, {}, {}

    for path in sorted(root.glob("*.list")):
        rules, errors = parse_classical_domain_file(path, allow_single_label_suffix=True)
        if errors: raise ValueError("\n".join(errors))
        for plat, cap in caps.items():
            counts: dict[str, int] = defaultdict(int)
            for r in rules:
                if not capability_supports_domain_rule(cap.domain, r.kind, r.value): counts[r.kind] += 1
            if counts:
                e = by_plat[plat]; e["affected_lists"] += 1; e["unsupported_rules"] += sum(counts.values())
                for k, c in counts.items(): e["by_kind"][k] = e["by_kind"].get(k, 0) + c
        compacted, removed = compact_domain_rules(rules)
        if removed: internal[path.stem] = removed
        keys = {(r.kind, r.value) for r in compacted}
        lists[path.stem], rules_by_list[path.stem] = len(keys), keys
        for k in keys:
            owners[k].append(path.stem)
            if k[0] == "DOMAIN-SUFFIX": suffix_owners[k[1]].append(path.stem)

    pairs = _count_pairs(owners)
    top = [{"left": a, "right": b, "exact_rules": c} for (a, b), c in sorted(pairs.items(), key=lambda x: (-x[1], x[0]))[:100]]
    covered_counts: dict[tuple[str, str], int] = defaultdict(int)
    for left, left_keys in rules_by_list.items():
        for kind, val in left_keys:
            cov = set(owners.get((kind, val), ()))
            if kind in {"DOMAIN", "DOMAIN-SUFFIX"}:
                if kind == "DOMAIN" and (so := suffix_owners.get(val)): cov.update(so)
                idx = val.find(".")
                while idx != -1:
                    if so := suffix_owners.get(val[idx + 1:]): cov.update(so)
                    idx = val.find(".", idx + 1)
            cov.discard(left)
            for right in cov: covered_counts[(left, right)] += 1

    containments = sorted(
        [{
            "additional_semantic_rules": cov - (ex := pairs.get((l, r), 0) or pairs.get((r, l), 0)),
            "coverage_percent": round(cov * 100 / lists[l], 2), "covered_rules": cov, "exact_rules": ex,
            "left": l, "left_rules": lists[l], "right": r,
        } for (l, r), cov in covered_counts.items()],
        key=lambda x: (-x["coverage_percent"], -x["covered_rules"], -x["additional_semantic_rules"], x["left"], x["right"]),
    )
    ident_groups: dict[frozenset[tuple[str, str]], list[str]] = defaultdict(list)
    for name, keys in rules_by_list.items(): ident_groups[frozenset(keys)].append(name)
    identical = sorted([{"lists": sorted(ns), "rules": len(ks)} for ks, ns in ident_groups.items() if len(ns) > 1], key=lambda x: (-x["rules"], x["lists"]))
    return {
        "full_semantic_containment_pairs": sum(x["covered_rules"] == x["left_rules"] for x in containments),
        "identical_rule_sets": identical, "lists": len(lists), "rules": sum(lists.values()),
        "semantic_containment_pairs": len(containments), "internal_redundancy": internal,
        "top_exact_overlaps": top, "top_semantic_containments": containments[:100],
    }, by_plat


def ip_audit(root: Path) -> dict:
    lists, internal, owners = {}, {}, defaultdict(list)
    for path in sorted(root.glob("*.list")):
        rows, errors = parse_classical_ip_intervals(path, require_canonical=True)
        if errors: raise ValueError("\n".join(errors))
        v4, v6 = [(s, e) for _, v, s, e, _, _ in rows if v == 4], [(s, e) for _, v, s, e, _, _ in rows if v == 6]
        compact = intervals_to_cidrs(merge_intervals(v4), 4) + intervals_to_cidrs(merge_intervals(v6), 6)
        if len(rows) != len(compact): internal[path.stem] = len(rows) - len(compact)
        keys = set(compact); lists[path.stem] = len(keys)
        for k in keys: owners[k].append(path.stem)
    pairs = _count_pairs(owners)
    top = [{"left": a, "right": b, "exact_prefixes": c} for (a, b), c in sorted(pairs.items(), key=lambda x: (-x[1], x[0]))[:100]]
    return {"lists": len(lists), "prefixes": sum(lists.values()), "internal_redundancy": internal, "top_exact_overlaps": top}


def main() -> int:
    p = argparse.ArgumentParser(description="Audit canonical rule-set redundancy and cross-list overlap.")
    p.add_argument("canonical_root"); p.add_argument("--output", required=True); p.add_argument("--fail-internal", action="store_true")
    args = p.parse_args()
    root = Path(args.canonical_root)
    dom, plat = domain_and_platform_audit(root / "domain")
    result = {"schema_version": 2, "domain": dom, "ip": ip_audit(root / "ip"), "platform_conversion_losses": plat}
    out = Path(args.output); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"overlap audit: domain_lists={dom['lists']} ip_lists={result['ip']['lists']} domain_internal={sum(dom['internal_redundancy'].values())} ip_internal={sum(result['ip']['internal_redundancy'].values())} domain_full_containments={dom['full_semantic_containment_pairs']} domain_identical_groups={len(dom['identical_rule_sets'])}")
    return 1 if args.fail_internal and (dom["internal_redundancy"] or result["ip"]["internal_redundancy"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
