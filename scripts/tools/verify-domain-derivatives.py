#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from domain_publish_policy import GEO_NOT_CN, PER_CATEGORY_CN_DERIVATIVES, load_publish_policy

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PUBLISH_POLICY = ROOT / "config" / "domain-publish-policy.json"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("manifest_file")
    p.add_argument("min_aggregate", type=int)
    p.add_argument("--publish-policy", type=Path, default=DEFAULT_PUBLISH_POLICY)
    args = p.parse_args()

    policy = load_publish_policy(args.publish_policy)
    proxy_name = policy.output_renames.get(GEO_NOT_CN, "proxy")
    agg_name = f"{proxy_name}@cn"
    required_rule_sets = {"cn", proxy_name, agg_name}

    lists = json.loads(Path(args.manifest_file).read_text(encoding="utf-8")).get("lists", [])
    by_name = {e.get("name", ""): e for e in lists if isinstance(e, dict)}
    agg = by_name.get(agg_name)
    n = agg.get("rules", 0) if agg else 0
    print(f"domain derivative rule sets: {agg_name}={n} (min {args.min_aggregate})")

    errors: list[str] = []
    if agg is None:
        errors.append(f"{agg_name} aggregate is missing")
    else:
        if n < args.min_aggregate:
            errors.append(f"{agg_name} rules too low: {n} < {args.min_aggregate}")
        if (agg.get("kind"), agg.get("base"), agg.get("attr")) != ("attr", proxy_name, "cn"):
            errors.append(f"{agg_name} must be a cn attribute derivative of {proxy_name}")
    if missing := sorted(required_rule_sets - set(by_name)):
        errors.append("missing required derivative rule sets: " + ", ".join(missing))

    for cat in sorted(PER_CATEGORY_CN_DERIVATIVES):
        out_base = policy.output_renames.get(cat, cat)
        deriv_name = f"{out_base}@cn"
        deriv = by_name.get(deriv_name)
        if out_base in by_name and deriv is None:
            errors.append(f"{deriv_name} derivative is missing for published category {out_base}")
        elif deriv is not None:
            if deriv.get("rules", 0) <= 0:
                errors.append(f"{deriv_name} rules must be positive")
            if (deriv.get("kind"), deriv.get("base"), deriv.get("attr")) != ("attr", out_base, "cn"):
                errors.append(f"{deriv_name} must be a cn attribute derivative of {out_base}")

    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
