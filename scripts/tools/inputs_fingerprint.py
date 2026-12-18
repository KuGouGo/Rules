#!/usr/bin/env python3
"""Fingerprint everything that determines the published rule artifacts.

The fingerprint covers the build code/config (git tree hashes of the paths that
trigger a push build) plus the normalized canonical rule data in
``<artifacts>/.canonical``. Scheduled runs compare it with the ``[inputs ...]``
tag recorded in the published branch commits and skip the full build when
nothing changed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

CODE_PATHS = ("Makefile", "config", "scripts", "sources/custom", "templates")
TAG_RE = re.compile(r"\[inputs ([0-9a-f]{64})\]")


def _git_tree_hash(repo: Path, rel: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), "rev-parse", f"HEAD:{rel}"], capture_output=True, text=True, check=False)
    return proc.stdout.strip() if proc.returncode == 0 else "-"


def compute_fingerprint(repo: Path, artifacts: Path) -> str:
    canonical = artifacts / ".canonical"
    files = sorted(p for p in canonical.rglob("*") if p.is_file()) if canonical.is_dir() else []
    if not files:
        raise SystemExit(f"no canonical rule data found in {canonical}")
    h = hashlib.sha256()
    h.update(b"rules-inputs-v1\n")
    for rel in CODE_PATHS:
        h.update(f"code\t{rel}\t{_git_tree_hash(repo, rel)}\n".encode())
    for path in files:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        h.update(f"data\t{path.relative_to(canonical).as_posix()}\t{digest}\n".encode())
    return h.hexdigest()


def extract_tag(message: str) -> str | None:
    m = TAG_RE.search(message)
    return m.group(1) if m else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_compute = sub.add_parser("compute", help="print the inputs fingerprint")
    p_compute.add_argument("repo", type=Path)
    p_compute.add_argument("artifacts", type=Path)
    p_extract = sub.add_parser("extract", help="print the [inputs ...] tag from a commit message on stdin")
    p_extract.set_defaults()
    args = parser.parse_args(argv)
    if args.command == "compute":
        print(compute_fingerprint(args.repo, args.artifacts))
        return 0
    tag = extract_tag(sys.stdin.read())
    if tag:
        print(tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
