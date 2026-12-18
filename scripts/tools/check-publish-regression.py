#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from artifact_stats import count_entries, count_entries_text
from platform_capabilities import load_platform_capabilities


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=check,
    )


def check_publish_regression(
    repo: Path,
    artifacts: Path,
    *,
    max_drop: float = 0.30,
    min_baseline: int = 20,
) -> tuple[list[str], int]:
    registry = load_platform_capabilities()
    errors: list[str] = []
    checked_branches = 0

    for plat_name, plat in registry.platforms.items():
        branch = plat.branch
        ref = f"origin/{branch}"
        if _git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}", check=False).returncode != 0:
            continue
        checked_branches += 1
        ls_proc = _git(repo, "ls-tree", "-r", "--name-only", ref, "domain", "ip", check=False)
        if ls_proc.returncode != 0:
            continue
        for rel in (ln.strip() for ln in ls_proc.stdout.splitlines() if ln.strip()):
            if "/" not in rel:
                continue
            section, filename = rel.split("/", 1)
            if section not in {"domain", "ip"}:
                continue
            new_path = artifacts / section / plat_name / filename
            if not new_path.is_file():
                errors.append(f"{branch}: missing previously published file {rel}")
                continue
            if new_path.suffix in {".list", ".yaml"}:
                show_proc = _git(repo, "show", f"{ref}:{rel}", check=False)
                if show_proc.returncode != 0:
                    errors.append(f"{branch}: failed to read previous {rel} from {ref}")
                    continue
                old_count = count_entries_text(show_proc.stdout, new_path.suffix)
                new_count = count_entries(new_path)
                if old_count is not None and new_count is not None and old_count >= min_baseline:
                    floor = old_count * (1.0 - max_drop)
                    if new_count < floor:
                        drop_pct = (old_count - new_count) / old_count * 100.0
                        errors.append(
                            f"{branch}: {rel} entry count dropped from {old_count} to {new_count} "
                            f"(-{drop_pct:.1f}%, max allowed -{max_drop * 100.0:.0f}%)"
                        )
    return errors, checked_branches


def main() -> int:
    p = argparse.ArgumentParser(description="Guard against disappeared files or sudden entry-count drops vs origin branches.")
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--artifacts", type=Path, required=True)
    p.add_argument("--max-drop", type=float, default=0.30)
    p.add_argument("--min-baseline", type=int, default=20)
    args = p.parse_args()

    errors, checked = check_publish_regression(
        args.repo,
        args.artifacts,
        max_drop=args.max_drop,
        min_baseline=args.min_baseline,
    )
    if errors:
        if os.environ.get("RULES_ALLOW_REGRESSION") == "1":
            for err in errors:
                print(f"::warning::{err}", file=sys.stderr)
            print(f"publish regression check bypassed via RULES_ALLOW_REGRESSION=1 ({len(errors)} warning(s))")
            return 0
        print("publish regression guard failed:\n" + "\n".join(errors), file=sys.stderr)
        return 1
    print(f"publish regression check passed ({checked} branch(es))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
