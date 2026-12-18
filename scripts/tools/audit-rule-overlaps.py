#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, TypedDict, TypeVar

from domain_rules import capability_supports_domain_rule, compact_domain_rules, parse_classical_domain_file
from ip_rules import format_cidr, intervals_to_cidrs, merge_intervals, parse_classical_ip_intervals
from platform_capabilities import load_platform_capabilities

_K = TypeVar("_K")


class _PlatformLoss(TypedDict):
    unsupported_rules: int
    affected_lists: int
    by_kind: dict[str, int]


def _count_pairs(owners: dict[_K, list[str]]) -> dict[tuple[str, str], int]:
    pairs: dict[tuple[str, str], int] = defaultdict(int)
    for names in owners.values():
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                pairs[(a, b)] += 1
    return pairs


def _merged_to_cidrs_and_bounds(intervals: list[tuple[int, int]], version: int) -> tuple[list[str], list[tuple[int, int]]]:
    max_bits = 32 if version == 4 else 128
    cidrs: list[str] = []
    bounds: list[tuple[int, int]] = []
    for start, end in intervals:
        while start <= end:
            max_len, lowbit = end - start + 1, start & -start
            size = lowbit if (start and lowbit <= max_len) else (1 << (max_len.bit_length() - 1))
            cidrs.append(format_cidr(version, start, max_bits - (size.bit_length() - 1)))
            bounds.append((start, start + size - 1))
            start += size
    return cidrs, bounds


def _intersect_cidr_bounds(
    a_bounds: list[tuple[int, int]],
    b_bounds: list[tuple[int, int]],
    version: int,
) -> tuple[int, int, int]:
    if not a_bounds or not b_bounds:
        return 0, 0, 0
    if a_bounds[0][0] > b_bounds[-1][1] or b_bounds[0][0] > a_bounds[-1][1]:
        return 0, 0, 0
    i = j = 0
    na, nb = len(a_bounds), len(b_bounds)
    a_hit = b_hit = 0
    last_a = last_b = -1
    inter: list[tuple[int, int]] = []
    while i < na and j < nb:
        as_, ae = a_bounds[i]
        bs, be = b_bounds[j]
        if ae < bs:
            i += 1
        elif be < as_:
            j += 1
        else:
            if i != last_a:
                a_hit += 1
                last_a = i
            if j != last_b:
                b_hit += 1
                last_b = j
            os_ = as_ if as_ >= bs else bs
            oe = ae if ae <= be else be
            if inter and os_ <= inter[-1][1] + 1:
                if oe > inter[-1][1]:
                    inter[-1] = (inter[-1][0], oe)
            else:
                inter.append((os_, oe))
            if ae <= be:
                i += 1
            else:
                j += 1
    inter_cidrs = len(intervals_to_cidrs(inter, version)) if inter else 0
    return a_hit, b_hit, inter_cidrs


def domain_and_platform_audit(root: Path) -> tuple[dict, dict]:
    caps = load_platform_capabilities().platforms
    by_plat: dict[str, _PlatformLoss] = {name: {"unsupported_rules": 0, "affected_lists": 0, "by_kind": {}} for name in caps}
    owners: dict[tuple[str, str], list[str]] = defaultdict(list)
    suffix_owners: dict[str, list[str]] = defaultdict(list)
    lists: dict[str, int] = {}
    rules_by_list: dict[str, set[tuple[str, str]]] = {}
    internal: dict[str, int] = {}

    for path in sorted(root.glob("*.list")):
        rules, errors = parse_classical_domain_file(path, allow_single_label_suffix=True)
        if errors: raise ValueError("\n".join(errors))
        for plat, cap in caps.items():
            counts: dict[str, int] = defaultdict(int)
            for r in rules:
                if not capability_supports_domain_rule(cap.domain, r.kind, r.value): counts[r.kind] += 1
            if counts:
                e = by_plat[plat]; e["affected_lists"] += 1; e["unsupported_rules"] += sum(counts.values())
                for kind, c in counts.items(): e["by_kind"][kind] = e["by_kind"].get(kind, 0) + c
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

    containment_rows: list[dict[str, Any]] = [{
        "additional_semantic_rules": cov - (ex := pairs.get((lft, rgt), 0) or pairs.get((rgt, lft), 0)),
        "coverage_percent": round(cov * 100 / lists[lft], 2), "covered_rules": cov, "exact_rules": ex,
        "left": lft, "left_rules": lists[lft], "right": rgt,
    } for (lft, rgt), cov in covered_counts.items()]
    containments = sorted(
        containment_rows,
        key=lambda x: (-x["coverage_percent"], -x["covered_rules"], -x["additional_semantic_rules"], x["left"], x["right"]),
    )
    ident_groups: dict[frozenset[tuple[str, str]], list[str]] = defaultdict(list)
    for name, keys in rules_by_list.items(): ident_groups[frozenset(keys)].append(name)
    identical_rows: list[dict[str, Any]] = [{"lists": sorted(ns), "rules": len(ks)} for ks, ns in ident_groups.items() if len(ns) > 1]
    identical = sorted(identical_rows, key=lambda x: (-x["rules"], x["lists"]))
    return {
        "full_semantic_containment_pairs": sum(x["covered_rules"] == x["left_rules"] for x in containments),
        "identical_rule_sets": identical, "lists": len(lists), "rules": sum(lists.values()),
        "semantic_containment_pairs": len(containments), "internal_redundancy": internal,
        "top_exact_overlaps": top, "top_semantic_containments": containments[:100],
    }, by_plat


