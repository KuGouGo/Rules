#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
TOOL="$ROOT/scripts/tools/lint-config.py"

assert_lint_fails_with() {
  local label="$1"
  local expected="$2"
  shift 2

  if python3 "$TOOL" "$@" >"$TMP_DIR/${label}.stdout" 2>"$TMP_DIR/${label}.stderr"; then
    echo "test failed: expected config lint to fail for $label" >&2
    exit 1
  fi
  if ! grep -Fq "$expected" "$TMP_DIR/${label}.stderr"; then
    echo "test failed: missing config lint message for $label: $expected" >&2
    cat "$TMP_DIR/${label}.stderr" >&2
    exit 1
  fi
}

python3 "$TOOL"

cat > "$TMP_DIR/bad-domain-publish-policy.json" <<'EOF'
{
  "compatibility_replacements": {},
  "geographic_roots": ["geolocation-!cn"],
  "geolocation_cn": [],
  "geolocation_not_cn": ["telegram", "google", "google"],
  "output_renames": {},
  "schema_version": 6,
  "standalone": []
}
EOF
assert_lint_fails_with \
  "domain-publish-policy" \
  "domain_publish_policy: geolocation_not_cn must be a list of unique non-empty names" \
  --domain-publish-policy "$TMP_DIR/bad-domain-publish-policy.json"

python3 - <<'PY'
import json
from pathlib import Path

policy = json.loads(Path("config/domain-publish-policy.json").read_text(encoding="utf-8"))
expected_renames = {
    "category-ai-chat-!cn": "ai",
    "category-entertainment": "media",
    "category-game-platforms-download": "games-download",
    "category-games-!cn": "games",
    "category-httpdns-cn": "httpdns-cn",
    "category-scholar-!cn": "scholar",
    "geolocation-!cn": "proxy",
}
if policy.get("output_renames") != expected_renames:
    raise SystemExit(f"test failed: unexpected output_renames: {policy.get('output_renames')!r}")
PY

python3 - <<'PY'
from scripts.tools.platform_capabilities import load_platform_capabilities

capabilities = load_platform_capabilities()
assert capabilities.platforms
PY

python3 - <<'PY'
import json
from pathlib import Path

config = json.loads(Path("config/upstreams.json").read_text(encoding="utf-8"))
dlc = config["domain"]["dlc"]
if dlc.get("parser") != "git-tree":
    raise SystemExit("test failed: domain.dlc must use the git-tree parser to preserve @attribute filters")
if dlc.get("url") != "https://github.com/v2fly/domain-list-community.git":
    raise SystemExit("test failed: domain.dlc URL must point at the domain-list-community source")
ip_sources = config["ip"]
if "cn-geoip" in ip_sources:
    raise SystemExit("test failed: transitive IPinfo China source must remain excluded")
cn_apnic = ip_sources.get("cn-ipv46-apnic", {})
if cn_apnic.get("trust") != "registry":
    raise SystemExit("test failed: APNIC-derived China IP source must retain registry trust")
if cn_apnic.get("health", {}).get("min_entries", 0) < 5000:
    raise SystemExit("test failed: APNIC China source must reject heavily truncated output")
cn_clang_ipv46 = ip_sources.get("cn-clang-ipv46", {})
if cn_clang_ipv46.get("trust") != "community" or cn_clang_ipv46.get("health", {}).get("family") != "dual":
    raise SystemExit("test failed: Clang China combined source must be a community dual-family source")
if cn_clang_ipv46.get("health", {}).get("min_entries", 0) < 5500:
    raise SystemExit("test failed: Clang China combined source must reject heavily truncated output")
if "cn-clang-ipv4" in ip_sources or "cn-clang-ipv6" in ip_sources:
    raise SystemExit(
        "test failed: Clang per-family sources must stay folded into the combined "
        "all_cn_ipv46.txt source (verified byte-for-byte equivalent upstream)"
    )
