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
import ipaddress
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from scripts.tools.platform_capabilities import load_platform_capabilities

capabilities = load_platform_capabilities()
assert capabilities.platforms

config = json.loads(Path("config/upstreams.json").read_text(encoding="utf-8"))
policy = json.loads(Path("config/domain-publish-policy.json").read_text(encoding="utf-8"))
assert isinstance(policy.get("output_renames"), dict) and "geolocation-!cn" in policy["output_renames"]

# Forbidden third-party geoip/IPinfo sources must remain absent
ip_sources = config["ip"]
for banned in ("cn-geoip", "geoip-asn-ipv4", "geoip-asn-ipv6"):
    if banned in ip_sources:
        raise SystemExit(f"test failed: banned MaxMind/IPinfo source present: {banned}")

# Structural checks across all configured sources
for sec in ("domain", "ip"):
    assert isinstance(config.get(sec), dict) and config[sec], f"empty {sec} section"
    for name, src in config[sec].items():
        assert "kind" not in src, f"{sec}.{name} must not declare deprecated kind field"
        parsed = urlparse(src["url"])
        assert parsed.scheme == "https" and parsed.netloc, f"{sec}.{name} url must be https"
        assert src["trust"] in {"community", "official", "registry"}, f"{sec}.{name} invalid trust"
        health = src["health"]
        assert health["requirement"] == "required", f"{sec}.{name} requirement must be required"
        assert isinstance(health["min_entries"], int) and health["min_entries"] > 0
        assert isinstance(health["min_raw_bytes"], int) and health["min_raw_bytes"] > 0
        assert health["family"] in {"any", "ipv4", "ipv6", "dual"}

asn_groups = config["asn_groups"]
assert isinstance(asn_groups, dict) and asn_groups
for group, asns in asn_groups.items():
    assert isinstance(asns, list) and asns and all(isinstance(a, int) and a > 0 for a in asns), group

excl = config["cn_exclude_registry_asns"]
assert isinstance(excl, list) and excl and excl == sorted(set(excl))
assert all(isinstance(a, int) and a > 0 for a in excl)

discovery = config.get("asn_discovery", {})
assert isinstance(discovery, dict) and set(discovery) == set(asn_groups)
for group, rules in discovery.items():
    assert set(rules) == {"include", "exclude"}, f"asn_discovery.{group} keys"
    assert rules["include"]
    for pattern in rules["include"] + rules["exclude"]:
        re.compile(pattern, re.IGNORECASE)

# Structural checks on repository-owned custom IP lists
for custom_ip in ("private.list", "cloudflare.list", "telegram.list"):
    path = Path("sources/custom/ip") / custom_ip
    assert path.is_file(), f"missing {path}"
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    assert lines, f"{path} is empty"
    for ln in lines:
        kind, cidr = ln.split(",", 1)
        assert kind in {"IP-CIDR", "IP-CIDR6"}, ln
        ipaddress.ip_network(cidr, strict=True)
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

cp config/upstreams.json "$TMP_DIR/upstreams.optional.json"
python3 - <<'PY' "$TMP_DIR/upstreams.optional.json"
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
data["ip"]["gaoyifan-cn-ipv4"]["health"]["requirement"] = "optional"
path.write_text(json.dumps(data), encoding="utf-8")
PY
assert_lint_fails_with \
  "optional-requirement" \
  "upstreams.ip.gaoyifan-cn-ipv4.health.requirement: must be required" \
  --upstreams "$TMP_DIR/upstreams.optional.json"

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

cp config/platform-capabilities.json "$TMP_DIR/capabilities.invalid.json"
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
  --platform-capabilities "$TMP_DIR/capabilities.invalid.json"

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
