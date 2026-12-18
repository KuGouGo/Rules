#!/usr/bin/env python3
from __future__ import annotations

import re
import warnings
from collections.abc import Mapping, Set
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple, Protocol, TypeVar

try:
    from re import _parser as _re_parser  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover - Python <3.11 fallback
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        import sre_parse as _re_parser

DOMAIN_RULE_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX"}
DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
FAST_FQDN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
ASCII_WS_RE = re.compile(r"[\t\n\x0b\x0c\r\x1c-\x1f ]")
_INLINE_COMMENT_RE = re.compile(r"(?<!\\)[ \t]+#.*$")
_WILDCARD_PLUS, _WILDCARD_DOT = r"(?:[^.]+\.)*", r"(?:[^.]+\.)+"
_IDNA_UTS46_UNSAFE_CHARS = frozenset({"\u00df", "\u03c2", "\u200c", "\u200d"})
_UPPERCASE_REGEX_ESCAPES = frozenset({"D", "S", "W", "B"})
_UNSUPPORTED_RE2_OPS = frozenset({
    op
    for name in (
        "ASSERT",
        "ASSERT_NOT",
        "GROUPREF",
        "GROUPREF_EXISTS",
        "GROUPREF_IGNORE",
        "GROUPREF_LOC_IGNORE",
        "GROUPREF_UNI_IGNORE",
        "ATOMIC_GROUP",
        "POSSESSIVE_REPEAT",
    )
    if (op := getattr(_re_parser, name, None)) is not None
})
_MAX_EXPAND_REPEAT = 3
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


class DomainRuleLike(Protocol):
    @property
    def kind(self) -> str: ...

    @property
    def value(self) -> str: ...


class DomainCapabilityLike(Protocol):
    @property
    def rule_mappings(self) -> Mapping[str, str]: ...

    @property
    def unsupported_kinds(self) -> Set[str]: ...


_R = TypeVar("_R", bound=DomainRuleLike)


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
    if value.isascii():
        return value
    if any(ch in _IDNA_UTS46_UNSAFE_CHARS for ch in value):
        return None
    try:
        return ".".join(lbl if lbl.isascii() else lbl.encode("idna").decode("ascii") for lbl in value.split("."))
    except UnicodeError:
        return None


def normalize_domain_value(kind: str, value: str) -> str:
    value = value.strip()
    if kind in {"DOMAIN", "DOMAIN-SUFFIX"}:
        value = value.lower().rstrip(".")
        return value if value.isascii() else (to_ascii_domain(value) or value)
    return value.lower() if kind == "DOMAIN-KEYWORD" else value


def _has_ws(value: str) -> bool:
    return (ASCII_WS_RE.search(value) is not None) if value.isascii() else any(c.isspace() for c in value)


def _has_numeric_tld(value: str) -> bool:
    return value.rsplit(".", 1)[-1].isdigit()


def _regex_tree(pattern: str):
    return _re_parser.parse(pattern)


def _find_unsupported_re2_construct(nodes) -> str | None:
    for op, av in nodes:
        if op in _UNSUPPORTED_RE2_OPS:
            return str(op)
        if op == _re_parser.SUBPATTERN:
            if bad := _find_unsupported_re2_construct(av[3]):
                return bad
        elif op == _re_parser.BRANCH:
            for branch in av[1]:
                if bad := _find_unsupported_re2_construct(branch):
                    return bad
        elif op in {_re_parser.MAX_REPEAT, _re_parser.MIN_REPEAT}:
            if bad := _find_unsupported_re2_construct(av[2]):
                return bad
    return None


def _regex_has_disallowed_uppercase(pattern: str) -> bool:
    i, n = 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "\\" and i + 1 < n:
            nxt = pattern[i + 1]
            if nxt in _UPPERCASE_REGEX_ESCAPES:
                i += 2
                continue
            if nxt != nxt.lower():
                return True
            i += 2
            continue
        if ch != ch.lower():
            return True
        i += 1
    return False


