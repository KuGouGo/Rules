#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from domain_rules import capability_supports_domain_rule, parse_classical_domain_file, render_mihomo_domain_entry
from platform_capabilities import load_platform_capabilities

MARKER = "<!-- artifact-table -->"
LICENSE_MARKER = "<!-- license-footer -->"
LICENSE_FRAGMENT = "_license.md"


def _line_count(path: Path, yaml: bool = False) -> int:
    lines = path.read_text(encoding="utf-8").splitlines()
    return sum(1 for ln in lines if (ln.lstrip().startswith("- ") if yaml else (ln.strip() and not ln.lstrip().startswith("#"))))


def collect_rows(platform: str, artifact_root: Path) -> list[tuple[str, int]]:
    rows: list[tuple[str, int]] = []
    if platform in {"surge", "quanx", "egern"}:
        ext, is_yaml = ("yaml", True) if platform == "egern" else ("list", False)
        for sec in ("domain", "ip"):
            for p in sorted((artifact_root / sec / platform).glob(f"*.{ext}")): rows.append((f"{sec}/{p.name}", _line_count(p, is_yaml)))
    elif platform in {"sing-box", "mihomo"}:
        cap, ext = load_platform_capabilities().platform(platform).domain, ("srs" if platform == "sing-box" else "mrs")
        for sec in ("domain", "ip"):
            art_dir, canon_dir = artifact_root / sec / platform, artifact_root / ".canonical" / sec
            if not canon_dir.is_dir(): continue
            for p in sorted(canon_dir.glob("*.list")):
                if not (art_dir / f"{p.stem}.{ext}").exists(): continue
                if sec == "ip": count = _line_count(p)
                else:
                    rules, errs = parse_classical_domain_file(p, allow_single_label_suffix=True)
                    if errs: raise ValueError("\n".join(errs))
                    count = len({e for r in rules for e in render_mihomo_domain_entry(r.kind, r.value, cap.rule_mappings, cap.unsupported_kinds)}) if platform == "mihomo" else sum(1 for r in rules if capability_supports_domain_rule(cap, r.kind, r.value))
                rows.append((f"{sec}/{p.stem}.{ext}", count))
    else:
        raise ValueError(f"unsupported platform: {platform}")
    return rows


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--platform", required=True); p.add_argument("--artifact-root", required=True, type=Path)
    p.add_argument("--template", required=True, type=Path); p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    rows = collect_rows(a.platform, a.artifact_root)
    if not rows: print(f"no artifacts found for platform {a.platform} under {a.artifact_root}", file=sys.stderr); return 1
    table = "\n".join(["## 产物清单", "", "| 列表 | 条目数 |", "| --- | ---: |", *(f"| {n} | {c} |" for n, c in rows)]) + "\n"
    tpl = a.template.read_text(encoding="utf-8")
    rendered = tpl.replace(MARKER, table.rstrip("\n")) if MARKER in tpl else tpl.rstrip("\n") + "\n\n" + table
    if LICENSE_MARKER in rendered:
        license_path = a.template.parent / LICENSE_FRAGMENT
        if not license_path.is_file():
            print(f"missing shared license fragment: {license_path}", file=sys.stderr)
            return 1
        rendered = rendered.replace(LICENSE_MARKER, license_path.read_text(encoding="utf-8").rstrip("\n"))
    a.output.write_text(rendered, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
