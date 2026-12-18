#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

rm -rf .tmp .output
rm -f .bin/*.download .bin/*.download.*
find . -maxdepth 4 \( -name __pycache__ -o -name .mypy_cache -o -name .ruff_cache \) -type d -not -path './.git/*' -not -path './.venv/*' -prune -exec rm -rf {} +

echo "cleaned generated artifacts"
