#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

CUSTOM_FILE="$ROOT/sources/custom/domain/fakeip-filter.list"

if [ ! -s "$CUSTOM_FILE" ]; then
  echo "test failed: local fakeip-filter custom source is missing" >&2
  exit 1
fi
if [ -e "$ROOT/scripts/tools/merge-domain-rule-source.py" ]; then
  echo "test failed: obsolete merge-domain-rule-source.py still exists" >&2
  exit 1
fi
if grep -RInE 'shellcrash-fakeip|merge-domain-rule-source|wwqgtxx|sync-fakeip-filter' \
  "$ROOT/scripts/commands" "$ROOT/scripts/lib" "$ROOT/scripts/tools" \
  "$ROOT/config" "$ROOT/.github/workflows" "$ROOT/Makefile"; then
  echo "test failed: retired remote Fake-IP provider or parser reference remains" >&2
  exit 1
fi

for forbidden in 'DOMAIN-SUFFIX,xiami.com' 'media.dssott.com' 'proxy.golang.org' '^[*]$'; do
  if grep -Eq "$forbidden" "$CUSTOM_FILE"; then
    echo "test failed: local fakeip-filter contains unwanted entry matching $forbidden" >&2
    exit 1
  fi
done

python3 "$ROOT/scripts/tools/lint-custom-rules.py" >/dev/null

mkdir -p "$TMP_DIR/input" "$TMP_DIR/out/surge" "$TMP_DIR/out/quanx" "$TMP_DIR/out/egern"
python3 "$ROOT/scripts/tools/export-domain-rules.py" normalize-classical \
  "$CUSTOM_FILE" \
  "$TMP_DIR/input/fakeip-filter.list"

python3 "$ROOT/scripts/tools/export-domain-rules.py" text-platform-dirs \
  "$TMP_DIR/input" \
  "$TMP_DIR/out/surge" \
  "$TMP_DIR/out/quanx" \
  "$TMP_DIR/out/egern" \
  >/dev/null 2>"$TMP_DIR/render.stderr"
python3 "$ROOT/scripts/tools/export-domain-rules.py" surge-list \
  "$TMP_DIR/input/fakeip-filter.list" \
  "$TMP_DIR/out/fakeip-filter.surge.single.list" \
  >/dev/null 2>>"$TMP_DIR/render.stderr"
python3 "$ROOT/scripts/tools/export-domain-rules.py" quanx-list \
  "$TMP_DIR/input/fakeip-filter.list" \
  "$TMP_DIR/out/fakeip-filter.quanx.single.list" \
  fakeip-filter \
  >/dev/null 2>>"$TMP_DIR/render.stderr"
if [ -s "$TMP_DIR/render.stderr" ]; then
  echo "test failed: local fakeip-filter should have zero unsupported rules on Surge/QuanX" >&2
  cat "$TMP_DIR/render.stderr" >&2
  exit 1
fi

grep -Fx 'DOMAIN-SUFFIX,pool.ntp.org' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-SUFFIX,msftconnecttest.com' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-SUFFIX,home.arpa' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-SUFFIX,ts.net' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-SUFFIX,quickconnect.cn' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN,time-macos.apple.com' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN,ntp.ntsc.ac.cn' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN,connect.rom.miui.com' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-WILDCARD,*.internal' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-WILDCARD,*.lan' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-WILDCARD,time.*.com' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-WILDCARD,stun.*.*' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-WILDCARD,*.stun.*.*' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
if grep -Fx 'DOMAIN-WILDCARD,stun.*.*.*' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null; then
  echo "test failed: Surge output retained redundant stun.*.*.* wildcard" >&2
  exit 1
fi
if grep -Fx 'DOMAIN-WILDCARD,xbox.*.*.microsoft.com' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null; then
  echo "test failed: Surge output retained redundant xbox.*.*.microsoft.com wildcard" >&2
  exit 1
fi
if grep -F 'DOMAIN-REGEX,' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null; then
  echo "test failed: Surge output retained unsupported regex rules" >&2
  exit 1
fi

grep -Fx 'HOST-SUFFIX,pool.ntp.org,fakeip-filter' "$TMP_DIR/out/quanx/fakeip-filter.list" >/dev/null
grep -Fx 'HOST-SUFFIX,ts.net,fakeip-filter' "$TMP_DIR/out/quanx/fakeip-filter.list" >/dev/null
grep -Fx 'HOST-WILDCARD,*.internal,fakeip-filter' "$TMP_DIR/out/quanx/fakeip-filter.list" >/dev/null
grep -Fx 'HOST-WILDCARD,*.lan,fakeip-filter' "$TMP_DIR/out/quanx/fakeip-filter.list" >/dev/null
grep -Fx 'HOST-WILDCARD,time.*.com,fakeip-filter' "$TMP_DIR/out/quanx/fakeip-filter.list" >/dev/null
if grep -F 'HOST-REGEX,' "$TMP_DIR/out/quanx/fakeip-filter.list" >/dev/null; then
  echo "test failed: QuanX output retained unsupported regex rules" >&2
  exit 1
fi

grep -Fx "domain_suffix_set:" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null
grep -Fx "  - 'pool.ntp.org'" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null
grep -Fx "domain_regex_set:" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null
grep -Fx "  - '^(?:[^.]+\.)+lan$'" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null
grep -Fx "  - '^(?:[^.]+\.)*stun\.[^.]+\.[^.]+$'" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null

python3 "$ROOT/scripts/tools/export-domain-rules.py" singbox-json \
  "$TMP_DIR/input/fakeip-filter.list" \
  "$TMP_DIR/out/fakeip-filter.json" >/dev/null 2>&1
python3 - "$TMP_DIR/out/fakeip-filter.json" <<'PY'
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
rule = payload["rules"][0]
assert "pool.ntp.org" in rule["domain_suffix"], rule
assert "msftconnecttest.com" in rule["domain_suffix"], rule
assert "captive.apple.com" in rule["domain"], rule
assert r"^(?:[^.]+\.)+lan$" in rule["domain_regex"], rule
assert r"^time\.[^.]+\.com$" in rule["domain_regex"], rule
assert r"^(?:[^.]+\.)*stun\.[^.]+\.[^.]+$" in rule["domain_regex"], rule
PY

python3 "$ROOT/scripts/tools/export-domain-rules.py" mihomo-text \
  "$TMP_DIR/input/fakeip-filter.list" \
  "$TMP_DIR/out/fakeip-filter.mihomo.txt" \
  2>"$TMP_DIR/mihomo.stderr"
if [ -s "$TMP_DIR/mihomo.stderr" ]; then
  echo "test failed: local fakeip-filter should have zero unsupported rules on mihomo" >&2
  cat "$TMP_DIR/mihomo.stderr" >&2
  exit 1
fi
for expected in \
  '.internal' \
  '.lan' \
  '.local' \
  '+.home.arpa' \
  '+.ts.net' \
  '+.pool.ntp.org' \
  'time.*.com' \
  'ntp1.*.com' \
  'xbox.*.*.microsoft.com' \
  '+.stun.*.*' \
  'captive.apple.com' \
  'time-macos.apple.com' \
  'ntp.ntsc.ac.cn' \
  'connect.rom.miui.com'; do
  grep -Fx "$expected" "$TMP_DIR/out/fakeip-filter.mihomo.txt" >/dev/null || {
    echo "test failed: mihomo output missing expected entry: $expected" >&2
    cat "$TMP_DIR/out/fakeip-filter.mihomo.txt" >&2
    exit 1
  }
done

echo "Fake-IP filter tests passed"
