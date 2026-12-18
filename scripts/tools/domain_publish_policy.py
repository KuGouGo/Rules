#!/usr/bin/env python3
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from domain_rules import DomainRuleLike

SCHEMA_VERSION, GEO_CN, GEO_NOT_CN = 6, "geolocation-cn", "geolocation-!cn"
PER_CATEGORY_CN_DERIVATIVES = frozenset({"apple", "google", "microsoft", "steam"})
_FIELDS = {"schema_version", "geographic_roots", "geolocation_cn", "geolocation_not_cn", "standalone", "compatibility_replacements", "output_renames"}
_R = TypeVar("_R", bound="DomainRuleLike")


def filter_geo_not_cn_against_cn(not_cn_rules: list[_R], cn_rules: list[_R]) -> list[_R]:
    """Subtract only exact (kind, value) duplicates present in geolocation-cn.

    Narrower opposite-policy overrides (e.g. a specific !cn subdomain under a
    broader cn suffix) are preserved so routing precedence is not altered.
    """
    cn_exact = {(r.kind, r.value) for r in cn_rules}
    return [r for r in not_cn_rules if (r.kind, r.value) not in cn_exact]


@dataclass(frozen=True)
class PublishPolicy:
    geographic_roots: frozenset[str]
    geolocation_cn: frozenset[str]
    geolocation_not_cn: frozenset[str]
    standalone: frozenset[str]
    compatibility_replacements: dict[str, str]
    output_renames: dict[str, str]


def _name_list(src: str, loc: str, val: object) -> frozenset[str]:
    if not isinstance(val, list) or any(not isinstance(n, str) or not n for n in val) or len(val) != len(set(val)):
        raise ValueError(f"{src}: {loc} must be a list of unique non-empty names")
    if val != sorted(val): raise ValueError(f"{src}: {loc} must be sorted")
    return frozenset(val)


def _str_map(src: str, loc: str, val: object) -> dict[str, str]:
    if not isinstance(val, dict) or any(not isinstance(k, str) or not k or not isinstance(v, str) or not v or k == v for k, v in val.items()):
        raise ValueError(f"{src}: {loc} must map non-empty distinct names")
    if list(val) != sorted(val): raise ValueError(f"{src}: {loc} must be sorted")
    return dict(val)


def parse_publish_policy(data: object, source: str = "publish policy") -> PublishPolicy:
    if not isinstance(data, dict): raise ValueError(f"{source}: top level must be an object")
    if set(data) != _FIELDS: raise ValueError(f"{source}: expected exactly {', '.join(sorted(_FIELDS))}")
    if data["schema_version"] != SCHEMA_VERSION: raise ValueError(f"{source}: schema_version must be {SCHEMA_VERSION}")
    repl = _str_map(source, "compatibility_replacements", data["compatibility_replacements"])
    if chained := set(repl) & set(repl.values()):
        raise ValueError(f"{source}: compatibility replacements must not be chained: {', '.join(sorted(chained))}")
    roots = _name_list(source, "geographic_roots", data["geographic_roots"])
    if roots != {GEO_NOT_CN}: raise ValueError(f"{source}: geographic_roots must be exactly [{GEO_NOT_CN}] (cn covers geolocation-cn/tld-cn)")
    geo_cn, geo_not_cn, standalone = _name_list(source, "geolocation_cn", data["geolocation_cn"]), _name_list(source, "geolocation_not_cn", data["geolocation_not_cn"]), _name_list(source, "standalone", data["standalone"])
    renames = _str_map(source, "output_renames", data["output_renames"])
    if len(set(renames.values())) != len(renames): raise ValueError(f"{source}: output_renames targets must be unique")
    reserved = {".", "..", "cn", "private"} | set(roots)
    for dst in renames.values():
        if dst in reserved or any(c in dst for c in "/\\@\x00") or any(c.isspace() for c in dst):
            raise ValueError(f"{source}: invalid output_renames target name: {dst!r}")
    pub = geo_cn | geo_not_cn | standalone | roots
    if unpub := sorted(set(renames) - pub): raise ValueError(f"{source}: output_renames references unpublished lists: {', '.join(unpub)}")
    if cols := sorted(set(renames.values()) & (pub - set(renames))): raise ValueError(f"{source}: output_renames targets collide with published lists: {', '.join(cols)}")
    return PublishPolicy(roots, geo_cn, geo_not_cn, standalone, repl, renames)


def load_publish_policy(path: Path) -> PublishPolicy:
    return parse_publish_policy(json.loads(path.read_text(encoding="utf-8")), str(path))
