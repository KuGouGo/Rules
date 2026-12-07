#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ipaddress
import sys
from pathlib import Path

from ip_rules import cidr_is_global_fast, parse_cidr_interval

IP_RULE_TYPES = {"IP-CIDR", "IP-CIDR6", "IP6-CIDR"}


def check_dir(dir_path: Path, label: str) -> list[str]:
    violations: list[str] = []
    if not dir_path.exists(): return violations
    for path in sorted(dir_path.glob("*.list")):
        allow_non_global = path.stem == "private"
        for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith("#"): continue
            parts = [part.strip() for part in line.split(",")]
            if parts[0] not in IP_RULE_TYPES: continue
            if len(parts) < 2 or not parts[1]:
                violations.append(f"{label}/{path.name}:{line_no}: missing CIDR value"); continue
            try: ver, s, e, _ = parse_cidr_interval(parts[1])
            except ValueError as exc:
                violations.append(f"{label}/{path.name}:{line_no}: invalid CIDR {parts[1]!r} ({exc})"); continue
            exp_v = 4 if parts[0] == "IP-CIDR" else 6
            if ver != exp_v:
                violations.append(f"{label}/{path.name}:{line_no}: {parts[0]} requires IPv{exp_v}, got {ipaddress.ip_network(parts[1], strict=False)}")
            if not allow_non_global and not cidr_is_global_fast(ver, s, e, parts[1]):
                violations.append(f"{label}/{path.name}:{line_no}: non-global CIDR outside private.list: {ipaddress.ip_network(parts[1], strict=False)}")
    return violations


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path); p.add_argument("label")
    args = p.parse_args()
    if violations := check_dir(args.directory, args.label):
        print("IP CIDR validity guard failed:\n" + "\n".join(violations), file=sys.stderr); return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
