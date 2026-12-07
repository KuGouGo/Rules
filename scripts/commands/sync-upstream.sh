#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

# shellcheck source=/dev/null
source "$ROOT_DIR/scripts/commands/check-runtime.sh"

WORK_TMP_DIR="$ROOT_DIR/.tmp/sync"
BIN_DIR="$ROOT_DIR/.bin"
DOMAIN_BUILD_TMP_DIR="$WORK_TMP_DIR/domain-build"
DOMAIN_RULE_TMP_DIR="$WORK_TMP_DIR/domain-rules"
IP_BUILD_TMP_DIR="$WORK_TMP_DIR/ip-build"
ARTIFACTS_DIR="${RULES_ARTIFACT_ROOT:-$ROOT_DIR/.output}"
DOMAIN_ARTIFACTS_DIR="$ARTIFACTS_DIR/domain"
IP_ARTIFACTS_DIR="$ARTIFACTS_DIR/ip"
CANONICAL_ARTIFACTS_DIR="$ARTIFACTS_DIR/.canonical"
DOMAIN_RULE_MANIFEST_FILE="$DOMAIN_ARTIFACTS_DIR/rule-manifest.json"
IP_TEXT_ARTIFACTS=(cn apple facebook google netflix twitter)
UPSTREAMS_CONFIG_FILE="$ROOT_DIR/config/upstreams.json"
DLC_MIN_AGGREGATE_CN_RULES="${DLC_MIN_AGGREGATE_CN_RULES:-500}"
DOMAIN_PUBLISH_POLICY="$ROOT_DIR/config/domain-publish-policy.json"

declare -A UPSTREAM_SETTINGS=()
while IFS=$'\t' read -r key value; do
  UPSTREAM_SETTINGS["$key"]="$value"
done < <(python3 -c '
import json, sys
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
for sec in ("domain", "ip"):
    for n, s in cfg[sec].items():
        for k in ("url", "parser", "trust"): print(f"{sec}.{n}.{k}\t{s[k]}")
        h = s["health"]
        for k in ("min_entries", "min_raw_bytes"): print(f"{sec}.{n}.{k}\t{h[k]}")
for g, asns in cfg.get("asn_groups", {}).items(): print(f"asn.{g}\t" + " ".join(map(str, asns)))
print("cn.exclude_registry_asns\t" + ",".join(map(str, cfg.get("cn_exclude_registry_asns", []))))
' "$UPSTREAMS_CONFIG_FILE")

# shellcheck source=scripts/lib/common.sh
source "$ROOT_DIR/scripts/lib/common.sh"
# shellcheck source=scripts/lib/rules.sh
source "$ROOT_DIR/scripts/lib/rules.sh"
setup_tool_cache

slug_of() { printf '%s' "$1" | tr '-' '_'; }

declare -a IP_TEXT_SOURCE_NAMES=() IP_ASN_SOURCE_NAMES=() ASN_GROUP_NAMES=() ASN_GROUP_SPECS=()
declare -A IP_SOURCE_EXTENSIONS=() ASN_GROUP_EFFECTIVE=()
while IFS= read -r k; do
  sec="${k%%.*}"; name="${k#*.}"; name="${name%.parser}"; parser="${UPSTREAM_SETTINGS[$k]}"
  case "$sec:$parser" in
    ip:cidr-text) IP_TEXT_SOURCE_NAMES+=("$name"); IP_SOURCE_EXTENSIONS["$name"]="txt" ;;
    ip:iptoasn-tsv) IP_ASN_SOURCE_NAMES+=("$name"); IP_SOURCE_EXTENSIONS["$name"]="tsv.gz" ;;
    domain:git-tree) ;;
    *) echo "unsupported IP source parser for $name: $parser" >&2; exit 1 ;;
  esac
done < <(printf '%s\n' "${!UPSTREAM_SETTINGS[@]}" | grep '\.parser$' | sort)

while IFS= read -r k; do
  if [ -z "${UPSTREAM_SETTINGS[${k%.url}.parser]:-}" ]; then
    echo "configured source is missing a parser classification: ${k%.url}" >&2; exit 1
  fi
done < <(printf '%s\n' "${!UPSTREAM_SETTINGS[@]}" | grep '\.url$' | sort)
while IFS= read -r k; do ASN_GROUP_NAMES+=("${k#asn.}"); done < <(printf '%s\n' "${!UPSTREAM_SETTINGS[@]}" | grep '^asn\.' | sort)

for g in "${ASN_GROUP_NAMES[@]}"; do
  case " ${IP_TEXT_ARTIFACTS[*]} " in *" $g "*) ;; *) echo "asn group $g is missing from IP_TEXT_ARTIFACTS" >&2; exit 1 ;; esac
