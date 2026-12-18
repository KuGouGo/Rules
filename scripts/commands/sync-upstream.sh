#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

# shellcheck source=/dev/null
source "$ROOT_DIR/scripts/commands/check-runtime.sh"

WORK_TMP_DIR="${RULES_SYNC_TMP_DIR:-$ROOT_DIR/.tmp/sync}"
BIN_DIR="$ROOT_DIR/.bin"
DOMAIN_BUILD_TMP_DIR="$WORK_TMP_DIR/domain-build"
DOMAIN_RULE_TMP_DIR="$WORK_TMP_DIR/domain-rules"
IP_BUILD_TMP_DIR="$WORK_TMP_DIR/ip-build"
ARTIFACTS_DIR="${RULES_ARTIFACT_ROOT:-$ROOT_DIR/.output}"
STAGE_ARTIFACTS_DIR="$ARTIFACTS_DIR/.staging-$$"
DOMAIN_ARTIFACTS_DIR="$STAGE_ARTIFACTS_DIR/domain"
IP_ARTIFACTS_DIR="$STAGE_ARTIFACTS_DIR/ip"
CANONICAL_ARTIFACTS_DIR="$STAGE_ARTIFACTS_DIR/.canonical"
DOMAIN_RULE_MANIFEST_FILE="$DOMAIN_ARTIFACTS_DIR/rule-manifest.json"
UPSTREAMS_CONFIG_FILE="${UPSTREAMS_CONFIG_FILE:-$ROOT_DIR/config/upstreams.json}"
DLC_MIN_AGGREGATE_CN_RULES="${DLC_MIN_AGGREGATE_CN_RULES:-500}"
DOMAIN_PUBLISH_POLICY="${DOMAIN_PUBLISH_POLICY:-$ROOT_DIR/config/domain-publish-policy.json}"
RULES_SYNC_TEXT_ONLY="${RULES_SYNC_TEXT_ONLY:-0}"

UPSTREAM_TSV="$(python3 "$ROOT_DIR/scripts/tools/lint-config.py" --upstreams "$UPSTREAMS_CONFIG_FILE" --dump-upstreams-tsv)"
read -r -a IP_TEXT_ARTIFACTS <<< "$(python3 "$ROOT_DIR/scripts/tools/lint-config.py" --upstreams "$UPSTREAMS_CONFIG_FILE" --dump-ip-artifacts)"
declare -A UPSTREAM_SETTINGS=()
while IFS=$'\t' read -r key value; do
  if [ -n "$key" ]; then UPSTREAM_SETTINGS["$key"]="$value"; fi
done <<< "$UPSTREAM_TSV"

# shellcheck source=scripts/lib/common.sh
source "$ROOT_DIR/scripts/lib/common.sh"
# shellcheck source=scripts/lib/rules.sh
source "$ROOT_DIR/scripts/lib/rules.sh"
setup_tool_cache

slug_of() { printf '%s' "$1" | tr '-' '_'; }

declare -a IP_TEXT_SOURCE_NAMES=() IP_JSON_SOURCE_NAMES=() IP_ASN_SOURCE_NAMES=() ASN_GROUP_NAMES=()
declare -A IP_SOURCE_EXTENSIONS=()
while IFS= read -r k; do
  sec="${k%%.*}"; name="${k#*.}"; name="${name%.parser}"; parser="${UPSTREAM_SETTINGS[$k]}"
  case "$sec:$parser" in
    ip:cidr-text) IP_TEXT_SOURCE_NAMES+=("$name"); IP_SOURCE_EXTENSIONS["$name"]="txt" ;;
    ip:google-ipranges-json) IP_JSON_SOURCE_NAMES+=("$name"); IP_SOURCE_EXTENSIONS["$name"]="json" ;;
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
  if [ "$a" = "google" ]; then
    if [ -z "${UPSTREAM_SETTINGS[ip.google-official.url]:-}" ] || [ -z "${UPSTREAM_SETTINGS[ip.google-cloud-exclude.url]:-}" ]; then
      echo "IP artifact google requires ip.google-official and ip.google-cloud-exclude in config" >&2; exit 1
    fi
    continue
  fi
  case " ${ASN_GROUP_NAMES[*]:-} " in *" $a "*) ;; *) echo "IP text artifact $a has no matching asn group in config" >&2; exit 1 ;; esac
done

rm -rf "$WORK_TMP_DIR" "$STAGE_ARTIFACTS_DIR"
mkdir -p "$ARTIFACTS_DIR" "$WORK_TMP_DIR" "$BIN_DIR" "$DOMAIN_BUILD_TMP_DIR" "$DOMAIN_RULE_TMP_DIR" "$IP_BUILD_TMP_DIR" "$DOMAIN_ARTIFACTS_DIR" "$IP_ARTIFACTS_DIR" "$CANONICAL_ARTIFACTS_DIR"
trap 'rm -rf "$WORK_TMP_DIR" "$STAGE_ARTIFACTS_DIR"' EXIT

