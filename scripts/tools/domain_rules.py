#!/usr/bin/env python3
from __future__ import annotations

import ipaddress
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

DOMAIN_RULE_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX"}
DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_WILDCARD_PREFIX_PLUS = r"(?:[^.]+\.)*"
_WILDCARD_PREFIX_DOT = r"(?:[^.]+\.)+"

ASCII_WHITESPACE_RE = re.compile(r"[\t\n\x0b\x0c\r\x1c-\x1f ]")
UNWANTED_DLC_ATTRS = frozenset({"ads", "telemetry"})
GEOGRAPHIC_BASE_EXCLUDED_ATTRS = {
    "cn": frozenset({"!cn"}) | UNWANTED_DLC_ATTRS,
    "geolocation-cn": frozenset({"!cn"}) | UNWANTED_DLC_ATTRS,
    "geolocation-!cn": frozenset({"cn"}) | UNWANTED_DLC_ATTRS,
}

@dataclass(frozen=True)
class ParsedDomainRule:
    kind: str
    value: str
    line_no: int

    @property
    def text(self) -> str:
        return f"{self.kind},{self.value}"

def domain_rule_is_covered(
    kind: str,
    value: str,
    covering_rules: set[tuple[str, str]],
) -> bool:

    if (kind, value) in covering_rules:
        return True
    if kind not in {"DOMAIN", "DOMAIN-SUFFIX"}:
        return False

    labels = value.split(".")
    return any(
        ("DOMAIN-SUFFIX", ".".join(labels[index:])) in covering_rules
        for index in range(len(labels))
    )

def strip_inline_comment(line: str) -> str:

    return "" if line.lstrip().startswith("#") else line.rstrip("\r")

def normalize_rule_type(value: str) -> str:
    return value.strip().upper().replace("_", "-")

def to_ascii_domain(value: str) -> str | None:

    if value.isascii():
        return value
    labels: list[str] = []
    for label in value.split("."):
        if label.isascii():
            labels.append(label)
            continue
        try:
            labels.append(label.encode("idna").decode("ascii"))
        except UnicodeError:
            return None
    return ".".join(labels)

def normalize_domain_value(kind: str, value: str) -> str:
    value = value.strip()
    if kind in {"DOMAIN", "DOMAIN-SUFFIX"}:
        value = value.lower().rstrip(".")
        converted = to_ascii_domain(value)
        return converted if converted is not None else value
    if kind == "DOMAIN-KEYWORD":

        return value.lower()
    return value

def _has_whitespace(value: str) -> bool:
    if value.isascii():
        return ASCII_WHITESPACE_RE.search(value) is not None
    return any(char.isspace() for char in value)

def domain_value_errors(
    kind: str,
    value: str,
    *,
    require_canonical: bool,
    allow_single_label_suffix: bool = False,
) -> list[str]:
    errors: list[str] = []
    if not value:
        return ["rule value must not be empty"]
    if kind in {"DOMAIN", "DOMAIN-SUFFIX"}:
        if value.startswith("."):
            errors.append(f"{kind} value must not start with a dot: {value}")
        if value.endswith("."):
            errors.append(f"{kind} value must not end with a dot: {value}")
        if "," in value:
            errors.append(f"{kind} value must not contain commas: {value}")
        if _has_whitespace(value):
            errors.append(f"{kind} value must not contain whitespace: {value}")
        if require_canonical and value != value.lower():
            errors.append(f"{kind} value must be lowercase: {value}")
        canonical = value.lower().rstrip(".")
        if not canonical.isascii():
            converted = to_ascii_domain(canonical)
            if converted is None:
                errors.append(f"{kind} value cannot be converted to punycode: {value}")
                return errors
            canonical = converted
        if len(canonical) > 253:
            errors.append(f"{kind} value is longer than 253 characters: {value}")
        elif "." not in canonical and not (allow_single_label_suffix and kind == "DOMAIN-SUFFIX"):
            errors.append(f"{kind} value is too broad; use a fully qualified domain: {value}")
        else:
            for label in canonical.split("."):
                if not label:
                    errors.append(f"{kind} value contains an empty label: {value}")
                    break
                if not DOMAIN_LABEL_RE.fullmatch(label):
                    errors.append(f"{kind} value has an invalid label: {value}")
                    break
    elif kind == "DOMAIN-KEYWORD":
        if "," in value:
            errors.append(f"DOMAIN-KEYWORD value must not contain commas: {value}")
        if _has_whitespace(value):
            errors.append(f"DOMAIN-KEYWORD value must not contain whitespace: {value}")
        if require_canonical and value != value.lower():
            errors.append(f"DOMAIN-KEYWORD value must be lowercase: {value}")
    else:
        try:
            re.compile(value)
        except re.error as exc:
            errors.append(f"invalid DOMAIN-REGEX pattern: {exc}")
    return errors

