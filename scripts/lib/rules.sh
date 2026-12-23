#!/usr/bin/env bash

: "${ROOT:=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
# shellcheck source=scripts/lib/common.sh
source "$ROOT/scripts/lib/common.sh"

: "${SURGE_IP_APPEND_NO_RESOLVE:=0}"
: "${RULES_COMPILE_JOBS:=}"
SINGBOX_RULE_SET_SOURCE_VERSION_CACHE="${SINGBOX_RULE_SET_SOURCE_VERSION_CACHE:-}"

is_positive_integer() { case "$1" in ''|*[!0-9]*) return 1 ;; esac; [ "$1" -gt 0 ]; }

detect_compile_jobs() {
  if [ -n "$RULES_COMPILE_JOBS" ]; then
    if ! is_positive_integer "$RULES_COMPILE_JOBS"; then echo "RULES_COMPILE_JOBS must be a positive integer" >&2; return 1; fi
    printf '%s' "$RULES_COMPILE_JOBS"
    return 0
  fi
  local cpus=""
  cpus="$(getconf _NPROCESSORS_ONLN 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || nproc 2>/dev/null || echo 1)"
  if ! is_positive_integer "$cpus"; then cpus=1; fi
  printf '%s' "$cpus"
}

detect_singbox_rule_set_source_version() {
  if [ -n "${SINGBOX_RULE_SET_VERSION:-}" ]; then printf '%s' "$SINGBOX_RULE_SET_VERSION"; return 0; fi
  if [ -n "$SINGBOX_RULE_SET_SOURCE_VERSION_CACHE" ]; then printf '%s' "$SINGBOX_RULE_SET_SOURCE_VERSION_CACHE"; return 0; fi
  local sb=""
  sb="$(command -v sing-box 2>/dev/null || true)"
  SINGBOX_RULE_SET_SOURCE_VERSION_CACHE="$(python3 "$ROOT/scripts/tools/common_utils.py" detect-singbox-version "$sb")"
  printf '%s' "$SINGBOX_RULE_SET_SOURCE_VERSION_CACHE"
}

render_domain_rule_dir_to_text_platform_dirs() { python3 "$ROOT/scripts/tools/export-domain-rules.py" text-platform-dirs "$1" "$2" "$3" "$4"; }

stage_domain_canonical_rules() {
  rm -rf "$2"; mkdir -p "$2"
  local f; for f in "$1"/*.list; do if [ -f "$f" ]; then cp "$f" "$2/"; fi; done
  if ! compgen -G "$2/*.list" >/dev/null; then echo "canonical domain rule directory is empty: $1" >&2; return 1; fi
}

assert_compiled_file_count() {
  local actual
  actual="$(find "$3" -maxdepth 1 -type f -name "$4" -size +0c | wc -l | tr -d ' ')"
  if [ "$actual" -ne "$2" ]; then echo "$1 produced $actual non-empty artifacts; expected $2" >&2; return 1; fi
}

_compile_binary_dir() {
  local tmp_dir="$1" out_dir="$2" jobs="$3" glob="$4" in_ext="$5" mode="$6" out_ext="$7" label="$8"
  local list_file="$tmp_dir/.compile-inputs-${mode}-${out_ext}" expected
  find "$tmp_dir" -maxdepth 1 -type f -name "$glob" -size +0c -print0 > "$list_file"
  expected="$(find "$tmp_dir" -maxdepth 1 -type f -name "$glob" -size +0c | wc -l | tr -d ' ')"
  if [ "$expected" -eq 0 ]; then return 0; fi
  # shellcheck disable=SC2016
  xargs -0 -n 1 -P "$jobs" sh -c '
    out_dir="$1"; mode="$2"; out_ext="$3"; in_ext="$4"; input="$5"
    base="$(basename "$input" "$in_ext")"
    case "$mode" in
      sing-box) sing-box rule-set compile "$input" --output "$out_dir/$base.$out_ext" ;;
      mihomo-domain) mihomo convert-ruleset domain text "$input" "$out_dir/$base.$out_ext" >/dev/null ;;
      mihomo-ip) mihomo convert-ruleset ipcidr text "$input" "$out_dir/$base.$out_ext" >/dev/null ;;
    esac
    test -s "$out_dir/$base.$out_ext"
  ' sh "$out_dir" "$mode" "$out_ext" "$in_ext" < "$list_file" || return 1
  assert_compiled_file_count "$label" "$expected" "$out_dir" "*.$out_ext"
}

compile_domain_singbox_json_dir() { _compile_binary_dir "$1" "$2" "$3" '*.json' '.json' sing-box srs "sing-box domain compile"; }
compile_domain_mihomo_text_dir() { _compile_binary_dir "$1" "$2" "$3" '*.mihomo.txt' '.mihomo.txt' mihomo-domain mrs "mihomo domain compile"; }

build_domain_artifacts_from_rule_dir() {
  local rule_dir="$1" tmp_dir="$2" singbox_dir="$3" mihomo_dir="$4" json_file base jobs built=0 skipped=0
  ensure_sing_box
  rm -rf "$singbox_dir" "$mihomo_dir" "$tmp_dir"; mkdir -p "$singbox_dir" "$mihomo_dir" "$tmp_dir"
  SINGBOX_RULE_SET_VERSION="$(detect_singbox_rule_set_source_version)" \
    python3 "$ROOT/scripts/tools/export-domain-rules.py" binary-input-dir "$rule_dir" "$tmp_dir"
  jobs="$(detect_compile_jobs)"
  for json_file in "$tmp_dir"/*.json; do
    if [ ! -f "$json_file" ]; then continue; fi
    base="$(basename "$json_file" .json)"
    if [ -s "$tmp_dir/$base.mihomo.txt" ]; then built=$((built + 1)); else skipped=$((skipped + 1)); fi
  done
  echo "domain binary compile jobs: $jobs"
  compile_domain_singbox_json_dir "$tmp_dir" "$singbox_dir" "$jobs"
  if [ "$built" -gt 0 ]; then ensure_mihomo; compile_domain_mihomo_text_dir "$tmp_dir" "$mihomo_dir" "$jobs"; fi
  if [ "$skipped" -gt 0 ]; then echo "skipped mihomo domain artifacts for $skipped list(s) without DOMAIN/DOMAIN-SUFFIX entries" >&2; fi
  if [ "$built" -eq 0 ]; then echo "warning: no mihomo domain artifacts were generated" >&2; fi
}

compile_ip_binary_dirs() {
  _compile_binary_dir "$1" "$2" "$4" '*.json' '.json' sing-box srs "sing-box IP compile" || return 1
  _compile_binary_dir "$1" "$3" "$4" '*.txt' '.txt' mihomo-ip mrs "mihomo IP compile"
}

build_ip_artifacts_from_plain_dir() {
  local tmp_dir="$1" singbox_dir="$2" mihomo_dir="$3" jobs
  ensure_sing_box; ensure_mihomo
  rm -rf "$singbox_dir" "$mihomo_dir"; mkdir -p "$singbox_dir" "$mihomo_dir"
  jobs="$(detect_compile_jobs)"
  echo "IP binary compile jobs: $jobs"
  compile_ip_binary_dirs "$tmp_dir" "$singbox_dir" "$mihomo_dir" "$jobs"
}