if "cn-17mon-ipv4" in ip_sources:
    raise SystemExit("test failed: stale 17mon China IP source must remain removed")
for local_ip_source in ("cloudflare-ipv4", "cloudflare-ipv6", "telegram-cidr"):
    if local_ip_source in ip_sources:
        raise SystemExit(f"test failed: small/static IP source {local_ip_source} must not be fetched remotely")
cn_metowolf = ip_sources.get("cn-metowolf-ipv4", {})
if cn_metowolf.get("trust") != "community" or cn_metowolf.get("health", {}).get("family") != "ipv4":
    raise SystemExit("test failed: metowolf China source must be a community IPv4 source")
if cn_metowolf.get("health", {}).get("min_entries", 0) < 4500:
    raise SystemExit("test failed: metowolf China source must reject heavily truncated output")
cn_ipverse = ip_sources.get("cn-ipverse-ipv6", {})
if cn_ipverse.get("trust") != "registry" or cn_ipverse.get("health", {}).get("family") != "ipv6":
    raise SystemExit("test failed: ipverse China IPv6 source must be a registry IPv6 source")
if cn_ipverse.get("health", {}).get("min_entries", 0) < 1500:
    raise SystemExit("test failed: ipverse China IPv6 source must reject heavily truncated output")
for gaoyifan_name, expected_family, min_floor, max_ceiling in (
    ("gaoyifan-cn-ipv4", "ipv4", 3000, 4000),
    ("gaoyifan-cn-ipv6", "ipv6", 1000, 1250),
):
    gaoyifan_src = ip_sources.get(gaoyifan_name, {})
    gaoyifan_health = gaoyifan_src.get("health", {})
    if gaoyifan_src.get("trust") != "official" or gaoyifan_health.get("family") != expected_family:
        raise SystemExit(f"test failed: {gaoyifan_name} must remain an official BGP-only {expected_family} source")
    if not (min_floor <= gaoyifan_health.get("min_entries", 0) <= max_ceiling):
        raise SystemExit(
            f"test failed: {gaoyifan_name} min_entries must fit BGP-only china lists "
            f"([{min_floor}, {max_ceiling}]), got {gaoyifan_health.get('min_entries')!r}"
        )
if config.get("cn_exclude_registry_asns") != [
    9009,
    9304,
    10099,
    11983,
    21859,
    23764,
    45102,
    51847,
    55933,
    58453,
    58807,
    59257,
    63199,
    132203,
    134963,
    135377,
    136907,
    137280,
    137872,
    138423,
    138699,
    139341,
    141180,
    396986,
]:
    raise SystemExit("test failed: cn_exclude_registry_asns must match reviewed overseas cloud and leased-APNIC ASNs")
if "geoip-asn-ipv4" in ip_sources or "geoip-asn-ipv6" in ip_sources:
    raise SystemExit(
        "test failed: GeoLite2-ASN CSV sources were replaced by iptoasn.com snapshots "
        "(hourly updates, PDDL license, BGP routing-table view)"
    )
for asn_source_name, expected_family, expected_min in (("iptoasn-ipv4", "ipv4", 500000), ("iptoasn-ipv6", "ipv6", 150000)):
    asn_source = ip_sources.get(asn_source_name, {})
    if asn_source.get("parser") != "iptoasn-tsv":
        raise SystemExit(f"test failed: {asn_source_name} must use the iptoasn-tsv parser")
    if asn_source.get("health", {}).get("family") != expected_family:
        raise SystemExit(f"test failed: {asn_source_name} must be a {expected_family} snapshot")
    if asn_source.get("health", {}).get("min_entries", 0) < expected_min:
        raise SystemExit(f"test failed: {asn_source_name} must reject heavily truncated snapshots")
if "aws" in ip_sources:
    raise SystemExit("test failed: full AWS IP source must be trimmed to CloudFront CDN only")
if "apple" in ip_sources:
    raise SystemExit("test failed: Apple IP must be a built-in source, not a remote fetch")
