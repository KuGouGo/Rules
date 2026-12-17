#!/usr/bin/env python3
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple, TypeVar

DOMAIN_RULE_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX"}
DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
FAST_FQDN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
ASCII_WS_RE = re.compile(r"[\t\n\x0b\x0c\r\x1c-\x1f ]")
_INLINE_COMMENT_RE = re.compile(r"(?<!\\)[ \t]+#.*$")
_WILDCARD_PLUS, _WILDCARD_DOT = r"(?:[^.]+\.)*", r"(?:[^.]+\.)+"
UNWANTED_DLC_ATTRS = frozenset({"ads", "telemetry"})
GEOGRAPHIC_BASE_EXCLUDED_ATTRS = {
    "cn": frozenset({"!cn"}) | UNWANTED_DLC_ATTRS,
    "geolocation-cn": frozenset({"!cn"}) | UNWANTED_DLC_ATTRS,
    "geolocation-!cn": frozenset({"cn"}) | UNWANTED_DLC_ATTRS,
}
DLC_KIND_ALIASES = {
    "domain": "DOMAIN-SUFFIX", "domain-suffix": "DOMAIN-SUFFIX", "domain_suffix": "DOMAIN-SUFFIX", "suffix": "DOMAIN-SUFFIX",
    "full": "DOMAIN", "domain-full": "DOMAIN", "domain_full": "DOMAIN",
    "keyword": "DOMAIN-KEYWORD", "domain-keyword": "DOMAIN-KEYWORD", "domain_keyword": "DOMAIN-KEYWORD",
    "regexp": "DOMAIN-REGEX", "regex": "DOMAIN-REGEX", "domain-regex": "DOMAIN-REGEX", "domain_regex": "DOMAIN-REGEX",
}
_R = TypeVar("_R")


@dataclass(frozen=True)
class ParsedDomainRule:
    kind: str
    value: str
    line_no: int

    @property
    def text(self) -> str:
        return f"{self.kind},{self.value}"


class DlcRule(NamedTuple):
    kind: str
    value: str
    attrs: frozenset[str]


class DlcInclude(NamedTuple):
    target: str
    must: frozenset[str]
    excluded: frozenset[str]
    line: int = 0


def has_suffix_ancestor(value: str, suffixes: set[str], include_self: bool = False) -> bool:
    if include_self and value in suffixes:
        return True
    idx = value.find(".")
    while idx != -1:
        if value[idx + 1:] in suffixes:
            return True
        idx = value.find(".", idx + 1)
    return False


def strip_inline_comment(line: str) -> str:
    if line.lstrip().startswith("#"):
        return ""
    return _INLINE_COMMENT_RE.sub("", line.rstrip("\r"))

def normalize_rule_type(value: str) -> str:
    return value.strip().upper().replace("_", "-")

def to_ascii_domain(value: str) -> str | None:
    if value.isascii(): return value
    try: return ".".join(lbl if lbl.isascii() else lbl.encode("idna").decode("ascii") for lbl in value.split("."))
    except UnicodeError: return None

def normalize_domain_value(kind: str, value: str) -> str:
    value = value.strip()
    if kind in {"DOMAIN", "DOMAIN-SUFFIX"}:
        value = value.lower().rstrip(".")
        return value if value.isascii() else (to_ascii_domain(value) or value)
    return value.lower() if kind == "DOMAIN-KEYWORD" else value

def _has_ws(value: str) -> bool:
    return (ASCII_WS_RE.search(value) is not None) if value.isascii() else any(c.isspace() for c in value)