def compact_domain_rules(rules: list[ParsedDomainRule]) -> tuple[list[ParsedDomainRule], int]:

    suffixes = sorted(
        {rule.value for rule in rules if rule.kind == "DOMAIN-SUFFIX"},
        key=lambda value: value.count("."),
    )
    minimal_suffixes: set[str] = set()
    for value in suffixes:
        labels = value.split(".")
        if any(".".join(labels[index:]) in minimal_suffixes for index in range(1, len(labels))):
            continue
        minimal_suffixes.add(value)

    compacted: list[ParsedDomainRule] = []
    removed = 0

    for rule in rules:
        if rule.kind not in {"DOMAIN", "DOMAIN-SUFFIX"}:
            compacted.append(rule)
            continue
        labels = rule.value.split(".")
        start = 1 if rule.kind == "DOMAIN-SUFFIX" else 0
        covered = any(
            ".".join(labels[index:]) in minimal_suffixes
            for index in range(start, len(labels))
        )
        if covered:
            removed += 1
        else:
            compacted.append(rule)
    return compacted, removed

def compact_classical_domain_file(path: Path) -> tuple[int, int]:
    rules, errors = parse_classical_domain_file(
        path,
        require_canonical=True,
        allow_single_label_suffix=True,
    )
    if errors:
        raise ValueError("\n".join(errors))
    compacted, removed = compact_domain_rules(rules)
    text = "\n".join(rule.text for rule in compacted)
    path.write_text(text + ("\n" if text else ""), encoding="utf-8")
    return len(rules), removed

def parse_classical_domain_file(
    path: Path,
    *,
    require_canonical: bool = True,
    allow_single_label_suffix: bool = False,
) -> tuple[list[ParsedDomainRule], list[str]]:
    rules: list[ParsedDomainRule] = []
    errors: list[str] = []
    seen: dict[tuple[str, str], int] = {}

    for line_no, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = strip_inline_comment(raw_line)
        if not line.strip():
            continue
        if "," not in line:
            errors.append(f"{path}:{line_no} invalid domain rule syntax: {line}")
            continue
        kind_raw, value_raw = line.split(",", 1)
        kind = normalize_rule_type(kind_raw)
        if kind not in DOMAIN_RULE_TYPES:
            errors.append(f"{path}:{line_no} invalid domain rule type: {kind_raw}")
            continue
        if require_canonical and kind_raw != kind:
            errors.append(f"{path}:{line_no} rule type must be canonical; use {kind} instead of {kind_raw}")
            continue
        if require_canonical and value_raw != value_raw.strip():
            errors.append(f"{path}:{line_no} rule value must not have surrounding whitespace: {value_raw!r}")
            continue
        value_errors = domain_value_errors(
            kind,
            value_raw,
            require_canonical=require_canonical,
            allow_single_label_suffix=allow_single_label_suffix,
        )
        errors.extend(f"{path}:{line_no} {message}" for message in value_errors)
        if value_errors:
            continue
        value = normalize_domain_value(kind, value_raw)
        if require_canonical and value_raw != value:
            errors.append(f"{path}:{line_no} rule value must be canonical; use {value} instead of {value_raw}")
            continue
        key = (kind, value)
        if key in seen:
            errors.append(f"{path}:{line_no} duplicate rule; first seen at {path}:{seen[key]}: {kind},{value}")
            continue
        seen[key] = line_no
        rules.append(ParsedDomainRule(kind, value, line_no))
    return rules, errors

