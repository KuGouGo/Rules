#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

MRS_MAGIC = b"\x28\xb5\x2f\xfd"


def count_entries_text(text: str, suffix: str) -> int | None:
    if suffix == ".list":
        return sum(1 for raw in text.splitlines() if (s := raw.strip()) and not s.startswith("#"))
    if suffix == ".yaml":
        return sum(1 for raw in text.splitlines() if raw.lstrip().startswith("- "))
    return None


def count_entries(path: Path) -> int | None:
    if path.suffix not in {".list", ".yaml"}:
        return None
    return count_entries_text(path.read_text(encoding="utf-8"), path.suffix)


def count_ip_entries(path: Path) -> tuple[int, int]:
    v4 = 0
    v6 = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        kind = line.split(",", 1)[0].strip()
        if kind == "IP-CIDR":
            v4 += 1
        elif kind in {"IP-CIDR6", "IP6-CIDR"}:
            v6 += 1
    return v4, v6


def check_mrs_magic(paths: list[Path]) -> list[str]:
    errors: list[str] = []
    for path in paths:
        try:
            with path.open("rb") as fh:
                head = fh.read(len(MRS_MAGIC))
        except OSError as exc:
            errors.append(f"failed to read {path}: {exc}")
            continue
        if head != MRS_MAGIC:
            errors.append(f"invalid .mrs header magic in {path}: got {head.hex()!r}, expected {MRS_MAGIC.hex()!r}")
    return errors


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    sp_count = sub.add_parser("count")
    sp_count.add_argument("file", type=Path)

    sp_ip = sub.add_parser("ip-counts")
    sp_ip.add_argument("file", type=Path)

    sp_mrs = sub.add_parser("check-mrs")
    sp_mrs.add_argument("dirs", type=Path, nargs="+")

    args = p.parse_args()
    if args.cmd == "count":
        n = count_entries(args.file)
        if n is None:
            print(f"unsupported file format for entry counting: {args.file}", file=sys.stderr)
            return 1
        print(n)
        return 0
    if args.cmd == "ip-counts":
        v4, v6 = count_ip_entries(args.file)
        print(f"{v4} {v6}")
        return 0
    if args.cmd == "check-mrs":
        files: list[Path] = []
        for directory in args.dirs:
            if directory.is_dir():
                files.extend(sorted(directory.glob("*.mrs")))
        if not files:
            print("mihomo .mrs spot-check checked 0 files", file=sys.stderr)
            return 1
        if errors := check_mrs_magic(files):
            print("mihomo .mrs magic check failed:\n" + "\n".join(errors), file=sys.stderr)
            return 1
        print(f"mihomo binary spot-check passed ({len(files)} file(s))")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
