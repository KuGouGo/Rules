#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

if [ -e "$ROOT/sources/custom/domain/fakeip-filter.list" ]; then
  echo "test failed: fakeip-filter must not remain a local custom source" >&2
  exit 1
fi
if [ -e "$ROOT/scripts/commands/sync-fakeip-filter.sh" ]; then
  echo "test failed: unused Fake-IP sync wrapper still exists" >&2
  exit 1
fi
if grep -RInE 'wwqgtxx|sync-fakeip-filter' \
  "$ROOT/scripts/commands" "$ROOT/scripts/lib" "$ROOT/scripts/tools" \
  "$ROOT/config" "$ROOT/.github/workflows" "$ROOT/Makefile"; then
  echo "test failed: legacy Fake-IP provider or wrapper reference remains" >&2
  exit 1
fi

python3 - "$ROOT" <<'PY'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
config = json.loads((root / "config/upstreams.json").read_text(encoding="utf-8"))
source = config["domain"]["shellcrash-fakeip"]
expected_url = "https://raw.githubusercontent.com/juewuy/ShellCrash/refs/heads/dev/public/fake_ip_filter.list"
assert source["kind"] == "text", source
assert source["parser"] == "domain-set-text", source
assert source["url"] == expected_url, source
assert source["health"]["min_entries"] >= 1, source
PY

grep -F '"shellcrash-fakeip": ("text", "domain-set-text")' \
  "$ROOT/scripts/tools/lint-config.py" >/dev/null
python3 "$ROOT/scripts/tools/lint-config.py" >/dev/null

SYNC="$ROOT/scripts/commands/sync-upstream.sh"
# shellcheck disable=SC2016
grep -F 'shellcrash-fakeip "${UPSTREAM_SETTINGS[domain.shellcrash-fakeip.url]}"' "$SYNC" >/dev/null
grep -F 'merge-domain-rule-source.py' "$SYNC" >/dev/null
# shellcheck disable=SC2016
grep -F '"$WORK_TMP_DIR/shellcrash-fakeip.raw.list"' "$SYNC" >/dev/null
grep -F 'check_upstream_health' "$SYNC" >/dev/null
grep -F 'fakeip-filter.list' "$SYNC" >/dev/null

cat > "$TMP_DIR/upstream.list" <<'EOF'
#LAN
*
*.lan
+.pool.ntp.org
.sub.example.org
time.*.com
*.*.xboxlive.com
+.stun.*.*
music.163.com
*.music.163.com
time-ios.apple.com
example.com
Mijia Cloud
EOF
: > "$TMP_DIR/fakeip-filter.list"
output="$(python3 "$ROOT/scripts/tools/merge-domain-rule-source.py" \
  "$TMP_DIR/upstream.list" \
  "$TMP_DIR/fakeip-filter.list" \
  "$TMP_DIR/fakeip-filter.normalized.list")"
grep -q 'source=10 skipped=2 added=10' <<<"$output"
grep -Fx 'DOMAIN-REGEX,^[^.]+\.lan$' "$TMP_DIR/fakeip-filter.list" >/dev/null
grep -qx 'DOMAIN-SUFFIX,pool.ntp.org' "$TMP_DIR/fakeip-filter.list"
grep -Fx 'DOMAIN-REGEX,^(?:[^.]+\.)+sub\.example\.org$' "$TMP_DIR/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-REGEX,^time\.[^.]+\.com$' "$TMP_DIR/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-REGEX,^[^.]+\.[^.]+\.xboxlive\.com$' "$TMP_DIR/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN-REGEX,^(?:[^.]+\.)*stun\.[^.]+\.[^.]+$' "$TMP_DIR/fakeip-filter.list" >/dev/null
grep -qx 'DOMAIN,music.163.com' "$TMP_DIR/fakeip-filter.list"
grep -Fx 'DOMAIN-REGEX,^[^.]+\.music\.163\.com$' "$TMP_DIR/fakeip-filter.list" >/dev/null
grep -qx 'DOMAIN,time-ios.apple.com' "$TMP_DIR/fakeip-filter.list"
grep -qx 'DOMAIN,example.com' "$TMP_DIR/fakeip-filter.list"
if grep -Fx '*' "$TMP_DIR/fakeip-filter.list" >/dev/null; then
  echo "test failed: universal Fake-IP bypass must not be published" >&2
  exit 1
fi
if grep -F 'Mijia' "$TMP_DIR/fakeip-filter.list" "$TMP_DIR/fakeip-filter.normalized.list" >/dev/null; then
  echo "test failed: category label leaked from domain-set source" >&2
  exit 1
fi

