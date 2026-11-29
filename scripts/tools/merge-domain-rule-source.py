#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from domain_rules import (
    DOMAIN_LABEL_RE,
    ParsedDomainRule,
    compact_domain_rules,
    domain_value_errors,
    parse_classical_domain_file,
    to_ascii_domain,
)


_DOMAIN_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789.-+*")


def _looks_like_domain(line: str) -> bool:

    return bool(line) and all(c in _DOMAIN_CHARS for c in line.lower()) and "." in line


def _parse_domain_set_line(line: str, path: Path, line_no: int) -> ParsedDomainRule | None:
    if "," in line:
        raise ValueError(f"{path}:{line_no} invalid domain-set rule: {line}")
    if line.startswith("+") and not line.startswith("+."):
        raise ValueError(f"{path}:{line_no} malformed domain-set rule: {line}")
    if line == "*" or not _looks_like_domain(line):
        return None
    if line.endswith("."):
        raise ValueError(f"{path}:{line_no} domain-set rule must not end with a dot: {line}")

    parts = line.lower().split(".")
    if parts[0] == "+":
        prefix_mode = "plus"
        raw_labels = parts[1:]
    elif parts[0] == "":
        prefix_mode = "dot"
        raw_labels = parts[1:]
    else:
        prefix_mode = "exact"
        raw_labels = parts

    if not raw_labels or any(label == "" for label in raw_labels):
        raise ValueError(f"{path}:{line_no} domain-set rule contains an empty label: {line}")

    labels: list[str] = []
    for label in raw_labels:
        if "+" in label:
            raise ValueError(f"{path}:{line_no} '+' wildcard is only allowed as '+.' prefix: {line}")
        if "*" in label:
            if label != "*":
                raise ValueError(f"{path}:{line_no} '*' wildcard must occupy an entire label: {line}")
            labels.append("*")
            continue
        ascii_label = to_ascii_domain(label)
        if ascii_label is None or not DOMAIN_LABEL_RE.fullmatch(ascii_label):
            raise ValueError(f"{path}:{line_no} domain-set rule has an invalid label: {line}")
        labels.append(ascii_label)

    joined = ".".join(labels)
    if len(joined) > 253:
        raise ValueError(f"{path}:{line_no} domain-set rule is longer than 253 characters: {line}")

    has_star = "*" in labels
    if prefix_mode == "exact" and not has_star:
        kind, value = "DOMAIN", joined
    elif prefix_mode == "plus" and not has_star:
        kind, value = "DOMAIN-SUFFIX", joined
    else:
        body_re = r"\.".join("[^.]+" if label == "*" else label for label in labels)
        if prefix_mode == "plus":
            value = rf"^(?:[^.]+\.)*{body_re}$"
        elif prefix_mode == "dot":
            value = rf"^(?:[^.]+\.)+{body_re}$"
        else:
            value = rf"^{body_re}$"
        kind = "DOMAIN-REGEX"

    errors = domain_value_errors(
        kind,
        value,
        require_canonical=True,
        allow_single_label_suffix=True,
    )
    if errors:
        raise ValueError(f"{path}:{line_no} {'; '.join(errors)}")
    return ParsedDomainRule(kind, value, line_no)


def parse_source(path: Path) -> tuple[list[ParsedDomainRule], int]:
    rules: list[ParsedDomainRule] = []
    seen: set[tuple[str, str]] = set()
    skipped = 0

    for line_no, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        rule = _parse_domain_set_line(line, path, line_no)
        if rule is None:
            skipped += 1
            continue
        key = (rule.kind, rule.value)
        if key not in seen:
            seen.add(key)
            rules.append(rule)

    if not rules:
        raise ValueError(f"{path}: source contains no supported domain rules")
    return rules, skipped


def merge_rules(target: Path, additions: list[ParsedDomainRule]) -> tuple[int, int]:
    current, errors = parse_classical_domain_file(
        target,
        require_canonical=True,
        allow_single_label_suffix=True,
    )
    if errors:
        raise ValueError("\n".join(errors))

    existing = {(rule.kind, rule.value) for rule in current}
    appended = [rule for rule in additions if (rule.kind, rule.value) not in existing]
    compacted, removed = compact_domain_rules(current + appended)
    target.write_text("\n".join(rule.text for rule in compacted) + "\n", encoding="utf-8")
    return len(appended), removed


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize and merge a domain-set rule source.")
    parser.add_argument("source")
    parser.add_argument("target")
    parser.add_argument("normalized_output")
    args = parser.parse_args()

    rules, skipped = parse_source(Path(args.source))
    normalized = Path(args.normalized_output)
    normalized.parent.mkdir(parents=True, exist_ok=True)
    normalized.write_text("\n".join(rule.text for rule in rules) + "\n", encoding="utf-8")
    added, removed = merge_rules(Path(args.target), rules)
    print(
        f"source={len(rules)} skipped={skipped} "
        f"added={added} compacted={removed}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
