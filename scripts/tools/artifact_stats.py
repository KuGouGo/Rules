#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from common_utils import atomic_write_text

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


def write_sources_json(output: Path, dlc_url: str, dlc_commit: str, ip_specs: list[str]) -> None:
    ip_sources: dict[str, dict[str, str]] = {}
    for spec in ip_specs:
        name, sep1, rest = spec.partition("=")
        url, sep2, path_str = rest.partition("=")
        if not sep1 or not sep2 or not name or not path_str:
            raise ValueError(f"invalid source spec (expected name=url=path): {spec!r}")
        h = hashlib.sha256()
        with Path(path_str).open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        ip_sources[name] = {"url": url, "sha256": h.hexdigest()}
    payload = {
        "domain": {"dlc": {"url": dlc_url, "commit": dlc_commit}},
        "ip": dict(sorted(ip_sources.items())),
    }
    atomic_write_text(output, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def read_dlc_short_commit(sources_file: Path) -> str:
    if not sources_file.is_file():
        return ""
    data = json.loads(sources_file.read_text(encoding="utf-8"))
    commit = data.get("domain", {}).get("dlc", {}).get("commit", "")
    return commit[:7] if isinstance(commit, str) else ""


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    sp_count = sub.add_parser("count")
    sp_count.add_argument("file", type=Path)

    sp_ip = sub.add_parser("ip-counts")
    sp_ip.add_argument("file", type=Path)

    sp_mrs = sub.add_parser("check-mrs")
    sp_mrs.add_argument("dirs", type=Path, nargs="+")

    sp_src = sub.add_parser("write-sources-json")
    sp_src.add_argument("--output", type=Path, required=True)
    sp_src.add_argument("--dlc-url", required=True)
    sp_src.add_argument("--dlc-commit", required=True)
    sp_src.add_argument("--ip-source", action="append", default=[])

    sp_dlc = sub.add_parser("read-dlc-commit")
    sp_dlc.add_argument("sources_file", type=Path)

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
    if args.cmd == "write-sources-json":
        write_sources_json(args.output, args.dlc_url, args.dlc_commit, list(args.ip_source))
        return 0
    if args.cmd == "read-dlc-commit":
        print(read_dlc_short_commit(args.sources_file))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
