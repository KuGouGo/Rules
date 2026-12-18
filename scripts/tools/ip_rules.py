#!/usr/bin/env python3
from __future__ import annotations

import gzip
import socket
from bisect import bisect_right
from collections.abc import Iterator
from pathlib import Path

IP_RULE_TYPES = {"IP-CIDR", "IP-CIDR6"}
_AF4, _AF6 = socket.AF_INET, socket.AF_INET6
UPSTREAM_MIN_PREFIX = (8, 16)

# IANA non-global address blocks (RFC 6890 / RFC 9637), hardcoded to avoid
# depending on private CPython ipaddress internals.
NON_GLOBAL_V4 = (
    "0.0.0.0/8",
    "10.0.0.0/8",
    "100.64.0.0/10",
    "127.0.0.0/8",
    "169.254.0.0/16",
    "172.16.0.0/12",
    "192.0.0.0/24",
    "192.0.0.170/31",
    "192.0.2.0/24",
    "192.168.0.0/16",
    "198.18.0.0/15",
    "198.51.100.0/24",
    "203.0.113.0/24",
    "240.0.0.0/4",
    "255.255.255.255/32",
)
GLOBAL_EXCEPTIONS_V4 = (
    "192.0.0.9/32",
    "192.0.0.10/32",
)
NON_GLOBAL_V6 = (
    "::/128",
    "::1/128",
    "::ffff:0.0.0.0/96",
    "64:ff9b:1::/48",
    "100::/64",
    "2001::/23",
    "2001:db8::/32",
    "2002::/16",
    "3fff::/20",
    "fc00::/7",
    "fe80::/10",
)
GLOBAL_EXCEPTIONS_V6 = (
    "2001:1::1/128",
    "2001:1::2/128",
    "2001:3::/32",
    "2001:4:112::/48",
    "2001:20::/28",
    "2001:30::/28",
)


def strip_inline_comment(line: str) -> str:
    value, marker, _ = line.partition("#")
    return value.rstrip() if marker else value.rstrip("\r")


def parse_cidr_interval(
    cidr: str,
    *,
    strict: bool = False,
    min_prefix: tuple[int, int] | None = None,
) -> tuple[int, int, int, int]:
    addr_s, sep, plen_s = cidr.partition("/")
    ver, af, max_bits = (6, _AF6, 128) if ":" in addr_s else (4, _AF4, 32)
    try:
        addr_int = int.from_bytes(socket.inet_pton(af, addr_s), "big")
    except OSError as exc:
        raise ValueError(f"invalid IPv{ver} address: {cidr!r}") from exc
    if not sep:
        return ver, addr_int, addr_int, max_bits
    if not plen_s.isdigit() or (len(plen_s) > 1 and plen_s[0] == "0") or int(plen_s) > max_bits:
        raise ValueError(f"invalid prefix length: {cidr!r}")
    plen = int(plen_s)
    if min_prefix is not None:
        min_p = min_prefix[0] if ver == 4 else min_prefix[1]
        if plen < min_p:
            raise ValueError(f"prefix length /{plen} shorter than minimum /{min_p}: {cidr!r}")
    hb = max_bits - plen
    start = (addr_int >> hb) << hb
    if strict and start != addr_int:
        raise ValueError(f"host bits set: {cidr!r}")
    return ver, start, (start | ((1 << hb) - 1)) if hb else start, plen


def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if len(intervals) <= 1:
        return list(intervals)
    intervals.sort()
    merged: list[tuple[int, int]] = []
    cs, ce = intervals[0]
    for s, e in intervals[1:]:
        if s <= ce + 1:
            if e > ce: ce = e
        else:
            merged.append((cs, ce)); cs, ce = s, e
    merged.append((cs, ce))
    return merged


