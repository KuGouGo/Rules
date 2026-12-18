#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

python3 "$ROOT/scripts/tools/lint-custom-rules.py" \
  --domain-dir "$ROOT/rules/domain" \
  --ip-dir "$ROOT/rules/ip"

echo "custom rule lint passed"