done
for a in "${IP_TEXT_ARTIFACTS[@]}"; do
  if [ "$a" = "cn" ]; then continue; fi
  case " ${ASN_GROUP_NAMES[*]:-} " in *" $a "*) ;; *) echo "IP text artifact $a has no matching asn group in config" >&2; exit 1 ;; esac
done

rm -rf "$WORK_TMP_DIR" "$CANONICAL_ARTIFACTS_DIR" "$DOMAIN_ARTIFACTS_DIR" "$IP_ARTIFACTS_DIR"
mkdir -p "$WORK_TMP_DIR" "$BIN_DIR" "$DOMAIN_BUILD_TMP_DIR" "$DOMAIN_RULE_TMP_DIR" "$IP_BUILD_TMP_DIR" "$DOMAIN_ARTIFACTS_DIR" "$IP_ARTIFACTS_DIR" "$CANONICAL_ARTIFACTS_DIR"
trap 'rm -rf "$WORK_TMP_DIR"' EXIT

check_upstream_health() {
  if ! python3 "$ROOT_DIR/scripts/tools/verify-upstream-health.py" "$UPSTREAMS_CONFIG_FILE" "$1" "$2" "$3" "$4"; then
    echo "upstream $2 failed health policy" >&2; return 1
  fi
}
clone_repository_shallow() { git clone --depth=1 --single-branch "$1" "$2"; }
assert_files_present() { if ! compgen -G "$2" >/dev/null; then echo "$1 is empty: $2" >&2; exit 1; fi; }
merge_cidr_plain_files() { local out="$1"; shift; python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" merge "$out" "$@"; }

resolve_effective_asn_groups() {
  local name group asns effective_file="$IP_BUILD_TMP_DIR/asn-groups-effective.json"
  local -a snaps=()
  for name in "${IP_ASN_SOURCE_NAMES[@]}"; do snaps+=("$IP_BUILD_TMP_DIR/$(slug_of "$name").raw.${IP_SOURCE_EXTENSIONS[$name]}"); done
  if ! python3 "$ROOT_DIR/scripts/tools/discover-asn-groups.py" "$UPSTREAMS_CONFIG_FILE" "${snaps[@]}" "$effective_file"; then
    echo "effective ASN group resolution failed" >&2; return 1
  fi
  while IFS=$'\t' read -r group asns; do
    ASN_GROUP_SPECS+=("${group}=$(printf '%s' "$asns" | tr ' ' ',')")
    ASN_GROUP_EFFECTIVE["$group"]="$asns"
  done < <(python3 -c 'import json,sys; d=json.load(open(sys.argv[1],encoding="utf-8"))["groups"]; [print(f"{g}\t" + " ".join(map(str,d[g]["effective"]))) for g in sorted(d)]' "$effective_file")
  mkdir -p "$CANONICAL_ARTIFACTS_DIR/ip"
  cp "$effective_file" "$CANONICAL_ARTIFACTS_DIR/ip/asn-groups.json"
}

render_ip_text_artifact() {
  local name="$1"
  local plain_file="$IP_BUILD_TMP_DIR/${name}.cidr.txt"
  render_ip_plain_to_surge_list "$plain_file" "$IP_ARTIFACTS_DIR/surge/${name}.list"
  render_ip_plain_to_quanx_list "$plain_file" "$IP_ARTIFACTS_DIR/quanx/${name}.list" "$name"
  render_ip_plain_to_egern_yaml "$plain_file" "$IP_ARTIFACTS_DIR/egern/${name}.yaml"
}

render_ip_text_artifacts() {
  local name pid failed=0
  local -a pids=()
  for name in "$@"; do render_ip_text_artifact "$name" & pids+=("$!"); done
  for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
  [ "$failed" -eq 0 ]
}

extract_asn_group_cidrs() {
  local name slug family raw_file
  for name in "${IP_ASN_SOURCE_NAMES[@]}"; do
    slug="$(slug_of "$name")"
    case "$name" in *ipv6*) family="v6" ;; *ipv4*) family="v4" ;; *) echo "cannot determine address family for ASN source: $name" >&2; return 1 ;; esac
    raw_file="$IP_BUILD_TMP_DIR/${slug}.raw.${IP_SOURCE_EXTENSIONS[$name]}"
    python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" iptoasn-tsv-multi "$raw_file" "$IP_BUILD_TMP_DIR/{name}_asn_${family}.cidr.txt" "${ASN_GROUP_SPECS[@]}" || return 1
  done
}

