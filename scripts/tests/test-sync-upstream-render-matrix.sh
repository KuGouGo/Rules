#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

python3 - <<'PY'
import re
from pathlib import Path

script = Path("scripts/commands/sync-upstream.sh").read_text(encoding="utf-8")
build_custom = Path("scripts/commands/build-custom-rules.sh").read_text(encoding="utf-8")
rules = Path("scripts/lib/rules.sh").read_text(encoding="utf-8")

if "--dump-ip-artifacts" not in script:
    raise SystemExit("test failed: sync-upstream.sh must derive IP_TEXT_ARTIFACTS from lint-config.py --dump-ip-artifacts")

if "python3 -c" in script:
    raise SystemExit("test failed: inline python3 -c must not appear in sync-upstream.sh")
if "python3 -c" in build_custom:
    raise SystemExit("test failed: inline python3 -c must not appear in build-custom-rules.sh")

required_snippets = [
    'UPSTREAMS_CONFIG_FILE="${UPSTREAMS_CONFIG_FILE:-$ROOT_DIR/config/upstreams.json}"',
    'DOMAIN_PUBLISH_POLICY="${DOMAIN_PUBLISH_POLICY:-$ROOT_DIR/config/domain-publish-policy.json}"',
    'RULES_SYNC_TEXT_ONLY="${RULES_SYNC_TEXT_ONLY:-0}"',
    "lint-config.py",
    "--dump-upstreams-tsv",
    "declare -A UPSTREAM_SETTINGS",
    'IP_TEXT_SOURCE_NAMES+=("$name")',
    'IP_ASN_SOURCE_NAMES+=("$name")',
    'IP_SOURCE_EXTENSIONS["$name"]="tsv.gz"',
    "download_ip_sources()",
    'download_files_parallel "${download_args[@]}"',
    "generate_ip_normalize_manifest()",
    "triplets+=(",
    "check_ip_text_source_health()",
    'check_upstream_health ip "$name"',
    "slug_of()",
    "process-iptoasn",
    "--effective-asn-output",
    "--group-output-dir",
    "google-ipranges-json",
    "subtract",
    "render-dir",
    "build_ip_artifacts_from_plain_dir",
    '"$IP_BUILD_TMP_DIR/binary-compile"',
    'clone_repository_shallow "${UPSTREAM_SETTINGS[domain.dlc.url]}" "$WORK_TMP_DIR/domain-list-community"',
    '"$WORK_TMP_DIR/domain-list-community/data"',
    "verify-domain-derivatives.py",
]
for snippet in required_snippets:
    if snippet not in script:
        raise SystemExit(f"test failed: sync-upstream missing expected snippet {snippet!r}")

for obsolete in (
    "check_asn_source_gates",
    "merge_cn_cidr_sources",
    "resolve_effective_asn_groups",
    "extract_asn_group_cidrs",
    "sync_pure_asn_ip_list",
    "build_ip_artifacts_from_surge_dir",
    "iptoasn-tsv-multi",
    "exclude-asns",
    "discover-asn-groups.py",
    "render_ip_text_artifact",
    "render_ip_text_artifacts",
):
    if obsolete in script:
        raise SystemExit(f"test failed: obsolete 4-pass/Surge-roundtrip helper remains in sync-upstream.sh: {obsolete}")

for hardcoded_threshold in ("600000", "380000"):
    if hardcoded_threshold in script:
        raise SystemExit(
            f"test failed: ASN source health threshold {hardcoded_threshold} is hardcoded; "
            "read it from config/upstreams.json instead"
        )

for retired in ("geoip-asn-csv", "asn-csv", "geoip_asn", "GeoLite"):
    if retired in script:
        raise SystemExit(f"test failed: retired ASN source reference reintroduced: {retired}")

