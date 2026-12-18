#!/usr/bin/env bash
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT" || exit

TEST_DIR="${TEST_DIR:-$ROOT/scripts/tests}"
TEST_FILTER="${TEST_FILTER:-}"
TEST_TIMEOUT_SECONDS="${TEST_TIMEOUT_SECONDS:-300}"
TIMEOUT_HELPER="$ROOT/scripts/tools/run-with-timeout.py"

if ! [[ "$TEST_TIMEOUT_SECONDS" =~ ^[0-9]+([.][0-9]+)?$ ]] || [ "$TEST_TIMEOUT_SECONDS" = "0" ] || [ "$TEST_TIMEOUT_SECONDS" = "0.0" ]; then
  echo "TEST_TIMEOUT_SECONDS must be a positive number" >&2
  exit 2
fi

detect_test_jobs() {
  local cpus=""
  cpus="$(getconf _NPROCESSORS_ONLN 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || nproc 2>/dev/null || echo 1)"
  case "$cpus" in ''|*[!0-9]*) cpus=1 ;; esac
  if [ "$cpus" -lt 1 ]; then cpus=1; fi
  printf '%s' "$cpus"
}

MAX_JOBS="${TEST_JOBS:-$(detect_test_jobs)}"
case "$MAX_JOBS" in ''|*[!0-9]*) MAX_JOBS=1 ;; esac
if [ "$MAX_JOBS" -lt 1 ]; then MAX_JOBS=1; fi

names=()
scripts=()
for test_script in "$TEST_DIR"/test-*.sh; do
  [ -f "$test_script" ] || continue
  test_name="$(basename "$test_script")"
  if [ -n "$TEST_FILTER" ] && [[ "$test_name" != *"$TEST_FILTER"* ]]; then continue; fi
  names+=("$test_name")
  scripts+=("$test_script")
done

if [ -d "$TEST_DIR/python" ] && { [ -z "$TEST_FILTER" ] || [[ "test-python-unittest" == *"$TEST_FILTER"* ]]; }; then
  names+=("test-python-unittest")
  scripts+=("__PYTHON__")
fi

if [ "${#names[@]}" -eq 0 ]; then
  echo "no test scripts matched TEST_FILTER=$TEST_FILTER" >&2
  exit 1
fi

LOG_DIR="$(mktemp -d)"
trap 'rm -rf "$LOG_DIR"' EXIT

running=0
for i in "${!names[@]}"; do
  while [ "$running" -ge "$MAX_JOBS" ]; do
    wait -n || true
    running=$((running - 1))
  done
  if [ "${scripts[$i]}" = "__PYTHON__" ]; then
    (
      python3 "$TIMEOUT_HELPER" --timeout "$TEST_TIMEOUT_SECONDS" \
        python3 -m unittest discover -s "$TEST_DIR/python" -t "$TEST_DIR/python" \
        >"$LOG_DIR/$i.log" 2>&1
      printf '%s\n' "$?" > "$LOG_DIR/$i.rc"
    ) &
  else
    (
      python3 "$TIMEOUT_HELPER" --timeout "$TEST_TIMEOUT_SECONDS" \
        bash "${scripts[$i]}" >"$LOG_DIR/$i.log" 2>&1
      printf '%s\n' "$?" > "$LOG_DIR/$i.rc"
    ) &
  fi
  running=$((running + 1))
done
wait

ran=0 passed=0 failed=0 timed_out=0
results=()
for i in "${!names[@]}"; do
  test_name="${names[$i]}"
  ran=$((ran + 1))
  status="$(cat "$LOG_DIR/$i.rc")"
  echo "==> $test_name (timeout: ${TEST_TIMEOUT_SECONDS}s)"
  cat "$LOG_DIR/$i.log"
  case "$status" in
    0) passed=$((passed + 1)); results+=("PASS  $test_name") ;;
    124) timed_out=$((timed_out + 1)); failed=$((failed + 1)); results+=("TIMEOUT  $test_name (${TEST_TIMEOUT_SECONDS}s)") ;;
    *) failed=$((failed + 1)); results+=("FAIL  $test_name (exit $status)") ;;
  esac
done

printf '\nTest summary:\n'
printf '  %s\n' "${results[@]}"
printf 'total=%d passed=%d failed=%d timed_out=%d\n' "$ran" "$passed" "$failed" "$timed_out"

[ "$failed" -eq 0 ]
