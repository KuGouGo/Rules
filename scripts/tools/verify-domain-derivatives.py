#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


REQUIRED_RULE_SETS = {
    "cn",
    "proxy",
    "proxy@cn",
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest_file")
    parser.add_argument("min_aggregate", type=int)
    args = parser.parse_args()

    manifest = json.loads(Path(args.manifest_file).read_text(encoding="utf-8"))
    lists = manifest.get("lists", [])
    names = {entry.get("name", "") for entry in lists}
    aggregate = next(
        (entry for entry in lists if entry.get("name") == "proxy@cn"),
        None,
    )
    aggregate_rules = aggregate.get("rules", 0) if aggregate else 0

    print(
        "domain derivative rule sets: "
        f"proxy@cn={aggregate_rules} (min {args.min_aggregate})"
    )

    errors = []
    if aggregate is None:
        errors.append("proxy@cn aggregate is missing")
    else:
        if aggregate_rules < args.min_aggregate:
            errors.append(
                f"proxy@cn rules too low: {aggregate_rules} < {args.min_aggregate}"
            )
        if (
            aggregate.get("kind") != "attr"
            or aggregate.get("base") != "proxy"
            or aggregate.get("attr") != "cn"
        ):
            errors.append("proxy@cn must be a cn attribute derivative of proxy")

    required_rule_sets = set(REQUIRED_RULE_SETS)
    missing = sorted(required_rule_sets - names)
    if missing:
        errors.append("missing required derivative rule sets: " + ", ".join(missing))

    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