for hardcoded_source_line in (
    "cn-clang-ipv4 required",
    "cn-clang-ipv6 required",
    "cn-17mon-ipv4 required",
    "gaoyifan-cn-ipv4 required",
    "gaoyifan-cn-ipv6 required",
    "chnroutes-bgp-ipv4 required",
    "cn-clang-ipv4|",
    "gaoyifan-cn-ipv4|",
    "chnroutes-bgp-ipv4|",
):
    if hardcoded_source_line in script:
        raise SystemExit(
            f"test failed: per-source enumeration reintroduced: {hardcoded_source_line!r}; "
            "drive the pipeline from UPSTREAM_SETTINGS instead"
        )

for retired_domain in ("shellcrash-fakeip", "merge-domain-rule-source.py", "merge-domain-suffixes.py"):
    if retired_domain in script:
        raise SystemExit(f"test failed: retired domain upstream reference reintroduced: {retired_domain}")

if "apple.cidr.txt" in script or "private.cidr.txt" in script:
    raise SystemExit("test failed: repository-owned IP lists moved back into the sync stage")
if "apple.raw.html" in script or "APPLE_IP_SOURCE_URL" in script:
    raise SystemExit("test failed: Apple IP must not be fetched from a remote page")

for removed_helper in (
    "sync_asn_ip_list",
    "telegram_asn.list",
    "telegram_asn.yaml",
    "merge_cidr_plain_files_dedup",
    "generate_normalize_manifest",
    "first_batch_status",
    "first_batch_reason",
    "first_batch_raw_file",
    "first_batch_source_type",
    "first_batch_config_name",
    "first_batch_source_url",
    "normalize_first_batch_source",
    "sync_merged_asn_ip_list",
):
    if removed_helper in script:
        raise SystemExit(f"test failed: redundant helper was reintroduced: {removed_helper}")

if "compile_ip_plain_to_binary_artifacts" in rules:
    raise SystemExit("test failed: serial IP binary compiler was reintroduced")
if "build_ip_egern_artifacts_from_surge_dir" in rules:
    raise SystemExit("test failed: redundant Surge-to-Egern render path was reintroduced")
if "awk -v p=" in rules:
    raise SystemExit("test failed: hardcoded QuanX awk renderer was reintroduced in rules.sh")

plain_builder = re.search(
    r"build_ip_artifacts_from_plain_dir\(\) \{(?P<body>.*?)\n\}",
    rules,
    re.DOTALL,
)
if not plain_builder:
    raise SystemExit("test failed: build_ip_artifacts_from_plain_dir is missing from rules.sh")
for snippet in ("detect_compile_jobs", "compile_ip_binary_dirs"):
    if snippet not in plain_builder.group("body"):
        raise SystemExit(f"test failed: build_ip_artifacts_from_plain_dir missing {snippet!r}")
PY

FIXTURE_DIR="$TMP_DIR/fixtures"
DLC_REPO="$FIXTURE_DIR/dlc-repo"
mkdir -p "$DLC_REPO/data" "$FIXTURE_DIR/ip"

cat > "$DLC_REPO/data/cn" <<'EOF'
include:geolocation-cn
cn.example.com
EOF
cat > "$DLC_REPO/data/geolocation-cn" <<'EOF'
include:bilibili
baidu.com
qq.com
EOF
cat > "$DLC_REPO/data/bilibili" <<'EOF'
bilibili.com
biliapi.com
EOF
cat > "$DLC_REPO/data/apple" <<'EOF'
apple.com
icloud.com.cn @cn
EOF
cat > "$DLC_REPO/data/google" <<'EOF'
google.com
g.cn @cn
EOF
cat > "$DLC_REPO/data/telegram" <<'EOF'
telegram.org
t.me
EOF
cat > "$DLC_REPO/data/category-ads-all" <<'EOF'
ads.example.com
EOF
cat > "$DLC_REPO/data/private" <<'EOF'
localhost
lan
EOF
cat > "$DLC_REPO/data/geolocation-!cn" <<'EOF'
include:apple
include:google
include:telegram
example.org
global.example.com @cn
overseas.example.com @!cn
ad.example.com @ads
EOF

git -C "$DLC_REPO" init -q
git -C "$DLC_REPO" config user.name test
git -C "$DLC_REPO" config user.email test@example.com
git -C "$DLC_REPO" add data
git -C "$DLC_REPO" commit -q -m "fixture dlc"

