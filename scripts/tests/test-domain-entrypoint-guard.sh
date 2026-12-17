#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

# shellcheck source=scripts/lib/rules.sh
source "$ROOT/scripts/lib/rules.sh"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

TRACE_TEST="$TMP_DIR/test.trace"
TRACE_BUILD="$TMP_DIR/build.trace"

required_wrapper_commands=(
  normalize-classical
  surge-list
  quanx-list
  egern-yaml
  text-platform-dirs
)

required_individual_build_commands=(
  normalize-classical
  surge-list
  quanx-list
  egern-yaml
)

assert_trace_contains() {
  local trace_file="$1"
  local command="$2"
  local label="$3"

  if ! grep -Fxq "$command" "$trace_file"; then
    echo "test failed: $label missing traced command '$command'" >&2
    echo "trace contents:" >&2
    cat "$trace_file" >&2
    exit 1
  fi
}

assert_wrapper_calls_cli() {
  local function_name="$1"
  local expected_subcommand="$2"
  local body_file="$TMP_DIR/${function_name}.body"

  awk -v fn="$function_name" '
    $0 ~ ("^" fn "\\(\\) \\{") { capture = 1; print; next }
    capture {
      print
      if ($0 == "}") {
        exit
      }
    }
  ' "$ROOT/scripts/lib/rules.sh" > "$body_file"

  if ! grep -Fq "$expected_subcommand" "$body_file"; then
    echo "test failed: $function_name does not call expected CLI subcommand '$expected_subcommand'" >&2
    cat "$body_file" >&2
    exit 1
  fi

  if grep -Fq "<<'PY'" "$body_file"; then
    echo "test failed: $function_name still contains inline Python" >&2
    cat "$body_file" >&2
    exit 1
  fi
}

FIXTURE_MIXED="$ROOT/scripts/tests/fixtures/domain/input/mixed.list"
mkdir -p "$TMP_DIR/wrapper-input" "$TMP_DIR/wrapper-out/surge" "$TMP_DIR/wrapper-out/quanx" "$TMP_DIR/wrapper-out/egern"

RULES_TRACE_DOMAIN_CLI_FILE="$TRACE_TEST" \
  normalize_custom_domain_source "$FIXTURE_MIXED" "$TMP_DIR/wrapper-input/mixed.list"
RULES_TRACE_DOMAIN_CLI_FILE="$TRACE_TEST" \
  render_surge_domain_ruleset_from_rules "$TMP_DIR/wrapper-input/mixed.list" "$TMP_DIR/mixed.surge.list" 2>/dev/null
RULES_TRACE_DOMAIN_CLI_FILE="$TRACE_TEST" \
  render_quanx_domain_ruleset_from_rules "$TMP_DIR/wrapper-input/mixed.list" "$TMP_DIR/mixed.quanx.list" mixed 2>/dev/null
RULES_TRACE_DOMAIN_CLI_FILE="$TRACE_TEST" \
  render_egern_domain_ruleset_from_rules "$TMP_DIR/wrapper-input/mixed.list" "$TMP_DIR/mixed.egern.yaml"
RULES_TRACE_DOMAIN_CLI_FILE="$TRACE_TEST" \
  render_domain_rule_dir_to_text_platform_dirs \
    "$TMP_DIR/wrapper-input" \
    "$TMP_DIR/wrapper-out/surge" \
    "$TMP_DIR/wrapper-out/quanx" \
    "$TMP_DIR/wrapper-out/egern"

for command in "${required_wrapper_commands[@]}"; do
  assert_trace_contains "$TRACE_TEST" "$command" "rules.sh wrappers"
done

RULES_TRACE_DOMAIN_CLI_FILE="$TRACE_BUILD" \
  RULES_ARTIFACT_ROOT="$TMP_DIR/output" \
  RULES_BUILD_CUSTOM_TEXT_ONLY=1 \
  ./scripts/commands/build-custom-rules.sh >/dev/null

if ! grep -Fxq "custom-dir" "$TRACE_BUILD"; then
  for command in "${required_individual_build_commands[@]}"; do
    assert_trace_contains "$TRACE_BUILD" "$command" "build-custom"
  done
fi

assert_wrapper_calls_cli "normalize_custom_domain_source" "normalize-classical"
assert_wrapper_calls_cli "render_surge_domain_ruleset_from_rules" "surge-list"
assert_wrapper_calls_cli "render_quanx_domain_ruleset_from_rules" "quanx-list"
assert_wrapper_calls_cli "render_egern_domain_ruleset_from_rules" "egern-yaml"
assert_wrapper_calls_cli "render_domain_rule_dir_to_text_platform_dirs" "text-platform-dirs"

lint_invocation="\"\$ROOT/scripts/commands/lint-custom-rules.sh\""
tmp_setup="mkdir -p \"\$TMP_PARENT_DIR\""
lint_line="$(grep -nF "$lint_invocation" "$ROOT/scripts/commands/build-custom-rules.sh" | cut -d: -f1)"
tmp_line="$(grep -nF "$tmp_setup" "$ROOT/scripts/commands/build-custom-rules.sh" | cut -d: -f1)"
setup_line="$(grep -nF 'setup_tool_cache' "$ROOT/scripts/commands/build-custom-rules.sh" | cut -d: -f1)"
if [ -z "$lint_line" ] || [ -z "$tmp_line" ] || [ -z "$setup_line" ] \
  || [ "$lint_line" -ge "$tmp_line" ] || [ "$lint_line" -ge "$setup_line" ]; then
  echo "test failed: build-custom must lint strict custom sources before staging or tool setup" >&2
  exit 1
fi

echo "domain entrypoint guard passed"
