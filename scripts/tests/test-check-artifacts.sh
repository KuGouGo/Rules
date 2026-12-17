#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

# shellcheck source=scripts/commands/check-artifacts.sh
source "$ROOT/scripts/commands/check-artifacts.sh"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

assert_equals() {
  local expected="$1"
  local actual="$2"
  local label="$3"

  if [ "$expected" != "$actual" ]; then
    echo "test failed: $label" >&2
    echo "expected: $expected" >&2
    echo "actual:   $actual" >&2
    exit 1
  fi
}

mkdir -p "$TMP_DIR/files"
touch "$TMP_DIR/files/a.list" "$TMP_DIR/files/b.yaml" "$TMP_DIR/files/c.txt"
mkdir -p "$TMP_DIR/shape-ok" "$TMP_DIR/shape-bad"
touch \
  "$TMP_DIR/shape-ok/geolocation-cn.list" \
  "$TMP_DIR/shape-ok/category-games-!cn.list" \
  "$TMP_DIR/shape-ok/google@cn.list" \
  "$TMP_DIR/shape-ok/geolocation-!cn@cn.list" \
  "$TMP_DIR/shape-ok/geolocation-cn@!cn.list" \
  "$TMP_DIR/shape-ok/tracking-ads@ads.list"
touch \
  "$TMP_DIR/shape-bad/cn@cn.list" \
  "$TMP_DIR/shape-bad/geolocation-cn@cn.list" \
  "$TMP_DIR/shape-bad/category-ai-!cn@!cn.list"
mkdir -p "$TMP_DIR/ip-valid" "$TMP_DIR/ip-invalid"
cat > "$TMP_DIR/ip-valid/telegram.list" <<'RULES'
IP-CIDR,91.108.4.0/22,no-resolve
IP-CIDR6,2001:b28:f23c::/48,no-resolve
RULES
cat > "$TMP_DIR/ip-valid/private.list" <<'RULES'
IP-CIDR,10.0.0.0/8,no-resolve
IP-CIDR6,fc00::/7,no-resolve
RULES
cat > "$TMP_DIR/ip-invalid/example.list" <<'RULES'
IP-CIDR,10.0.0.0/8,no-resolve
IP-CIDR6,192.0.2.0/24,no-resolve
RULES

assert_equals "1" "$(count_matching_files "$TMP_DIR/files" "*.list")" "count_matching_files filters by extension"
assert_equals "0" "$(count_matching_files "$TMP_DIR/missing" "*.list")" "count_matching_files handles missing directories"
assert_equals "10" "$MIN_IP_CIDR_GOOGLE_V6" "google IPv6 guard default allows normal mid-teen payloads"
assert_equals "13" "$MIN_IP_CIDR_TELEGRAM" "telegram IP guard default matches curated CIDR list"
assert_equals "15" "$MIN_IP_CIDR_CLOUDFLARE" "cloudflare IP guard default matches official CIDR range"
assert_equals "50" "$MIN_IP_CIDR_FACEBOOK" "facebook IP guard default matches Meta ASN range"
assert_equals "40" "$MIN_IP_CIDR_NETFLIX" "netflix IP guard default matches Netflix ASN range"
assert_equals "10" "$MIN_IP_CIDR_TWITTER" "twitter IP guard default matches Twitter ASN range"
assert_equals "40" "$MIN_DOMAIN_ARTIFACT_FILES" "domain artifact minimum matches curated publication policy"
assert_equals "90" "$MAX_DOMAIN_ARTIFACT_FILES" "domain artifact maximum prevents publication growth"
assert_equals "9" "$MIN_IP_ARTIFACT_FILES" "IP artifact minimum matches 6 upstream + 3 custom lists"

