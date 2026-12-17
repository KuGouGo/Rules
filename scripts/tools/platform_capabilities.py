from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CAPABILITIES_FILE = ROOT / "config" / "domain-platform-capabilities.json"
SECTIONS = ("domain", "ip")
CANONICAL_PLATFORMS = ("surge", "quanx", "egern", "sing-box", "mihomo")
BRANCH_RE, EXT_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$"), re.compile(r"^[a-z0-9]+$")
KNOWN_RULE_KINDS = {"domain": frozenset({"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX"}), "ip": frozenset({"IP-CIDR", "IP-CIDR6"})}
KNOWN_FORMATS = {"binary", "classical", "yaml"}
KNOWN_COMPILERS = {"none", "sing-box", "mihomo-domain", "mihomo-ipcidr"}
KNOWN_MIHOMO_MAPPINGS = {"plain", "plus-dot", "wildcard-regex"}
KNOWN_CLASSICAL_REGEX_MAPPINGS = {"DOMAIN-WILDCARD", "HOST-WILDCARD"}
_CACHE: dict[tuple[Path, int, int], PlatformCapabilities] = {}


@dataclass(frozen=True)
class Capability:
    extension: str
    format: str
    rule_mappings: dict[str, str]
    unsupported_kinds: frozenset[str]
    compiler: str

    @property
    def supported_kinds(self) -> frozenset[str]:
        return frozenset(self.rule_mappings)

    def mapping_for(self, kind: str) -> str:
        if kind in self.unsupported_kinds: raise ValueError(f"rule kind {kind} is unsupported by this implementation")
        if kind not in self.rule_mappings: raise ValueError(f"rule kind {kind} is not classified by this implementation")
        return self.rule_mappings[kind]


@dataclass(frozen=True)
class Platform:
    public_name: str
    branch: str
    domain: Capability
    ip: Capability


@dataclass(frozen=True)
class PlatformCapabilities:
    platforms: dict[str, Platform]

    def iter_capabilities(self, section: str | None = None) -> Iterator[tuple[str, Platform, str, Capability]]:
        if section is not None and section not in SECTIONS: raise ValueError(f"unsupported capability section: {section}")
        for key, plat in self.platforms.items():
            for sec in (SECTIONS if section is None else (section,)):
                yield key, plat, sec, getattr(plat, sec)

    def platform(self, name: str) -> Platform:
        if name not in self.platforms: raise ValueError(f"unknown platform capability: {name}")
        return self.platforms[name]


def _req_str(value: Any, loc: str) -> str:
    if not isinstance(value, str) or not value: raise ValueError(f"{loc} must be a non-empty string")
    return value


def _load_cap(value: Any, section: str, declared: frozenset[str], loc: str) -> Capability:
    req = {"extension", "format", "rule_mappings", "unsupported_kinds", "compiler"}
    if not isinstance(value, dict) or set(value) != req: raise ValueError(f"{loc} must contain exactly {sorted(req)}")
    raw_map, raw_unsup = value["rule_mappings"], value["unsupported_kinds"]
    if not isinstance(raw_map, dict) or not raw_map: raise ValueError(f"{loc}.rule_mappings must be a non-empty object")
    if not isinstance(raw_unsup, list) or not all(isinstance(k, str) for k in raw_unsup) or len(raw_unsup) != len(set(raw_unsup)):
        raise ValueError(f"{loc}.unsupported_kinds must be a unique string list")
    mappings = {_req_str(k, f"{loc}.rule_mappings key"): _req_str(v, f"{loc}.rule_mappings.{k}") for k, v in raw_map.items()}
    unsupported = frozenset(raw_unsup)
    if set(mappings) & unsupported: raise ValueError(f"{loc} maps kinds also declared unsupported")
    if (set(mappings) | unsupported) != set(declared):
        raise ValueError(f"{loc} must classify every declared {section} kind; expected {sorted(declared)}, got {sorted(set(mappings) | unsupported)}")
    fmt, compiler = _req_str(value["format"], f"{loc}.format"), _req_str(value["compiler"], f"{loc}.compiler")
    if fmt not in KNOWN_FORMATS: raise ValueError(f"{loc}.format has unsupported implementation {fmt!r}")
    if compiler not in KNOWN_COMPILERS: raise ValueError(f"{loc}.compiler has unsupported implementation {compiler!r}")
    if compiler == "mihomo-domain":
        for k, v in mappings.items():
            if v not in KNOWN_MIHOMO_MAPPINGS: raise ValueError(f"{loc}.rule_mappings.{k} has unsupported implementation {v!r}")
    if section == "domain" and fmt == "classical" and (regex_impl := mappings.get("DOMAIN-REGEX")) is not None and regex_impl not in KNOWN_CLASSICAL_REGEX_MAPPINGS:
        raise ValueError(f"{loc}.rule_mappings.DOMAIN-REGEX has unsupported implementation {regex_impl!r}")
    ext = _req_str(value["extension"], f"{loc}.extension")
    if not EXT_RE.fullmatch(ext): raise ValueError(f"{loc}.extension must be lowercase alphanumeric without a dot")
    return Capability(ext, fmt, mappings, unsupported, compiler)


