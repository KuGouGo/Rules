#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from common_utils import Reporter, atomic_write_text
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
            rules, errs = parse_classical_domain_file(path, require_canonical=True, allow_single_label_suffix=True, require_lowercase_regex=True)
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
        if r.ip_span is None:
            raise TypeError(f"{r.location}: IP rule is missing its parsed span")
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


def find_cross_file_domain_overlaps(rules: list[LocatedRule]) -> list[tuple[LocatedRule, LocatedRule]]:
    exact_seen: dict[tuple[str, str], LocatedRule] = {}
    sfx_by_val: dict[str, list[LocatedRule]] = defaultdict(list)
    for r in rules:
        if r.text.startswith("DOMAIN-SUFFIX,"):
            sfx_by_val[r.value].append(r)
    overlaps: list[tuple[LocatedRule, LocatedRule]] = []
    for r in rules:
        key = (r.text.split(",", 1)[0], r.value)
        prev = exact_seen.get(key)
        if prev is not None and prev.file != r.file:
            overlaps.append((r, prev))
        elif prev is None:
            exact_seen[key] = r
        if not r.text.startswith(("DOMAIN,", "DOMAIN-SUFFIX,")):
            continue
        if r.text.startswith("DOMAIN,"):
            for cov in sfx_by_val.get(r.value, ()):
                if cov.file != r.file:
                    overlaps.append((r, cov))
        idx = r.value.find(".")
        while idx != -1:
            for cov in sfx_by_val.get(r.value[idx + 1:], ()):
                if cov.file != r.file:
                    overlaps.append((r, cov))
            idx = r.value.find(".", idx + 1)
    return overlaps


def find_cross_file_ip_overlaps(rules: list[LocatedRule]) -> list[tuple[LocatedRule, LocatedRule]]:
    by_ver: dict[int, list[tuple[int, int, LocatedRule]]] = defaultdict(list)
    for r in rules:
        if r.ip_span is None:
            raise TypeError(f"{r.location}: IP rule is missing its parsed span")
        ver, s, e = r.ip_span
        by_ver[ver].append((s, e, r))
    overlaps: list[tuple[LocatedRule, LocatedRule]] = []
    for items in by_ver.values():
        items.sort(key=lambda t: (t[0], -t[1]))
        active: list[tuple[int, LocatedRule]] = []
        for s, e, rule in items:
            active = [(ce, cov) for ce, cov in active if ce >= s]
            for _, cov in active:
                if cov.file != rule.file:
                    overlaps.append((rule, cov))
            active.append((e, rule))
    return overlaps


def main() -> int:
    p = argparse.ArgumentParser(description="Lint custom rule syntax and within-file redundancy.")
    p.add_argument("--domain-dir", default=str(ROOT / "sources" / "custom" / "domain"))
    p.add_argument("--ip-dir", default=str(ROOT / "sources" / "custom" / "ip"))
    p.add_argument("--read-custom-lists", default="")
    p.add_argument("--write-custom-lists", default="")
    p.add_argument("--manifest-names", default="")
    p.add_argument("items", nargs="*")
    args = p.parse_args()
    if args.read_custom_lists:
        path = Path(args.read_custom_lists)
        if not path.is_file():
            return 0
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
                raise ValueError("custom-lists.json must be a JSON string array")
            for item in data:
                print(item)
            return 0
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"failed to read custom lists {path}: {exc}", file=sys.stderr)
            return 1
    if args.write_custom_lists:
        path = Path(args.write_custom_lists)
        try:
            atomic_write_text(path, json.dumps(sorted(set(args.items)), ensure_ascii=False, indent=2) + "\n")
            return 0
        except OSError as exc:
            print(f"failed to write custom lists {path}: {exc}", file=sys.stderr)
            return 1
    if args.manifest_names:
        path = Path(args.manifest_names)
        if not path.is_file():
            return 0
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for entry in data.get("lists", []):
                if isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"]:
                    print(entry["name"])
            return 0
        except (OSError, AttributeError, json.JSONDecodeError) as exc:
            print(f"failed to read domain manifest {path}: {exc}", file=sys.stderr)
            return 1
    rep = Reporter()
    domain_rules = load_rules(Path(args.domain_dir), "domain", rep)
    ip_rules_list = load_rules(Path(args.ip_dir), "ip", rep)
    for covered, covering in find_domain_conflicts(domain_rules) + find_ip_conflicts(ip_rules_list):
        rep.error(f"{covered.location} {covered.text} is covered by {covering.text} at {covering.location}")
    for rule, other in find_cross_file_domain_overlaps(domain_rules) + find_cross_file_ip_overlaps(ip_rules_list):
        print(
            f"::warning::cross-file overlap: {rule.location} {rule.text} overlaps {other.text} at {other.location}",
            file=sys.stderr,
        )
    if not rep.ok: rep.emit(); return 1
    print("custom rule quality checks passed"); return 0


if __name__ == "__main__":
    raise SystemExit(main())