def domain_value_errors(
    kind: str,
    value: str,
    *,
    require_canonical: bool,
    allow_single_label_suffix: bool = False,
    require_lowercase_regex: bool = False,
) -> list[str]:
    if not value:
        return ["rule value must not be empty"]
    if kind in {"DOMAIN", "DOMAIN-SUFFIX"}:
        if len(value) <= 253 and not _has_numeric_tld(value) and (
            FAST_FQDN_RE.match(value)
            or (allow_single_label_suffix and kind == "DOMAIN-SUFFIX" and DOMAIN_LABEL_RE.match(value))
        ):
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
                    errors.append(f"{kind} value contains an empty label: {value}")
                    break
                if not DOMAIN_LABEL_RE.fullmatch(lbl):
                    errors.append(f"{kind} value has an invalid label: {value}")
                    break
            else:
                if _has_numeric_tld(canonical):
                    errors.append(f"{kind} value must not have an all-numeric TLD: {value}")
        return errors
    if kind == "DOMAIN-KEYWORD":
        return [
            msg for cond, msg in (
                ("," in value, f"DOMAIN-KEYWORD value must not contain commas: {value}"),
                (_has_ws(value), f"DOMAIN-KEYWORD value must not contain whitespace: {value}"),
                (not value.isascii(), f"DOMAIN-KEYWORD value must be ASCII: {value}"),
                (require_canonical and value != value.lower(), f"DOMAIN-KEYWORD value must be lowercase: {value}"),
            ) if cond
        ]
    try:
        re.compile(value)
        tree = _regex_tree(value)
    except re.error as exc:
        return [f"invalid DOMAIN-REGEX pattern: {exc}"]
    if bad := _find_unsupported_re2_construct(tree):
        return [f"unsupported regex construct for RE2/sing-box: {bad}"]
    if require_lowercase_regex and _regex_has_disallowed_uppercase(value):
        return [f"DOMAIN-REGEX pattern must be lowercase: {value}"]
    return []


def _is_start_or_dot_branch(node: tuple) -> bool:
    """Match (^|\\.) or (?:^|\\.) (and reversed) representing optional subdomain prefix."""
    op, av = node
    if op == _re_parser.SUBPATTERN:
        sub = av[3]
        if len(sub) != 1:
            return False
        op, av = sub[0]
    if op != _re_parser.BRANCH:
        return False
    branches = av[1]
    if len(branches) != 2:
        return False
    sigs = set()
    for br in branches:
        if len(br) != 1:
            return False
        bop, bav = br[0]
        if bop == _re_parser.AT and bav == _re_parser.AT_BEGINNING:
            sigs.add("start")
        elif bop == _re_parser.LITERAL and bav == ord("."):
            sigs.add("dot")
        else:
            return False
    return sigs == {"start", "dot"}


def _is_optional_subdomain_prefix(node: tuple) -> bool:
    """Match (?:.+\\.)? or (?:[^.]+\\.)* (capturing or non-capturing) right after ^."""
    op, av = node
    if op not in {_re_parser.MAX_REPEAT, _re_parser.MIN_REPEAT}:
        return False
    min_r, max_r, sub = av
    if min_r != 0:
        return False
    inner = sub[0][1][3] if (len(sub) == 1 and sub[0][0] == _re_parser.SUBPATTERN) else sub
    if len(inner) != 2 or inner[1] != (_re_parser.LITERAL, ord(".")):
        return False
    rep_op, rep_av = inner[0]
    if rep_op not in {_re_parser.MAX_REPEAT, _re_parser.MIN_REPEAT}:
        return False
    rmin, rmax, rsub = rep_av
    if rmin != 1 or rmax != _re_parser.MAXREPEAT or len(rsub) != 1:
        return False
    elem_op, elem_av = rsub[0]
    if max_r == 1 and elem_op == _re_parser.ANY:
        return True
    if max_r == _re_parser.MAXREPEAT and (
        (elem_op == _re_parser.NOT_LITERAL and elem_av == ord("."))
        or (elem_op == _re_parser.IN and elem_av == [(_re_parser.NEGATE, None), (_re_parser.LITERAL, ord("."))])
    ):
        return True
    return False


