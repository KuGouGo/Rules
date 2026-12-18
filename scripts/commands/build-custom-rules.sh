#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

# shellcheck source=/dev/null
source "$ROOT/scripts/commands/check-runtime.sh"

TEXT_ONLY_MODE="${RULES_BUILD_CUSTOM_TEXT_ONLY:-0}"
"$ROOT/scripts/commands/lint-custom-rules.sh"

TMP_PARENT_DIR="$ROOT/.tmp"
mkdir -p "$TMP_PARENT_DIR"
TMP_DIR="$(mktemp -d "$TMP_PARENT_DIR/custom.XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

BIN_DIR="$ROOT/.bin"
ARTIFACT_ROOT="${RULES_ARTIFACT_ROOT:-$ROOT/.output}"
CUSTOM_NAMES_FILE="$ARTIFACT_ROOT/custom-lists.json"
STAGE_ROOT="$TMP_DIR/output"
CANONICAL_STAGE_ROOT="$TMP_DIR/canonical"
TMP_DOMAIN_DIR="$TMP_DIR/domain"
TMP_IP_DIR="$TMP_DIR/ip"

# shellcheck source=scripts/lib/common.sh
source "$ROOT/scripts/lib/common.sh"
# shellcheck source=scripts/lib/rules.sh
source "$ROOT/scripts/lib/rules.sh"
setup_tool_cache

DOMAIN_RULE_FILES="$(list_rule_files "$ROOT/sources/custom/domain")"
IP_RULE_FILES="$(list_rule_files "$ROOT/sources/custom/ip")"
if [ -z "$DOMAIN_RULE_FILES" ] && [ -z "$IP_RULE_FILES" ]; then
  echo "no custom rule lists found, skip"; rm -f "$CUSTOM_NAMES_FILE"; exit 0
fi

for sec in domain ip; do
  for plat in surge quanx egern sing-box mihomo; do mkdir -p "$STAGE_ROOT/$sec/$plat"; done
done
mkdir -p "$BIN_DIR" "$TMP_DOMAIN_DIR" "$TMP_IP_DIR" "$CANONICAL_STAGE_ROOT/domain" "$CANONICAL_STAGE_ROOT/ip"
if [ -d "$ARTIFACT_ROOT/.canonical" ]; then cp -R "$ARTIFACT_ROOT/.canonical/." "$CANONICAL_STAGE_ROOT/"; fi

PREVIOUS_CUSTOM_NAMES=""
if [ -f "$CUSTOM_NAMES_FILE" ]; then
  PREVIOUS_CUSTOM_NAMES="$(python3 "$ROOT/scripts/tools/lint-custom-rules.py" --read-custom-lists "$CUSTOM_NAMES_FILE")"
fi

UPSTREAM_DOMAIN_NAMES=""
if [ -f "$ARTIFACT_ROOT/domain/rule-manifest.json" ]; then
  UPSTREAM_DOMAIN_NAMES="$(python3 "$ROOT/scripts/tools/lint-custom-rules.py" --manifest-names "$ARTIFACT_ROOT/domain/rule-manifest.json")"
fi

UPSTREAM_IP_NAMES="$(python3 "$ROOT/scripts/tools/lint-config.py" --dump-ip-artifacts | tr ' ' '\n')"

is_upstream_output() {
  local base="$1" sec="$2"
  if [ "$sec" = "domain" ]; then
    [ -n "$UPSTREAM_DOMAIN_NAMES" ] && grep -Fxq "$base" <<< "$UPSTREAM_DOMAIN_NAMES"
  else
    [ -n "$UPSTREAM_IP_NAMES" ] && grep -Fxq "$base" <<< "$UPSTREAM_IP_NAMES"
  fi
}