check_upstream_health() {
  if ! python3 "$ROOT_DIR/scripts/tools/verify-upstream-health.py" "$UPSTREAMS_CONFIG_FILE" "$1" "$2" "$3" "$4"; then
    echo "upstream $2 failed health policy" >&2; return 1
  fi
}
clone_repository_shallow() { git clone --depth=1 --single-branch "$1" "$2"; }
assert_files_present() { if ! compgen -G "$2" >/dev/null; then echo "$1 is empty: $2" >&2; exit 1; fi; }

download_ip_sources() {
  local name
  local -a download_args=()
  for name in "${IP_TEXT_SOURCE_NAMES[@]}" "${IP_JSON_SOURCE_NAMES[@]}" "${IP_ASN_SOURCE_NAMES[@]}"; do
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
  for name in "${IP_JSON_SOURCE_NAMES[@]}"; do
    slug="$(slug_of "$name")"
    triplets+=(google-ipranges-json "$IP_BUILD_TMP_DIR/${slug}.raw.json" "$IP_BUILD_TMP_DIR/${slug}.cidr.txt")
  done
  python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" generate-manifest "$1" "${triplets[@]}"
}

check_ip_text_source_health() {
  local name slug pid failed=0
  local -a pids=()
  for name in "${IP_TEXT_SOURCE_NAMES[@]}" "${IP_JSON_SOURCE_NAMES[@]}"; do
    slug="$(slug_of "$name")"
    check_upstream_health ip "$name" "$IP_BUILD_TMP_DIR/${slug}.raw.${IP_SOURCE_EXTENSIONS[$name]}" "$IP_BUILD_TMP_DIR/${slug}.cidr.txt" &
    pids+=("$!")
  done
  for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
  [ "$failed" -eq 0 ]
}

process_ip_asn_and_cn_sources() {
  local name slug
  local -a snaps=() non_official_cn=() official_cn=() args=()
  for name in "${IP_ASN_SOURCE_NAMES[@]}"; do
    snaps+=("${name}=$IP_BUILD_TMP_DIR/$(slug_of "$name").raw.${IP_SOURCE_EXTENSIONS[$name]}")
  done
  for name in "${IP_TEXT_SOURCE_NAMES[@]}"; do
    slug="$(slug_of "$name")"
    if [ "${UPSTREAM_SETTINGS[ip.${name}.trust]}" = "official" ]; then
      official_cn+=("$IP_BUILD_TMP_DIR/${slug}.cidr.txt")
    else
      non_official_cn+=("$IP_BUILD_TMP_DIR/${slug}.cidr.txt")
    fi
  done
  mkdir -p "$CANONICAL_ARTIFACTS_DIR/ip"
  args=(
    process-iptoasn
    --config "$UPSTREAMS_CONFIG_FILE"
    --snapshots "${snaps[@]}"
    --cn-output "$IP_BUILD_TMP_DIR/cn.cidr.txt"
    --effective-asn-output "$CANONICAL_ARTIFACTS_DIR/ip/asn-groups.json"
    --group-output-dir "$IP_BUILD_TMP_DIR"
  )
  if [ "${#non_official_cn[@]}" -gt 0 ]; then
    args+=(--non-official-cn "${non_official_cn[@]}")
  fi
  if [ "${#official_cn[@]}" -gt 0 ]; then
    args+=(--official-cn "${official_cn[@]}")
  fi
  python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" "${args[@]}"
}

