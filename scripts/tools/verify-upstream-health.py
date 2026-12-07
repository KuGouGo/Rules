#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ip_rules import parse_cidr_interval

FAMILY_VERSIONS = {"ipv4": {4}, "ipv6": {6}, "dual": {4, 6}}


def main() -> int:
    p = argparse.ArgumentParser()
    for name in ("config", "section", "name", "raw", "normalized"): p.add_argument(name)
    a = p.parse_args()
    pol = json.loads(Path(a.config).read_text(encoding="utf-8"))[a.section][a.name]["health"]
    raw, norm = Path(a.raw), Path(a.normalized)
    raw_bytes = raw.stat().st_size if raw.is_file() else sum(e.stat().st_size for e in raw.rglob("*") if e.is_file()) if raw.is_dir() else 0
    if norm.is_dir(): entries: list[str] | list[Path] = [e for e in norm.rglob("*") if e.is_file()]
    elif norm.is_file(): entries = [ln.strip() for ln in norm.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    else: entries = []
    errors = []
    if raw_bytes < pol["min_raw_bytes"]: errors.append(f"raw bytes {raw_bytes} < {pol['min_raw_bytes']}")
    if len(entries) < pol["min_entries"]: errors.append(f"normalized entries {len(entries)} < {pol['min_entries']}")
    if norm.is_file() and pol["family"] != "any":
        if (expected := FAMILY_VERSIONS.get(pol["family"])) is None:
            errors.append(f"unknown address family policy: {pol['family']}")
        else:
            versions, invalid = set(), 0
            for ln in entries:
                val = ln.split(",", 1)[-1].split(",", 1)[0] if ln.startswith("IP-CIDR") else ln
                try: versions.add(parse_cidr_interval(val)[0])
                except ValueError: invalid += 1
            if invalid: errors.append(f"{invalid} normalized entries are not IP networks")
            if versions != expected: errors.append(f"address family {pol['family']} not satisfied; found {sorted(versions)}")
    print(json.dumps({"source": a.name, "status": "ok" if not errors else "semantic_regression", "raw_bytes": raw_bytes, "entries": len(entries), "errors": errors}, sort_keys=True))
    if errors and pol["requirement"] == "required":
        print(f"required upstream {a.name} failed health: {'; '.join(errors)}", file=sys.stderr); return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
