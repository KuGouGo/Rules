#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from ip_rules import iter_iptoasn_rows


def _compile_combined(patterns: list[str]) -> re.Pattern[str] | None:
    if not patterns:
        return None
    for pat in patterns:
        try:
            re.compile(pat, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"invalid ASN discovery pattern {pat!r}: {exc}") from exc
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


def load_snapshot_asns(paths: list[Path], all_inc_rx: re.Pattern[str] | None) -> dict[str, set[str]]:
    if all_inc_rx is None:
        return {}
    desc_cache: dict[bytes, bool] = {}
    matched: set[bytes] = set()
    by_asn: dict[bytes, set[bytes]] = {}
    search = all_inc_rx.search
    for path in paths:
        for _, _, _, asn, desc, _ in iter_iptoasn_rows(path):
            if desc is None or asn == b"0":
                continue
            hit = desc_cache.get(desc)
            if hit is None:
                hit = search(desc.decode("utf-8", "replace")) is not None
                desc_cache[desc] = hit
            if hit:
                matched.add(asn)
            by_asn.setdefault(asn, set()).add(desc)
    return {a.decode("ascii"): {d.decode("utf-8", "replace") for d in by_asn[a]} for a in matched}


def discover_group(seed: list[int], rules: dict, descriptions: dict[str, set[str]], group_name: str = "") -> dict:
    inc_rx, exc_rx = _compile_combined(rules["include"]), _compile_combined(rules.get("exclude", []))
    seed_set = {str(a) for a in seed}
    cands = sorted(
        (int(asn), "/".join(sorted(descs)))
        for asn, descs in descriptions.items()
        if asn not in seed_set
        and inc_rx
        and any(inc_rx.search(t) for t in descs)
        and not (exc_rx and any(exc_rx.search(t) for t in descs))
    )
    label = group_name or "group"
    for a, d in cands:
        print(f"::warning::ASN discovery candidate for {label}: AS{a} {d}")
    return {
        "seed": sorted(seed),
        "discovered": [],
        "candidates": [a for a, _ in cands],
        "effective": sorted(seed),
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("config", type=Path)
    p.add_argument("snapshots", nargs="+", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    asn_groups, discovery = cfg.get("asn_groups", {}), cfg.get("asn_discovery", {})
    if unknown := sorted(set(discovery) - set(asn_groups)):
        raise ValueError(f"asn_discovery references unknown groups: {', '.join(unknown)}")
    for r in discovery.values():
        _compile_combined(r["include"])
        _compile_combined(r.get("exclude", []))
    descriptions = load_snapshot_asns(args.snapshots, _compile_combined([pat for r in discovery.values() for pat in r["include"]]))
    groups = {
        g: (
            {"seed": sorted(s), "discovered": [], "candidates": [], "effective": sorted(s)}
            if g not in discovery
            else discover_group(s, discovery[g], descriptions, group_name=g)
        )
        for g, s in asn_groups.items()
    }
    for g in sorted(groups):
        e = groups[g]
        print(f"asn groups effective: {g} seed={len(e['seed'])} discovered={len(e['discovered'])} effective={len(e['effective'])}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"groups": groups}, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"asn group discovery failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
