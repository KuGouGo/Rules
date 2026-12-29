#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

ARTIFACT_ROOT="${RULES_ARTIFACT_ROOT:-$ROOT/.output}"
CAPABILITY_REGISTRY="$(python3 "$ROOT/scripts/tools/platform_capabilities.py" shell-registry)"
_upstream_ip_count="$(python3 "$ROOT/scripts/tools/lint-config.py" --dump-ip-artifacts | wc -w | tr -d ' ')"
_custom_ip_count="$(find "$ROOT/rules/ip" -maxdepth 1 -type f -name '*.list' 2>/dev/null | wc -l | tr -d ' ')"
EXPECTED_IP_ARTIFACT_FILES="${EXPECTED_IP_ARTIFACT_FILES:-$((_upstream_ip_count + _custom_ip_count))}"

print_section() { printf '\n=== %s ===\n' "$1"; }

count_matching_files() { find "$1" -maxdepth 1 -type f -name "$2" 2>/dev/null | wc -l | tr -d ' '; }

check_no_empty_files_in_dir() {
  local dir="$1" label="$2" empty_files
  if [ ! -d "$dir" ]; then echo "$label directory is missing: $dir" >&2; exit 1; fi
  empty_files="$(find "$dir" -maxdepth 1 -type f -size 0c | sort)"
  if [ -n "$empty_files" ]; then
    printf '%s contains empty artifact file(s):\n%s\n' "$label" "$empty_files" >&2
    exit 1
  fi
  echo "$label: no empty artifact files"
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

check_core_domain_files_in_dir() {
  local dir="$1" label="$2" ext="$3" base file
  for base in cn proxy proxy@cn private; do
    file="$dir/$base.$ext"
    if [ ! -s "$file" ]; then
      echo "$label/$base.$ext is missing or empty" >&2
      exit 1
    fi
  done
  echo "$label: core domain artifacts present"
}

check_public_ip_cidrs_in_dir() { python3 "$ROOT/scripts/tools/check_ip_cidr_validity.py" "$1" "$2"; }

_check_ip_parity() {
  local root="$1" surge_file base quanx_file egern_file srs_file mrs_file peer
  local surge_count quanx_count egern_count found=0
  for surge_file in "$root/ip/surge"/*.list; do
    if [ ! -f "$surge_file" ]; then continue; fi
    found=1
    base="$(basename "$surge_file" .list)"
    quanx_file="$root/ip/quanx/$base.list"
    egern_file="$root/ip/egern/$base.yaml"
    srs_file="$root/ip/sing-box/$base.srs"
    mrs_file="$root/ip/mihomo/$base.mrs"
    for peer in "$quanx_file" "$egern_file" "$srs_file" "$mrs_file"; do
      if [ ! -s "$peer" ]; then
        echo "IP parity guard failed for $base: missing or empty $peer" >&2
        exit 1
      fi
    done
    surge_count="$(python3 "$ROOT/scripts/tools/artifact_stats.py" count "$surge_file")"
    quanx_count="$(python3 "$ROOT/scripts/tools/artifact_stats.py" count "$quanx_file")"
    egern_count="$(python3 "$ROOT/scripts/tools/artifact_stats.py" count "$egern_file")"
    if [ "$surge_count" -eq 0 ] || [ "$surge_count" -ne "$quanx_count" ] || [ "$surge_count" -ne "$egern_count" ]; then
      echo "IP parity guard failed for $base: CIDR counts invalid or differ (surge=$surge_count quanx=$quanx_count egern=$egern_count)" >&2
      exit 1
    fi
  done
  if [ "$found" -eq 0 ]; then
    echo "IP parity guard failed: no surge IP lists found in $root/ip/surge" >&2
    exit 1
  fi
  echo "IP cross-platform parity passed"
}

check_singbox_binary_spotcheck() {
  local root="$1" sb="" tmp_dir rel srs tmp_json checked=0 matched=0
  if [ -x "$ROOT/.bin/sing-box" ]; then
    sb="$ROOT/.bin/sing-box"
  elif sb="$(command -v sing-box 2>/dev/null)"; then
    :
  else
    if [ "${CI:-}" = "true" ] || [ "${REQUIRE_SINGBOX_SPOTCHECK:-0}" = "1" ]; then
      echo "sing-box binary not found while required (CI=${CI:-}, REQUIRE_SINGBOX_SPOTCHECK=${REQUIRE_SINGBOX_SPOTCHECK:-0})" >&2
      exit 1
    fi
    echo "sing-box binary not found; skipping .srs decompile spot-check"
    return 0
  fi
  tmp_dir="$(mktemp -d)"
  for rel in \
    domain/sing-box/cn.srs \
    domain/sing-box/proxy.srs \
    domain/sing-box/fakeip-filter.srs \
    ip/sing-box/cn.srs \
    ip/sing-box/private.srs; do
    srs="$root/$rel"
    if [ ! -f "$srs" ]; then
      echo "sing-box decompile spot-check missing core artifact: $srs" >&2
      rm -rf "$tmp_dir"
      exit 1
    fi
    tmp_json="$tmp_dir/${rel//\//_}.json"
    if ! "$sb" rule-set decompile "$srs" -o "$tmp_json" || [ ! -s "$tmp_json" ]; then
      echo "sing-box decompile spot-check failed for $srs" >&2
      rm -rf "$tmp_dir"
      exit 1
    fi
    checked=$((checked + 1))
  done
  rm -rf "$tmp_dir"
  for srs in "$root/domain/sing-box"/*.srs "$root/ip/sing-box"/*.srs; do
    if [ ! -f "$srs" ]; then continue; fi
    if ! "$sb" rule-set match --format binary "$srs" example.com >/dev/null; then
      echo "sing-box load/match check failed for $srs" >&2
      exit 1
    fi
    matched=$((matched + 1))
  done
  if [ "$matched" -eq 0 ]; then
    echo "sing-box load/match check checked 0 files" >&2
    exit 1
  fi
  echo "sing-box binary spot-check passed ($checked decompiled, $matched load-tested)"
}

check_mihomo_binary_spotcheck() {
  local root="$1"
  python3 "$ROOT/scripts/tools/artifact_stats.py" check-mrs "$root/domain/mihomo" "$root/ip/mihomo"
}

main() {
  print_section "Artifact presence & shape checks"
  local platform section extension count p1 p2
  while IFS=$'\t' read -r platform _ _ section extension _ _; do
    check_no_empty_files_in_dir "$ARTIFACT_ROOT/$section/$platform" "$section/$platform"
    count="$(count_matching_files "$ARTIFACT_ROOT/$section/$platform" "*.${extension}")"
    if [ "$count" -eq 0 ]; then
      echo "artifact guard failed for $section/$platform: 0 *.${extension} files" >&2
      exit 1
    fi
    if [ "$section" = ip ] && [ "$count" -lt "$EXPECTED_IP_ARTIFACT_FILES" ]; then
      echo "artifact guard failed for ip/$platform: expected at least $EXPECTED_IP_ARTIFACT_FILES files, got $count" >&2
      exit 1
    fi
    echo "$section/$platform: $count files"
    if [ "$section" = domain ]; then
      check_no_redundant_attr_filter_artifacts_in_dir "$ARTIFACT_ROOT/domain/$platform" "domain/$platform"
      check_core_domain_files_in_dir "$ARTIFACT_ROOT/domain/$platform" "domain/$platform" "$extension"
    fi
  done <<< "$CAPABILITY_REGISTRY"

  print_section "IP CIDR entry checks"
  check_public_ip_cidrs_in_dir "$ARTIFACT_ROOT/ip/surge" "ip-surge" & p1=$!
  check_public_ip_cidrs_in_dir "$ARTIFACT_ROOT/ip/quanx" "ip-quanx" & p2=$!
  wait "$p1"; wait "$p2"
  _check_ip_parity "$ARTIFACT_ROOT"

  print_section "Binary spot-check"
  check_singbox_binary_spotcheck "$ARTIFACT_ROOT"
  check_mihomo_binary_spotcheck "$ARTIFACT_ROOT"

  print_section "Artifact guard result"
  echo "artifact guard passed"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main "$@"; fi