asn_groups = config["asn_groups"]
if "telegram" in asn_groups or "telegram" in config.get("asn_discovery", {}):
    raise SystemExit("test failed: Telegram IP must be maintained locally in sources/custom/ip/telegram.list")
import ipaddress
tg_path = Path("sources/custom/ip/telegram.list")
if not tg_path.is_file():
    raise SystemExit("test failed: sources/custom/ip/telegram.list is missing")
tg_nets = [
    ipaddress.ip_network(line.split(",", 1)[1].strip())
    for line in tg_path.read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.strip().startswith("#")
]
if len(tg_nets) != 13:
    raise SystemExit(f"test failed: expected 13 canonical Telegram CIDRs, got {len(tg_nets)}")
required_tg_cidrs = [
    "91.105.192.0/23",
    "91.108.4.0/22",
    "91.108.8.0/21",
    "91.108.16.0/21",
    "91.108.56.0/22",
    "95.161.64.0/20",
    "149.154.160.0/20",
    "185.76.151.0/24",
    "194.221.250.50/32",
    "2001:b28:f23d::/48",
    "2001:b28:f23f::/48",
    "2001:67c:4e8::/48",
    "2001:b28:f23c::/48",
    "2a0a:f280::/32",
]
for expected_cidr in required_tg_cidrs:
    net = ipaddress.ip_network(expected_cidr)
    if not any(net.version == cur.version and net.subnet_of(cur) for cur in tg_nets):
        raise SystemExit(f"test failed: sources/custom/ip/telegram.list missing coverage for {expected_cidr}")
if asn_groups["apple"] != [714, 6185]:
    raise SystemExit("test failed: Apple ASN group must be [714, 6185]")
if asn_groups["facebook"] != [32934, 54115, 63293]:
    raise SystemExit("test failed: Facebook/Meta ASN group must be [32934, 54115, 63293]")
if asn_groups["netflix"] != [2906, 40027, 55095]:
    raise SystemExit("test failed: Netflix ASN group must be [2906, 40027, 55095]")
if asn_groups["twitter"] != [13414, 35995, 63179]:
    raise SystemExit("test failed: Twitter/X ASN group must be [13414, 35995, 63179]")
if "google" in asn_groups or "google" in config.get("asn_discovery", {}):
    raise SystemExit("test failed: Google IP must use official goog.json minus cloud.json, not iptoasn ASN groups")
for goog_src_name, min_floor in (("google-official", 80), ("google-cloud-exclude", 400)):
    gsrc = ip_sources.get(goog_src_name, {})
    if (
        gsrc.get("parser") != "google-ipranges-json"
        or gsrc.get("trust") != "official"
        or gsrc.get("health", {}).get("family") != "dual"
        or gsrc.get("health", {}).get("min_entries", 0) < min_floor
    ):
        raise SystemExit(f"test failed: {goog_src_name} must be an official dual-family google-ipranges-json source")
PY

python3 - <<'PY'
import json
from pathlib import Path

