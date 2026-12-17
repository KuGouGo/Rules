#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
TMP_DIR="$(mktemp -d)"; trap 'rm -rf "$TMP_DIR"' EXIT
mkdir -p "$TMP_DIR/domain" "$TMP_DIR/ip"
cat > "$TMP_DIR/domain/sample.list" <<'EOF'
DOMAIN-SUFFIX,example.com
DOMAIN,a.example.com
DOMAIN-SUFFIX,b.example.com
DOMAIN-KEYWORD,example
EOF
cat > "$TMP_DIR/ip/sample.list" <<'EOF'
IP-CIDR,10.0.0.0/8
IP-CIDR,10.1.0.0/16
IP-CIDR6,2001:db8::/32
EOF
cat > "$TMP_DIR/domain/superset.list" <<'EOF'
DOMAIN-SUFFIX,example.org
EOF
cat > "$TMP_DIR/domain/subset.list" <<'EOF'
DOMAIN,api.example.org
EOF
cat > "$TMP_DIR/domain/superset-alias.list" <<'EOF'
DOMAIN-SUFFIX,example.org
EOF
if python3 scripts/tools/audit-rule-overlaps.py "$TMP_DIR" --output "$TMP_DIR/report.json" --fail-internal >/dev/null; then
  echo 'test failed: audit should reject internal semantic redundancy' >&2; exit 1
fi
cat > "$TMP_DIR/domain/sample.list" <<'EOF'
DOMAIN-SUFFIX,example.com
DOMAIN-KEYWORD,example
EOF
python3 scripts/tools/normalize-ip-rules.py custom-source "$TMP_DIR/ip/sample.list" "$TMP_DIR/ip/sample.compact"
cat > "$TMP_DIR/ip/sample.list" <<'EOF'
IP-CIDR,10.0.0.0/8
IP-CIDR6,2001:db8::/32
EOF

# Add supernet/subnet IP overlap test (zero exact shared CIDRs, 2 semantic intersection CIDRs)
cat > "$TMP_DIR/ip/broad.list" <<'EOF'
IP-CIDR,198.51.100.0/23
IP-CIDR6,2001:db9:10::/47
EOF
cat > "$TMP_DIR/ip/narrow.list" <<'EOF'
IP-CIDR,198.51.100.0/24
IP-CIDR6,2001:db9:10::/48
EOF
cat > "$TMP_DIR/ip/asn-groups.json" <<'EOF'
{
  "groups": {
    "apple": {"seed": [714], "discovered": [6185], "effective": [714, 6185]}
  }
}
EOF

python3 scripts/tools/audit-rule-overlaps.py \
  "$TMP_DIR" \
  --output "$TMP_DIR/report.json" \
  --step-summary "$TMP_DIR/summary.md" \
  --fail-internal >/dev/null

python3 - "$TMP_DIR/report.json" "$TMP_DIR/summary.md" <<'PY'
import json, sys
from pathlib import Path

x = json.load(open(sys.argv[1], encoding="utf-8"))
assert x['schema_version'] == 2
assert not x['domain']['internal_redundancy']
assert not x['ip']['internal_redundancy']
rows = x['domain']['top_semantic_containments']
assert any(
    row['left'] == 'subset' and row['right'] == 'superset'
    and row['covered_rules'] == 1 and row['coverage_percent'] == 100.0
    for row in rows
)
assert {'lists': ['superset', 'superset-alias'], 'rules': 1} in x['domain']['identical_rule_sets']
assert x['domain']['full_semantic_containment_pairs'] >= 1

assert x['ip']['overlapping_pairs'] == 1, x['ip']
sem = x['ip']['top_semantic_overlaps']
assert sem == [{
    'exact_prefixes': 0,
    'intersection_cidrs': 2,
    'left': 'broad',
    'left_overlapping_prefixes': 2,
    'right': 'narrow',
    'right_overlapping_prefixes': 2,
}], sem

summary = Path(sys.argv[2]).read_text(encoding='utf-8')
assert '## Rule Audit Summary' in summary
assert '### ASN Groups' in summary
assert '| `apple` | 1 | 1 | 2 |' in summary
assert '### Platform Conversion Losses' in summary
assert '### IP Semantic Overlaps' in summary
assert '| `broad` | `narrow` | 2 | 2 | 2 | 0 |' in summary
assert '### Top Domain Semantic Containments' in summary
PY

# Verify clean IP semantic overlap summary renders "None"
rm -f "$TMP_DIR/ip/broad.list" "$TMP_DIR/ip/narrow.list"
python3 scripts/tools/audit-rule-overlaps.py \
  "$TMP_DIR" \
  --output "$TMP_DIR/report-clean.json" \
  --step-summary "$TMP_DIR/summary-clean.md" \
  --fail-internal >/dev/null
python3 - "$TMP_DIR/report-clean.json" "$TMP_DIR/summary-clean.md" <<'PY'
import json, sys
from pathlib import Path

x = json.load(open(sys.argv[1], encoding="utf-8"))
assert x['ip']['overlapping_pairs'] == 0
assert x['ip']['top_semantic_overlaps'] == []
summary = Path(sys.argv[2]).read_text(encoding='utf-8')
idx = summary.index('### IP Semantic Overlaps')
next_idx = summary.index('### Top Domain Semantic Containments')
assert '\nNone\n' in summary[idx:next_idx], summary[idx:next_idx]
PY

grep -F -- '--fail-internal' "$ROOT/.github/workflows/build.yml" >/dev/null
echo 'rule overlap audit tests passed'