mkdir -p "$TMP_DIR/range-ok" "$TMP_DIR/range-too-large"
touch "$TMP_DIR/range-ok/a.list" "$TMP_DIR/range-ok/b.list"
touch "$TMP_DIR/range-too-large/a.list" "$TMP_DIR/range-too-large/b.list" "$TMP_DIR/range-too-large/c.list"
check_max_files "range-ok" "$TMP_DIR/range-ok/*.list" 2 >/dev/null
if ( check_max_files "range-too-large" "$TMP_DIR/range-too-large/*.list" 2 ) >/dev/null 2>&1; then
  echo "test failed: maximum artifact count must reject oversized output" >&2
  exit 1
fi

mkdir -p "$TMP_DIR/large-matching" "$TMP_DIR/large-nonmatching"
python3 - <<'PY' "$TMP_DIR/large-matching" "$TMP_DIR/large-nonmatching"
import sys
from pathlib import Path

for directory, suffix in ((Path(sys.argv[1]), ".list"), (Path(sys.argv[2]), ".txt")):
    for index in range(2000):
        (directory / f"{index:04d}-{'x' * 80}{suffix}").touch()
PY
large_matching_summary="$(summarize_artifact_dir "large-matching" "$TMP_DIR/large-matching" "*.list")"
large_nonmatching_summary="$(summarize_artifact_dir "large-nonmatching" "$TMP_DIR/large-nonmatching" "*.list")"
assert_equals "$SUMMARY_LIMIT" "$(grep -Fc "$TMP_DIR/large-matching/" <<< "$large_matching_summary")" "large matching summary stays limited under pipefail"
assert_equals "$SUMMARY_LIMIT" "$(grep -Fc "$TMP_DIR/large-nonmatching/" <<< "$large_nonmatching_summary")" "large non-matching summary stays limited under pipefail"

for name in google@cn geolocation-!cn@cn geolocation-cn@!cn tracking-ads@ads geolocation-cn foo@bar@bar; do
  if is_redundant_attr_filter_artifact_name "$name"; then
    echo "test failed: $name should remain an allowed attr artifact name" >&2
    exit 1
  fi
done

for name in cn@cn geolocation-cn@cn category-ai-!cn@!cn; do
  if ! is_redundant_attr_filter_artifact_name "$name"; then
    echo "test failed: $name should be classified as a redundant attr artifact" >&2
    exit 1
  fi
done

check_no_redundant_attr_filter_artifacts_in_dir "$TMP_DIR/shape-ok" "shape-ok" >/dev/null

if ( check_no_redundant_attr_filter_artifacts_in_dir "$TMP_DIR/shape-bad" "shape-bad" ) >"$TMP_DIR/shape-bad.stdout" 2>"$TMP_DIR/shape-bad.stderr"; then
  echo "test failed: redundant attr filter artifacts should fail guard" >&2
  exit 1
fi

if ! grep -Fq "shape-bad redundant attr filter artifact should not be published: geolocation-cn@cn.list" "$TMP_DIR/shape-bad.stderr"; then
  echo "test failed: missing redundant attr artifact guard message" >&2
  cat "$TMP_DIR/shape-bad.stderr" >&2
  exit 1
fi

check_public_ip_cidrs_in_dir "$TMP_DIR/ip-valid" "ip-valid"

if ( check_public_ip_cidrs_in_dir "$TMP_DIR/ip-invalid" "ip-invalid" ) >"$TMP_DIR/ip-invalid.stdout" 2>"$TMP_DIR/ip-invalid.stderr"; then
  echo "test failed: invalid public IP artifacts should fail guard" >&2
  exit 1
fi

if ! grep -Fq "non-global CIDR outside private.list: 10.0.0.0/8" "$TMP_DIR/ip-invalid.stderr"; then
  echo "test failed: missing non-global CIDR guard message" >&2
  cat "$TMP_DIR/ip-invalid.stderr" >&2
  exit 1
fi

if ! grep -Fq "IP-CIDR6 requires IPv6, got 192.0.2.0/24" "$TMP_DIR/ip-invalid.stderr"; then
  echo "test failed: missing IP family guard message" >&2
  cat "$TMP_DIR/ip-invalid.stderr" >&2
  exit 1
fi