def ip_audit(root: Path) -> dict:
    lists: dict[str, int] = {}
    internal: dict[str, int] = {}
    owners: dict[str, list[str]] = defaultdict(list)
    bounds_by_list: dict[str, tuple[list[tuple[int, int]], list[tuple[int, int]]]] = {}

    for path in sorted(root.glob("*.list")):
        rows, errors = parse_classical_ip_intervals(path, require_canonical=True)
        if errors: raise ValueError("\n".join(errors))
        v4 = [(s, e) for _, v, s, e, _, _ in rows if v == 4]
        v6 = [(s, e) for _, v, s, e, _, _ in rows if v == 6]
        m4, m6 = merge_intervals(v4), merge_intervals(v6)
        c4, b4 = _merged_to_cidrs_and_bounds(m4, 4)
        c6, b6 = _merged_to_cidrs_and_bounds(m6, 6)
        compact = c4 + c6
        if len(rows) != len(compact): internal[path.stem] = len(rows) - len(compact)
        keys = set(compact); lists[path.stem] = len(keys)
        bounds_by_list[path.stem] = (b4, b6)
        for k in keys: owners[k].append(path.stem)

    pairs = _count_pairs(owners)
    top = [{"left": a, "right": b, "exact_prefixes": c} for (a, b), c in sorted(pairs.items(), key=lambda x: (-x[1], x[0]))[:100]]

    names = sorted(lists)
    semantic_overlaps: list[dict] = []
    for i, a in enumerate(names):
        a4, a6 = bounds_by_list[a]
        for b in names[i + 1:]:
            b4, b6 = bounds_by_list[b]
            l4, r4, i4 = _intersect_cidr_bounds(a4, b4, 4)
            l6, r6, i6 = _intersect_cidr_bounds(a6, b6, 6)
            inter = i4 + i6
            if inter > 0:
                semantic_overlaps.append({
                    "exact_prefixes": pairs.get((a, b), 0),
                    "intersection_cidrs": inter,
                    "left": a,
                    "left_overlapping_prefixes": l4 + l6,
                    "right": b,
                    "right_overlapping_prefixes": r4 + r6,
                })
    semantic_overlaps.sort(
        key=lambda x: (
            -x["intersection_cidrs"],
            -(x["left_overlapping_prefixes"] + x["right_overlapping_prefixes"]),
            x["left"],
            x["right"],
        )
    )
    return {
        "lists": len(lists),
        "prefixes": sum(lists.values()),
        "internal_redundancy": internal,
        "overlapping_pairs": len(semantic_overlaps),
        "top_exact_overlaps": top,
        "top_semantic_overlaps": semantic_overlaps[:100],
    }