render_ip_artifacts() {
  local -a render_args=(
    render-dir
    "$IP_BUILD_TMP_DIR"
    "$CANONICAL_ARTIFACTS_DIR/ip"
    "$IP_ARTIFACTS_DIR/surge"
    "$IP_ARTIFACTS_DIR/quanx"
    "$IP_ARTIFACTS_DIR/egern"
    --names "${IP_TEXT_ARTIFACTS[@]}"
  )
  if [ "$SURGE_IP_APPEND_NO_RESOLVE" != "1" ]; then
    render_args+=(--omit-no-resolve)
  fi
  if [ "$RULES_SYNC_TEXT_ONLY" != "1" ]; then
    ensure_sing_box
    ensure_mihomo
    rm -rf "$IP_BUILD_TMP_DIR/binary-compile"
    mkdir -p "$IP_BUILD_TMP_DIR/binary-compile"
    render_args+=(--binary-input-dir "$IP_BUILD_TMP_DIR/binary-compile")
    SINGBOX_RULE_SET_VERSION="$(detect_singbox_rule_set_source_version)" \
      python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" "${render_args[@]}"
    assert_files_present "$IP_ARTIFACTS_DIR/surge" "$IP_ARTIFACTS_DIR/surge/*.list"
    assert_files_present "$IP_ARTIFACTS_DIR/quanx" "$IP_ARTIFACTS_DIR/quanx/*.list"
    assert_files_present "$IP_ARTIFACTS_DIR/egern" "$IP_ARTIFACTS_DIR/egern/*.yaml"
    build_ip_artifacts_from_plain_dir "$IP_BUILD_TMP_DIR/binary-compile" "$IP_ARTIFACTS_DIR/sing-box" "$IP_ARTIFACTS_DIR/mihomo"
    assert_files_present "$IP_ARTIFACTS_DIR/sing-box" "$IP_ARTIFACTS_DIR/sing-box/*.srs"
    assert_files_present "$IP_ARTIFACTS_DIR/mihomo" "$IP_ARTIFACTS_DIR/mihomo/*.mrs"
  else
    python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" "${render_args[@]}"
    assert_files_present "$IP_ARTIFACTS_DIR/surge" "$IP_ARTIFACTS_DIR/surge/*.list"
    assert_files_present "$IP_ARTIFACTS_DIR/quanx" "$IP_ARTIFACTS_DIR/quanx/*.list"
    assert_files_present "$IP_ARTIFACTS_DIR/egern" "$IP_ARTIFACTS_DIR/egern/*.yaml"
  fi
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
  python3 "$ROOT_DIR/scripts/tools/verify-domain-derivatives.py" "$DOMAIN_RULE_MANIFEST_FILE" "$DLC_MIN_AGGREGATE_CN_RULES" --publish-policy "$DOMAIN_PUBLISH_POLICY"
  assert_files_present "$DOMAIN_RULE_TMP_DIR" "$DOMAIN_RULE_TMP_DIR/*.list"
  render_domain_rule_dir_to_text_platform_dirs "$DOMAIN_RULE_TMP_DIR" "$DOMAIN_ARTIFACTS_DIR/surge" "$DOMAIN_ARTIFACTS_DIR/quanx" "$DOMAIN_ARTIFACTS_DIR/egern"
  assert_files_present "$DOMAIN_ARTIFACTS_DIR/surge" "$DOMAIN_ARTIFACTS_DIR/surge/*.list"
  assert_files_present "$DOMAIN_ARTIFACTS_DIR/quanx" "$DOMAIN_ARTIFACTS_DIR/quanx/*.list"
  assert_files_present "$DOMAIN_ARTIFACTS_DIR/egern" "$DOMAIN_ARTIFACTS_DIR/egern/*.yaml"
  if [ "$RULES_SYNC_TEXT_ONLY" != "1" ]; then
    build_domain_artifacts_from_rule_dir "$DOMAIN_RULE_TMP_DIR" "$DOMAIN_BUILD_TMP_DIR/domain-compile" "$DOMAIN_ARTIFACTS_DIR/sing-box" "$DOMAIN_ARTIFACTS_DIR/mihomo"
    assert_files_present "$DOMAIN_ARTIFACTS_DIR/sing-box" "$DOMAIN_ARTIFACTS_DIR/sing-box/*.srs"
    assert_files_present "$DOMAIN_ARTIFACTS_DIR/mihomo" "$DOMAIN_ARTIFACTS_DIR/mihomo/*.mrs"
  fi

  download_ip_sources
  generate_ip_normalize_manifest "$IP_BUILD_TMP_DIR/normalize-tasks.json"
  python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" batch "$IP_BUILD_TMP_DIR/normalize-tasks.json"
  check_ip_text_source_health
  process_ip_asn_and_cn_sources
  python3 "$ROOT_DIR/scripts/tools/normalize-ip-rules.py" subtract \
    "$IP_BUILD_TMP_DIR/google.cidr.txt" \
    --base "$IP_BUILD_TMP_DIR/google_official.cidr.txt" \
    --exclude "$IP_BUILD_TMP_DIR/google_cloud_exclude.cidr.txt" "$IP_BUILD_TMP_DIR/cn.cidr.txt"
  render_ip_artifacts

  local dlc_commit name
  local -a src_args=()
  dlc_commit="$(git -C "$WORK_TMP_DIR/domain-list-community" rev-parse HEAD)"
  for name in "${IP_TEXT_SOURCE_NAMES[@]}" "${IP_JSON_SOURCE_NAMES[@]}" "${IP_ASN_SOURCE_NAMES[@]}"; do
    src_args+=(--ip-source "${name}=${UPSTREAM_SETTINGS[ip.${name}.url]}=$IP_BUILD_TMP_DIR/$(slug_of "$name").raw.${IP_SOURCE_EXTENSIONS[$name]}")
  done
  python3 "$ROOT_DIR/scripts/tools/artifact_stats.py" write-sources-json \
    --output "$STAGE_ARTIFACTS_DIR/SOURCES.json" \
    --dlc-url "${UPSTREAM_SETTINGS[domain.dlc.url]}" \
    --dlc-commit "$dlc_commit" \
    "${src_args[@]}"

  rm -rf "$ARTIFACTS_DIR/domain" "$ARTIFACTS_DIR/ip" "$ARTIFACTS_DIR/.canonical"
  mv "$DOMAIN_ARTIFACTS_DIR" "$ARTIFACTS_DIR/domain"
  mv "$IP_ARTIFACTS_DIR" "$ARTIFACTS_DIR/ip"
  mv "$CANONICAL_ARTIFACTS_DIR" "$ARTIFACTS_DIR/.canonical"
  mv "$STAGE_ARTIFACTS_DIR/SOURCES.json" "$ARTIFACTS_DIR/SOURCES.json"
  rm -rf "$STAGE_ARTIFACTS_DIR"
  echo "=== SYNC DONE ==="
}

main