def subtract_intervals(base: list[tuple[int, int]], excluded: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not base or not excluded:
        return list(base)
    out, idx, n = [], 0, len(excluded)
    for cs, ce in base:
        while idx < n and excluded[idx][1] < cs: idx += 1
        scan = idx
        while scan < n and excluded[scan][0] <= ce:
            es, ee = excluded[scan]
            if es > cs: out.append((cs, es - 1))
            cs = ee + 1
            if cs > ce: break
            scan += 1
        if cs <= ce: out.append((cs, ce))
    return out


def format_cidr(version: int, start: int, prefix: int) -> str:
    if version == 4:
        return f"{start >> 24}.{(start >> 16) & 255}.{(start >> 8) & 255}.{start & 255}/{prefix}"
    return f"{socket.inet_ntop(_AF6, start.to_bytes(16, 'big'))}/{prefix}"


def intervals_to_cidrs(intervals: list[tuple[int, int]], version: int) -> list[str]:
    max_bits, out = (32 if version == 4 else 128), []
    for start, end in intervals:
        while start <= end:
            max_len, lowbit = end - start + 1, start & -start
            size = lowbit if (start and lowbit <= max_len) else (1 << (max_len.bit_length() - 1))
            out.append(format_cidr(version, start, max_bits - (size.bit_length() - 1)))
            start += size
    return out


def collapse_cidr_strings(values: list[str]) -> list[str]:
    v4: list[tuple[int, int]] = []
    v6: list[tuple[int, int]] = []
    invalid: list[str] = []
    for value in values:
        if not (cidr := value.strip()):
            continue
        try:
            ver, s, e, _ = parse_cidr_interval(cidr)
            (v4 if ver == 4 else v6).append((s, e))
        except ValueError:
            invalid.append(cidr)
    if invalid:
        preview = ", ".join(repr(v) for v in invalid[:5])
        more = f" (and {len(invalid) - 5} more)" if len(invalid) > 5 else ""
        raise ValueError(f"invalid CIDR source entries: {preview}{more}")
    return intervals_to_cidrs(merge_intervals(v4), 4) + intervals_to_cidrs(merge_intervals(v6), 6)


def _non_global_ranges(version: int) -> tuple[list[int], list[int]]:
    blocks, exceptions = (NON_GLOBAL_V4, GLOBAL_EXCEPTIONS_V4) if version == 4 else (NON_GLOBAL_V6, GLOBAL_EXCEPTIONS_V6)
    ng = merge_intervals([(s, e) for _, s, e, _ in (parse_cidr_interval(c, strict=True) for c in blocks)])
    exc = merge_intervals([(s, e) for _, s, e, _ in (parse_cidr_interval(c, strict=True) for c in exceptions)])
    effective = subtract_intervals(ng, exc)
    return [s for s, _ in effective], [e for _, e in effective]


_NG4_S, _NG4_E = _non_global_ranges(4)
_NG6_S, _NG6_E = _non_global_ranges(6)


def cidr_is_global_fast(version: int, start: int, end: int, cidr_text: str = "") -> bool:
    del cidr_text
    starts, ends = (_NG4_S, _NG4_E) if version == 4 else (_NG6_S, _NG6_E)
    pos = bisect_right(starts, end) - 1
    return pos < 0 or ends[pos] < start


def parse_classical_ip_intervals(path: Path, *, require_canonical: bool = True) -> tuple[list[tuple[str, int, int, int, str, int]], list[str]]:
    rows: list[tuple[str, int, int, int, str, int]] = []
    errors: list[str] = []
    seen: dict[str, int] = {}
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = strip_inline_comment(raw)
        if not line.strip():
            continue
        if line.count(",") != 1:
            errors.append(f"{path}:{line_no} invalid IP rule syntax: {line}"); continue
        kind_raw, val_raw = line.split(",", 1)
        kind = kind_raw if kind_raw in IP_RULE_TYPES else kind_raw.strip().upper().replace("_", "-")
        if kind not in IP_RULE_TYPES:
            errors.append(f"{path}:{line_no} invalid IP rule type: {kind_raw}"); continue
        if require_canonical and kind_raw != kind:
            errors.append(f"{path}:{line_no} rule type must be canonical; use {kind} instead of {kind_raw}"); continue
        val = val_raw.strip()
        if require_canonical and val_raw != val:
            errors.append(f"{path}:{line_no} CIDR value must not have surrounding whitespace: {val_raw!r}"); continue
        if not val or any(c.isspace() for c in val):
            errors.append(f"{path}:{line_no} CIDR value must not be empty or contain whitespace: {val}"); continue
        try:
            ver, s, e, plen = parse_cidr_interval(val)
        except ValueError as exc:
            errors.append(f"{path}:{line_no} invalid CIDR value: {val} ({exc})"); continue
        exp_v = 4 if kind == "IP-CIDR" else 6
        if ver != exp_v:
            errors.append(f"{path}:{line_no} {kind} requires an IPv{exp_v} CIDR: {val}"); continue
        canonical = format_cidr(ver, s, plen)
        if require_canonical and val != canonical:
            errors.append(f"{path}:{line_no} CIDR must be canonical; use {canonical} instead of {val}"); continue
        if canonical in seen:
            errors.append(f"{path}:{line_no} duplicate CIDR; first seen at {path}:{seen[canonical]}: {canonical}"); continue
        seen[canonical] = line_no
        rows.append((kind, ver, s, e, canonical, line_no))
    return rows, errors


def iter_iptoasn_rows(path: Path) -> Iterator[tuple[int, bytes, bytes, bytes, bytes | None, bytes]]:
    """Stream iptoasn TSV (or .gz) rows as (row_no, start_b, end_b, asn_b, desc_b, line_b)."""
    fh = gzip.open(path, "rb") if path.suffix == ".gz" else path.open("rb")
    with fh:
        for row_no, raw_line in enumerate(fh, start=1):
            line = raw_line.rstrip(b"\r\n")
            parts = line.split(b"\t", 4)
            if len(parts) < 3:
                raise ValueError(f"{path}:{row_no} malformed iptoasn row: {line.decode('utf-8', 'replace').strip()!r}")
            desc = parts[4].strip() if len(parts) >= 5 else None
            yield row_no, parts[0].strip(), parts[1].strip(), parts[2].strip(), desc, line