def load_platform_capabilities(path: Path = DEFAULT_CAPABILITIES_FILE) -> PlatformCapabilities:
    st = path.stat()
    ckey = (path.resolve(), st.st_mtime_ns, st.st_size)
    if ckey in _CACHE: return _CACHE[ckey]
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"schema_version", "rule_kinds", "platforms"}:
        raise ValueError("platform capability config has unsupported top-level structure")
    if data["schema_version"] != 1: raise ValueError(f"unsupported platform capability schema_version: {data['schema_version']!r}")
    kinds_raw, plats_raw = data["rule_kinds"], data["platforms"]
    if not isinstance(kinds_raw, dict) or set(kinds_raw) != set(SECTIONS):
        raise ValueError(f"platform capability rule_kinds must contain exactly {list(SECTIONS)}")
    rule_kinds: dict[str, frozenset[str]] = {}
    for sec in SECTIONS:
        vals = kinds_raw[sec]
        if not isinstance(vals, list) or not all(isinstance(v, str) for v in vals) or len(vals) != len(set(vals)):
            raise ValueError(f"platform capability rule_kinds.{sec} must be a unique string list")
        if frozenset(vals) != KNOWN_RULE_KINDS[sec]: raise ValueError(f"unsupported {sec} rule-kind implementation: {sorted(vals)}")
        rule_kinds[sec] = frozenset(vals)
    if not isinstance(plats_raw, dict) or set(plats_raw) != set(CANONICAL_PLATFORMS):
        raise ValueError(f"platform capability platforms must contain exactly {list(CANONICAL_PLATFORMS)}")
    platforms: dict[str, Platform] = {}
    for name in CANONICAL_PLATFORMS:
        val, loc = plats_raw[name], f"platforms.{name}"
        if not isinstance(val, dict) or set(val) != {"public_name", "branch", "domain", "ip"}: raise ValueError(f"{loc} has unsupported structure")
        branch = _req_str(val["branch"], f"{loc}.branch")
        if not BRANCH_RE.fullmatch(branch): raise ValueError(f"{loc}.branch must be lowercase kebab-case")
        platforms[name] = Platform(_req_str(val["public_name"], f"{loc}.public_name"), branch, _load_cap(val["domain"], "domain", rule_kinds["domain"], f"{loc}.domain"), _load_cap(val["ip"], "ip", rule_kinds["ip"], f"{loc}.ip"))
    if len({p.branch for p in platforms.values()}) != len(platforms): raise ValueError("platform capability branches must be unique")
    result = PlatformCapabilities(platforms)
    _CACHE[ckey] = result
    return result


def shell_registry_rows(path: Path = DEFAULT_CAPABILITIES_FILE) -> Iterator[str]:
    for key, plat, sec, cap in load_platform_capabilities(path).iter_capabilities():
        vals = (key, plat.public_name, plat.branch, sec, cap.extension, cap.format, cap.compiler)
        if any("\t" in v or "\n" in v for v in vals): raise ValueError(f"capability registry value is not shell-safe for {key}.{sec}")
        yield "\t".join(vals)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--config", type=Path, default=DEFAULT_CAPABILITIES_FILE)
    p.add_subparsers(dest="command", required=True).add_parser("shell-registry")
    args = p.parse_args()
    try: print("\n".join(shell_registry_rows(args.config))); return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc: p.exit(1, f"{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
