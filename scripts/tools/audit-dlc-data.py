#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from domain_publish_policy import GEO_CN, GEO_NOT_CN, filter_geo_not_cn_against_cn
from domain_rules import GEOGRAPHIC_BASE_EXCLUDED_ATTRS, load_dlc_tree, resolve_dlc_name


def audit(data_dir: Path) -> list[str]:
    errors: list[str] = []
    direct, includes, affiliated = load_dlc_tree(data_dir, collect_errors=errors)
    if not direct:
        return ["data directory is empty"]
    for name, incs in includes.items():
        for inc in incs:
            if inc.target not in direct and inc.target not in affiliated:
                errors.append(f"{name}:{inc.line}: include target missing: {inc.target}")
    cache: dict[str, list] = {}
    cn_rules, cn_err = resolve_dlc_name(direct, includes, affiliated, GEO_CN, set(), cache)
    not_cn_rules, not_cn_err = resolve_dlc_name(direct, includes, affiliated, GEO_NOT_CN, set(), cache)
    errors.extend(cn_err + not_cn_err)
    cn_eff = [r for r in cn_rules if GEOGRAPHIC_BASE_EXCLUDED_ATTRS[GEO_CN].isdisjoint(r.attrs)]
    not_cn_base = [r for r in not_cn_rules if GEOGRAPHIC_BASE_EXCLUDED_ATTRS[GEO_NOT_CN].isdisjoint(r.attrs)]
    not_cn_eff = filter_geo_not_cn_against_cn(not_cn_base, cn_eff)
    if not cn_eff:
        errors.append(f"{GEO_CN} resolves to no effective base rules")
    if not not_cn_eff:
        errors.append(f"{GEO_NOT_CN} resolves to no effective base rules")
    return errors


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("data_dir", type=Path)
    p.add_argument("--warn-only", action="store_true")
    args = p.parse_args()
    if errors := audit(args.data_dir):
        print(f"DLC data audit found {len(errors)} hard problem(s):\n" + "\n".join(f"  - {e}" for e in errors), file=sys.stderr)
        if args.warn_only:
            print("DLC data audit problems reported in warn-only mode")
            return 0
        return 1
    print("DLC data audit passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
