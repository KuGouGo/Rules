#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

# shellcheck source=scripts/lib/rules.sh
source "$ROOT/scripts/lib/rules.sh"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

assert_file_content() {
  local file="$1"
  local expected="$2"
  local actual

  actual="$(cat "$file")"
  if [ "$actual" != "$expected" ]; then
    echo "test failed: unexpected content in $file" >&2
    echo "expected:" >&2
    printf '%s\n' "$expected" >&2
    echo "actual:" >&2
    printf '%s\n' "$actual" >&2
    exit 1
  fi
}

assert_equals() {
  local expected="$1"
  local actual="$2"
  local label="$3"

  if [ "$actual" != "$expected" ]; then
    echo "test failed: $label" >&2
    echo "expected: $expected" >&2
    echo "actual: $actual" >&2
    exit 1
  fi
}

assert_equals "4" "$(singbox_rule_set_source_version_for_release 1.13.11)" "sing-box 1.13 uses source format v4"
assert_equals "5" "$(singbox_rule_set_source_version_for_release 1.14.0)" "sing-box 1.14 uses source format v5"
assert_equals "3" "$(singbox_rule_set_source_version_for_release 1.12.0)" "sing-box 1.12 uses source format v3"

normalize_body="$TMP_DIR/normalize-ip-rule-source.body"
awk '
  /^normalize_ip_rule_source\(\) \{/ { capture = 1 }
  capture { print }
  capture && $0 == "}" { exit }
' "$ROOT/scripts/lib/rules.sh" > "$normalize_body"
if ! grep -Fq 'normalize-ip-rules.py" custom-source' "$normalize_body"; then
  echo "test failed: custom IP normalization must use the strict shared entrypoint" >&2
  cat "$normalize_body" >&2
  exit 1
fi

cat > "$TMP_DIR/mixed.txt" <<'CIDRS'
192.168.1.0/24
192.168.1.0/24
2001:db8::/32
# comment
CIDRS

python3 "$ROOT/scripts/tools/normalize-ip-rules.py" single text "$TMP_DIR/mixed.txt" "$TMP_DIR/mixed.out"
assert_file_content "$TMP_DIR/mixed.out" $'192.168.1.0/24\n2001:db8::/32'

for bad_line in '192.168.1.1/24' '2001:db8::1/32' '1.0.0.0/7' '2000::/15'; do
  printf '%s\n' "$bad_line" > "$TMP_DIR/strict-bad.txt"
  if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" single text "$TMP_DIR/strict-bad.txt" "$TMP_DIR/strict-bad.out" >/dev/null 2>&1; then
    echo "test failed: upstream text parser should reject $bad_line" >&2
    exit 1
  fi
done

cat > "$TMP_DIR/merge-a.txt" <<'CIDRS'
10.0.0.0/8
192.168.1.0/24
2001:db8::/32
CIDRS
cat > "$TMP_DIR/merge-b.txt" <<'CIDRS'
10.1.0.0/16
192.168.2.0/24
2001:db8:1::/48
CIDRS

python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  merge \
  "$TMP_DIR/merged.out" \
  "$TMP_DIR/merge-a.txt" \
  "$TMP_DIR/merge-b.txt"
assert_file_content "$TMP_DIR/merged.out" $'10.0.0.0/8\n192.168.1.0/24\n192.168.2.0/24\n2001:db8::/32'

cat > "$TMP_DIR/adjacent-a.txt" <<'CIDRS'
192.0.2.0/25
2001:db8::/33
CIDRS
cat > "$TMP_DIR/adjacent-b.txt" <<'CIDRS'
192.0.2.128/25
2001:db8:8000::/33
CIDRS

python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  merge \
  "$TMP_DIR/adjacent-merged.out" \
  "$TMP_DIR/adjacent-a.txt" \
  "$TMP_DIR/adjacent-b.txt"
assert_file_content "$TMP_DIR/adjacent-merged.out" $'192.0.2.0/24\n2001:db8::/32'

cat > "$TMP_DIR/invalid-text.txt" <<'CIDRS'
192.0.2.0/24
not-a-cidr
CIDRS
if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" single text \
  "$TMP_DIR/invalid-text.txt" "$TMP_DIR/invalid-text.out" >"$TMP_DIR/invalid-text.stdout" 2>"$TMP_DIR/invalid-text.stderr"; then
  echo "test failed: invalid effective text-source line should fail" >&2
  exit 1
fi
if ! grep -Fq "invalid CIDR entry: not-a-cidr" "$TMP_DIR/invalid-text.stderr"; then
  echo "test failed: strict text-source parser did not identify invalid line" >&2
  cat "$TMP_DIR/invalid-text.stderr" >&2
  exit 1
fi

cat > "$TMP_DIR/empty.txt" <<'CIDRS'
# comment only
CIDRS

python3 "$ROOT/scripts/tools/normalize-ip-rules.py" single text "$TMP_DIR/empty.txt" "$TMP_DIR/empty.out"
if [ -s "$TMP_DIR/empty.out" ]; then
  echo "test failed: empty normalization output should be zero bytes" >&2
  cat "$TMP_DIR/empty.out" >&2
  exit 1
fi

printf 'preserved single output\n' > "$TMP_DIR/atomic-single.out"
printf 'not-a-cidr\n' > "$TMP_DIR/invalid-text.cidr"
if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" single text \
  "$TMP_DIR/invalid-text.cidr" "$TMP_DIR/atomic-single.out" >/dev/null 2>&1; then
  echo "test failed: invalid single input should fail" >&2
  exit 1
fi
assert_file_content "$TMP_DIR/atomic-single.out" 'preserved single output'

printf 'preserved batch one\n' > "$TMP_DIR/atomic-batch-one.out"
printf 'preserved batch two\n' > "$TMP_DIR/atomic-batch-two.out"
cat > "$TMP_DIR/atomic-batch.json" <<EOF
[
  {"source_type":"text","input_file":"$TMP_DIR/mixed.txt","output_file":"$TMP_DIR/atomic-batch-one.out"},
  {"source_type":"text","input_file":"$TMP_DIR/invalid-text.cidr","output_file":"$TMP_DIR/atomic-batch-two.out"}
]
EOF
if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" batch "$TMP_DIR/atomic-batch.json" >/dev/null 2>&1; then
  echo "test failed: late invalid batch task should fail" >&2
  exit 1
fi
assert_file_content "$TMP_DIR/atomic-batch-one.out" 'preserved batch one'
assert_file_content "$TMP_DIR/atomic-batch-two.out" 'preserved batch two'
if grep -q . < <(find "$TMP_DIR" -maxdepth 1 -type f -name '.*.tmp'); then
  echo "test failed: atomic normalization left temporary files" >&2
  exit 1
fi

cat > "$TMP_DIR/custom-source.list" <<'CIDRS'
IP-CIDR,192.168.1.0/24
IP-CIDR6,2001:db8::/32
# comment
CIDRS

normalize_ip_rule_source \
  "$TMP_DIR/custom-source.list" \
  "$TMP_DIR/custom-source.surge" \
  "$TMP_DIR/custom-source.plain"
assert_file_content \
  "$TMP_DIR/custom-source.plain" \
  $'192.168.1.0/24\n2001:db8::/32'
assert_file_content \
  "$TMP_DIR/custom-source.surge" \
  $'IP-CIDR,192.168.1.0/24,no-resolve\nIP-CIDR6,2001:db8::/32,no-resolve'

printf '%s\n' 'IP-CIDR,192.168.1.1/24' > "$TMP_DIR/noncanonical-custom.list"
if normalize_ip_rule_source \
  "$TMP_DIR/noncanonical-custom.list" \
  "$TMP_DIR/noncanonical-custom.surge" \
  "$TMP_DIR/noncanonical-custom.plain" \
  >"$TMP_DIR/noncanonical-custom.stdout" 2>"$TMP_DIR/noncanonical-custom.stderr"; then
  echo "test failed: custom IP normalizer should reject non-canonical CIDR" >&2
  exit 1
fi
if ! grep -Fq "CIDR must be canonical; use 192.168.1.0/24" "$TMP_DIR/noncanonical-custom.stderr"; then
  echo "test failed: missing strict custom IP normalizer error" >&2
  cat "$TMP_DIR/noncanonical-custom.stderr" >&2
  exit 1
fi

render_ip_plain_to_egern_yaml "$TMP_DIR/custom-source.plain" "$TMP_DIR/custom-source.egern.yaml"
assert_file_content \
  "$TMP_DIR/custom-source.egern.yaml" \
  $'no_resolve: true\n\nip_cidr_set:\n  - \'192.168.1.0/24\'\n\nip_cidr6_set:\n  - \'2001:db8::/32\''

cat > "$TMP_DIR/surge-source.list" <<'CIDRS'
IP-CIDR,10.1.0.0/16,no-resolve
IP-CIDR,10.0.0.0/8,no-resolve
IP-CIDR6,2001:db8::/32,no-resolve
CIDRS

normalize_ip_surge_list_to_plain "$TMP_DIR/surge-source.list" "$TMP_DIR/surge-source.plain"
assert_file_content \
  "$TMP_DIR/surge-source.plain" \
  $'10.0.0.0/8\n2001:db8::/32'

cat > "$TMP_DIR/singbox-source.txt" <<'CIDRS'
192.168.1.1/24
192.168.1.0/24
2001:db8::1/32
CIDRS

python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  singbox-json \
  "$TMP_DIR/singbox-source.txt" \
  "$TMP_DIR/singbox.json"
assert_file_content \
  "$TMP_DIR/singbox.json" \
  '{"version":4,"rules":[{"ip_cidr":["192.168.1.0/24","2001:db8::/32"]}]}'

cat > "$TMP_DIR/iptoasn-v4.tsv" <<'TSV'
167904256	167904511	15169	US	Google
167904512	167904767	15169	US	Google
167904768	167905023	139070	US	Google
167905024	167905279	714	US	Apple
2822033664	2822033919	62041	NL	Telegram
TSV
gzip -c "$TMP_DIR/iptoasn-v4.tsv" > "$TMP_DIR/iptoasn-v4.tsv.gz"

python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  iptoasn-tsv-multi \
  "$TMP_DIR/iptoasn-v4.tsv.gz" \
  "$TMP_DIR/{name}_asn.cidr.txt" \
  'google=15169,139070' \
  'apple=714' \
  'telegram=62041'
assert_file_content "$TMP_DIR/google_asn.cidr.txt" $'10.2.4.0/23\n10.2.6.0/24'
assert_file_content "$TMP_DIR/apple_asn.cidr.txt" '10.2.7.0/24'
assert_file_content "$TMP_DIR/telegram_asn.cidr.txt" '168.52.209.0/24'

cat > "$TMP_DIR/iptoasn-v6.tsv" <<'TSV'
2001:db8::	2001:db8::00ff	62041	NL	Telegram
2001:db8:1::	2001:db8:1::ffff	714	US	Apple
TSV
python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  iptoasn-tsv-multi \
  "$TMP_DIR/iptoasn-v6.tsv" \
  "$TMP_DIR/{name}_asn_v6.cidr.txt" \
  'apple=714,6185' \
  'telegram=62041'
assert_file_content "$TMP_DIR/apple_asn_v6.cidr.txt" '2001:db8:1::/112'
assert_file_content "$TMP_DIR/telegram_asn_v6.cidr.txt" '2001:db8::/120'

cat > "$TMP_DIR/iptoasn-empty.tsv" <<'TSV'
167904256	167904511	99999	US	Other
TSV
python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  iptoasn-tsv-multi \
  "$TMP_DIR/iptoasn-empty.tsv" \
  "$TMP_DIR/{name}_asn.cidr.txt" \
  'google=15169'
if [ -s "$TMP_DIR/google_asn.cidr.txt" ]; then
  echo "test failed: group without matches must produce an empty file" >&2
  exit 1
fi

if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  iptoasn-tsv-multi \
  "$TMP_DIR/iptoasn-v4.tsv" \
  "$TMP_DIR/{name}_bad.cidr.txt" \
  'google=15169' 'google=714' >/dev/null 2>&1; then
  echo "test failed: duplicate ASN group spec must fail" >&2
  exit 1
fi

if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  iptoasn-tsv-multi \
  "$TMP_DIR/iptoasn-v4.tsv" \
  "$TMP_DIR/{name}_bad.cidr.txt" \
  'google=' >/dev/null 2>&1; then
  echo "test failed: empty ASN list in group spec must fail" >&2
  exit 1
fi

cat > "$TMP_DIR/iptoasn-malformed.tsv" <<'TSV'
not-a-valid-row
TSV
if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  iptoasn-tsv-multi \
  "$TMP_DIR/iptoasn-malformed.tsv" \
  "$TMP_DIR/{name}_bad.cidr.txt" \
  'google=15169' \
  >"$TMP_DIR/malformed.stdout" 2>"$TMP_DIR/malformed.stderr"; then
  echo "test failed: malformed iptoasn row must fail" >&2
  exit 1
fi
if ! grep -Fq "malformed iptoasn row" "$TMP_DIR/malformed.stderr"; then
  echo "test failed: malformed row error not reported" >&2
  cat "$TMP_DIR/malformed.stderr" >&2
  exit 1
fi

cat > "$TMP_DIR/exclude-registry.txt" <<'CIDRS'
198.51.100.0/23
203.0.113.0/24
2001:db8:10::/47
CIDRS
cat > "$TMP_DIR/exclude-snap-v4.tsv" <<'TSV'
3325256704	3325256959	132203	CN	TENCENT-NET-AP-CN
3405803776	3405803903	45102	CN	ALIBABA-CN-NET
3405803904	3405804031	4134	CN	CHINANET-BACKBONE
TSV
gzip -c "$TMP_DIR/exclude-snap-v4.tsv" > "$TMP_DIR/exclude-snap-v4.tsv.gz"
cat > "$TMP_DIR/exclude-snap-v6.tsv" <<'TSV'
2001:db8:10::	2001:db8:10:ffff:ffff:ffff:ffff:ffff	132203	CN	TENCENT-NET-AP-CN
2001:db8:11::	2001:db8:11:ffff:ffff:ffff:ffff:ffff	4134	CN	CHINANET-BACKBONE
TSV

python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  exclude-asns \
  "$TMP_DIR/exclude-filtered.cidr.txt" \
  --asns '45102,132203' \
  --snapshots "$TMP_DIR/exclude-snap-v4.tsv.gz" "$TMP_DIR/exclude-snap-v6.tsv" \
  --inputs "$TMP_DIR/exclude-registry.txt"
assert_file_content \
  "$TMP_DIR/exclude-filtered.cidr.txt" \
  $'198.51.101.0/24\n203.0.113.128/25\n2001:db8:11::/48'

# --- render-classical quanx ---
python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  render-classical quanx \
  "$TMP_DIR/custom-source.plain" \
  "$TMP_DIR/custom-source.quanx" \
  --policy-tag custom
assert_file_content \
  "$TMP_DIR/custom-source.quanx" \
  $'IP-CIDR,192.168.1.0/24,custom\nIP6-CIDR,2001:db8::/32,custom'

if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  render-classical quanx \
  "$TMP_DIR/custom-source.plain" \
  "$TMP_DIR/custom-source-missing-tag.quanx" >/dev/null 2>&1; then
  echo "test failed: render-classical quanx without --policy-tag must fail" >&2
  exit 1
fi

# --- process-iptoasn ---
cat > "$TMP_DIR/process-upstreams.json" <<'JSON'
{
  "asn_groups": {
    "apple": [714],
    "google": [15169]
  },
  "asn_discovery": {
    "apple": {
      "include": ["^APPLE-AS"],
      "exclude": ["HOSTMYAPPLE"]
    },
    "google": {
      "include": ["^GOOGLE-AS"],
      "exclude": []
    }
  },
  "cn_exclude_registry_asns": [132203],
  "ip": {
    "iptoasn-ipv4": {
      "health": {"family": "ipv4", "min_entries": 4, "min_raw_bytes": 10, "requirement": "required"}
    },
    "iptoasn-ipv6": {
      "health": {"family": "ipv6", "min_entries": 2, "min_raw_bytes": 10, "requirement": "required"}
    }
  }
}
JSON

cat > "$TMP_DIR/proc-v4.tsv" <<'TSV'
3325256704	3325256959	132203	CN	TENCENT-NET-AP-CN
3405803776	3405804031	714	US	APPLE-AS1
3405804032	3405804287	6185	US	APPLE-AS2
167904256	167904511	15169	US	GOOGLE-AS
TSV
gzip -c "$TMP_DIR/proc-v4.tsv" > "$TMP_DIR/proc-v4.tsv.gz"

cat > "$TMP_DIR/proc-v6.tsv" <<'TSV'
2001:db8:10::	2001:db8:10:ffff:ffff:ffff:ffff:ffff	132203	CN	TENCENT-NET-AP-CN
2001:db8:20::	2001:db8:20:ffff:ffff:ffff:ffff:ffff	714	US	APPLE-AS1
2001:db8:30::	2001:db8:30:ffff:ffff:ffff:ffff:ffff	15169	US	GOOGLE-AS
TSV

# non-official CN includes AS132203 range (198.51.100.0/24, 2001:db8:10::/48) + normal CN (198.51.101.0/24)
# plus half of Apple's 203.0.113.0/24 (203.0.113.0/25) to verify CN subtraction from service ASN groups!
cat > "$TMP_DIR/proc-non-off.cidr.txt" <<'CIDRS'
198.51.100.0/23
203.0.113.0/25
2001:db8:10::/47
CIDRS

# official CN includes 198.51.100.0/25 (also excluded after union because AS132203 is in cn_exclude_registry_asns)
cat > "$TMP_DIR/proc-off.cidr.txt" <<'CIDRS'
198.51.100.0/25
CIDRS

mkdir -p "$TMP_DIR/proc-groups"
python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  process-iptoasn \
  --config "$TMP_DIR/process-upstreams.json" \
  --snapshots "iptoasn-ipv4=$TMP_DIR/proc-v4.tsv.gz" "iptoasn-ipv6=$TMP_DIR/proc-v6.tsv" \
  --non-official-cn "$TMP_DIR/proc-non-off.cidr.txt" \
  --official-cn "$TMP_DIR/proc-off.cidr.txt" \
  --cn-output "$TMP_DIR/proc-groups/cn.cidr.txt" \
  --effective-asn-output "$TMP_DIR/proc-effective.json" \
  --group-output-dir "$TMP_DIR/proc-groups" \
  >"$TMP_DIR/proc.stdout"

if ! grep -Fq "iptoasn snapshot health gate: iptoasn-ipv4 lines=4/4" "$TMP_DIR/proc.stdout"; then
  echo "test failed: process-iptoasn missing health gate log" >&2
  cat "$TMP_DIR/proc.stdout" >&2
  exit 1
fi
if ! grep -Fq "::warning::ASN discovery candidate for apple: AS6185 APPLE-AS2" "$TMP_DIR/proc.stdout"; then
  echo "test failed: process-iptoasn missing candidate warning" >&2
  cat "$TMP_DIR/proc.stdout" >&2
  exit 1
fi
if ! grep -Fq "asn groups effective: apple seed=1 discovered=0 effective=1" "$TMP_DIR/proc.stdout"; then
  echo "test failed: process-iptoasn missing effective ASN summary" >&2
  cat "$TMP_DIR/proc.stdout" >&2
  exit 1
fi

assert_file_content \
  "$TMP_DIR/proc-groups/cn.cidr.txt" \
  $'198.51.101.0/24\n203.0.113.0/25\n2001:db8:11::/48'
# Apple seed AS714 had 203.0.113.0/24 + 2001:db8:20::/48 (candidate AS6185 is report-only);
# CN had 203.0.113.0/25 so Apple must have 203.0.113.128/25 + 2001:db8:20::/48 (zero CN overlap)
assert_file_content \
  "$TMP_DIR/proc-groups/apple.cidr.txt" \
  $'203.0.113.128/25\n2001:db8:20::/48'
assert_file_content \
  "$TMP_DIR/proc-groups/google.cidr.txt" \
  $'10.2.4.0/24\n2001:db8:30::/48'

python3 - "$TMP_DIR/proc-effective.json" <<'PY'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
assert data["groups"]["apple"] == {"seed": [714], "discovered": [], "candidates": [6185], "effective": [714]}
assert data["groups"]["google"] == {"seed": [15169], "discovered": [], "candidates": [], "effective": [15169]}
PY

# Health gate failure on truncated snapshot
head -n 1 "$TMP_DIR/proc-v4.tsv" > "$TMP_DIR/proc-v4-short.tsv"
if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  process-iptoasn \
  --config "$TMP_DIR/process-upstreams.json" \
  --snapshots "iptoasn-ipv4=$TMP_DIR/proc-v4-short.tsv" \
  --official-cn "$TMP_DIR/proc-off.cidr.txt" \
  --cn-output "$TMP_DIR/proc-short-cn.cidr.txt" \
  --effective-asn-output "$TMP_DIR/proc-short-eff.json" \
  --group-output-dir "$TMP_DIR/proc-short-groups" >/dev/null 2>&1; then
  echo "test failed: process-iptoasn must fail on truncated snapshot" >&2
  exit 1
fi

# Family mismatch failure (IPv6 row inside ipv4 snapshot)
cat > "$TMP_DIR/proc-v4-badfam.tsv" <<'TSV'
2001:db8:20::	2001:db8:20:ffff:ffff:ffff:ffff:ffff	714	US	APPLE-AS1
167904256	167904511	15169	US	GOOGLE-AS
167904512	167904767	15169	US	GOOGLE-AS
167904768	167905023	15169	US	GOOGLE-AS
TSV
if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  process-iptoasn \
  --config "$TMP_DIR/process-upstreams.json" \
  --snapshots "iptoasn-ipv4=$TMP_DIR/proc-v4-badfam.tsv" \
  --official-cn "$TMP_DIR/proc-off.cidr.txt" \
  --cn-output "$TMP_DIR/proc-badfam-cn.cidr.txt" \
  --effective-asn-output "$TMP_DIR/proc-badfam-eff.json" \
  --group-output-dir "$TMP_DIR/proc-badfam-groups" >/dev/null 2>&1; then
  echo "test failed: process-iptoasn must reject family mismatch in snapshot" >&2
  exit 1
fi

# --- render-dir ---
python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  render-dir \
  "$TMP_DIR/proc-groups" \
  "$TMP_DIR/render-canonical" \
  "$TMP_DIR/render-surge" \
  "$TMP_DIR/render-quanx" \
  "$TMP_DIR/render-egern" \
  --binary-input-dir "$TMP_DIR/render-bin" \
  --names apple google

assert_file_content \
  "$TMP_DIR/render-canonical/google.list" \
  $'IP-CIDR,10.2.4.0/24\nIP-CIDR6,2001:db8:30::/48'
assert_file_content \
  "$TMP_DIR/render-surge/google.list" \
  $'IP-CIDR,10.2.4.0/24,no-resolve\nIP-CIDR6,2001:db8:30::/48,no-resolve'
assert_file_content \
  "$TMP_DIR/render-quanx/google.list" \
  $'IP-CIDR,10.2.4.0/24,google\nIP6-CIDR,2001:db8:30::/48,google'
assert_file_content \
  "$TMP_DIR/render-egern/google.yaml" \
  $'no_resolve: true\n\nip_cidr_set:\n  - \'10.2.4.0/24\'\n\nip_cidr6_set:\n  - \'2001:db8:30::/48\''
assert_file_content \
  "$TMP_DIR/render-bin/google.txt" \
  $'10.2.4.0/24\n2001:db8:30::/48'
assert_file_content \
  "$TMP_DIR/render-bin/google.json" \
  '{"version":4,"rules":[{"ip_cidr":["10.2.4.0/24","2001:db8:30::/48"]}]}'

# --- custom-dir ---
mkdir -p "$TMP_DIR/custom-src"
cat > "$TMP_DIR/custom-src/myip.list" <<'CIDRS'
IP-CIDR,192.0.2.0/25
IP-CIDR,192.0.2.128/25
IP-CIDR6,2001:db8::/32
CIDRS

python3 "$ROOT/scripts/tools/normalize-ip-rules.py" \
  custom-dir \
  "$TMP_DIR/custom-src" \
  "$TMP_DIR/custom-canonical" \
  "$TMP_DIR/custom-stage" \
  "$TMP_DIR/custom-tmp" \
  --binary-inputs \
  >"$TMP_DIR/custom-dir.stdout"

assert_file_content \
  "$TMP_DIR/custom-dir.stdout" \
  'Building IP rules for myip: 2 CIDRs (IPv4=1, IPv6=1)'
assert_file_content \
  "$TMP_DIR/custom-canonical/myip.list" \
  $'IP-CIDR,192.0.2.0/24\nIP-CIDR6,2001:db8::/32'
assert_file_content \
  "$TMP_DIR/custom-stage/surge/myip.list" \
  $'IP-CIDR,192.0.2.0/24,no-resolve\nIP-CIDR6,2001:db8::/32,no-resolve'
assert_file_content \
  "$TMP_DIR/custom-stage/quanx/myip.list" \
  $'IP-CIDR,192.0.2.0/24,myip\nIP6-CIDR,2001:db8::/32,myip'
assert_file_content \
  "$TMP_DIR/custom-stage/egern/myip.yaml" \
  $'no_resolve: true\n\nip_cidr_set:\n  - \'192.0.2.0/24\'\n\nip_cidr6_set:\n  - \'2001:db8::/32\''
assert_file_content \
  "$TMP_DIR/custom-tmp/myip.txt" \
  $'192.0.2.0/24\n2001:db8::/32'
assert_file_content \
  "$TMP_DIR/custom-tmp/myip.json" \
  '{"version":4,"rules":[{"ip_cidr":["192.0.2.0/24","2001:db8::/32"]}]}'

# --- google-ipranges-json & subtract ---
cat > "$TMP_DIR/goog.json" <<'JSON'
{
  "prefixes": [
    {"ipv4Prefix": "8.8.8.0/24"},
    {"ipv4Prefix": "34.0.0.0/16"},
    {"ipv6Prefix": "2001:4860::/32"},
    {"ipv6Prefix": "2600:1900::/32"}
  ]
}
JSON
cat > "$TMP_DIR/cloud.json" <<'JSON'
{
  "prefixes": [
    {"ipv4Prefix": "34.0.0.0/16"},
    {"ipv6Prefix": "2600:1900::/32"}
  ]
}
JSON
python3 "$ROOT/scripts/tools/normalize-ip-rules.py" single google-ipranges-json "$TMP_DIR/goog.json" "$TMP_DIR/goog.cidr.txt"
python3 "$ROOT/scripts/tools/normalize-ip-rules.py" single google-ipranges-json "$TMP_DIR/cloud.json" "$TMP_DIR/cloud.cidr.txt"
assert_file_content "$TMP_DIR/goog.cidr.txt" $'8.8.8.0/24\n34.0.0.0/16\n2001:4860::/32\n2600:1900::/32'

printf '8.8.8.128/25\n' > "$TMP_DIR/cn-sub.cidr.txt"
python3 "$ROOT/scripts/tools/normalize-ip-rules.py" subtract \
  "$TMP_DIR/google-fp.cidr.txt" \
  --base "$TMP_DIR/goog.cidr.txt" \
  --exclude "$TMP_DIR/cloud.cidr.txt" "$TMP_DIR/cn-sub.cidr.txt"
assert_file_content "$TMP_DIR/google-fp.cidr.txt" $'8.8.8.0/25\n2001:4860::/32'

printf '{"prefixes":[{"ipv4Prefix":"not-a-cidr"}]}\n' > "$TMP_DIR/bad-goog.json"
if python3 "$ROOT/scripts/tools/normalize-ip-rules.py" single google-ipranges-json "$TMP_DIR/bad-goog.json" "$TMP_DIR/bad-goog.out" >/dev/null 2>&1; then
  echo "test failed: invalid google-ipranges-json prefix should fail" >&2
  exit 1
fi

echo "ip normalization tests passed"