printf '223.64.0.0/10\n' > "$FIXTURE_DIR/ip/cn-community-v4.txt"
printf '203.0.113.0/24\n' > "$FIXTURE_DIR/ip/cn-registry-v4.txt"
printf '47.92.0.0/14\n17.81.2.0/23\n' > "$FIXTURE_DIR/ip/cn-official-v4.txt"
printf '240e::/32\n' > "$FIXTURE_DIR/ip/cn-official-v6.txt"
printf '2409::/32\n' > "$FIXTURE_DIR/ip/cn-registry-v6.txt"

python3 - "$FIXTURE_DIR" "$DLC_REPO" <<'PY'
import gzip
import json
import sys
from pathlib import Path

fixture_dir = Path(sys.argv[1])
dlc_repo = Path(sys.argv[2])
ip_dir = fixture_dir / "ip"

v4_rows = [
    ("223.118.0.0", "223.119.255.255", "58453", "HK", "CMI-INT-HK"),
    ("17.80.0.0", "17.95.255.255", "714", "US", "APPLE-ENGINEERING"),
    ("157.240.0.0", "157.240.255.255", "32934", "US", "FACEBOOK"),
    ("8.8.8.0", "8.8.8.255", "15169", "US", "GOOGLE"),
    ("23.246.0.0", "23.246.63.255", "2906", "US", "NETFLIX"),
    ("104.244.40.0", "104.244.47.255", "13414", "US", "TWITTER"),
]
v6_rows = [
    ("2620:149::", "2620:149:ffff:ffff:ffff:ffff:ffff:ffff", "714", "US", "APPLE-ENGINEERING"),
    ("2a03:2880::", "2a03:2880:ffff:ffff:ffff:ffff:ffff:ffff", "32934", "US", "FACEBOOK"),
    ("2001:4860::", "2001:4860:ffff:ffff:ffff:ffff:ffff:ffff", "15169", "US", "GOOGLE"),
    ("2620:108:700f::", "2620:108:700f:ffff:ffff:ffff:ffff:ffff", "2906", "US", "NETFLIX"),
    ("2620:109:c000::", "2620:109:c000:ffff:ffff:ffff:ffff:ffff", "13414", "US", "TWITTER"),
]

with gzip.open(ip_dir / "iptoasn-v4.tsv.gz", "wt", encoding="utf-8") as fh:
    for row in v4_rows:
        fh.write("\t".join(row) + "\n")
with gzip.open(ip_dir / "iptoasn-v6.tsv.gz", "wt", encoding="utf-8") as fh:
    for row in v6_rows:
        fh.write("\t".join(row) + "\n")

policy = {
    "schema_version": 6,
    "geographic_roots": ["geolocation-!cn"],
    "geolocation_cn": ["bilibili"],
    "geolocation_not_cn": ["apple", "google", "telegram"],
    "standalone": [],
    "compatibility_replacements": {},
    "output_renames": {
        "geolocation-!cn": "proxy",
    },
}
(fixture_dir / "domain-publish-policy.json").write_text(
    json.dumps(policy, indent=2) + "\n", encoding="utf-8"
)

def make_ip_src(filename: str, trust: str, family: str, parser: str = "cidr-text") -> dict:
    return {
        "parser": parser,
        "trust": trust,
        "url": (ip_dir / filename).as_uri(),
        "health": {
            "family": family,
            "min_entries": 1,
            "min_raw_bytes": 5,
            "requirement": "required",
        },
    }

(ip_dir / "google-official.json").write_text(
    json.dumps(
        {
            "prefixes": [
                {"ipv4Prefix": "8.8.8.0/24"},
                {"ipv4Prefix": "34.0.0.0/16"},
                {"ipv4Prefix": "47.92.0.0/14"},
                {"ipv6Prefix": "2001:4860::/32"},
                {"ipv6Prefix": "2600:1900::/32"},
            ]
        }
    )
    + "\n",
    encoding="utf-8",
)
(ip_dir / "google-cloud-exclude.json").write_text(
    json.dumps(
        {
            "prefixes": [
                {"ipv4Prefix": "34.0.0.0/16"},
                {"ipv6Prefix": "2600:1900::/32"},
            ]
        }
    )
    + "\n",
    encoding="utf-8",
)

