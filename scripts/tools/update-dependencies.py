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
COMPILER_ASSETS: dict[str, tuple[tuple[str, str], ...]] = {
    "SagerNet/sing-box": (
        ("SING_BOX_SHA256_LINUX_AMD64", "sing-box-{version}-linux-amd64.tar.gz"),
        ("SING_BOX_SHA256_LINUX_ARM64", "sing-box-{version}-linux-arm64.tar.gz"),
        ("SING_BOX_SHA256_DARWIN_AMD64", "sing-box-{version}-darwin-amd64.tar.gz"),
        ("SING_BOX_SHA256_DARWIN_ARM64", "sing-box-{version}-darwin-arm64.tar.gz"),
    ),
    "MetaCubeX/mihomo": (
        ("MIHOMO_SHA256_LINUX_AMD64", "mihomo-linux-amd64-compatible-v{version}.gz"),
        ("MIHOMO_SHA256_LINUX_ARM64", "mihomo-linux-arm64-v{version}.gz"),
        ("MIHOMO_SHA256_DARWIN_AMD64", "mihomo-darwin-amd64-compatible-v{version}.gz"),
        ("MIHOMO_SHA256_DARWIN_ARM64", "mihomo-darwin-arm64-v{version}.gz"),
    ),
}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_RELEASE_ASSETS: dict[str, dict[str, str]] = {}
ACTION_FILES = sorted([*ROOT.glob(".github/workflows/*.yml"), *ROOT.glob(".github/workflows/*.yaml"), *ROOT.glob(".github/actions/**/action.yml"), *ROOT.glob(".github/actions/**/action.yaml")])
# None = follow the newest major release; an int pins updates to that major.
TRACKED_ACTIONS: dict[str, int | None] = {
    "actions/checkout": None,
    "actions/setup-python": None,
    "actions/cache": None,
    "actions/upload-artifact": None,
    "actions/download-artifact": None,
}
ALLOW_WORKFLOW_UPDATES_ENV = "RULES_ALLOW_WORKFLOW_UPDATES"
DEV_REQUIREMENTS = "pyproject.toml"
DEV_TOOLS = ("ruff", "mypy")


def latest_pypi_version(name: str) -> str:
    req = urllib.request.Request(f"https://pypi.org/pypi/{name}/json", headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp: payload = json.load(resp)
    version = payload.get("info", {}).get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9][0-9A-Za-z.+!-]*", version):
        raise RuntimeError(f"PyPI returned an invalid version for {name}: {version!r}")
    return version


def latest_release(repo: str) -> str:
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest", headers={"Accept": "application/vnd.github+json"})
    if token := os.environ.get("GITHUB_TOKEN"): req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp: payload = json.load(resp)
    assets: dict[str, str] = {}
    for asset in payload.get("assets", []):
        name, digest = asset.get("name"), asset.get("digest")
        if isinstance(name, str) and isinstance(digest, str) and digest.startswith("sha256:"):
            assets[name] = digest.removeprefix("sha256:")
    _RELEASE_ASSETS[repo] = assets
    return payload["tag_name"].removeprefix("v")


def latest_tag_in_major(repo: str, major: int | None) -> tuple[str, str]:
    out = subprocess.run(["git", "ls-remote", "--tags", f"https://github.com/{repo}"], capture_output=True, text=True, check=True).stdout
    rx = re.compile(rf"v{major if major is not None else r'[0-9]+'}\.\d+\.\d+")
    tags: dict[str, str] = {}
    for ln in out.splitlines():
        if "\t" not in ln:
            continue
        sha, ref = ln.split("\t", 1)
        if not ref.startswith("refs/tags/"):
            continue
        tag = ref.removeprefix("refs/tags/")
        peeled = tag.endswith("^{}")
        if peeled:
            tag = tag[:-3]
        if not rx.fullmatch(tag):
            continue
        if peeled or tag not in tags:
            tags[tag] = sha
    if not tags: raise RuntimeError(f"{repo} has no v{major if major is not None else '*'}.*.* tags")
    return max(tags.items(), key=lambda item: [int(x) for x in item[0][1:].split(".")])


