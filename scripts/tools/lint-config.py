#!/usr/bin/env python3
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tokenize
from pathlib import Path
from urllib.parse import urlparse

from common_utils import Reporter
from domain_publish_policy import parse_publish_policy
from platform_capabilities import load_platform_capabilities

ROOT = Path(__file__).resolve().parents[2]
SOURCE_IMPLS = {
    "domain": {"dlc": ("git", "git-tree")},
    "ip": {
        "chnroutes-bgp-ipv4": ("text", "cidr-text"), "cn-clang-ipv46": ("text", "cidr-text"),
        "cn-ipv46-apnic": ("text", "cidr-text"), "cn-ipverse-ipv6": ("text", "cidr-text"),
        "cn-metowolf-ipv4": ("text", "cidr-text"), "gaoyifan-cn-ipv4": ("text", "cidr-text"),
        "gaoyifan-cn-ipv6": ("text", "cidr-text"), "google-cloud-exclude": ("json", "google-ipranges-json"),
        "google-official": ("json", "google-ipranges-json"), "iptoasn-ipv4": ("text", "iptoasn-tsv"),
        "iptoasn-ipv6": ("text", "iptoasn-tsv"),
    },
}
REQUIRED_ASN_GROUPS = {"apple", "facebook", "netflix", "twitter"}
SUPPORTED_PARSERS = {p for sec in SOURCE_IMPLS.values() for _, p in sec.values()}
ALLOWED_KINDS = {"domain": {"git"}, "ip": {"json", "text"}}


def _is_pos_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def _load_obj(path: Path, rep: Reporter) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        rep.error(str(path), "file does not exist" if isinstance(exc, FileNotFoundError) else f"invalid JSON: {exc.msg}")
        return {}
    if not isinstance(data, dict):
        rep.error(str(path), "top-level value must be a JSON object"); return {}
    return data


def _check_source(sec: str, name: str, item: object, rep: Reporter) -> None:
    loc = f"upstreams.{sec}.{name}"
    if not isinstance(item, dict): return rep.error(loc, "source entry must be an object")
    kind, trust, parser = item.get("kind"), item.get("trust"), item.get("parser")
    if kind not in ALLOWED_KINDS[sec]: rep.error(f"{loc}.kind", f"unsupported kind {kind!r}")
    if trust not in {"community", "official", "registry"}: rep.error(f"{loc}.trust", f"unsupported trust value {trust!r}")
    if "url" not in item and "base_url" not in item: rep.error(loc, "must declare url or base_url")
    for k, v in item.items():
        if k in {"url", "base_url"} or k.endswith("_url"):
            if not isinstance(v, str) or not v or urlparse(v).scheme != "https" or not urlparse(v).netloc:
                rep.error(f"{loc}.{k}", f"URL must be absolute https: {v}")
        elif (k.startswith("min_") or k.endswith("_min_bytes")) and not _is_pos_int(v):
            rep.error(f"{loc}.{k}", f"must be a positive integer, got {v!r}")
    if parser not in SUPPORTED_PARSERS: rep.error(f"{loc}.parser", f"unsupported or missing parser {parser!r}")
    if "target" in item: rep.error(f"{loc}.target", "unexpected target field")
    if exp := SOURCE_IMPLS[sec].get(name):
        if kind in ALLOWED_KINDS[sec] and kind != exp[0]: rep.error(f"{loc}.kind", f"must equal {exp[0]!r} for source {name!r}, got {kind!r}")
        if parser in SUPPORTED_PARSERS and parser != exp[1]: rep.error(f"{loc}.parser", f"must equal {exp[1]!r} for source {name!r}, got {parser!r}")
    health, req_h = item.get("health"), {"requirement", "min_raw_bytes", "min_entries", "family"}
    if not isinstance(health, dict):
        rep.error(f"{loc}.health", "must be an object")
    else:
        if set(health) != req_h: rep.error(f"{loc}.health", f"must contain exactly {sorted(req_h)}")
        if health.get("requirement") not in {"required", "optional"}: rep.error(f"{loc}.health.requirement", "must be required or optional")
        for hk in ("min_raw_bytes", "min_entries"):
            if not _is_pos_int(health.get(hk)): rep.error(f"{loc}.health.{hk}", f"must be a positive integer, got {health.get(hk)!r}")
        if health.get("family") not in {"any", "ipv4", "ipv6", "dual"}: rep.error(f"{loc}.health.family", f"unsupported family {health.get('family')!r}")


