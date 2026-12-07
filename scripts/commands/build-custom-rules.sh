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

# shellcheck source=/dev/null
source "$ROOT/scripts/lib/common.sh"
# shellcheck source=/dev/null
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
  PREVIOUS_CUSTOM_NAMES="$(python3 -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1]))))' "$CUSTOM_NAMES_FILE")"
fi

assert_no_name_conflict() {
  local base="$1" sec="$2" p
  local -a conflicts=()
  if grep -Fxq "$base" <<< "$PREVIOUS_CUSTOM_NAMES"; then return 0; fi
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
  base="$(basename "$f" .list)"; CUSTOM_NAMES+=("$base"); CURRENT_NAMES["$base"]=1
  assert_no_name_conflict "$base" domain
  plain="$TMP_DOMAIN_DIR/$base.list"
  normalize_custom_domain_source "$f" "$plain"
  awk -F, -v n="$base" '$1=="DOMAIN"{d++}$1=="DOMAIN-SUFFIX"{s++}$1=="DOMAIN-KEYWORD"{k++}$1=="DOMAIN-REGEX"{r++}END{printf "Building domain rules for %s: %d rules (DOMAIN=%d, SUFFIX=%d, KEYWORD=%d, REGEX=%d)\n",n,d+s+k+r,d+0,s+0,k+0,r+0}' "$plain"
  cp "$plain" "$CANONICAL_STAGE_ROOT/domain/$base.list"
  render_surge_domain_ruleset_from_rules "$plain" "$TMP_DOMAIN_DIR/$base.surge.tmp"
  render_quanx_domain_ruleset_from_rules "$plain" "$TMP_DOMAIN_DIR/$base.quanx.tmp" "$base"
  render_egern_domain_ruleset_from_rules "$plain" "$TMP_DOMAIN_DIR/$base.egern.tmp"
  write_if_nonempty_or_remove "$TMP_DOMAIN_DIR/$base.surge.tmp" "$STAGE_ROOT/domain/surge/$base.list"
  write_if_nonempty_or_remove "$TMP_DOMAIN_DIR/$base.quanx.tmp" "$STAGE_ROOT/domain/quanx/$base.list"
  write_if_nonempty_or_remove "$TMP_DOMAIN_DIR/$base.egern.tmp" "$STAGE_ROOT/domain/egern/$base.yaml"
done <<< "$DOMAIN_RULE_FILES"

while IFS= read -r f; do
  if [ -z "$f" ]; then continue; fi
  base="$(basename "$f" .list)"; CUSTOM_NAMES+=("$base"); CURRENT_NAMES["$base"]=1
  assert_no_name_conflict "$base" ip
  plain="$TMP_IP_DIR/$base.txt"
  normalize_ip_rule_source "$f" "$TMP_IP_DIR/$base.surge.tmp" "$plain"
  awk -v n="$base" '!/^[[:space:]]*(#|$)/{if(/:/)v6++;else v4++}END{printf "Building IP rules for %s: %d CIDRs (IPv4=%d, IPv6=%d)\n",n,v4+v6,v4+0,v6+0}' "$plain"
  render_ip_plain_to_quanx_list "$plain" "$TMP_IP_DIR/$base.quanx.tmp" "$base"
  render_ip_plain_to_egern_yaml "$plain" "$TMP_IP_DIR/$base.egern.tmp"
  write_if_nonempty_or_remove "$TMP_IP_DIR/$base.surge.tmp" "$STAGE_ROOT/ip/surge/$base.list"
  write_if_nonempty_or_remove "$TMP_IP_DIR/$base.quanx.tmp" "$STAGE_ROOT/ip/quanx/$base.list"
  write_if_nonempty_or_remove "$TMP_IP_DIR/$base.egern.tmp" "$STAGE_ROOT/ip/egern/$base.yaml"
  render_ip_plain_to_canonical_list "$plain" "$CANONICAL_STAGE_ROOT/ip/$base.list"
done <<< "$IP_RULE_FILES"

if [ "$TEXT_ONLY_MODE" -ne 1 ]; then
  ensure_sing_box
  if [ -n "$IP_RULE_FILES" ]; then ensure_mihomo; fi
  src_ver="$(detect_singbox_rule_set_source_version)"
  jobs="$(detect_compile_jobs)"
  for plain in "$TMP_DOMAIN_DIR"/*.list; do
    if [ ! -f "$plain" ]; then continue; fi
    base="$(basename "$plain" .list)"
    SINGBOX_RULE_SET_VERSION="$src_ver" build_domain_json_from_rules "$plain" "$TMP_DOMAIN_DIR/$base.json"
    build_mihomo_domain_text_from_rules "$plain" "$TMP_DOMAIN_DIR/$base.mihomo.txt"
    if [ ! -s "$TMP_DOMAIN_DIR/$base.mihomo.txt" ]; then
      echo "custom domain list $base has no DOMAIN/DOMAIN-SUFFIX entries; skip mihomo mrs" >&2
      rm -f "$STAGE_ROOT/domain/mihomo/$base.mrs" "$TMP_DOMAIN_DIR/$base.mihomo.txt"
    fi
  done
  for plain in "$TMP_IP_DIR"/*.txt; do
    if [ ! -f "$plain" ]; then continue; fi
    SINGBOX_RULE_SET_VERSION="$src_ver" build_ip_json_from_plain "$plain" "$TMP_IP_DIR/$(basename "$plain" .txt).json"
  done
  if compgen -G "$TMP_DOMAIN_DIR/*.list" >/dev/null; then
    echo "Compiling domain binaries with $jobs parallel jobs..."
    compile_domain_singbox_json_dir "$TMP_DOMAIN_DIR" "$STAGE_ROOT/domain/sing-box" "$jobs"
    ensure_mihomo
    compile_domain_mihomo_text_dir "$TMP_DOMAIN_DIR" "$STAGE_ROOT/domain/mihomo" "$jobs"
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

while IFS= read -r base; do
  if [ -z "$base" ] || [ -n "${CURRENT_NAMES[$base]:-}" ]; then continue; fi
  for sec in domain ip; do
    for rel in "$sec/surge/$base.list" "$sec/quanx/$base.list" "$sec/egern/$base.yaml" "$sec/sing-box/$base.srs" "$sec/mihomo/$base.mrs"; do _commit_one "$rel"; done
  done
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
python3 -c 'import json,os,sys,tempfile; p=sys.argv[1]; os.makedirs(os.path.dirname(p),exist_ok=True); f=tempfile.NamedTemporaryFile("w",encoding="utf-8",dir=os.path.dirname(p),delete=False); f.write(json.dumps(sorted(sys.argv[2:]),indent=2)+"\n"); f.close(); os.replace(f.name,p)' "$CUSTOM_NAMES_FILE" "${CUSTOM_NAMES[@]}"
if [ "$TEXT_ONLY_MODE" -eq 1 ]; then echo "custom build done (text only)"; else echo "custom build done"; fi
