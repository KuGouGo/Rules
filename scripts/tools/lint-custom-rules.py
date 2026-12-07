#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from common_utils import Reporter
from domain_rules import parse_classical_domain_file
from ip_rules import parse_classical_ip_intervals

ROOT = Path(__file__).resolve().parents[2]
RULE_FILE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


@dataclass(frozen=True)
class LocatedRule:
    file: str
    path: Path
    line_no: int
    text: str
    value: str
    ip_span: tuple[int, int, int] | None = None

    @property
    def location(self) -> str:
        return f"{self.path}:{self.line_no}"


def load_rules(directory: Path, family: str, rep: Reporter) -> list[LocatedRule]:
    if not directory.exists(): return []
    out: list[LocatedRule] = []
    for path in sorted(p for p in directory.glob("*.list") if p.is_file()):
        if not RULE_FILE_NAME_RE.fullmatch(path.stem):
            rep.error(f"{path}:0 invalid custom rule filename; use lowercase letters, digits, and hyphens only")
        if family == "domain":
            rules, errs = parse_classical_domain_file(path, require_canonical=True)
            rep.errors.extend(errs)
            if not rules: rep.error(f"{path}:0 has no effective rules")
            out.extend(LocatedRule(path.name, path, r.line_no, r.text, r.value) for r in rules)
        else:
            rows, errs = parse_classical_ip_intervals(path, require_canonical=True)
            rep.errors.extend(errs)
            if not rows: rep.error(f"{path}:0 has no effective rules")
            out.extend(LocatedRule(path.name, path, ln, f"{k},{c}", c, (v, s, e)) for k, v, s, e, c, ln in rows)
    return out


def find_domain_conflicts(rules: list[LocatedRule]) -> list[tuple[LocatedRule, LocatedRule]]:
    by_file: dict[str, list[LocatedRule]] = defaultdict(list)
    for r in rules: by_file[r.file].append(r)
    conflicts: list[tuple[LocatedRule, LocatedRule]] = []
    for f_rules in by_file.values():
        sfx = {r.value: r for r in f_rules if r.text.startswith("DOMAIN-SUFFIX,")}
        if not sfx: continue
        for r in f_rules:
            if not r.text.startswith(("DOMAIN,", "DOMAIN-SUFFIX,")): continue
            if r.text.startswith("DOMAIN,") and r.value in sfx: conflicts.append((r, sfx[r.value]))
            idx = r.value.find(".")
            while idx != -1:
                if cov := sfx.get(r.value[idx + 1:]): conflicts.append((r, cov))
                idx = r.value.find(".", idx + 1)
    return conflicts


def find_ip_conflicts(rules: list[LocatedRule]) -> list[tuple[LocatedRule, LocatedRule]]:
    by_key: dict[tuple[str, int], list[tuple[int, int, LocatedRule]]] = defaultdict(list)
    for r in rules:
        ver, s, e = r.ip_span
        by_key[(r.file, ver)].append((s, e, r))
    conflicts: list[tuple[LocatedRule, LocatedRule]] = []
    for items in by_key.values():
        items.sort(key=lambda t: (t[0], -t[1]))
        active: list[tuple[int, LocatedRule]] = []
        for s, e, rule in items:
            active = [(ce, cov) for ce, cov in active if ce >= s]
            for ce, cov in active:
                if e <= ce: conflicts.append((rule, cov))
            active.append((e, rule))
    return conflicts


def main() -> int:
    p = argparse.ArgumentParser(description="Lint custom rule syntax and within-file redundancy.")
    p.add_argument("--domain-dir", default=str(ROOT / "sources" / "custom" / "domain"))
    p.add_argument("--ip-dir", default=str(ROOT / "sources" / "custom" / "ip"))
    args = p.parse_args()
    rep = Reporter()
    for covered, covering in find_domain_conflicts(load_rules(Path(args.domain_dir), "domain", rep)) + find_ip_conflicts(load_rules(Path(args.ip_dir), "ip", rep)):
        rep.error(f"{covered.location} {covered.text} is covered by {covering.text} at {covering.location}")
    if not rep.ok: rep.emit(); return 1
    print("custom rule quality checks passed"); return 0


if __name__ == "__main__":
    raise SystemExit(main())