def _expand_nodes(nodes, cap: int) -> list[str] | None:
    acc = [""]
    for op, av in nodes:
        if op == _re_parser.LITERAL:
            ch = chr(av)
            acc = [p + ch for p in acc]
        elif op == _re_parser.CATEGORY and av == _re_parser.CATEGORY_DIGIT:
            choices: list[str] = list("0123456789")
            if len(acc) * len(choices) > cap:
                return None
            acc = [p + c for p in acc for c in choices]
        elif op == _re_parser.IN:
            if not av or av[0][0] == _re_parser.NEGATE:
                return None
            choices = []
            seen_ch: set[str] = set()
            for iop, iav in av:
                if iop == _re_parser.LITERAL:
                    c = chr(iav)
                    if c not in seen_ch:
                        seen_ch.add(c)
                        choices.append(c)
                elif iop == _re_parser.RANGE:
                    lo, hi = iav
                    if hi - lo + 1 > cap:
                        return None
                    for code in range(lo, hi + 1):
                        c = chr(code)
                        if c not in seen_ch:
                            seen_ch.add(c)
                            choices.append(c)
                elif iop == _re_parser.CATEGORY and iav == _re_parser.CATEGORY_DIGIT:
                    for c in "0123456789":
                        if c not in seen_ch:
                            seen_ch.add(c)
                            choices.append(c)
                else:
                    return None
            if not choices or len(acc) * len(choices) > cap:
                return None
            acc = [p + c for p in acc for c in choices]
        elif op == _re_parser.SUBPATTERN:
            sub_vals = _expand_nodes(av[3], cap)
            if sub_vals is None or len(acc) * len(sub_vals) > cap:
                return None
            acc = [p + s for p in acc for s in sub_vals]
        elif op == _re_parser.BRANCH:
            combined: list[str] = []
            for br in av[1]:
                br_vals = _expand_nodes(br, cap)
                if br_vals is None:
                    return None
                combined.extend(br_vals)
                if len(combined) > cap:
                    return None
            if len(acc) * len(combined) > cap:
                return None
            acc = [p + s for p in acc for s in combined]
        elif op in {_re_parser.MAX_REPEAT, _re_parser.MIN_REPEAT}:
            min_r, max_r, sub = av
            if max_r == _re_parser.MAXREPEAT or max_r > _MAX_EXPAND_REPEAT:
                return None
            sub_vals = _expand_nodes(sub, cap)
            if sub_vals is None:
                return None
            rep_choices: list[str] = []
            cur_pow = [""]
            for count in range(max_r + 1):
                if count >= min_r:
                    rep_choices.extend(cur_pow)
                    if len(rep_choices) > cap:
                        return None
                if count < max_r:
                    if len(cur_pow) * len(sub_vals) > cap:
                        return None
                    cur_pow = [p + s for p in cur_pow for s in sub_vals]
            if len(acc) * len(rep_choices) > cap:
                return None
            acc = [p + s for p in acc for s in rep_choices]
        else:
            return None
        if len(acc) > cap:
            return None
    return acc


def expand_regex_to_domain_rules(pattern: str, cap: int = 256) -> list[tuple[str, str]] | None:
    """Expand a finite anchored regex into exact DOMAIN or DOMAIN-SUFFIX rules.

    Returns None when the pattern cannot be finitely expanded within `cap` valid
    FQDN entries.
    """
    try:
        tree = _regex_tree(pattern)
    except re.error:
        return None
    nodes = list(tree)
    if len(nodes) < 2 or nodes[-1] != (_re_parser.AT, _re_parser.AT_END):
        return None
    body_nodes = nodes[:-1]
    if _is_start_or_dot_branch(body_nodes[0]):
        kind = "DOMAIN-SUFFIX"
        body_nodes = body_nodes[1:]
    elif body_nodes[0] == (_re_parser.AT, _re_parser.AT_BEGINNING):
        body_nodes = body_nodes[1:]
        if body_nodes and _is_optional_subdomain_prefix(body_nodes[0]):
            kind = "DOMAIN-SUFFIX"
            body_nodes = body_nodes[1:]
        else:
            kind = "DOMAIN"
    else:
        return None
    if not body_nodes:
        return None
    expanded = _expand_nodes(body_nodes, cap)
    if not expanded:
        return None
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for val in expanded:
        if domain_value_errors(kind, val, require_canonical=True, allow_single_label_suffix=False):
            return None
        if val not in seen:
            seen.add(val)
            out.append((kind, val))
    return out


def compact_domain_rules(rules: list[_R]) -> tuple[list[_R], int]:
    suffixes = {r.value for r in rules if r.kind == "DOMAIN-SUFFIX"}
    minimal = {s for s in suffixes if not has_suffix_ancestor(s, suffixes)}
    exact_domains = {r.value for r in rules if r.kind == "DOMAIN"}
    compacted: list[_R] = []
    seen: set[tuple[str, str]] = set()
    removed = 0
    for r in rules:
        key = (r.kind, r.value)
        if key in seen or (r.kind == "DOMAIN-SUFFIX" and r.value not in minimal) or (r.kind == "DOMAIN" and has_suffix_ancestor(r.value, minimal, include_self=True)):
            removed += 1
            continue
        if r.kind == "DOMAIN-REGEX":
            if expanded := expand_regex_to_domain_rules(r.value):
                if all(
                    (has_suffix_ancestor(ev, minimal, include_self=True) if ek == "DOMAIN-SUFFIX" else (ev in exact_domains or has_suffix_ancestor(ev, minimal, include_self=True)))
                    for ek, ev in expanded
                ):
                    removed += 1
                    continue
        seen.add(key)
        compacted.append(r)
    return compacted, removed