config = json.loads(Path("config/upstreams.json").read_text(encoding="utf-8"))
expected_urls = {
    "domain.dlc": "https://github.com/v2fly/domain-list-community.git",
    "ip.chnroutes-bgp-ipv4": "https://raw.githubusercontent.com/misakaio/chnroutes2/master/chnroutes.txt",
    "ip.cn-clang-ipv46": "https://ispip.clang.cn/all_cn_ipv46.txt",
    "ip.cn-ipv46-apnic": "https://ispip.clang.cn/all_cn_ipv46_apnic.txt",
    "ip.cn-ipverse-ipv6": "https://raw.githubusercontent.com/ipverse/country-ip-blocks/master/country/cn/ipv6-aggregated.txt",
    "ip.cn-metowolf-ipv4": "https://raw.githubusercontent.com/metowolf/iplist/master/data/special/china.txt",
    "ip.gaoyifan-cn-ipv4": "https://raw.githubusercontent.com/gaoyifan/china-operator-ip/ip-lists/china.txt",
    "ip.gaoyifan-cn-ipv6": "https://raw.githubusercontent.com/gaoyifan/china-operator-ip/ip-lists/china6.txt",
    "ip.google-cloud-exclude": "https://www.gstatic.com/ipranges/cloud.json",
    "ip.google-official": "https://www.gstatic.com/ipranges/goog.json",
    "ip.iptoasn-ipv4": "https://iptoasn.com/data/ip2asn-v4-u32.tsv.gz",
    "ip.iptoasn-ipv6": "https://iptoasn.com/data/ip2asn-v6.tsv.gz",
}
for key, url in expected_urls.items():
    section, _, name = key.partition(".")
    entry = config[section][name]
    actual = entry.get("url") or entry.get("base_url")
    if actual != url:
        raise SystemExit(f"test failed: {key} URL must be pinned exactly, got {actual!r}")
PY

python3 - <<'PY'
from pathlib import Path

expected = {
    "IP-CIDR,0.0.0.0/8",
    "IP-CIDR,10.0.0.0/8",
    "IP-CIDR,100.64.0.0/10",
    "IP-CIDR,127.0.0.0/8",
    "IP-CIDR,169.254.0.0/16",
    "IP-CIDR,172.16.0.0/12",
    "IP-CIDR,192.0.0.0/24",
    "IP-CIDR,192.0.2.0/24",
    "IP-CIDR,192.88.99.0/24",
    "IP-CIDR,192.168.0.0/16",
    "IP-CIDR,198.18.0.0/15",
    "IP-CIDR,198.51.100.0/24",
    "IP-CIDR,203.0.113.0/24",
    "IP-CIDR,224.0.0.0/3",
    "IP-CIDR6,::/127",
    "IP-CIDR6,::ffff:0.0.0.0/96",
    "IP-CIDR6,64:ff9b::/96",
    "IP-CIDR6,64:ff9b:1::/48",
    "IP-CIDR6,100::/64",
    "IP-CIDR6,2001::/32",
    "IP-CIDR6,2001:2::/48",
    "IP-CIDR6,2001:10::/28",
    "IP-CIDR6,2001:db8::/32",
    "IP-CIDR6,2002::/16",
    "IP-CIDR6,3fff::/20",
    "IP-CIDR6,fc00::/7",
    "IP-CIDR6,fe80::/10",
    "IP-CIDR6,ff00::/8",
}
actual = set(Path("sources/custom/ip/private.list").read_text(encoding="utf-8").splitlines())
if actual != expected:
    raise SystemExit("test failed: built-in private ranges changed without updating the reviewed baseline")

cf_lines = [
    ln.strip()
    for ln in Path("sources/custom/ip/cloudflare.list").read_text(encoding="utf-8").splitlines()
    if ln.strip() and not ln.lstrip().startswith("#")
]
cf_v4 = [ln for ln in cf_lines if ln.startswith("IP-CIDR,")]
cf_v6 = [ln for ln in cf_lines if ln.startswith("IP-CIDR6,")]
if len(cf_v4) != 15 or len(cf_v6) != 7:
    raise SystemExit(f"test failed: unexpected local cloudflare.list counts v4={len(cf_v4)} v6={len(cf_v6)}")
PY

cp config/upstreams.json "$TMP_DIR/upstreams.invalid-url.json"
python3 - <<'PY' "$TMP_DIR/upstreams.invalid-url.json"
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
data["ip"]["gaoyifan-cn-ipv4"]["url"] = "http://example.invalid/china.txt"
path.write_text(json.dumps(data), encoding="utf-8")
PY
assert_lint_fails_with \
  "invalid-url" \
  "upstreams.ip.gaoyifan-cn-ipv4.url: URL must be absolute https" \
  --upstreams "$TMP_DIR/upstreams.invalid-url.json"

