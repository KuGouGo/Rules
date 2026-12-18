#!/usr/bin/env bash
# Test-only shell helpers kept out of production scripts/lib/.

: "${ROOT:=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}"

write_if_nonempty_or_remove() {
  if [ ! -s "$1" ]; then rm -f "$1" "$2"; else write_if_changed "$1" "$2"; fi
}