def parse_classical_domain_file(
    path: Path,
    *,
    require_canonical: bool = True,
    allow_single_label_suffix: bool = False,
    require_lowercase_regex: bool = False,
) -> tuple[list[ParsedDomainRule], list[str]]:
    rules: list[ParsedDomainRule] = []
    errors: list[str] = []
    seen: dict[tuple[str, str], int] = {}
    fqdn_m, lbl_m = FAST_FQDN_RE.match, DOMAIN_LABEL_RE.match
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = strip_inline_comment(raw)
        if not line.strip():
            continue
        if "," not in line:
            errors.append(f"{path}:{line_no} invalid domain rule syntax: {line}")
            continue
        kind_raw, val_raw = line.split(",", 1)
        if (
            kind_raw in {"DOMAIN", "DOMAIN-SUFFIX"}
            and len(val_raw) <= 253
            and not _has_numeric_tld(val_raw)
            and (fqdn_m(val_raw) or (allow_single_label_suffix and kind_raw == "DOMAIN-SUFFIX" and lbl_m(val_raw)))
        ):
            kind, value = kind_raw, val_raw
        else:
            kind = kind_raw if kind_raw in DOMAIN_RULE_TYPES else normalize_rule_type(kind_raw)
            if kind not in DOMAIN_RULE_TYPES:
                errors.append(f"{path}:{line_no} invalid domain rule type: {kind_raw}")
                continue
            if require_canonical and kind_raw != kind:
                errors.append(f"{path}:{line_no} rule type must be canonical; use {kind} instead of {kind_raw}")
                continue
            if require_canonical and val_raw != val_raw.strip():
                errors.append(f"{path}:{line_no} rule value must not have surrounding whitespace: {val_raw!r}")
                continue
            verrs = domain_value_errors(
                kind,
                val_raw,
                require_canonical=require_canonical,
                allow_single_label_suffix=allow_single_label_suffix,
                require_lowercase_regex=require_lowercase_regex,
            )
            if verrs:
                errors.extend(f"{path}:{line_no} {m}" for m in verrs)
                continue
            value = normalize_domain_value(kind, val_raw)
            if require_canonical and val_raw != value:
                errors.append(f"{path}:{line_no} rule value must be canonical; use {value} instead of {val_raw}")
                continue
        key = (kind, value)
        if key in seen:
            errors.append(f"{path}:{line_no} duplicate rule; first seen at {path}:{seen[key]}: {kind},{value}")
            continue
        seen[key] = line_no
        rules.append(ParsedDomainRule(kind, value, line_no))
    return rules, errors


def _parse_wildcard_regex(pattern: str) -> tuple[str, list[str], str] | None:
    """Parse structured single-label wildcard regexes for mihomo and Surge/QuanX.

    Note: Surge/Quantumult X DOMAIN-WILDCARD / HOST-WILDCARD `*` can match across
    dots, so lowering `[^.]+` to `*` intentionally broadens single-label matches
    (acceptable for rulesets like fakeip-filter).
    """
    if not (pattern.startswith("^") and pattern.endswith("$")):
        return None
    body = pattern[1:-1].replace(r"[^\.]", "[^.]")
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
    """Lower structured wildcard regexes to Surge/QuanX glob patterns.

    Surge/QuanX `*` matches any characters including dots, so middle `[^.]+`
    wildcards (e.g. `time.*.com`) intentionally match multi-label middles too.
    """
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
            if expanded := expand_regex_to_domain_rules(value):
                for ek, ev in expanded:
                    if ek in unsupported_kinds:
                        continue
                    emapped = rule_mappings.get(ek)
                    if emapped is None:
                        continue
                    line = f"{emapped},{ev}{suffix}"
                    if line not in seen_lines:
                        seen_lines.add(line)
                        lines.append(line)
                continue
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


def render_mihomo_domain_entry(kind: str, value: str, rule_mappings: dict[str, str], unsupported_kinds: frozenset[str]) -> list[str]:
    if kind in unsupported_kinds:
        return []
    impl = rule_mappings.get(kind)
    if impl == "plain":
        return [value]
    if impl == "plus-dot":
        return [f"+.{value}"]
    if impl == "wildcard-regex":
        if expanded := expand_regex_to_domain_rules(value):
            return [f"+.{ev}" if ek == "DOMAIN-SUFFIX" else ev for ek, ev in expanded]
        w = mihomo_wildcard_from_regex(value)
        return [w] if w is not None else []
    raise ValueError(f"unsupported mihomo domain mapping implementation: {impl!r}")