assert_no_name_conflict() {
  local base="$1" sec="$2" p
  local -a conflicts=()
  if grep -Fxq "$sec/$base" <<< "$PREVIOUS_CUSTOM_NAMES"; then return 0; fi
  if grep -Fxq "$base" <<< "$PREVIOUS_CUSTOM_NAMES" && ! is_upstream_output "$base" "$sec"; then return 0; fi
  for p in "$sec/surge/$base.list" "$sec/quanx/$base.list" "$sec/egern/$base.yaml" "$sec/sing-box/$base.srs" "$sec/mihomo/$base.mrs"; do
    if [ -e "$ARTIFACT_ROOT/$p" ]; then conflicts+=("$p"); fi
  done
  if [ ${#conflicts[@]} -gt 0 ]; then
    printf 'custom rule name conflict detected for base %q\nconflicting generated files:\n' "$base" >&2
    printf '  - %s\n' "${conflicts[@]}" >&2
    echo "rename the list to a unique name and retry: sources/custom/$sec/$base.list" >&2
    return 1
  fi
}

CUSTOM_NAMES=()
declare -A CURRENT_NAMES=()
while IFS= read -r f; do
  if [ -z "$f" ]; then continue; fi
  base="$(basename "$f" .list)"
  CUSTOM_NAMES+=("domain/$base")
  CURRENT_NAMES["domain/$base"]=1
  assert_no_name_conflict "$base" domain
done <<< "$DOMAIN_RULE_FILES"

while IFS= read -r f; do
  if [ -z "$f" ]; then continue; fi
  base="$(basename "$f" .list)"
  CUSTOM_NAMES+=("ip/$base")
  CURRENT_NAMES["ip/$base"]=1
  assert_no_name_conflict "$base" ip
done <<< "$IP_RULE_FILES"

src_ver=""
jobs=""
if [ "$TEXT_ONLY_MODE" -ne 1 ]; then
  ensure_sing_box
  if [ -n "$IP_RULE_FILES" ]; then ensure_mihomo; fi
  src_ver="$(detect_singbox_rule_set_source_version)"
  jobs="$(detect_compile_jobs)"
fi

if [ -n "$DOMAIN_RULE_FILES" ]; then
  domain_args=(custom-dir "$ROOT/sources/custom/domain" "$CANONICAL_STAGE_ROOT/domain" "$STAGE_ROOT/domain" "$TMP_DOMAIN_DIR")
  if [ "$TEXT_ONLY_MODE" -ne 1 ]; then domain_args+=(--binary-inputs); fi
  SINGBOX_RULE_SET_VERSION="${src_ver:-${SINGBOX_RULE_SET_VERSION:-}}" \
    python3 "$ROOT/scripts/tools/export-domain-rules.py" "${domain_args[@]}"
fi

if [ -n "$IP_RULE_FILES" ]; then
  ip_args=(custom-dir "$ROOT/sources/custom/ip" "$CANONICAL_STAGE_ROOT/ip" "$STAGE_ROOT/ip" "$TMP_IP_DIR")
  if [ "$TEXT_ONLY_MODE" -ne 1 ]; then ip_args+=(--binary-inputs); fi
  if [ "$SURGE_IP_APPEND_NO_RESOLVE" != "1" ]; then ip_args+=(--omit-no-resolve); fi
  SINGBOX_RULE_SET_VERSION="${src_ver:-${SINGBOX_RULE_SET_VERSION:-}}" \
    python3 "$ROOT/scripts/tools/normalize-ip-rules.py" "${ip_args[@]}"
fi

if [ "$TEXT_ONLY_MODE" -ne 1 ]; then
  if compgen -G "$TMP_DOMAIN_DIR/*.json" >/dev/null; then
    echo "Compiling domain binaries with $jobs parallel jobs..."
    compile_domain_singbox_json_dir "$TMP_DOMAIN_DIR" "$STAGE_ROOT/domain/sing-box" "$jobs"
    if compgen -G "$TMP_DOMAIN_DIR/*.mihomo.txt" >/dev/null; then
      ensure_mihomo
      compile_domain_mihomo_text_dir "$TMP_DOMAIN_DIR" "$STAGE_ROOT/domain/mihomo" "$jobs"
    fi
  fi
  if compgen -G "$TMP_IP_DIR/*.txt" >/dev/null; then
    echo "Compiling IP binaries with $jobs parallel jobs..."
    compile_ip_binary_dirs "$TMP_IP_DIR" "$STAGE_ROOT/ip/sing-box" "$STAGE_ROOT/ip/mihomo" "$jobs"
  fi
fi

_commit_one() {
  local rel="$1"
  mkdir -p "$(dirname "$ARTIFACT_ROOT/$rel")"
  if [ -f "$STAGE_ROOT/$rel" ]; then write_if_changed "$STAGE_ROOT/$rel" "$ARTIFACT_ROOT/$rel"; else rm -f "$ARTIFACT_ROOT/$rel"; fi
}

while IFS= read -r entry; do
  if [ -z "$entry" ]; then continue; fi
  if [[ "$entry" == */* ]]; then
    sec="${entry%%/*}"; base="${entry#*/}"
    if [ -n "${CURRENT_NAMES[$sec/$base]:-}" ]; then continue; fi
    for rel in "$sec/surge/$base.list" "$sec/quanx/$base.list" "$sec/egern/$base.yaml" "$sec/sing-box/$base.srs" "$sec/mihomo/$base.mrs"; do
      rm -f "$ARTIFACT_ROOT/$rel"
    done
    rm -f "$CANONICAL_STAGE_ROOT/$sec/$base.list"
  else
    base="$entry"
    for sec in domain ip; do
      if [ -n "${CURRENT_NAMES[$sec/$base]:-}" ] || is_upstream_output "$base" "$sec"; then continue; fi
      for rel in "$sec/surge/$base.list" "$sec/quanx/$base.list" "$sec/egern/$base.yaml" "$sec/sing-box/$base.srs" "$sec/mihomo/$base.mrs"; do
        rm -f "$ARTIFACT_ROOT/$rel"
      done
      rm -f "$CANONICAL_STAGE_ROOT/$sec/$base.list"
    done
  fi
done <<< "$PREVIOUS_CUSTOM_NAMES"

for spec in "domain:$DOMAIN_RULE_FILES" "ip:$IP_RULE_FILES"; do
  sec="${spec%%:*}"; files="${spec#*:}"
  while IFS= read -r f; do
    if [ -z "$f" ]; then continue; fi
    base="$(basename "$f" .list)"
    for rel in "$sec/surge/$base.list" "$sec/quanx/$base.list" "$sec/egern/$base.yaml"; do _commit_one "$rel"; done
    if [ "$TEXT_ONLY_MODE" -ne 1 ]; then
      for rel in "$sec/sing-box/$base.srs" "$sec/mihomo/$base.mrs"; do _commit_one "$rel"; done
    fi
  done <<< "$files"
done

rm -rf "$ARTIFACT_ROOT/.canonical"
cp -R "$CANONICAL_STAGE_ROOT" "$ARTIFACT_ROOT/.canonical"
python3 "$ROOT/scripts/tools/lint-custom-rules.py" --write-custom-lists "$CUSTOM_NAMES_FILE" "${CUSTOM_NAMES[@]}"
if [ "$TEXT_ONLY_MODE" -eq 1 ]; then echo "custom build done (text only)"; else echo "custom build done"; fi