cp config/upstreams.json "$TMP_DIR/upstreams.unused.json"
python3 - <<'PY' "$TMP_DIR/upstreams.unused.json"
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
data["domain"]["unused-domain"] = data["domain"]["dlc"].copy()
data["ip"]["unused-ip"] = data["ip"]["cn-clang-ipv46"].copy()
data["asn_groups"]["unused-group"] = [64512]
path.write_text(json.dumps(data), encoding="utf-8")
PY
assert_lint_fails_with \
  "unused-domain" \
  "upstreams.domain: unsupported sources: ['unused-domain']" \
  --upstreams "$TMP_DIR/upstreams.unused.json"
assert_lint_fails_with \
  "unused-ip" \
  "upstreams.ip: unsupported sources: ['unused-ip']" \
  --upstreams "$TMP_DIR/upstreams.unused.json"
assert_lint_fails_with \
  "unused-asn-group" \
  "upstreams.asn_groups: unsupported groups: ['unused-group']" \
  --upstreams "$TMP_DIR/upstreams.unused.json"

cp config/domain-platform-capabilities.json "$TMP_DIR/capabilities.invalid.json"
python3 - <<'PY' "$TMP_DIR/capabilities.invalid.json"
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
data["platforms"]["surge"]["domain"]["unsupported_kinds"].append("DOMAIN-GLOB")
path.write_text(json.dumps(data), encoding="utf-8")
PY
assert_lint_fails_with \
  "invalid-capability" \
  "platforms.surge.domain must classify every declared domain kind" \
  --domain-platform-capabilities "$TMP_DIR/capabilities.invalid.json"

python3 - <<'PY'
import json
import re
from pathlib import Path

config = json.loads(Path("config/upstreams.json").read_text(encoding="utf-8"))
discovery = config.get("asn_discovery")
if not isinstance(discovery, dict) or not discovery:
    raise SystemExit("test failed: asn_discovery must be declared for automated ASN expansion")
if set(discovery) != set(config["asn_groups"]):
    raise SystemExit(
        "test failed: asn_discovery must cover exactly the declared asn_groups: "
        f"{sorted(discovery)} vs {sorted(config['asn_groups'])}"
    )
for group, rules in discovery.items():
    if not rules["include"]:
        raise SystemExit(f"test failed: asn_discovery.{group}.include must not be empty")
    for pattern in rules["include"] + rules["exclude"]:
        re.compile(pattern, re.IGNORECASE)
    if "max_auto_add" in rules:
        raise SystemExit(f"test failed: asn_discovery.{group} must not declare max_auto_add")
apple_rules = discovery["apple"]
if "HOSTMYAPPLE" not in apple_rules["exclude"] and not any(
    p.startswith("^") for p in apple_rules["include"]
):
    raise SystemExit("test failed: apple discovery must anchor patterns to reject same-name impostors")
PY

cp config/upstreams.json "$TMP_DIR/upstreams.bad-discovery.json"
python3 - <<'PY' "$TMP_DIR/upstreams.bad-discovery.json"
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
data["asn_discovery"]["apple"]["include"].append("(")
path.write_text(json.dumps(data), encoding="utf-8")
PY
assert_lint_fails_with \
  "bad-discovery-regex" \
  "invalid regex '('" \
  --upstreams "$TMP_DIR/upstreams.bad-discovery.json"

cp config/upstreams.json "$TMP_DIR/upstreams.unknown-discovery-group.json"
python3 - <<'PY' "$TMP_DIR/upstreams.unknown-discovery-group.json"
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
data["asn_discovery"]["ghost"] = {"include": ["X"], "exclude": []}
path.write_text(json.dumps(data), encoding="utf-8")
PY
assert_lint_fails_with \
  "unknown-discovery-group" \
  "upstreams.asn_discovery.ghost: references an unknown asn group" \
  --upstreams "$TMP_DIR/upstreams.unknown-discovery-group.json"

echo "upstream config tests passed"