def capability_supports_domain_rule(capability: DomainCapabilityLike, kind: str, value: str) -> bool:
    if kind in capability.unsupported_kinds:
        return False
    impl = capability.rule_mappings.get(kind)
    if impl is None:
        raise ValueError(f"rule kind {kind} is not classified by this implementation")
    if impl == "wildcard-regex":
        return expand_regex_to_domain_rules(value) is not None or mihomo_wildcard_from_regex(value) is not None
    if kind == "DOMAIN-REGEX" and impl in {"DOMAIN-WILDCARD", "HOST-WILDCARD"}:
        return expand_regex_to_domain_rules(value) is not None or bool(glob_wildcards_from_regex(value))
    return True


def load_dlc_tree(data_dir: Path, *, collect_errors: list[str] | None = None) -> tuple[dict[str, list[DlcRule]], dict[str, list[DlcInclude]], dict[str, list[DlcRule]]]:
    direct: dict[str, list[DlcRule]] = {}
    includes: dict[str, list[DlcInclude]] = {}
    affiliated: dict[str, list[DlcRule]] = {}

    def fail(label: str, line_no: int, msg: str) -> None:
        if collect_errors is not None:
            collect_errors.append(f"{label}:{line_no}: {msg}")
        else:
            raise ValueError(f"{label}:{line_no} {msg}")

    for path in sorted(data_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file():
            continue
        rules, incs, label = [], [], (path.name if collect_errors is not None else str(path))
        for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not (line := strip_inline_comment(raw).strip()):
                continue
            head, _, tail = line.partition(" ")
            is_inc = head.startswith("include:")
            attrs, must, excl, affs, bad = [], [], [], [], []
            for tok in (tail.split() if tail else ()):
                if tok.startswith("@") and len(tok) > 1:
                    a = tok[1:]
                    (excl.append(a[1:]) if a.startswith("-") and len(a) > 1 else must.append(a)) if is_inc else attrs.append(a)
                elif tok.startswith("&") and len(tok) > 1 and not is_inc:
                    affs.append(tok[1:])
                else:
                    bad.append(tok)
            if bad:
                fail(label, line_no, f"unsupported trailing token: {' '.join(bad)}")
                continue
            if is_inc:
                target = head.split(":", 1)[1]
                if not target:
                    fail(label, line_no, "include target must not be empty")
                    continue
                incs.append(DlcInclude(target, frozenset(must), frozenset(excl), line_no))
                continue
            prefix, raw_val = head.split(":", 1) if ":" in head else ("domain", head)
            if (kind := DLC_KIND_ALIASES.get(prefix.lower())) is None:
                fail(label, line_no, f"unsupported rule prefix: {prefix}")
                continue
            val = normalize_domain_value(kind, raw_val)
            if verrs := domain_value_errors(kind, val, require_canonical=False, allow_single_label_suffix=True):
                fail(label, line_no, verrs[0])
                continue
            rule = DlcRule(kind, val, frozenset(attrs))
            rules.append(rule)
            for target in affs:
                affiliated.setdefault(target, []).append(rule)
        direct[path.name], includes[path.name] = rules, incs
    return direct, includes, affiliated


def resolve_dlc_name(
    direct: dict[str, list[DlcRule]], includes: dict[str, list[DlcInclude]],
    affiliated: dict[str, list[DlcRule]], name: str, visiting: set[str], cache: dict[str, list[DlcRule]],
    *, strict: bool = False,
) -> tuple[list[DlcRule], list[str]]:
    if name in cache:
        return cache[name], []
    if name not in direct and name not in affiliated:
        return ([], []) if strict else ([], [f"include target does not exist: {name}"])
    if name in visiting:
        if strict:
            raise RuntimeError(f"cyclic include detected for {name}")
        return [], [f"include cycle detected at {name}"]
    errors: list[str] = []
    resolved = list(direct.get(name, ())) + affiliated.get(name, [])
    nxt = visiting | {name}
    for inc in includes.get(name, ()):
        if inc.target in visiting:
            if strict:
                raise RuntimeError(f"cyclic include detected for {inc.target}")
            errors.append(f"include cycle detected at {name} -> {inc.target}")
            continue
        child, cerr = resolve_dlc_name(direct, includes, affiliated, inc.target, nxt, cache, strict=strict)
        errors.extend(cerr)
        resolved.extend(child if (not inc.must and not inc.excluded) else (r for r in child if inc.must <= r.attrs and inc.excluded.isdisjoint(r.attrs)))
    if not errors:
        cache[name] = resolved
    return resolved, errors