for bad_rule in '+ .invalid.example' 'api-*.example.com' 'a.+.example.com'; do
  printf 'example.com\n%s\n' "$bad_rule" > "$TMP_DIR/malformed.list"
  : > "$TMP_DIR/malformed-target.list"
  if python3 "$ROOT/scripts/tools/merge-domain-rule-source.py" \
    "$TMP_DIR/malformed.list" \
    "$TMP_DIR/malformed-target.list" \
    "$TMP_DIR/malformed.normalized.list" >/dev/null 2>&1; then
    echo "test failed: malformed domain-set rule was accepted: $bad_rule" >&2
    exit 1
  fi
done

mkdir -p "$TMP_DIR/input" "$TMP_DIR/out/surge" "$TMP_DIR/out/quanx" "$TMP_DIR/out/egern"
cp "$TMP_DIR/fakeip-filter.list" "$TMP_DIR/input/fakeip-filter.list"
python3 "$ROOT/scripts/tools/export-domain-rules.py" text-platform-dirs \
  "$TMP_DIR/input" \
  "$TMP_DIR/out/surge" \
  "$TMP_DIR/out/quanx" \
  "$TMP_DIR/out/egern" \
  >/dev/null 2>"$TMP_DIR/render.stderr"

grep -Fx 'DOMAIN-SUFFIX,pool.ntp.org' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN,music.163.com' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
grep -Fx 'DOMAIN,example.com' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null
if grep -F 'DOMAIN-REGEX,' "$TMP_DIR/out/surge/fakeip-filter.list" >/dev/null; then
  echo "test failed: Surge output retained unsupported regex rules" >&2
  exit 1
fi

grep -Fx 'HOST-SUFFIX,pool.ntp.org,fakeip-filter' "$TMP_DIR/out/quanx/fakeip-filter.list" >/dev/null
grep -Fx 'HOST,example.com,fakeip-filter' "$TMP_DIR/out/quanx/fakeip-filter.list" >/dev/null
if grep -F 'HOST-REGEX,' "$TMP_DIR/out/quanx/fakeip-filter.list" >/dev/null; then
  echo "test failed: QuanX output retained unsupported regex rules" >&2
  exit 1
fi

grep -Fx "domain_suffix_set:" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null
grep -Fx "  - 'pool.ntp.org'" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null
grep -Fx "domain_regex_set:" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null
grep -Fx "  - '^[^.]+\.lan$'" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null
grep -Fx "  - '^time\.[^.]+\.com$'" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null
grep -Fx "  - '^(?:[^.]+\.)*stun\.[^.]+\.[^.]+$'" "$TMP_DIR/out/egern/fakeip-filter.yaml" >/dev/null

python3 "$ROOT/scripts/tools/export-domain-rules.py" singbox-json \
  "$TMP_DIR/fakeip-filter.list" \
  "$TMP_DIR/out/fakeip-filter.json" >/dev/null 2>&1
python3 - "$TMP_DIR/out/fakeip-filter.json" <<'PY'
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
rule = payload["rules"][0]
assert "pool.ntp.org" in rule["domain_suffix"], rule
assert "example.com" in rule["domain"], rule
assert "music.163.com" in rule["domain"], rule
assert r"^[^.]+\.lan$" in rule["domain_regex"], rule
assert r"^time\.[^.]+\.com$" in rule["domain_regex"], rule
assert r"^[^.]+\.[^.]+\.xboxlive\.com$" in rule["domain_regex"], rule
assert r"^(?:[^.]+\.)*stun\.[^.]+\.[^.]+$" in rule["domain_regex"], rule
PY

cp "$TMP_DIR/fakeip-filter.list" "$TMP_DIR/fakeip-filter-with-general-regex.list"
printf 'DOMAIN-REGEX,^foo[0-9]+\\.example\\.com$\n' >> "$TMP_DIR/fakeip-filter-with-general-regex.list"
python3 "$ROOT/scripts/tools/export-domain-rules.py" mihomo-text \
  "$TMP_DIR/fakeip-filter-with-general-regex.list" \
  "$TMP_DIR/out/fakeip-filter.mihomo.txt" >/dev/null 2>&1
for expected in \
  '*.lan' \
  '+.pool.ntp.org' \
  '.sub.example.org' \
  'time.*.com' \
  '*.*.xboxlive.com' \
  '+.stun.*.*' \
  'music.163.com' \
  '*.music.163.com' \
  'example.com'; do
  grep -Fx "$expected" "$TMP_DIR/out/fakeip-filter.mihomo.txt" >/dev/null || {
    echo "test failed: mihomo output missing expected entry: $expected" >&2
    cat "$TMP_DIR/out/fakeip-filter.mihomo.txt" >&2
    exit 1
  }
done
if grep -F 'foo[0-9]+' "$TMP_DIR/out/fakeip-filter.mihomo.txt" >/dev/null; then
  echo "test failed: mihomo output retained unsupported general regex rules" >&2
  exit 1
fi

echo "Fake-IP filter tests passed"