def render_step_summary(result: dict, asn_groups_data: dict | None = None) -> str:
    dom = result["domain"]
    ip = result["ip"]
    plat = result["platform_conversion_losses"]
    lines = [
        "## Rule Audit Summary",
        "",
        "| Category | Lists | Rules / Prefixes | Internal Redundancy |",
        "| --- | ---: | ---: | ---: |",
        f"| Domain | {dom['lists']} | {dom['rules']} | {sum(dom['internal_redundancy'].values())} |",
        f"| IP | {ip['lists']} | {ip['prefixes']} | {sum(ip['internal_redundancy'].values())} |",
        "",
    ]
    groups = asn_groups_data.get("groups", {}) if isinstance(asn_groups_data, dict) else {}
    if groups:
        lines.extend([
            "### ASN Groups",
            "",
            "| Group | Seed | Discovered | Effective |",
            "| --- | ---: | ---: | ---: |",
        ])
        for g in sorted(groups):
            entry = groups[g]
            lines.append(
                f"| `{g}` | {len(entry.get('seed', []))} | {len(entry.get('discovered', []))} | {len(entry.get('effective', []))} |"
            )
        lines.append("")

    lines.extend([
        "### Platform Conversion Losses",
        "",
        "| Platform | Affected Lists | Unsupported Rules | By Kind |",
        "| --- | ---: | ---: | --- |",
    ])
    for pname in sorted(plat):
        info = plat[pname]
        by_kind = ", ".join(f"{k}: {v}" for k, v in sorted(info.get("by_kind", {}).items())) or "-"
        lines.append(f"| `{pname}` | {info['affected_lists']} | {info['unsupported_rules']} | {by_kind} |")
    lines.append("")

    lines.extend(["### IP Semantic Overlaps", ""])
    ip_overlaps = ip.get("top_semantic_overlaps", [])
    if ip_overlaps:
        lines.extend([
            "| Left | Right | Intersection CIDRs | Left Overlapping | Right Overlapping | Exact Prefixes |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ])
        for row in ip_overlaps[:20]:
            lines.append(
                f"| `{row['left']}` | `{row['right']}` | {row['intersection_cidrs']} | "
                f"{row['left_overlapping_prefixes']} | {row['right_overlapping_prefixes']} | {row['exact_prefixes']} |"
            )
    else:
        lines.append("None")
    lines.append("")

    lines.extend(["### Top Domain Semantic Containments", ""])
    dom_cont = dom.get("top_semantic_containments", [])[:10]
    if dom_cont:
        lines.extend([
            "| Left | Right | Coverage | Covered / Total | Exact | Additional Semantic |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ])
        for row in dom_cont:
            lines.append(
                f"| `{row['left']}` | `{row['right']}` | {row['coverage_percent']}% | "
                f"{row['covered_rules']} / {row['left_rules']} | {row['exact_rules']} | {row['additional_semantic_rules']} |"
            )
    else:
        lines.append("None")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit canonical rule-set redundancy and cross-list overlap.")
    p.add_argument("canonical_root")
    p.add_argument("--output", required=True)
    p.add_argument("--fail-internal", action="store_true")
    p.add_argument("--step-summary", default="")
    p.add_argument("--asn-groups", default="")
    args = p.parse_args()
    root = Path(args.canonical_root)
    dom, plat = domain_and_platform_audit(root / "domain")
    result: dict[str, Any] = {"schema_version": 2, "domain": dom, "ip": ip_audit(root / "ip"), "platform_conversion_losses": plat}
    out = Path(args.output); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.step_summary:
        asn_path = Path(args.asn_groups) if args.asn_groups else (root / "ip" / "asn-groups.json")
        asn_data = json.loads(asn_path.read_text(encoding="utf-8")) if asn_path.is_file() else None
        summary_path = Path(args.step_summary)
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        with summary_path.open("a", encoding="utf-8") as fh:
            fh.write(render_step_summary(result, asn_data))
    print(
        f"overlap audit: domain_lists={dom['lists']} ip_lists={result['ip']['lists']} "
        f"domain_internal={sum(dom['internal_redundancy'].values())} ip_internal={sum(result['ip']['internal_redundancy'].values())} "
        f"domain_full_containments={dom['full_semantic_containment_pairs']} "
        f"domain_identical_groups={len(dom['identical_rule_sets'])} "
        f"ip_semantic_overlaps={result['ip']['overlapping_pairs']}"
    )
    return 1 if args.fail_internal and (dom["internal_redundancy"] or result["ip"]["internal_redundancy"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
