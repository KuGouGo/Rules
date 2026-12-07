#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REQUIRED_RULE_SETS = {"cn", "proxy", "proxy@cn"}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("manifest_file")
    p.add_argument("min_aggregate", type=int)
    args = p.parse_args()
    lists = json.loads(Path(args.manifest_file).read_text(encoding="utf-8")).get("lists", [])
    agg = next((e for e in lists if e.get("name") == "proxy@cn"), None)
    n = agg.get("rules", 0) if agg else 0
    print(f"domain derivative rule sets: proxy@cn={n} (min {args.min_aggregate})")
    errors = []
    if agg is None:
        errors.append("proxy@cn aggregate is missing")
    else:
        if n < args.min_aggregate: errors.append(f"proxy@cn rules too low: {n} < {args.min_aggregate}")
        if (agg.get("kind"), agg.get("base"), agg.get("attr")) != ("attr", "proxy", "cn"):
            errors.append("proxy@cn must be a cn attribute derivative of proxy")
    if missing := sorted(REQUIRED_RULE_SETS - {e.get("name", "") for e in lists}):
        errors.append("missing required derivative rule sets: " + ", ".join(missing))
    if errors:
        print("\n".join(errors), file=sys.stderr); return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