assert_equals "4000" "$MIN_DOMAIN_RULES_CN" "domain cn rule floor default"
assert_equals "15000" "$MIN_DOMAIN_RULES_PROXY" "domain proxy rule floor default"
assert_equals "50" "$MIN_DOMAIN_RULES_PRIVATE" "domain private rule floor default"

mkdir -p "$TMP_DIR/nonempty-ok" "$TMP_DIR/nonempty-bad"
printf 'DOMAIN-SUFFIX,example.com\n' > "$TMP_DIR/nonempty-ok/a.list"
printf 'DOMAIN-SUFFIX,example.com\n' > "$TMP_DIR/nonempty-bad/a.list"
: > "$TMP_DIR/nonempty-bad/empty.list"
check_no_empty_files_in_dir "$TMP_DIR/nonempty-ok" "nonempty-ok" >/dev/null
if ( check_no_empty_files_in_dir "$TMP_DIR/nonempty-bad" "nonempty-bad" ) >"$TMP_DIR/empty.stdout" 2>"$TMP_DIR/empty.stderr"; then
  echo "test failed: 0-byte artifact file should fail empty-file guard" >&2
  exit 1
fi
grep -Fq "nonempty-bad contains empty artifact file(s):" "$TMP_DIR/empty.stderr"

mkdir -p "$TMP_DIR/dom-list-ok" "$TMP_DIR/dom-list-low" "$TMP_DIR/dom-egern-ok" "$TMP_DIR/dom-egern-missing"
printf 'DOMAIN-SUFFIX,cn1.example\nDOMAIN-SUFFIX,cn2.example\n' > "$TMP_DIR/dom-list-ok/cn.list"
printf 'DOMAIN-SUFFIX,p1.example\nDOMAIN-SUFFIX,p2.example\n' > "$TMP_DIR/dom-list-ok/proxy.list"
printf 'DOMAIN-SUFFIX,lan\n' > "$TMP_DIR/dom-list-ok/private.list"
(
  MIN_DOMAIN_RULES_CN=2 MIN_DOMAIN_RULES_PROXY=2 MIN_DOMAIN_RULES_PRIVATE=1 \
    _check_domain_counts_dir "$TMP_DIR/dom-list-ok" "domain/surge" >/dev/null
)

printf 'DOMAIN-SUFFIX,cn1.example\n' > "$TMP_DIR/dom-list-low/cn.list"
printf 'DOMAIN-SUFFIX,p1.example\nDOMAIN-SUFFIX,p2.example\n' > "$TMP_DIR/dom-list-low/proxy.list"
printf 'DOMAIN-SUFFIX,lan\n' > "$TMP_DIR/dom-list-low/private.list"
if (
  MIN_DOMAIN_RULES_CN=2 MIN_DOMAIN_RULES_PROXY=2 MIN_DOMAIN_RULES_PRIVATE=1 \
    _check_domain_counts_dir "$TMP_DIR/dom-list-low" "domain/surge"
) >"$TMP_DIR/dom-low.stdout" 2>"$TMP_DIR/dom-low.stderr"; then
  echo "test failed: below-floor domain rule count should fail guard" >&2
  exit 1
fi
grep -Fq "domain/surge/cn entries too low: 1 < 2" "$TMP_DIR/dom-low.stderr"

printf "domain_suffix_set:\n  - 'cn1.example'\n  - 'cn2.example'\n" > "$TMP_DIR/dom-egern-ok/cn.yaml"
printf "domain_suffix_set:\n  - 'p1.example'\n  - 'p2.example'\n" > "$TMP_DIR/dom-egern-ok/proxy.yaml"
printf "domain_suffix_set:\n  - 'lan'\n" > "$TMP_DIR/dom-egern-ok/private.yaml"
(
  MIN_DOMAIN_RULES_CN=2 MIN_DOMAIN_RULES_PROXY=2 MIN_DOMAIN_RULES_PRIVATE=1 \
    _check_domain_counts_dir "$TMP_DIR/dom-egern-ok" "domain/egern" >/dev/null
)