sync_pure_asn_ip_list() {
  local g v4 v6
  for g in "$@"; do
    v4="$IP_BUILD_TMP_DIR/${g}_asn_v4.cidr.txt"; v6="$IP_BUILD_TMP_DIR/${g}_asn_v6.cidr.txt"
    if [ ! -s "$v4" ] && [ ! -s "$v6" ]; then echo "iptoasn group $g produced no prefixes (ASNs: ${ASN_GROUP_EFFECTIVE[$g]})" >&2; return 1; fi
    merge_cidr_plain_files "$IP_BUILD_TMP_DIR/${g}.cidr.txt" "$v4" "$v6"
  done
}

download_ip_sources() {
  local name
  local -a download_args=()
  for name in "${IP_TEXT_SOURCE_NAMES[@]}" "${IP_ASN_SOURCE_NAMES[@]}"; do
    download_args+=("$name" "${UPSTREAM_SETTINGS[ip.${name}.url]}" "$IP_BUILD_TMP_DIR/$(slug_of "$name").raw.${IP_SOURCE_EXTENSIONS[$name]}")
  done
  download_files_parallel "${download_args[@]}"
}

generate_ip_normalize_manifest() {
  local name slug
  local -a triplets=()
  for name in "${IP_TEXT_SOURCE_NAMES[@]}"; do
    slug="$(slug_of "$name")"
    triplets+=(text "$IP_BUILD_TMP_DIR/${slug}.raw.txt" "$IP_BUILD_TMP_DIR/${slug}.cidr.txt")
  done
  python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" generate-manifest "$1" "${triplets[@]}"
}

check_asn_source_gates() {
  local name raw min_lines min_bytes lines bytes
  for name in "${IP_ASN_SOURCE_NAMES[@]}"; do
    raw="$IP_BUILD_TMP_DIR/$(slug_of "$name").raw.${IP_SOURCE_EXTENSIONS[$name]}"
    min_lines="${UPSTREAM_SETTINGS[ip.${name}.min_entries]}"; min_bytes="${UPSTREAM_SETTINGS[ip.${name}.min_raw_bytes]}"
    if [ "${IP_SOURCE_EXTENSIONS[$name]}" = "tsv.gz" ]; then
      if ! lines="$(gzip -dc "$raw" | wc -l)"; then echo "failed to read ASN source snapshot: $raw" >&2; return 1; fi
    else
      lines="$(wc -l < "$raw")"
    fi
    bytes="$(wc -c < "$raw")"
    echo "iptoasn snapshot health gate: $name lines=$lines/$min_lines bytes=$bytes/$min_bytes"
    if [ "$lines" -lt "$min_lines" ] || [ "$bytes" -lt "$min_bytes" ]; then echo "iptoasn snapshot health gate failed: $name" >&2; return 1; fi
  done
}

check_ip_text_source_health() {
  local name slug pid failed=0
  local -a pids=()
  for name in "${IP_TEXT_SOURCE_NAMES[@]}"; do
    slug="$(slug_of "$name")"
    check_upstream_health ip "$name" "$IP_BUILD_TMP_DIR/${slug}.raw.txt" "$IP_BUILD_TMP_DIR/${slug}.cidr.txt" &
    pids+=("$!")
  done
  for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
  [ "$failed" -eq 0 ]
}

merge_cn_cidr_sources() {
  local name slug
  local -a merge_inputs=() reg_inputs=() snaps=()
  for name in "${IP_TEXT_SOURCE_NAMES[@]}"; do
    slug="$(slug_of "$name")"
    if [ "${UPSTREAM_SETTINGS[ip.${name}.trust]}" = "registry" ]; then reg_inputs+=("$IP_BUILD_TMP_DIR/${slug}.cidr.txt"); else merge_inputs+=("$IP_BUILD_TMP_DIR/${slug}.cidr.txt"); fi
  done
  if [ "${#reg_inputs[@]}" -gt 0 ]; then
    for name in "${IP_ASN_SOURCE_NAMES[@]}"; do snaps+=("$IP_BUILD_TMP_DIR/$(slug_of "$name").raw.${IP_SOURCE_EXTENSIONS[$name]}"); done
    python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" exclude-asns "$IP_BUILD_TMP_DIR/cn_registry_filtered.cidr.txt" \
      --asns "${UPSTREAM_SETTINGS[cn.exclude_registry_asns]}" --snapshots "${snaps[@]}" --inputs "${reg_inputs[@]}"
    merge_inputs+=("$IP_BUILD_TMP_DIR/cn_registry_filtered.cidr.txt")
  fi
  merge_cidr_plain_files "$IP_BUILD_TMP_DIR/cn.cidr.txt" "${merge_inputs[@]}"
}

