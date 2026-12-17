#!/usr/bin/env bash

: "${ROOT:=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
# shellcheck source=scripts/lib/common.sh
source "$ROOT/scripts/lib/common.sh"

: "${SURGE_IP_APPEND_NO_RESOLVE:=1}"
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

singbox_rule_set_source_version_for_release() {
  local v="${1#v}" major minor rest
  major="${v%%.*}"; rest="${v#*.}"
  if [ "$rest" = "$v" ]; then minor=0; else minor="${rest%%.*}"; fi
  major="${major//[^0-9]/}"; minor="${minor//[^0-9]/}"; major="${major:-0}"; minor="${minor:-0}"
  if [ "$major" -gt 1 ]; then printf '5'
  elif [ "$major" -lt 1 ]; then printf '1'
  elif [ "$minor" -ge 14 ]; then printf '5'
  elif [ "$minor" -ge 13 ]; then printf '4'
  elif [ "$minor" -ge 11 ]; then printf '3'
  elif [ "$minor" -ge 10 ]; then printf '2'
  else printf '1'; fi
}

detect_singbox_rule_set_source_version() {
  if [ -n "${SINGBOX_RULE_SET_VERSION:-}" ]; then printf '%s' "$SINGBOX_RULE_SET_VERSION"; return 0; fi
  if [ -n "$SINGBOX_RULE_SET_SOURCE_VERSION_CACHE" ]; then printf '%s' "$SINGBOX_RULE_SET_SOURCE_VERSION_CACHE"; return 0; fi
  local line
  if line="$(sing-box version 2>/dev/null | head -n 1)" && [ -n "$line" ]; then
    SINGBOX_RULE_SET_SOURCE_VERSION_CACHE="$(singbox_rule_set_source_version_for_release "${line##* }")"
  else
    SINGBOX_RULE_SET_SOURCE_VERSION_CACHE="4"
  fi
  printf '%s' "$SINGBOX_RULE_SET_SOURCE_VERSION_CACHE"
}

normalize_custom_domain_source() { python3 "$ROOT/scripts/tools/export-domain-rules.py" normalize-classical "$1" "$2"; }
render_surge_domain_ruleset_from_rules() { python3 "$ROOT/scripts/tools/export-domain-rules.py" surge-list "$1" "$2"; }
render_quanx_domain_ruleset_from_rules() { python3 "$ROOT/scripts/tools/export-domain-rules.py" quanx-list "$1" "$2" "$3"; }
render_egern_domain_ruleset_from_rules() { python3 "$ROOT/scripts/tools/export-domain-rules.py" egern-yaml "$1" "$2"; }
render_domain_rule_dir_to_text_platform_dirs() { python3 "$ROOT/scripts/tools/export-domain-rules.py" text-platform-dirs "$1" "$2" "$3" "$4"; }
build_domain_json_from_rules() { SINGBOX_RULE_SET_VERSION="${SINGBOX_RULE_SET_VERSION:-4}" python3 "$ROOT/scripts/tools/export-domain-rules.py" singbox-json "$1" "$2"; }
build_mihomo_domain_text_from_rules() { python3 "$ROOT/scripts/tools/export-domain-rules.py" mihomo-text "$1" "$2"; }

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
  local rule_dir="$1" tmp_dir="$2" singbox_dir="$3" mihomo_dir="$4" mihomo_txt jobs built=0 skipped=0
  ensure_sing_box
  rm -rf "$singbox_dir" "$mihomo_dir" "$tmp_dir"; mkdir -p "$singbox_dir" "$mihomo_dir" "$tmp_dir"
  SINGBOX_RULE_SET_VERSION="$(detect_singbox_rule_set_source_version)" \
    python3 "$ROOT/scripts/tools/export-domain-rules.py" binary-input-dir "$rule_dir" "$tmp_dir"
  jobs="$(detect_compile_jobs)"
  for mihomo_txt in "$tmp_dir"/*.mihomo.txt; do
    if [ ! -f "$mihomo_txt" ]; then continue; fi
    if [ -s "$mihomo_txt" ]; then built=$((built + 1)); else skipped=$((skipped + 1)); fi
  done
  echo "domain binary compile jobs: $jobs"
  compile_domain_singbox_json_dir "$tmp_dir" "$singbox_dir" "$jobs"
  if [ "$built" -gt 0 ]; then ensure_mihomo; compile_domain_mihomo_text_dir "$tmp_dir" "$mihomo_dir" "$jobs"; fi
  if [ "$skipped" -gt 0 ]; then echo "skipped mihomo domain artifacts for $skipped list(s) without DOMAIN/DOMAIN-SUFFIX entries" >&2; fi
  if [ "$built" -eq 0 ]; then echo "warning: no mihomo domain artifacts were generated" >&2; fi
}

normalize_ip_rule_source() {
  python3 "$ROOT/scripts/tools/normalize-ip-rules.py" custom-source "$1" "$3"
  render_ip_plain_to_surge_list "$3" "$2"
}

normalize_ip_surge_list_to_plain() {
  local raw="${2}.raw"
  awk -F, '!/^[[:space:]]*(#|$)/ && ($1=="IP-CIDR" || $1=="IP-CIDR6") { v=$2; gsub(/\r$|^[[:space:]]+|[[:space:]]+$/,"",v); if(v!="") print v }' "$1" > "$raw"
  python3 "$ROOT/scripts/tools/normalize-ip-rules.py" single text "$raw" "$2"
  rm -f "$raw"
}

render_ip_plain_to_surge_list() {
  local -a args=(render-classical surge "$1" "$2")
  if [ "$SURGE_IP_APPEND_NO_RESOLVE" != "1" ]; then args+=(--omit-no-resolve); fi
  python3 "$ROOT/scripts/tools/normalize-ip-rules.py" "${args[@]}"
}

render_ip_plain_to_canonical_list() {
  mkdir -p "$(dirname "$2")"
  awk '!/^[[:space:]]*(#|$)/ { printf "%s,%s\n", ($0 ~ /:/ ? "IP-CIDR6" : "IP-CIDR"), $0 }' "$1" > "$2"
  if [ ! -s "$2" ]; then echo "canonical IP rule source is empty: $1" >&2; return 1; fi
}

render_ip_plain_to_quanx_list() {
  python3 "$ROOT/scripts/tools/normalize-ip-rules.py" render-classical quanx "$1" "$2" --policy-tag "$3"
}

render_ip_plain_to_egern_yaml() { python3 "$ROOT/scripts/tools/normalize-ip-rules.py" render-egern "$1" "$2"; }
build_ip_json_from_plain() { SINGBOX_RULE_SET_VERSION="${SINGBOX_RULE_SET_VERSION:-4}" python3 "$ROOT/scripts/tools/normalize-ip-rules.py" singbox-json "$1" "$2"; }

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

build_ip_artifacts_from_surge_dir() {
  local surge_dir="$1" tmp_dir="$2" singbox_dir="$3" mihomo_dir="$4" list base plain_txt source_version jobs
  ensure_sing_box; ensure_mihomo
  rm -rf "$singbox_dir" "$mihomo_dir" "$tmp_dir"; mkdir -p "$singbox_dir" "$mihomo_dir" "$tmp_dir"
  source_version="$(detect_singbox_rule_set_source_version)"
  for list in "$surge_dir"/*.list; do
    if [ ! -f "$list" ]; then continue; fi
    base="$(basename "$list" .list)"; plain_txt="$tmp_dir/$base.txt"
    normalize_ip_surge_list_to_plain "$list" "$plain_txt"
    if [ ! -s "$plain_txt" ]; then echo "skipping empty IP list: $base" >&2; continue; fi
    SINGBOX_RULE_SET_VERSION="$source_version" build_ip_json_from_plain "$plain_txt" "$tmp_dir/$base.json"
  done
  jobs="$(detect_compile_jobs)"
  echo "IP binary compile jobs: $jobs"
  compile_ip_binary_dirs "$tmp_dir" "$singbox_dir" "$mihomo_dir" "$jobs"
}