def domain_value_errors(kind: str, value: str, *, require_canonical: bool, allow_single_label_suffix: bool = False) -> list[str]:
    if not value:
        return ["rule value must not be empty"]
    if kind in {"DOMAIN", "DOMAIN-SUFFIX"}:
        if len(value) <= 253 and (FAST_FQDN_RE.match(value) or (allow_single_label_suffix and kind == "DOMAIN-SUFFIX" and DOMAIN_LABEL_RE.match(value))):
            return []
        errors = [
            msg for cond, msg in (
                (value.startswith("."), f"{kind} value must not start with a dot: {value}"),
                (value.endswith("."), f"{kind} value must not end with a dot: {value}"),
                ("," in value, f"{kind} value must not contain commas: {value}"),
                (_has_ws(value), f"{kind} value must not contain whitespace: {value}"),
                (require_canonical and value != value.lower(), f"{kind} value must be lowercase: {value}"),
            ) if cond
        ]
        canonical = value.lower().rstrip(".")
        if not canonical.isascii():
            converted = to_ascii_domain(canonical)
            if converted is None:
                return errors + [f"{kind} value cannot be converted to punycode: {value}"]
            canonical = converted
        if len(canonical) > 253:
            errors.append(f"{kind} value is longer than 253 characters: {value}")
        elif "." not in canonical and not (allow_single_label_suffix and kind == "DOMAIN-SUFFIX"):
            errors.append(f"{kind} value is too broad; use a fully qualified domain: {value}")
        else:
            for lbl in canonical.split("."):
                if not lbl:
                    errors.append(f"{kind} value contains an empty label: {value}"); break
                if not DOMAIN_LABEL_RE.fullmatch(lbl):
                    errors.append(f"{kind} value has an invalid label: {value}"); break
        return errors
    if kind == "DOMAIN-KEYWORD":
        return [
            msg for cond, msg in (
                ("," in value, f"DOMAIN-KEYWORD value must not contain commas: {value}"),
                (_has_ws(value), f"DOMAIN-KEYWORD value must not contain whitespace: {value}"),
                (require_canonical and value != value.lower(), f"DOMAIN-KEYWORD value must be lowercase: {value}"),
            ) if cond
        ]
    try:
        re.compile(value)
        return []
    except re.error as exc:
        return [f"invalid DOMAIN-REGEX pattern: {exc}"]


def compact_domain_rules(rules: list[_R]) -> tuple[list[_R], int]:
    suffixes = {r.value for r in rules if r.kind == "DOMAIN-SUFFIX"}
    minimal = {s for s in suffixes if not has_suffix_ancestor(s, suffixes)}
    compacted: list[_R] = []
    seen: set[tuple[str, str]] = set()
    removed = 0
    for r in rules:
        key = (r.kind, r.value)
        if key in seen or (r.kind == "DOMAIN-SUFFIX" and r.value not in minimal) or (r.kind == "DOMAIN" and has_suffix_ancestor(r.value, minimal, include_self=True)):
            removed += 1
        else:
            seen.add(key)
            compacted.append(r)
    return compacted, removed


def parse_classical_domain_file(path: Path, *, require_canonical: bool = True, allow_single_label_suffix: bool = False) -> tuple[list[ParsedDomainRule], list[str]]:
    rules: list[ParsedDomainRule] = []
    errors: list[str] = []
    seen: dict[tuple[str, str], int] = {}
    fqdn_m, lbl_m = FAST_FQDN_RE.match, DOMAIN_LABEL_RE.match
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = strip_inline_comment(raw)
        if not line.strip():
            continue
        if "," not in line:
            errors.append(f"{path}:{line_no} invalid domain rule syntax: {line}"); continue
        kind_raw, val_raw = line.split(",", 1)
        if kind_raw in {"DOMAIN", "DOMAIN-SUFFIX"} and len(val_raw) <= 253 and (fqdn_m(val_raw) or (allow_single_label_suffix and kind_raw == "DOMAIN-SUFFIX" and lbl_m(val_raw))):
            kind, value = kind_raw, val_raw
        else:
            kind = kind_raw if kind_raw in DOMAIN_RULE_TYPES else normalize_rule_type(kind_raw)
            if kind not in DOMAIN_RULE_TYPES:
                errors.append(f"{path}:{line_no} invalid domain rule type: {kind_raw}"); continue
            if require_canonical and kind_raw != kind:
                errors.append(f"{path}:{line_no} rule type must be canonical; use {kind} instead of {kind_raw}"); continue
            if require_canonical and val_raw != val_raw.strip():
                errors.append(f"{path}:{line_no} rule value must not have surrounding whitespace: {val_raw!r}"); continue
            verrs = domain_value_errors(kind, val_raw, require_canonical=require_canonical, allow_single_label_suffix=allow_single_label_suffix)
            if verrs:
                errors.extend(f"{path}:{line_no} {m}" for m in verrs); continue
            value = normalize_domain_value(kind, val_raw)
            if require_canonical and val_raw != value:
                errors.append(f"{path}:{line_no} rule value must be canonical; use {value} instead of {val_raw}"); continue
        key = (kind, value)
        if key in seen:
            errors.append(f"{path}:{line_no} duplicate rule; first seen at {path}:{seen[key]}: {kind},{value}"); continue
        seen[key] = line_no
        rules.append(ParsedDomainRule(kind, value, line_no))
    return rules, errors


