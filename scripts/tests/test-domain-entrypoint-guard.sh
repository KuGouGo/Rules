#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

# shellcheck source=scripts/lib/rules.sh
source "$ROOT/scripts/lib/rules.sh"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

FIXTURE_MIXED="$ROOT/scripts/tests/fixtures/domain/input/mixed.list"
mkdir -p "$TMP_DIR/input" "$TMP_DIR/out/surge" "$TMP_DIR/out/quanx" "$TMP_DIR/out/egern"
cp "$FIXTURE_MIXED" "$TMP_DIR/input/mixed.list"

render_domain_rule_dir_to_text_platform_dirs \
  "$TMP_DIR/input" \
  "$TMP_DIR/out/surge" \
  "$TMP_DIR/out/quanx" \
  "$TMP_DIR/out/egern"

for f in "$TMP_DIR/out/surge/mixed.list" "$TMP_DIR/out/quanx/mixed.list" "$TMP_DIR/out/egern/mixed.yaml"; do
  if [ ! -s "$f" ]; then
    echo "test failed: expected non-empty rendered output: $f" >&2
    exit 1
  fi
done

RULES_ARTIFACT_ROOT="$TMP_DIR/custom-output" \
  RULES_BUILD_CUSTOM_TEXT_ONLY=1 \
  ./scripts/commands/build-custom-rules.sh >/dev/null

for f in \
  "$TMP_DIR/custom-output/domain/surge/fakeip-filter.list" \
  "$TMP_DIR/custom-output/domain/quanx/fakeip-filter.list" \
  "$TMP_DIR/custom-output/domain/egern/fakeip-filter.yaml" \
  "$TMP_DIR/custom-output/ip/surge/private.list" \
  "$TMP_DIR/custom-output/.canonical/domain/fakeip-filter.list"; do
  if [ ! -s "$f" ]; then
    echo "test failed: build-custom-rules.sh missing expected output: $f" >&2
    exit 1
  fi
done

echo "domain entrypoint guard passed"