upstreams = {
    "domain": {
        "dlc": {
            "parser": "git-tree",
            "trust": "community",
            "url": dlc_repo.as_uri(),
            "health": {
                "family": "any",
                "min_entries": 1,
                "min_raw_bytes": 10,
                "requirement": "required",
            },
        }
    },
    "ip": {
        "chnroutes-bgp-ipv4": make_ip_src("cn-community-v4.txt", "community", "ipv4"),
        "cn-clang-ipv46": make_ip_src("cn-community-v4.txt", "community", "ipv4"),
        "cn-ipv46-apnic": make_ip_src("cn-registry-v4.txt", "registry", "ipv4"),
        "cn-ipverse-ipv6": make_ip_src("cn-registry-v6.txt", "registry", "ipv6"),
        "cn-metowolf-ipv4": make_ip_src("cn-community-v4.txt", "community", "ipv4"),
        "gaoyifan-cn-ipv4": make_ip_src("cn-official-v4.txt", "official", "ipv4"),
        "gaoyifan-cn-ipv6": make_ip_src("cn-official-v6.txt", "official", "ipv6"),
        "google-cloud-exclude": make_ip_src("google-cloud-exclude.json", "official", "dual", parser="google-ipranges-json"),
        "google-official": make_ip_src("google-official.json", "official", "dual", parser="google-ipranges-json"),
        "iptoasn-ipv4": make_ip_src("iptoasn-v4.tsv.gz", "community", "ipv4", parser="iptoasn-tsv"),
        "iptoasn-ipv6": make_ip_src("iptoasn-v6.tsv.gz", "community", "ipv6", parser="iptoasn-tsv"),
    },
    "asn_groups": {
        "apple": [714],
        "facebook": [32934],
        "netflix": [2906],
        "twitter": [13414],
    },
    "asn_discovery": {},
    "cn_exclude_registry_asns": [58453],
}
(fixture_dir / "upstreams.json").write_text(
    json.dumps(upstreams, indent=2) + "\n", encoding="utf-8"
)
PY

RULES_ALLOW_FILE_URLS=1 \
RULES_SYNC_TEXT_ONLY=1 \
DLC_MIN_AGGREGATE_CN_RULES=1 \
UPSTREAMS_CONFIG_FILE="$FIXTURE_DIR/upstreams.json" \
DOMAIN_PUBLISH_POLICY="$FIXTURE_DIR/domain-publish-policy.json" \
RULES_ARTIFACT_ROOT="$TMP_DIR/out" \
RULES_SYNC_TMP_DIR="$TMP_DIR/sync-work" \
  ./scripts/commands/sync-upstream.sh >/dev/null

python3 "$ROOT/scripts/tools/audit-rule-overlaps.py" \
  "$TMP_DIR/out/.canonical" \
  --output "$TMP_DIR/overlap.json" \
  --fail-internal >/dev/null

python3 - "$TMP_DIR/out" "$TMP_DIR/overlap.json" <<'PY'
import ipaddress
import json
import sys
from pathlib import Path

out_dir = Path(sys.argv[1])
overlap = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))

assert overlap["ip"]["overlapping_pairs"] == 0, overlap["ip"]
assert not overlap["ip"]["internal_redundancy"], overlap["ip"]
assert not overlap["domain"]["internal_redundancy"], overlap["domain"]

def load_surge_cidrs(path: Path) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    nets = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(",")
        assert parts[0] in {"IP-CIDR", "IP-CIDR6"}, line
        assert parts[-1] == "no-resolve", line
        nets.append(ipaddress.ip_network(parts[1], strict=True))
    return nets

def covers(nets, addr_str: str) -> bool:
    addr = ipaddress.ip_address(addr_str)
    return any(addr in n for n in nets if n.version == addr.version)

cn_nets = load_surge_cidrs(out_dir / "ip" / "surge" / "cn.list")
apple_nets = load_surge_cidrs(out_dir / "ip" / "surge" / "apple.list")