cp "$TMP_DIR/dom-egern-ok/cn.yaml" "$TMP_DIR/dom-egern-ok/proxy.yaml" "$TMP_DIR/dom-egern-missing/"
if (
  MIN_DOMAIN_RULES_CN=2 MIN_DOMAIN_RULES_PROXY=2 MIN_DOMAIN_RULES_PRIVATE=1 \
    _check_domain_counts_dir "$TMP_DIR/dom-egern-missing" "domain/egern"
) >"$TMP_DIR/dom-miss.stdout" 2>"$TMP_DIR/dom-miss.stderr"; then
  echo "test failed: missing private.yaml should fail domain count guard" >&2
  exit 1
fi
grep -Fq "domain/egern/private.yaml is missing" "$TMP_DIR/dom-miss.stderr"

PARITY_OK="$TMP_DIR/parity-ok"
mkdir -p "$PARITY_OK/ip/surge" "$PARITY_OK/ip/quanx" "$PARITY_OK/ip/egern" "$PARITY_OK/ip/sing-box" "$PARITY_OK/ip/mihomo"
printf 'IP-CIDR,1.1.1.0/24,no-resolve\nIP-CIDR6,2606:4700::/32,no-resolve\n' > "$PARITY_OK/ip/surge/cloudflare.list"
printf 'IP-CIDR,1.1.1.0/24,cloudflare\nIP6-CIDR,2606:4700::/32,cloudflare\n' > "$PARITY_OK/ip/quanx/cloudflare.list"
printf "no_resolve: true\n\nip_cidr_set:\n  - '1.1.1.0/24'\n\nip_cidr6_set:\n  - '2606:4700::/32'\n" > "$PARITY_OK/ip/egern/cloudflare.yaml"
printf 'srs' > "$PARITY_OK/ip/sing-box/cloudflare.srs"
printf 'mrs' > "$PARITY_OK/ip/mihomo/cloudflare.mrs"
_check_ip_parity "$PARITY_OK" >/dev/null

PARITY_BAD="$TMP_DIR/parity-bad"
cp -R "$PARITY_OK" "$PARITY_BAD"
printf "no_resolve: true\n\nip_cidr_set:\n  - '1.1.1.0/24'\n" > "$PARITY_BAD/ip/egern/cloudflare.yaml"
if ( _check_ip_parity "$PARITY_BAD" ) >"$TMP_DIR/parity-bad.stdout" 2>"$TMP_DIR/parity-bad.stderr"; then
  echo "test failed: Egern IP CIDR count mismatch should fail parity guard" >&2
  exit 1
fi
grep -Fq "IP parity guard failed for cloudflare: CIDR counts differ (surge=2 quanx=2 egern=1)" "$TMP_DIR/parity-bad.stderr"

CUSTOM_WS="$TMP_DIR/custom-ws"
mkdir -p "$CUSTOM_WS/sources"
cp -R "$ROOT/scripts" "$ROOT/config" "$CUSTOM_WS/"
cp -R "$ROOT/sources/custom" "$CUSTOM_WS/sources/custom"
OUT_WS="$CUSTOM_WS/.output"
mkdir -p \
  "$OUT_WS/domain/surge" "$OUT_WS/domain/quanx" "$OUT_WS/domain/egern" "$OUT_WS/domain/sing-box" "$OUT_WS/domain/mihomo" \
  "$OUT_WS/ip/surge" "$OUT_WS/ip/quanx" "$OUT_WS/ip/egern" "$OUT_WS/ip/sing-box" "$OUT_WS/ip/mihomo" \
  "$OUT_WS/.canonical/domain" "$OUT_WS/.canonical/ip"
