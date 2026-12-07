#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

SUMMARY_LIMIT="${SUMMARY_LIMIT:-15}"
ARTIFACT_ROOT="${RULES_ARTIFACT_ROOT:-$ROOT/.output}"
CAPABILITY_REGISTRY="$(python3 "$ROOT/scripts/tools/platform_capabilities.py" shell-registry)"

MIN_IP_CIDR_CN="${MIN_IP_CIDR_CN:-7500}"
MIN_IP_CIDR_CN_V4="${MIN_IP_CIDR_CN_V4:-5000}"
MIN_IP_CIDR_CN_V6="${MIN_IP_CIDR_CN_V6:-2000}"
MIN_IP_CIDR_GOOGLE="${MIN_IP_CIDR_GOOGLE:-80}"
MIN_IP_CIDR_GOOGLE_V4="${MIN_IP_CIDR_GOOGLE_V4:-40}"
MIN_IP_CIDR_GOOGLE_V6="${MIN_IP_CIDR_GOOGLE_V6:-10}"
MIN_IP_CIDR_TELEGRAM="${MIN_IP_CIDR_TELEGRAM:-13}"
MIN_IP_CIDR_APPLE="${MIN_IP_CIDR_APPLE:-10}"
MIN_IP_CIDR_CLOUDFLARE="${MIN_IP_CIDR_CLOUDFLARE:-15}"
MIN_IP_CIDR_FACEBOOK="${MIN_IP_CIDR_FACEBOOK:-50}"
MIN_IP_CIDR_NETFLIX="${MIN_IP_CIDR_NETFLIX:-40}"
MIN_IP_CIDR_TWITTER="${MIN_IP_CIDR_TWITTER:-10}"
MIN_IP_CIDR_PRIVATE="${MIN_IP_CIDR_PRIVATE:-15}"
MIN_DOMAIN_ARTIFACT_FILES="${MIN_DOMAIN_ARTIFACT_FILES:-40}"
MAX_DOMAIN_ARTIFACT_FILES="${MAX_DOMAIN_ARTIFACT_FILES:-90}"
MIN_IP_ARTIFACT_FILES="${MIN_IP_ARTIFACT_FILES:-9}"

print_section() { printf '\n=== %s ===\n' "$1"; }

summarize_artifact_dir() {
  local label="$1" dir="$2" pattern="$3" sample
  if [ ! -d "$dir" ]; then echo "$label directory is missing: $dir"; return 0; fi
  sample="$(find "$dir" -maxdepth 1 -type f -name "$pattern" | sort | awk -v n="$SUMMARY_LIMIT" 'NR<=n')"
  if [ -n "$sample" ]; then printf '%s matching file sample:\n%s\n' "$label" "$sample"; return 0; fi
  sample="$(find "$dir" -maxdepth 1 -type f | sort | awk -v n="$SUMMARY_LIMIT" 'NR<=n')"
  if [ -n "$sample" ]; then printf '%s non-matching file sample:\n%s\n' "$label" "$sample"; return 0; fi
  echo "$label directory has no files: $dir"
}

count_matching_files() { find "$1" -maxdepth 1 -type f -name "$2" 2>/dev/null | wc -l | tr -d ' '; }
count_artifact_files() { DIR="${1%/*}"; PATTERN="${1##*/}"; count_matching_files "$DIR" "$PATTERN"; }

check_min_files() {
  local count
  count="$(count_artifact_files "$2")"
  echo "$1: $count files (min expected: $3)"
  if [ "$count" -lt "$3" ]; then
    echo "artifact guard failed for $1: expected at least $3 files, got $count" >&2
    summarize_artifact_dir "$1" "$DIR" "$PATTERN"
    exit 1
  fi
}

check_max_files() {
  local count
  count="$(count_artifact_files "$2")"
  echo "$1: $count files (max expected: $3)"
  if [ "$count" -gt "$3" ]; then
    echo "artifact guard failed for $1: expected at most $3 files, got $count" >&2
    summarize_artifact_dir "$1" "$DIR" "$PATTERN"
    exit 1
  fi
}

is_redundant_attr_filter_artifact_name() {
  case "$1" in *@*@*) return 1 ;; *@*) ;; *) return 1 ;; esac
  local base="${1%@*}" attr="${1##*@}"
  if [ -z "$base" ] || [ -z "$attr" ]; then return 1; fi
  case "$attr" in
    cn) [ "$base" = "cn" ] || [ "${base%-cn}" != "$base" ] ;;
    '!cn') [ "${base%-!cn}" != "$base" ] ;;
    *) return 1 ;;
  esac
}