def _parse_wildcard_regex(pattern: str) -> tuple[str, list[str], str] | None:
    if not (pattern.startswith("^") and pattern.endswith("$")):
        return None
    body = pattern[1:-1]
    if body.startswith(_WILDCARD_PLUS):
        prefix, body = _WILDCARD_PLUS, body[len(_WILDCARD_PLUS):]
    elif body.startswith(_WILDCARD_DOT):
        prefix, body = _WILDCARD_DOT, body[len(_WILDCARD_DOT):]
    else:
        prefix = ""
    if not body:
        return None
    segs = body.split(r"\.")
    if not prefix and len(segs) < 2:
        return None
    labels = ["*" if s == "[^.]+" else (s if DOMAIN_LABEL_RE.fullmatch(s) else "") for s in segs]
    if "" in labels:
        return None
    joined = ".".join(labels)
    if len(joined) > 253 or (not prefix and "*" not in labels):
        return None
    return prefix, labels, joined


def mihomo_wildcard_from_regex(pattern: str) -> str | None:
    parsed = _parse_wildcard_regex(pattern)
    if parsed is None:
        return None
    prefix, _, joined = parsed
    if prefix == _WILDCARD_PLUS:
        return f"+.{joined}"
    if prefix == _WILDCARD_DOT:
        return f".{joined}"
    return joined


def glob_wildcards_from_regex(pattern: str) -> tuple[str, ...]:
    parsed = _parse_wildcard_regex(pattern)
    if parsed is None:
        return ()
    prefix, labels, joined = parsed
    if prefix == _WILDCARD_PLUS:
        if "*" in labels:
            return (joined, f"*.{joined}") if len(labels) >= 2 else ()
        return (joined, f"*.{joined}")
    if prefix == _WILDCARD_DOT:
        return (f"*.{joined}",)
    return (joined,)


def _wildcard_subsumed(wildcard: str, seen_wildcards: set[str]) -> bool:
    if wildcard in seen_wildcards:
        return True
    pending = [wildcard]
    visited = {wildcard}
    while pending:
        cur = pending.pop()
        idx = cur.find("*.*")
        while idx != -1:
            cand = cur[:idx] + "*" + cur[idx + 3:]
            if cand in seen_wildcards:
                return True
            if cand not in visited:
                visited.add(cand)
                pending.append(cand)
            idx = cur.find("*.*", idx + 2)
    return False


def render_classical_domain_lines(
    rules: list[_R],
    rule_mappings: dict[str, str],
    unsupported_kinds: frozenset[str],
    policy_tag: str | None = None,
) -> list[str]:
    lines: list[str] = []
    seen_lines: set[str] = set()
    seen_wildcards: set[str] = set()
    suffix = "" if policy_tag is None else f",{policy_tag}"
    for r in rules:
        kind, value = r.kind, r.value
        if kind in unsupported_kinds:
            continue
        mapped = rule_mappings.get(kind)
        if mapped is None:
            continue
        if kind == "DOMAIN-REGEX":
            if mapped not in {"DOMAIN-WILDCARD", "HOST-WILDCARD"}:
                continue
            for w in glob_wildcards_from_regex(value):
                if _wildcard_subsumed(w, seen_wildcards):
                    continue
                seen_wildcards.add(w)
                line = f"{mapped},{w}{suffix}"
                if line not in seen_lines:
                    seen_lines.add(line)
                    lines.append(line)
            continue
        line = f"{mapped},{value}{suffix}"
        if line not in seen_lines:
            seen_lines.add(line)
            lines.append(line)
    return lines


def render_mihomo_domain_entry(kind: str, value: str, rule_mappings: dict[str, str], unsupported_kinds: frozenset[str]) -> str | None:
    if kind in unsupported_kinds:
        return None
    impl = rule_mappings.get(kind)
    if impl == "plain":
        return value
    if impl == "plus-dot":
        return f"+.{value}"
    if impl == "wildcard-regex":
        return mihomo_wildcard_from_regex(value)
    raise ValueError(f"unsupported mihomo domain mapping implementation: {impl!r}")