printf '{"lists":[{"name":"cloudflare"},{"name":"cn"}]}\n' > "$OUT_WS/domain/rule-manifest.json"
printf 'DOMAIN-SUFFIX,cloudflare.com\n' > "$OUT_WS/domain/surge/cloudflare.list"
printf 'HOST-SUFFIX,cloudflare.com,cloudflare\n' > "$OUT_WS/domain/quanx/cloudflare.list"
printf "domain_suffix_set:\n  - 'cloudflare.com'\n" > "$OUT_WS/domain/egern/cloudflare.yaml"
printf 'srs' > "$OUT_WS/domain/sing-box/cloudflare.srs"
printf 'mrs' > "$OUT_WS/domain/mihomo/cloudflare.mrs"
printf 'DOMAIN-SUFFIX,cloudflare.com\n' > "$OUT_WS/.canonical/domain/cloudflare.list"
printf 'IP-CIDR,1.1.1.0/24,no-resolve\n' > "$OUT_WS/ip/surge/cloudflare.list"
printf 'IP-CIDR,1.1.1.0/24,cloudflare\n' > "$OUT_WS/ip/quanx/cloudflare.list"
printf "no_resolve: true\n\nip_cidr_set:\n  - '1.1.1.0/24'\n" > "$OUT_WS/ip/egern/cloudflare.yaml"
printf 'srs' > "$OUT_WS/ip/sing-box/cloudflare.srs"
printf 'mrs' > "$OUT_WS/ip/mihomo/cloudflare.mrs"
printf 'IP-CIDR,1.1.1.0/24\n' > "$OUT_WS/.canonical/ip/cloudflare.list"
printf '["ip/cloudflare"]\n' > "$OUT_WS/custom-lists.json"

RULES_BUILD_CUSTOM_TEXT_ONLY=1 "$CUSTOM_WS/scripts/commands/build-custom-rules.sh" >/dev/null
rm -f "$CUSTOM_WS/sources/custom/ip/cloudflare.list"
RULES_BUILD_CUSTOM_TEXT_ONLY=1 "$CUSTOM_WS/scripts/commands/build-custom-rules.sh" >/dev/null

if [ ! -f "$OUT_WS/domain/surge/cloudflare.list" ] || [ ! -f "$OUT_WS/.canonical/domain/cloudflare.list" ]; then
  echo "test failed: removing custom ip/cloudflare deleted upstream domain/cloudflare artifacts" >&2
  exit 1
fi
for removed in \
  "$OUT_WS/ip/surge/cloudflare.list" \
  "$OUT_WS/ip/quanx/cloudflare.list" \
  "$OUT_WS/ip/egern/cloudflare.yaml" \
  "$OUT_WS/ip/sing-box/cloudflare.srs" \
  "$OUT_WS/ip/mihomo/cloudflare.mrs" \
  "$OUT_WS/.canonical/ip/cloudflare.list"; do
  if [ -e "$removed" ]; then
    echo "test failed: stale custom IP artifact was not removed: $removed" >&2
    exit 1
  fi
done
python3 - "$OUT_WS/custom-lists.json" <<'PY'
import json
import sys
from pathlib import Path

entries = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert entries, "custom-lists.json must not be empty"
assert all(e.startswith(("domain/", "ip/")) for e in entries), entries
assert "ip/cloudflare" not in entries, entries
assert "ip/private" in entries and "domain/fakeip-filter" in entries, entries
PY

printf '["cloudflare"]\n' > "$OUT_WS/custom-lists.json"
printf 'DOMAIN-SUFFIX,custom-cf.example\n' > "$CUSTOM_WS/sources/custom/domain/cloudflare.list"
if RULES_BUILD_CUSTOM_TEXT_ONLY=1 "$CUSTOM_WS/scripts/commands/build-custom-rules.sh" >"$TMP_DIR/cf-conflict.stdout" 2>"$TMP_DIR/cf-conflict.stderr"; then
  echo "test failed: custom domain/cloudflare must conflict with upstream domain/cloudflare even with legacy bare entry" >&2
  exit 1
fi
grep -Fq "custom rule name conflict detected for base" "$TMP_DIR/cf-conflict.stderr"

echo "guard artifact tests passed"
