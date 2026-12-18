#!/usr/bin/env bash
# Test-only shell wrappers moved out of production scripts/lib/.

: "${ROOT:=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}"

write_if_nonempty_or_remove() {
  if [ ! -s "$1" ]; then rm -f "$1" "$2"; else write_if_changed "$1" "$2"; fi
}

normalize_custom_domain_source() { python3 "$ROOT/scripts/tools/export-domain-rules.py" normalize-classical "$1" "$2"; }
render_surge_domain_ruleset_from_rules() { python3 "$ROOT/scripts/tools/export-domain-rules.py" surge-list "$1" "$2"; }
render_quanx_domain_ruleset_from_rules() { python3 "$ROOT/scripts/tools/export-domain-rules.py" quanx-list "$1" "$2" "$3"; }
render_egern_domain_ruleset_from_rules() { python3 "$ROOT/scripts/tools/export-domain-rules.py" egern-yaml "$1" "$2"; }
build_domain_json_from_rules() { python3 "$ROOT/scripts/tools/export-domain-rules.py" singbox-json "$1" "$2"; }
build_mihomo_domain_text_from_rules() { python3 "$ROOT/scripts/tools/export-domain-rules.py" mihomo-text "$1" "$2"; }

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
  if [ "${SURGE_IP_APPEND_NO_RESOLVE:-1}" != "1" ]; then args+=(--omit-no-resolve); fi
  python3 "$ROOT/scripts/tools/normalize-ip-rules.py" "${args[@]}"
}

render_ip_plain_to_quanx_list() {
  python3 "$ROOT/scripts/tools/normalize-ip-rules.py" render-classical quanx "$1" "$2" --policy-tag "$3"
}

render_ip_plain_to_egern_yaml() { python3 "$ROOT/scripts/tools/normalize-ip-rules.py" render-egern "$1" "$2"; }
build_ip_json_from_plain() { python3 "$ROOT/scripts/tools/normalize-ip-rules.py" singbox-json "$1" "$2"; }