check_no_redundant_attr_filter_artifacts_in_dir() {
  local dir="$1" label="$2" file filename violations=0
  if [ ! -d "$dir" ]; then return 0; fi
  for file in "$dir"/*; do
    if [ ! -f "$file" ]; then continue; fi
    filename="$(basename "$file")"
    if is_redundant_attr_filter_artifact_name "${filename%.*}"; then
      echo "$label redundant attr filter artifact should not be published: $filename" >&2
      violations=$((violations + 1))
    fi
  done
  if [ "$violations" -gt 0 ]; then exit 1; fi
  echo "$label: no redundant attr filter artifacts"
}

check_public_ip_cidrs_in_dir() { python3 "$ROOT/scripts/tools/check_ip_cidr_validity.py" "$1" "$2"; }

_check_ip_counts_dir() {
  local dir="$1" label="$2" file base min v4 v6 total min4 min6
  for file in "$dir"/*.list; do
    if [ ! -f "$file" ]; then continue; fi
    base="$(basename "$file" .list)"
    read -r v4 v6 <<< "$(awk -F, '$1=="IP-CIDR"{v4++} $1=="IP-CIDR6"||$1=="IP6-CIDR"{v6++} END{print v4+0, v6+0}' "$file")"
    total=$((v4 + v6))
    case "$base" in
      cn) min="$MIN_IP_CIDR_CN" ;; google) min="$MIN_IP_CIDR_GOOGLE" ;; telegram) min="$MIN_IP_CIDR_TELEGRAM" ;;
      private) min="$MIN_IP_CIDR_PRIVATE" ;; apple) min="$MIN_IP_CIDR_APPLE" ;; cloudflare) min="$MIN_IP_CIDR_CLOUDFLARE" ;;
      facebook) min="$MIN_IP_CIDR_FACEBOOK" ;; netflix) min="$MIN_IP_CIDR_NETFLIX" ;; twitter) min="$MIN_IP_CIDR_TWITTER" ;;
      *) min="" ;;
    esac
    if [ -n "$min" ]; then
      echo "$label/$base entries: $total (min expected: $min)"
      if [ "$total" -lt "$min" ]; then echo "$label/$base entries too low: $total < $min" >&2; exit 1; fi
    fi
    if [ "$base" = "cn" ] || [ "$base" = "google" ]; then
      if [ "$base" = "cn" ]; then min4="$MIN_IP_CIDR_CN_V4"; min6="$MIN_IP_CIDR_CN_V6"
      else min4="$MIN_IP_CIDR_GOOGLE_V4"; min6="$MIN_IP_CIDR_GOOGLE_V6"; fi
      echo "$label/$base v4 entries: $v4 (min expected: $min4)"
      if [ "$v4" -lt "$min4" ]; then echo "$label/$base v4 entries too low: $v4 < $min4" >&2; exit 1; fi
      echo "$label/$base v6 entries: $v6 (min expected: $min6)"
      if [ "$v6" -lt "$min6" ]; then echo "$label/$base v6 entries too low: $v6 < $min6" >&2; exit 1; fi
    fi
  done
}

main() {
  print_section "Artifact count checks"
  local platform section extension min_expected p1 p2
  while IFS=$'\t' read -r platform _ _ section extension _ _; do
    if [ "$section" = domain ]; then min_expected="$MIN_DOMAIN_ARTIFACT_FILES"; else min_expected="$MIN_IP_ARTIFACT_FILES"; fi
    check_min_files "$ARTIFACT_ROOT/$section/$platform" "$ARTIFACT_ROOT/$section/$platform/*.${extension}" "$min_expected"
    if [ "$section" = domain ]; then
      check_max_files "$ARTIFACT_ROOT/$section/$platform" "$ARTIFACT_ROOT/$section/$platform/*.${extension}" "$MAX_DOMAIN_ARTIFACT_FILES"
    fi
  done <<< "$CAPABILITY_REGISTRY"

  print_section "Domain artifact shape checks"
  while IFS=$'\t' read -r platform _ _ section _ _ _; do
    if [ "$section" = domain ]; then check_no_redundant_attr_filter_artifacts_in_dir "$ARTIFACT_ROOT/domain/$platform" "domain/$platform"; fi
  done <<< "$CAPABILITY_REGISTRY"

  print_section "IP CIDR entry checks"
  check_public_ip_cidrs_in_dir "$ARTIFACT_ROOT/ip/surge" "ip-surge" & p1=$!
  check_public_ip_cidrs_in_dir "$ARTIFACT_ROOT/ip/quanx" "ip-quanx" & p2=$!
  wait "$p1"; wait "$p2"
  _check_ip_counts_dir "$ARTIFACT_ROOT/ip/surge" "ip-surge"
  _check_ip_counts_dir "$ARTIFACT_ROOT/ip/quanx" "ip-quanx"

  print_section "Artifact guard result"
  echo "artifact guard passed"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main "$@"; fi
