#!/usr/bin/env bash

required_bash_major=5
required_python_major=3
required_python_minor=11

_check_nonneg_int() {
  case "$2" in ''|*[!0-9]*) echo "$1 must be a non-negative integer" >&2; exit 2 ;; esac
}

for _spec in \
  "RULES_RUNTIME_TEST_BASH_MIN_MAJOR:required_bash_major" \
  "RULES_RUNTIME_TEST_PYTHON_MIN_MAJOR:required_python_major" \
  "RULES_RUNTIME_TEST_PYTHON_MIN_MINOR:required_python_minor"; do
  _env="${_spec%%:*}"
  _var="${_spec##*:}"
  if [ -n "${!_env:-}" ]; then
    _check_nonneg_int "$_env" "${!_env}"
    printf -v "$_var" '%s' "${!_env}"
  fi
done

if [ -z "${BASH_VERSION:-}" ] || [ "${BASH_VERSINFO[0]:-0}" -lt "$required_bash_major" ]; then
  echo "Bash ${required_bash_major}+ is required (found ${BASH_VERSION:-non-Bash shell})" >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python ${required_python_major}.${required_python_minor}+ is required (python3 not found in PATH)" >&2
  exit 1
fi
python3 -c 'import sys; req=tuple(map(int, sys.argv[1:])); cur=".".join(map(str, sys.version_info[:3])); sys.version_info[:2] < req and sys.exit(f"Python {req[0]}.{req[1]}+ is required (found {cur})")' \
  "$required_python_major" "$required_python_minor"