def validate_upstreams(data: dict, rep: Reporter) -> None:
    sections: dict[str, dict] = {}
    for key, exp, noun in (("domain", set(SOURCE_IMPLS["domain"]), "sources"), ("ip", set(SOURCE_IMPLS["ip"]), "sources"), ("asn_groups", REQUIRED_ASN_GROUPS, "groups")):
        val = data.get(key)
        if not isinstance(val, dict):
            rep.error(f"upstreams.{key}", "must be an object"); val = {}
        sections[key] = val
        if exp - set(val): rep.error(f"upstreams.{key}", f"missing required {noun}: {sorted(exp - set(val))}")
        if set(val) - exp: rep.error(f"upstreams.{key}", f"unsupported {noun}: {sorted(set(val) - exp)}")
    for sec in ("domain", "ip"):
        for name, item in sorted(sections[sec].items()): _check_source(sec, name, item, rep)
    asn_groups = sections["asn_groups"]
    for name, vals in sorted(asn_groups.items()):
        if not isinstance(vals, list) or not vals:
            rep.error(f"upstreams.asn_groups.{name}", "must be a non-empty integer list"); continue
        for i, v in enumerate(vals):
            if not _is_pos_int(v): rep.error(f"upstreams.asn_groups.{name}[{i}]", f"ASN must be a positive integer, got {v!r}")
    discovery = data.get("asn_discovery") or {}
    if not isinstance(discovery, dict):
        rep.error("upstreams.asn_discovery", "must be an object"); discovery = {}
    for name, rules in sorted(discovery.items()):
        loc = f"upstreams.asn_discovery.{name}"
        if name not in asn_groups: rep.error(loc, "references an unknown asn group"); continue
        if not isinstance(rules, dict) or set(rules) != {"include", "exclude", "max_auto_add"}:
            rep.error(loc, "must contain exactly ['exclude', 'include', 'max_auto_add']"); continue
        for key in ("include", "exclude"):
            pats = rules[key]
            if not isinstance(pats, list) or any(not isinstance(p, str) or not p for p in pats) or len(pats) != len(set(pats)):
                rep.error(f"{loc}.{key}", "must be a list of unique non-empty patterns"); continue
            for pat in pats:
                try: re.compile(pat, re.IGNORECASE)
                except re.error as exc: rep.error(f"{loc}.{key}", f"invalid regex {pat!r}: {exc}")
        if not rules["include"]: rep.error(f"{loc}.include", "must declare at least one discovery pattern")
        if not _is_pos_int(rules.get("max_auto_add")): rep.error(f"{loc}.max_auto_add", f"must be a positive integer, got {rules.get('max_auto_add')!r}")
    excl = data.get("cn_exclude_registry_asns")
    if not isinstance(excl, list) or not excl or any(not _is_pos_int(a) for a in excl) or len(excl) != len(set(excl)):
        rep.error("upstreams.cn_exclude_registry_asns", "must be a non-empty list of unique positive integer ASNs")
    elif excl != sorted(excl):
        rep.error("upstreams.cn_exclude_registry_asns", "must be sorted in ascending order")
    custom_ip = ROOT / "sources" / "custom" / "ip"
    if custom_ip.is_dir() and (cols := sorted({p.stem for p in custom_ip.glob("*.list")} & ({"cn", "google"} | set(asn_groups)))):
        rep.error("upstreams.ip.custom_collision", f"upstream IP outputs collide with custom IP lists: {cols}")


def validate_domain_publish_policy(data: dict, rep: Reporter) -> None:
    loc = "domain_publish_policy"
    try: policy = parse_publish_policy(data, loc)
    except ValueError as exc: return rep.error(loc, str(exc))
    if not policy.geolocation_not_cn: return rep.error(f"{loc}.geolocation_not_cn", "must be a list (geographic list cannot be empty)")
    if missing := sorted({"apple", "google", "telegram"} - policy.geolocation_not_cn):
        rep.error(f"{loc}.geolocation_not_cn", f"missing README-promised lists: {missing}")
    custom_dom = ROOT / "sources" / "custom" / "domain"
    if custom_dom.is_dir():
        pub = ((policy.geolocation_cn | policy.geolocation_not_cn | policy.standalone | policy.geographic_roots) - set(policy.output_renames)) | set(policy.output_renames.values())
        if cols := sorted(pub & {p.stem for p in custom_dom.glob("*.list")}):
            rep.error(f"{loc}.custom_collision", f"published lists collide with custom domain lists: {cols}")