def update_compilers(resolved: dict[str, str] | None = None, digests: dict[str, dict[str, str]] | None = None) -> list[str]:
    path = ROOT / "scripts/lib/common.sh"
    src, resolved, changed = path.read_text(encoding="utf-8"), ({r: latest_release(r) for r in COMPILERS.values()} if resolved is None else resolved), []
    digest_map = _RELEASE_ASSETS if digests is None else digests
    for var, repo in COMPILERS.items():
        latest, m = resolved[repo], re.search(rf'^{var}="([0-9.]+)"$', src, re.M)
        if not m: raise RuntimeError(f"{path} 中未找到 {var}")
        if m.group(1) != latest:
            src = src.replace(f'{var}="{m.group(1)}"', f'{var}="{latest}"', 1)
            changed.append(f"compiler {repo.split('/')[1]} {m.group(1)} -> {latest}")
        asset_specs = COMPILER_ASSETS.get(repo, ())
        sha_matches = [(sha_var, asset_tpl, re.search(rf'^{sha_var}="([^"]*)"$', src, re.M)) for sha_var, asset_tpl in asset_specs]
        present_sha = [item for item in sha_matches if item[2] is not None]
        if present_sha:
            if len(present_sha) != len(asset_specs):
                missing_vars = [sha_var for sha_var, _, sm in sha_matches if sm is None]
                raise RuntimeError(f"{path} 缺少 {repo} 的校验和变量: {', '.join(missing_vars)}")
            repo_digests = digest_map.get(repo, {})
            for sha_var, asset_tpl, sm in sha_matches:
                assert sm is not None
                asset_name = asset_tpl.format(version=latest)
                expected_digest = repo_digests.get(asset_name)
                if not isinstance(expected_digest, str) or not SHA256_RE.fullmatch(expected_digest):
                    raise RuntimeError(f"{repo} 缺少或包含无效 SHA-256 摘要 ({asset_name}): {expected_digest!r}")
                if sm.group(1) != expected_digest:
                    src = src.replace(f'{sha_var}="{sm.group(1)}"', f'{sha_var}="{expected_digest}"', 1)
                    changed.append(f"checksum {sha_var} -> {expected_digest}")
    if changed: path.write_text(src, encoding="utf-8")
    return changed


def update_actions(resolved: dict[str, tuple[str, str]] | None = None, skip_workflow_files: set[Path] | None = None) -> list[str]:
    if resolved is None: resolved = {r: latest_tag_in_major(r, m) for r, m in TRACKED_ACTIONS.items()}
    unpinned_rx = re.compile(r"uses:\s*([^\s@#]+)@([^\s#]+)")
    sha_rx = re.compile(r"^[0-9a-f]{40}$")
    planned: list[tuple[Path, str, list[str]]] = []
    for path in ACTION_FILES:
        src, notes = path.read_text(encoding="utf-8"), []
        for m in unpinned_rx.finditer(src):
            action_ref, version_ref = m.group(1), m.group(2)
            if action_ref.startswith(("./", "docker://")):
                continue
            if not sha_rx.fullmatch(version_ref):
                print(f"warning: unpinned action reference in {path}: {m.group(0)}", file=sys.stderr)
        for repo, (tag, sha) in resolved.items():
            rx, hit = re.compile(rf"uses: {re.escape(repo)}@([0-9a-f]{{40}})( # v[0-9.]+)?"), False

            def sub(m: re.Match[str], _r: str = repo, _t: str = tag, _s: str = sha) -> str:
                nonlocal hit
                if m.group(1) == _s and (m.group(2) or "") == f" # {_t}": return m.group(0)
                hit = True; return f"uses: {_r}@{_s} # {_t}"

            src = rx.sub(sub, src)
            if hit: notes.append(f"action {repo} -> {tag}")
        if notes: planned.append((path, src, notes))
    if skip_workflow_files is not None:
        blocked_set = set(skip_workflow_files)
    elif os.environ.get(ALLOW_WORKFLOW_UPDATES_ENV) == "1":
        blocked_set = set()  # a token with the workflows permission can push .github/workflows changes
    else:
        blocked_set = {p for p in ACTION_FILES if ".github/workflows/" in p.as_posix()}
    if blocked := [p for p, _, _ in planned if p in blocked_set]:
        raise RuntimeError(f"refusing to bump a third-party action inside a workflow file ({', '.join(p.as_posix() for p in blocked)}); pin it from .github/actions, or set RULES_AUTOMATION_TOKEN to a PAT with Workflows write so the scheduled update can publish it")
    changed = []
    for path, src, notes in planned: path.write_text(src, encoding="utf-8"); changed.extend(notes)
    return changed


def update_dev_tools(resolved: dict[str, str] | None = None) -> list[str]:
    path = ROOT / DEV_REQUIREMENTS
    if not path.is_file(): return []
    if resolved is None: resolved = {name: latest_pypi_version(name) for name in DEV_TOOLS}
    src, changed = path.read_text(encoding="utf-8"), []
    for name in DEV_TOOLS:
        m = re.search(rf'"{re.escape(name)}==([^"\s]+)"', src)
        if not m: raise RuntimeError(f"{path} is missing a pinned \"{name}==<version>\" dev dependency")
        latest = resolved[name]
        if m.group(1) != latest:
            src = src[:m.start(1)] + latest + src[m.end(1):]
            changed.append(f"dev-tool {name} {m.group(1)} -> {latest}")
    if changed: path.write_text(src, encoding="utf-8")
    return changed


def main() -> int:
    with ThreadPoolExecutor(max_workers=len(COMPILERS) + len(TRACKED_ACTIONS) + len(DEV_TOOLS)) as pool:
        cf = {r: pool.submit(latest_release, r) for r in COMPILERS.values()}
        af = {r: pool.submit(latest_tag_in_major, r, m) for r, m in TRACKED_ACTIONS.items()}
        df = {n: pool.submit(latest_pypi_version, n) for n in DEV_TOOLS}
        compilers, actions = {r: f.result() for r, f in cf.items()}, {r: f.result() for r, f in af.items()}
        dev_tools = {n: f.result() for n, f in df.items()}
    changed = update_compilers(compilers) + update_actions(actions) + update_dev_tools(dev_tools)
    print("\n".join(f"updated: {ln}" for ln in changed) if changed else "up-to-date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