def capability_supports_domain_rule(capability: object, kind: str, value: str) -> bool:
    if kind in getattr(capability, "unsupported_kinds"):
        return False
    impl = getattr(capability, "rule_mappings").get(kind)
    if impl is None:
        raise ValueError(f"rule kind {kind} is not classified by this implementation")
    if impl == "wildcard-regex":
        return mihomo_wildcard_from_regex(value) is not None
    if kind == "DOMAIN-REGEX" and impl in {"DOMAIN-WILDCARD", "HOST-WILDCARD"}:
        return bool(glob_wildcards_from_regex(value))
    return True


def load_dlc_tree(data_dir: Path, *, collect_errors: list[str] | None = None) -> tuple[dict[str, list[DlcRule]], dict[str, list[DlcInclude]], dict[str, list[DlcRule]]]:
    direct, includes, affiliated = {}, {}, {}

    def fail(label: str, line_no: int, msg: str) -> None:
        if collect_errors is not None: collect_errors.append(f"{label}:{line_no}: {msg}")
        else: raise ValueError(f"{label}:{line_no} {msg}")

    for path in sorted(data_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file(): continue
        rules, incs, label = [], [], (path.name if collect_errors is not None else str(path))
        for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not (line := raw.split("#", 1)[0].strip()): continue
            head, _, tail = line.partition(" ")
            is_inc = head.startswith("include:")
            attrs, must, excl, affs, bad = [], [], [], [], []
            for tok in (tail.split() if tail else ()):
                if tok.startswith("@") and len(tok) > 1:
                    a = tok[1:]
                    (excl.append(a[1:]) if a.startswith("-") and len(a) > 1 else must.append(a)) if is_inc else attrs.append(a)
                elif tok.startswith("&") and len(tok) > 1 and not is_inc: affs.append(tok[1:])
                else: bad.append(tok)
            if bad: fail(label, line_no, f"unsupported trailing token: {' '.join(bad)}"); continue
            if is_inc:
                target = head.split(":", 1)[1]
                if not target: fail(label, line_no, "include target must not be empty"); continue
                incs.append(DlcInclude(target, frozenset(must), frozenset(excl), line_no)); continue
            prefix, raw_val = head.split(":", 1) if ":" in head else ("domain", head)
            if (kind := DLC_KIND_ALIASES.get(prefix.lower())) is None:
                fail(label, line_no, f"unsupported rule prefix: {prefix}"); continue
            val = normalize_domain_value(kind, raw_val)
            if verrs := domain_value_errors(kind, val, require_canonical=False, allow_single_label_suffix=True):
                fail(label, line_no, verrs[0]); continue
            rule = DlcRule(kind, val, frozenset(attrs))
            rules.append(rule)
            for target in affs: affiliated.setdefault(target, []).append(rule)
        direct[path.name], includes[path.name] = rules, incs
    return direct, includes, affiliated


def resolve_dlc_name(
    direct: dict[str, list[DlcRule]], includes: dict[str, list[DlcInclude]],
    affiliated: dict[str, list[DlcRule]], name: str, visiting: set[str], cache: dict[str, list[DlcRule]],
    *, strict: bool = False,
) -> tuple[list[DlcRule], list[str]]:
    if name in cache: return cache[name], []
    if name not in direct and name not in affiliated:
        return ([], []) if strict else ([], [f"include target does not exist: {name}"])
    if name in visiting:
        if strict: raise RuntimeError(f"cyclic include detected for {name}")
        return [], [f"include cycle detected at {name}"]
    errors: list[str] = []
    resolved = list(direct.get(name, ())) + affiliated.get(name, [])
    nxt = visiting | {name}
    for inc in includes.get(name, ()):
        if inc.target in visiting:
            if strict: raise RuntimeError(f"cyclic include detected for {inc.target}")
            errors.append(f"include cycle detected at {name} -> {inc.target}"); continue
        child, cerr = resolve_dlc_name(direct, includes, affiliated, inc.target, nxt, cache, strict=strict)
        errors.extend(cerr)
        resolved.extend(child if (not inc.must and not inc.excluded) else (r for r in child if inc.must <= r.attrs and inc.excluded.isdisjoint(r.attrs)))
    if not errors: cache[name] = resolved
    return resolved, errors