main() {
  echo "=== SYNC START ==="
  mkdir -p "$IP_ARTIFACTS_DIR/surge" "$IP_ARTIFACTS_DIR/quanx" "$IP_ARTIFACTS_DIR/egern"
  clone_repository_shallow "${UPSTREAM_SETTINGS[domain.dlc.url]}" "$WORK_TMP_DIR/domain-list-community"
  python3 "$ROOT_DIR/scripts/tools/audit-dlc-data.py" "$WORK_TMP_DIR/domain-list-community/data"
  python3 "$ROOT_DIR/scripts/tools/export-domain-rules.py" export "$WORK_TMP_DIR/domain-list-community/data" "$DOMAIN_RULE_TMP_DIR" --publish-policy "$DOMAIN_PUBLISH_POLICY"
  check_upstream_health domain dlc "$WORK_TMP_DIR/domain-list-community/data" "$DOMAIN_RULE_TMP_DIR"
  python3 "$ROOT_DIR/scripts/tools/export-domain-rules.py" domain-rule-manifest "$DOMAIN_RULE_TMP_DIR" "$DOMAIN_RULE_MANIFEST_FILE"
  stage_domain_canonical_rules "$DOMAIN_RULE_TMP_DIR" "$CANONICAL_ARTIFACTS_DIR/domain"
  python3 "$ROOT_DIR/scripts/tools/verify-domain-derivatives.py" "$DOMAIN_RULE_MANIFEST_FILE" "$DLC_MIN_AGGREGATE_CN_RULES"
  assert_files_present "$DOMAIN_RULE_TMP_DIR" "$DOMAIN_RULE_TMP_DIR/*.list"
  render_domain_rule_dir_to_text_platform_dirs "$DOMAIN_RULE_TMP_DIR" "$DOMAIN_ARTIFACTS_DIR/surge" "$DOMAIN_ARTIFACTS_DIR/quanx" "$DOMAIN_ARTIFACTS_DIR/egern"
  assert_files_present "$DOMAIN_ARTIFACTS_DIR/surge" "$DOMAIN_ARTIFACTS_DIR/surge/*.list"
  assert_files_present "$DOMAIN_ARTIFACTS_DIR/quanx" "$DOMAIN_ARTIFACTS_DIR/quanx/*.list"
  assert_files_present "$DOMAIN_ARTIFACTS_DIR/egern" "$DOMAIN_ARTIFACTS_DIR/egern/*.yaml"
  build_domain_artifacts_from_rule_dir "$DOMAIN_RULE_TMP_DIR" "$DOMAIN_BUILD_TMP_DIR/domain-compile" "$DOMAIN_ARTIFACTS_DIR/sing-box" "$DOMAIN_ARTIFACTS_DIR/mihomo"
  assert_files_present "$DOMAIN_ARTIFACTS_DIR/sing-box" "$DOMAIN_ARTIFACTS_DIR/sing-box/*.srs"
  assert_files_present "$DOMAIN_ARTIFACTS_DIR/mihomo" "$DOMAIN_ARTIFACTS_DIR/mihomo/*.mrs"

  download_ip_sources
  check_asn_source_gates
  generate_ip_normalize_manifest "$IP_BUILD_TMP_DIR/normalize-tasks.json"
  python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" batch "$IP_BUILD_TMP_DIR/normalize-tasks.json"
  check_ip_text_source_health
  merge_cn_cidr_sources
  resolve_effective_asn_groups
  extract_asn_group_cidrs
  sync_pure_asn_ip_list "${ASN_GROUP_NAMES[@]}"
  render_ip_text_artifacts "${IP_TEXT_ARTIFACTS[@]}"
  mkdir -p "$CANONICAL_ARTIFACTS_DIR/ip"
  for name in "${IP_TEXT_ARTIFACTS[@]}"; do render_ip_plain_to_canonical_list "$IP_BUILD_TMP_DIR/${name}.cidr.txt" "$CANONICAL_ARTIFACTS_DIR/ip/${name}.list"; done
  assert_files_present "$IP_ARTIFACTS_DIR/surge" "$IP_ARTIFACTS_DIR/surge/*.list"
  assert_files_present "$IP_ARTIFACTS_DIR/quanx" "$IP_ARTIFACTS_DIR/quanx/*.list"
  build_ip_artifacts_from_surge_dir "$IP_ARTIFACTS_DIR/surge" "$IP_BUILD_TMP_DIR/binary-compile" "$IP_ARTIFACTS_DIR/sing-box" "$IP_ARTIFACTS_DIR/mihomo"
  assert_files_present "$IP_ARTIFACTS_DIR/sing-box" "$IP_ARTIFACTS_DIR/sing-box/*.srs"
  assert_files_present "$IP_ARTIFACTS_DIR/mihomo" "$IP_ARTIFACTS_DIR/mihomo/*.mrs"
  assert_files_present "$IP_ARTIFACTS_DIR/egern" "$IP_ARTIFACTS_DIR/egern/*.yaml"
  echo "=== SYNC DONE ==="
}

main