def validate_python_fstrings(scripts_dir: Path, rep: Reporter) -> None:
    if not scripts_dir.is_dir():
        return
    fstart = getattr(tokenize, "FSTRING_START", None)
    fend = getattr(tokenize, "FSTRING_END", None)
    for py_path in sorted(scripts_dir.rglob("*.py")):
        if not py_path.is_file():
            continue
        try:
            rel = str(py_path.relative_to(ROOT))
        except ValueError:
            rel = str(py_path)
        text = py_path.read_text(encoding="utf-8")
        try:
            compile(text, str(py_path), "exec")
        except SyntaxError as exc:
            rep.error(f"{rel}:{exc.lineno or 1}", f"Python syntax error: {exc.msg}")
            continue
        if fstart is None or fend is None:
            continue
        raw_lines = text.splitlines()
        brace_stack: list[int] = []
        reported_lines: set[int] = set()
        prev_inside = False
        prev_end = (0, 0)
        try:
            for tok in tokenize.generate_tokens(io.StringIO(text).readline):
                inside_before = any(d > 0 for d in brace_stack)
                if prev_inside and inside_before and tok.start[0] > prev_end[0]:
                    tail = raw_lines[prev_end[0] - 1][prev_end[1]:]
                    if "\\" in tail and prev_end[0] not in reported_lines:
                        reported_lines.add(prev_end[0])
                        rep.error(f"{rel}:{prev_end[0]}", "f-string expression must not contain backslashes (Python 3.11 compatibility)")
                if tok.type == fstart:
                    brace_stack.append(0)
                elif tok.type == fend:
                    if brace_stack:
                        brace_stack.pop()
                elif brace_stack and tok.type == tokenize.OP and tok.string == "{":
                    brace_stack[-1] += 1
                elif brace_stack and tok.type == tokenize.OP and tok.string == "}":
                    if brace_stack[-1] > 0:
                        brace_stack[-1] -= 1
                elif inside_before and "\\" in tok.string:
                    line_no = tok.start[0]
                    if line_no not in reported_lines:
                        reported_lines.add(line_no)
                        rep.error(f"{rel}:{line_no}", "f-string expression must not contain backslashes (Python 3.11 compatibility)")
                prev_inside = any(d > 0 for d in brace_stack)
                prev_end = tok.end
        except tokenize.TokenError as exc:
            rep.error(rel, f"tokenize error: {exc}")


def dump_upstreams_tsv(path: Path) -> None:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    for sec in ("domain", "ip"):
        for n, s in cfg[sec].items():
            for k in ("url", "parser", "trust"):
                print(f"{sec}.{n}.{k}\t{s[k]}")
            h = s["health"]
            for k in ("min_entries", "min_raw_bytes"):
                print(f"{sec}.{n}.{k}\t{h[k]}")
    for g, asns in cfg.get("asn_groups", {}).items():
        print(f"asn.{g}\t" + " ".join(map(str, asns)))
    print("cn.exclude_registry_asns\t" + ",".join(map(str, cfg.get("cn_exclude_registry_asns", []))))


def main() -> int:
    p = argparse.ArgumentParser(description="Validate repository config files.")
    p.add_argument("--upstreams", default=str(ROOT / "config" / "upstreams.json"))
    p.add_argument("--domain-platform-capabilities", default=str(ROOT / "config" / "domain-platform-capabilities.json"))
    p.add_argument("--domain-publish-policy", default=str(ROOT / "config" / "domain-publish-policy.json"))
    p.add_argument("--scripts-dir", default=str(ROOT / "scripts"))
    p.add_argument("--dump-upstreams-tsv", action="store_true")
    args = p.parse_args()
    if args.dump_upstreams_tsv:
        try:
            dump_upstreams_tsv(Path(args.upstreams))
            return 0
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            print(f"failed to dump upstreams TSV: {exc}", file=sys.stderr)
            return 1
    rep = Reporter()
    validate_upstreams(_load_obj(Path(args.upstreams), rep), rep)
    try: load_platform_capabilities(Path(args.domain_platform_capabilities))
    except (OSError, ValueError, json.JSONDecodeError) as exc: rep.error("domain_platform_capabilities", str(exc))
    validate_domain_publish_policy(_load_obj(Path(args.domain_publish_policy), rep), rep)
    validate_python_fstrings(Path(args.scripts_dir), rep)
    if not rep.ok: rep.emit(); return 1
    print("config lint passed"); return 0


if __name__ == "__main__":
    raise SystemExit(main())