assert not covers(cn_nets, "223.118.1.1"), "AS58453 overseas carrier IP must be excluded from ip/cn"
assert covers(cn_nets, "223.64.0.1"), "non-excluded CN community IP must stay in ip/cn"
assert covers(cn_nets, "203.0.113.1"), "CN registry IP must stay in ip/cn"
assert covers(cn_nets, "47.92.1.1"), "CN official IP must be in ip/cn"
assert covers(cn_nets, "17.81.2.1"), "CN official IP overlapping Apple ASN must be in ip/cn"
assert covers(cn_nets, "240e::1") and covers(cn_nets, "2409::1"), "CN IPv6 CIDRs must be in ip/cn"

assert not covers(apple_nets, "17.81.2.1"), "ip/cn overlap must be subtracted from ip/apple"
assert covers(apple_nets, "17.80.0.1"), "non-CN Apple IP must remain in ip/apple"
assert covers(apple_nets, "2620:149::1"), "Apple IPv6 must remain in ip/apple"

google_nets = load_surge_cidrs(out_dir / "ip" / "surge" / "google.list")
assert covers(google_nets, "8.8.8.8"), "Google first-party IPv4 must be in ip/google"
assert covers(google_nets, "2001:4860::1"), "Google first-party IPv6 must be in ip/google"
assert not covers(google_nets, "34.0.0.1"), "GCP cloud.json IPv4 must be excluded from ip/google"
assert not covers(google_nets, "2600:1900::1"), "GCP cloud.json IPv6 must be excluded from ip/google"
assert not covers(google_nets, "47.92.1.1"), "ip/cn overlap must be excluded from ip/google"

for ip_name in ("cn", "apple", "facebook", "google", "netflix", "twitter"):
    surge_p = out_dir / "ip" / "surge" / f"{ip_name}.list"
    quanx_p = out_dir / "ip" / "quanx" / f"{ip_name}.list"
    egern_p = out_dir / "ip" / "egern" / f"{ip_name}.yaml"
    assert surge_p.is_file() and surge_p.stat().st_size > 0, surge_p
    assert quanx_p.is_file() and quanx_p.stat().st_size > 0, quanx_p
    assert egern_p.is_file() and egern_p.stat().st_size > 0, egern_p
    quanx_lines = [ln for ln in quanx_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert all(ln.endswith(f",{ip_name}") for ln in quanx_lines), quanx_lines
    egern_text = egern_p.read_text(encoding="utf-8")
    assert egern_text.startswith("no_resolve: true\n"), egern_text

for dom_name in ("cn", "proxy", "proxy@cn", "private", "apple", "google", "telegram", "bilibili"):
    surge_p = out_dir / "domain" / "surge" / f"{dom_name}.list"
    quanx_p = out_dir / "domain" / "quanx" / f"{dom_name}.list"
    egern_p = out_dir / "domain" / "egern" / f"{dom_name}.yaml"
    assert surge_p.is_file() and surge_p.stat().st_size > 0, surge_p
    assert quanx_p.is_file() and quanx_p.stat().st_size > 0, quanx_p
    assert egern_p.is_file() and egern_p.stat().st_size > 0, egern_p
    quanx_lines = [ln for ln in quanx_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert all(ln.endswith(f",{dom_name}") for ln in quanx_lines), quanx_lines

assert not (out_dir / "domain" / "sing-box").exists(), "text-only sync must skip domain sing-box"
assert not (out_dir / "ip" / "sing-box").exists(), "text-only sync must skip IP sing-box"
assert (out_dir / ".canonical" / "ip" / "asn-groups.json").is_file()
sources_meta = json.loads((out_dir / "SOURCES.json").read_text(encoding="utf-8"))
assert len(sources_meta["domain"]["dlc"]["commit"]) == 40
assert "iptoasn-ipv4" in sources_meta["ip"] and len(sources_meta["ip"]["iptoasn-ipv4"]["sha256"]) == 64
PY

echo "sync upstream render matrix tests passed"
