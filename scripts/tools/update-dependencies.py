#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPILERS = {"SING_BOX_VERSION": "SagerNet/sing-box", "MIHOMO_VERSION": "MetaCubeX/mihomo"}
ACTION_FILES = sorted([*ROOT.glob(".github/workflows/*.yml"), *ROOT.glob(".github/workflows/*.yaml"), *ROOT.glob(".github/actions/**/action.yml"), *ROOT.glob(".github/actions/**/action.yaml")])
TRACKED_ACTIONS = {"actions/setup-python": 7, "actions/cache": 6, "actions/upload-artifact": 7, "actions/download-artifact": 8}


def latest_release(repo: str) -> str:
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest", headers={"Accept": "application/vnd.github+json"})
    if token := os.environ.get("GITHUB_TOKEN"): req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp: return json.load(resp)["tag_name"].removeprefix("v")


def latest_tag_in_major(repo: str, major: int) -> tuple[str, str]:
    out = subprocess.run(["git", "ls-remote", "--tags", f"https://github.com/{repo}"], capture_output=True, text=True, check=True).stdout
    rx = re.compile(rf"v{major}\.\d+\.\d+")
    versions = [(ref.removeprefix("refs/tags/"), sha) for sha, ref in (ln.split("\t") for ln in out.splitlines()) if rx.fullmatch(ref.removeprefix("refs/tags/"))]
    if not versions: raise RuntimeError(f"{repo} has no v{major}.*.* tags")
    return max(versions, key=lambda item: [int(x) for x in item[0][1:].split(".")])


def update_compilers(resolved: dict[str, str] | None = None) -> list[str]:
    path = ROOT / "scripts/lib/common.sh"
    src, resolved, changed = path.read_text(encoding="utf-8"), ({r: latest_release(r) for r in COMPILERS.values()} if resolved is None else resolved), []
    for var, repo in COMPILERS.items():
        latest, m = resolved[repo], re.search(rf'^{var}="([0-9.]+)"$', src, re.M)
        if not m: raise RuntimeError(f"{path} 中未找到 {var}")
        if m.group(1) != latest:
            src = src.replace(f'{var}="{m.group(1)}"', f'{var}="{latest}"', 1)
            changed.append(f"compiler {repo.split('/')[1]} {m.group(1)} -> {latest}")
    if changed: path.write_text(src, encoding="utf-8")
    return changed


def update_actions(resolved: dict[str, tuple[str, str]] | None = None, skip_workflow_files: set[Path] | None = None) -> list[str]:
    if resolved is None: resolved = {r: latest_tag_in_major(r, m) for r, m in TRACKED_ACTIONS.items()}
    planned: list[tuple[Path, str, list[str]]] = []
    for path in ACTION_FILES:
        src, notes = path.read_text(encoding="utf-8"), []
        for repo, (tag, sha) in resolved.items():
            rx, hit = re.compile(rf"uses: {re.escape(repo)}@([0-9a-f]{{40}})( # v[0-9.]+)?"), False

            def sub(m: re.Match[str], _r: str = repo, _t: str = tag, _s: str = sha) -> str:
                nonlocal hit
                if m.group(1) == _s and (m.group(2) or "") == f" # {_t}": return m.group(0)
                hit = True; return f"uses: {_r}@{_s} # {_t}"

            src = rx.sub(sub, src)
            if hit: notes.append(f"action {repo} -> {tag}")
        if notes: planned.append((path, src, notes))
    blocked_set = {p for p in ACTION_FILES if ".github/workflows/" in p.as_posix()} if skip_workflow_files is None else set(skip_workflow_files)
    if blocked := [p for p, _, _ in planned if p in blocked_set]:
        raise RuntimeError(f"refusing to bump a third-party action inside a workflow file ({', '.join(p.as_posix() for p in blocked)}); pin it from .github/actions so the scheduled update can publish it")
    changed = []
    for path, src, notes in planned: path.write_text(src, encoding="utf-8"); changed.extend(notes)
    return changed


def main() -> int:
    with ThreadPoolExecutor(max_workers=len(COMPILERS) + len(TRACKED_ACTIONS)) as pool:
        cf = {r: pool.submit(latest_release, r) for r in COMPILERS.values()}
        af = {r: pool.submit(latest_tag_in_major, r, m) for r, m in TRACKED_ACTIONS.items()}
        compilers, actions = {r: f.result() for r, f in cf.items()}, {r: f.result() for r, f in af.items()}
    changed = update_compilers(compilers) + update_actions(actions)
    print("\n".join(f"updated: {ln}" for ln in changed) if changed else "up-to-date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