RuleEntry = tuple[str, str]

def normalized_semantic_entries(entries: Counter[RuleEntry]) -> Counter[RuleEntry]:
    kinds = {kind for kind, _ in entries}
    if kinds and kinds <= {"IP-CIDR", "IP-CIDR6"}:
        result: Counter[RuleEntry] = Counter()
        for version in (4, 6):
            networks = [
                ipaddress.ip_network(value)
                for (kind, value) in entries
                if (kind == "IP-CIDR6") == (version == 6)
            ]
            for network in ipaddress.collapse_addresses(networks):
                kind = "IP-CIDR6" if network.version == 6 else "IP-CIDR"
                result[(kind, str(network))] = 1
        return result

    suffixes = {value for (kind, value) in entries if kind == "DOMAIN-SUFFIX"}

    def has_suffix_ancestor(value: str, candidates: set[str]) -> bool:
        while "." in value:
            value = value.split(".", 1)[1]
            if value in candidates:
                return True
        return False

    minimal_suffixes = {
        suffix
        for suffix in suffixes
        if not has_suffix_ancestor(suffix, suffixes)
    }
    covering_rules = {("DOMAIN-SUFFIX", suffix) for suffix in minimal_suffixes}
    result = Counter({("DOMAIN-SUFFIX", suffix): 1 for suffix in minimal_suffixes})
    for (kind, value), count in entries.items():
        if kind == "DOMAIN-SUFFIX":
            continue
        if kind == "DOMAIN" and domain_rule_is_covered(kind, value, covering_rules):
            continue
        result[(kind, value)] = 1 if count else 0
    return +result


def mihomo_wildcard_from_regex(pattern: str) -> str | None:
    if not (pattern.startswith("^") and pattern.endswith("$")):
        return None
    body = pattern[1:-1]
    if body.startswith(_WILDCARD_PREFIX_PLUS):
        prefix = "+."
        body = body[len(_WILDCARD_PREFIX_PLUS):]
    elif body.startswith(_WILDCARD_PREFIX_DOT):
        prefix = "."
        body = body[len(_WILDCARD_PREFIX_DOT):]
    else:
        prefix = ""
    if not body:
        return None
    segments = body.split(r"\.")
    if not prefix and len(segments) < 2:
        return None
    labels: list[str] = []
    for segment in segments:
        if segment == "[^.]+":
            labels.append("*")
        elif DOMAIN_LABEL_RE.fullmatch(segment):
            labels.append(segment)
        else:
            return None
    joined = ".".join(labels)
    if len(joined) > 253:
        return None
    if not prefix and "*" not in labels:
        return None
    return f"{prefix}{joined}"


def render_mihomo_domain_entry(
    kind: str,
    value: str,
    rule_mappings: dict[str, str],
    unsupported_kinds: frozenset[str],
) -> str | None:
    if kind in unsupported_kinds:
        return None
    implementation = rule_mappings.get(kind)
    if implementation == "plain":
        return value
    if implementation == "plus-dot":
        return f"+.{value}"
    if implementation == "wildcard-regex":
        return mihomo_wildcard_from_regex(value)
    raise ValueError(f"unsupported mihomo domain mapping implementation: {implementation!r}")


def capability_supports_domain_rule(capability: object, kind: str, value: str) -> bool:
    unsupported_kinds = getattr(capability, "unsupported_kinds")
    if kind in unsupported_kinds:
        return False
    rule_mappings = getattr(capability, "rule_mappings")
    implementation = rule_mappings.get(kind)
    if implementation is None:
        raise ValueError(f"rule kind {kind} is not classified by this implementation")
    if implementation == "wildcard-regex":
        return mihomo_wildcard_from_regex(value) is not None
    return True
