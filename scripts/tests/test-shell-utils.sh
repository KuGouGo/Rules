#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

# shellcheck source=scripts/lib/common.sh
source "$ROOT/scripts/lib/common.sh"
# shellcheck source=scripts/tests/lib/test-helpers.sh
source "$ROOT/scripts/tests/lib/test-helpers.sh"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

assert_equals() {
  local expected="$1"
  local actual="$2"
  local label="$3"

  if [ "$expected" != "$actual" ]; then
    echo "test failed: $label" >&2
    echo "expected: $expected" >&2
    echo "actual:   $actual" >&2
    exit 1
  fi
}

assert_file_content() {
  local file="$1"
  local expected="$2"
  local actual
  actual="$(cat "$file")"
  assert_equals "$expected" "$actual" "$file content"
}

test_list_rule_files_sorts_lists_only() {
  mkdir -p "$TMP_DIR/rules"
  touch "$TMP_DIR/rules/z.list" "$TMP_DIR/rules/a.list" "$TMP_DIR/rules/ignore.txt"
  mkdir -p "$TMP_DIR/rules/nested.list"

  local actual expected
  actual="$(list_rule_files "$TMP_DIR/rules")"
  expected="$TMP_DIR/rules/a.list
$TMP_DIR/rules/z.list"

  assert_equals "$expected" "$actual" "list_rule_files returns sorted .list files only"
}

test_list_rule_files_missing_dir_is_empty() {
  local actual
  actual="$(list_rule_files "$TMP_DIR/missing")"
  assert_equals "" "$actual" "list_rule_files missing directory is empty"
}

test_write_if_changed_replaces_different_file() {
  printf 'old\n' > "$TMP_DIR/dst"
  printf 'new\n' > "$TMP_DIR/src"

  write_if_changed "$TMP_DIR/src" "$TMP_DIR/dst"

  assert_file_content "$TMP_DIR/dst" "new"
  if [ -e "$TMP_DIR/src" ]; then
    echo "test failed: write_if_changed should move changed source" >&2
    exit 1
  fi
}

test_write_if_changed_removes_identical_source() {
  printf 'same\n' > "$TMP_DIR/dst"
  printf 'same\n' > "$TMP_DIR/src"

  write_if_changed "$TMP_DIR/src" "$TMP_DIR/dst"

  assert_file_content "$TMP_DIR/dst" "same"
  if [ -e "$TMP_DIR/src" ]; then
    echo "test failed: write_if_changed should remove identical source" >&2
    exit 1
  fi
}

test_write_if_nonempty_or_remove_moves_nonempty_source() {
  printf 'old\n' > "$TMP_DIR/nonempty-dst"
  printf 'new\n' > "$TMP_DIR/nonempty-src"

  write_if_nonempty_or_remove "$TMP_DIR/nonempty-src" "$TMP_DIR/nonempty-dst"

  assert_file_content "$TMP_DIR/nonempty-dst" "new"
  if [ -e "$TMP_DIR/nonempty-src" ]; then
    echo "test failed: nonempty source should be moved" >&2
    exit 1
  fi
}

test_write_if_nonempty_or_remove_deletes_empty_output_and_stale_target() {
  printf 'stale\n' > "$TMP_DIR/empty-dst"
  : > "$TMP_DIR/empty-src"

  write_if_nonempty_or_remove "$TMP_DIR/empty-src" "$TMP_DIR/empty-dst"

  if [ -e "$TMP_DIR/empty-src" ] || [ -e "$TMP_DIR/empty-dst" ]; then
    echo "test failed: empty source and stale target should be removed" >&2
    exit 1
  fi
}

test_common_source_has_no_tool_cache_side_effects() {
  local probe_root="$TMP_DIR/source_probe"
  local probe_output
  mkdir -p "$probe_root"

  probe_output="$(
    ROOT="$probe_root" \
    BIN_DIR="$probe_root/.bin" \
    ORIGINAL_PATH="$PATH" \
    bash -c 'set -euo pipefail; source scripts/lib/common.sh; [ ! -e "$BIN_DIR" ]; printf "bin=%s\npath=%s\n" "$([ -e "$BIN_DIR" ] && printf exists || printf missing)" "$([ "$PATH" = "$ORIGINAL_PATH" ] && printf unchanged || printf changed)"'
  )"

  assert_equals "bin=missing
path=unchanged" "$probe_output" "sourcing common.sh has no tool-cache side effects"
}

test_setup_tool_cache_creates_bin_and_updates_path_once() {
  local probe_root="$TMP_DIR/setup_probe"
  local probe_output
  mkdir -p "$probe_root"

  probe_output="$(
    ROOT="$probe_root" \
    BIN_DIR="$probe_root/.bin" \
    bash -c 'set -euo pipefail; source scripts/lib/common.sh; setup_tool_cache; setup_tool_cache; case ":$PATH:" in *":$BIN_DIR:$BIN_DIR:"*) path=duplicated ;; *":$BIN_DIR:"*) path=present ;; *) path=missing ;; esac; printf "bin=%s\npath=%s\n" "$([ -d "$BIN_DIR" ] && printf exists || printf missing)" "$path"'
  )"

  assert_equals "bin=exists
path=present" "$probe_output" "setup_tool_cache is explicit and idempotent"
}

test_sha256_file_uses_python_fallback_without_sha256sum() {
  local fallback_path="$TMP_DIR/no-sha256sum"
  local input_file="$TMP_DIR/empty"
  local actual

  mkdir -p "$fallback_path"
  ln -s "$(command -v python3)" "$fallback_path/python3"
  : > "$input_file"

  actual="$(PATH="$fallback_path" sha256_file "$input_file")"
  assert_equals \
    "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855" \
    "$actual" \
    "sha256_file Python fallback"
}

test_parallel_downloads_preserve_failure_semantics() {
  local download_root="$TMP_DIR/parallel-downloads"
  local ready_dir="$download_root/ready"
  mkdir -p "$ready_dir"

  download_file() {
    local url="$1"
    local output="$2"
    local name="${url##*/}"
    touch "$ready_dir/$name"
    local attempts=0
    while [ "$(find "$ready_dir" -type f | wc -l | tr -d ' ')" -lt 3 ]; do
      attempts=$((attempts + 1))
      if [ "$attempts" -gt 100 ]; then
        echo "downloads did not start concurrently" >&2
        return 1
      fi
      sleep 0.01
    done
    if [ "$name" = "required-fail" ]; then
      return 1
    fi
    printf '%s\n' "$name" > "$output"
  }

  RULES_DOWNLOAD_LOG_DIR="$download_root/logs" download_files_parallel \
    one mock://one "$download_root/one.out" \
    two mock://two "$download_root/two.out" \
    three mock://three "$download_root/three.out"
  assert_file_content "$download_root/one.out" "one"
  assert_file_content "$download_root/two.out" "two"
  assert_file_content "$download_root/three.out" "three"

  find "$ready_dir" -type f -delete
  if RULES_DOWNLOAD_LOG_DIR="$download_root/logs" download_files_parallel \
    one mock://one "$download_root/one.out" \
    two mock://two "$download_root/two.out" \
    required-fail mock://required-fail "$download_root/required.out"; then
    echo "test failed: required parallel download failure should fail the batch" >&2
    exit 1
  fi
  if [ -e "$download_root/required.out" ]; then
    echo "test failed: failed required download output should be removed" >&2
    exit 1
  fi
}

test_expected_tool_sha256_covers_all_supported_platforms() {
  local tool platform digest
  for tool in sing-box mihomo; do
    for platform in linux-amd64 linux-arm64 darwin-amd64 darwin-arm64; do
      digest="$(expected_tool_sha256 "$tool" "$platform")"
      if [[ ! "$digest" =~ ^[0-9a-f]{64}$ ]]; then
        echo "test failed: invalid SHA-256 digest for ${tool}:${platform}: ${digest}" >&2
        exit 1
      fi
    done
  done

  if expected_tool_sha256 sing-box freebsd-amd64 >/dev/null 2>&1; then
    echo "test failed: unknown platform should fail expected_tool_sha256" >&2
    exit 1
  fi
  if expected_tool_sha256 unknown linux-amd64 >/dev/null 2>&1; then
    echo "test failed: unknown tool should fail expected_tool_sha256" >&2
    exit 1
  fi
  if ( SING_BOX_SHA256_LINUX_AMD64="" expected_tool_sha256 sing-box linux-amd64 >/dev/null 2>&1 ); then
    echo "test failed: empty pinned digest should fail expected_tool_sha256" >&2
    exit 1
  fi
}

test_ensure_tool_rejects_sha256_mismatch_before_extract_or_exec() {
  local test_root="$TMP_DIR/ensure-tool-mismatch"
  local test_bin="$test_root/.bin"
  local sentinel="$test_root/extracted"
  local err_file="$test_root/stderr.log"
  mkdir -p "$test_root"

  if (
    BIN_DIR="$test_bin"
    require_non_windows_shell() { printf 'darwin'; }
    detect_arch() { printf 'arm64'; }
    download_file() { printf 'tampered-archive-bytes\n' > "$2"; }
    tar() { touch "$sentinel"; return 1; }
    gzip() { touch "$sentinel"; return 1; }
    chmod() { touch "$sentinel"; return 1; }
    ensure_sing_box
  ) 2>"$err_file"; then
    echo "test failed: ensure_sing_box should reject mismatched SHA-256" >&2
    exit 1
  fi

  if ! grep -q "SHA-256 mismatch for sing-box" "$err_file"; then
    echo "test failed: expected SHA-256 mismatch diagnostic, got: $(cat "$err_file")" >&2
    exit 1
  fi
  if [ -e "$sentinel" ]; then
    echo "test failed: ensure_tool must reject mismatch before tar/gzip/chmod" >&2
    exit 1
  fi
  if [ -n "$(find "$test_bin" -mindepth 1 -maxdepth 1 2>/dev/null)" ]; then
    echo "test failed: ensure_tool left temporary files behind in $test_bin" >&2
    exit 1
  fi

  if (
    BIN_DIR="$test_bin"
    require_non_windows_shell() { printf 'linux'; }
    detect_arch() { printf 'amd64'; }
    download_file() { printf 'tampered-mihomo-bytes\n' > "$2"; }
    tar() { touch "$sentinel"; return 1; }
    gzip() { touch "$sentinel"; return 1; }
    chmod() { touch "$sentinel"; return 1; }
    ensure_mihomo
  ) 2>"$err_file"; then
    echo "test failed: ensure_mihomo should reject mismatched SHA-256" >&2
    exit 1
  fi

  if ! grep -q "SHA-256 mismatch for mihomo" "$err_file"; then
    echo "test failed: expected SHA-256 mismatch diagnostic for mihomo, got: $(cat "$err_file")" >&2
    exit 1
  fi
  if [ -e "$sentinel" ]; then
    echo "test failed: ensure_mihomo must reject mismatch before gzip/chmod" >&2
    exit 1
  fi
  if [ -n "$(find "$test_bin" -mindepth 1 -maxdepth 1 2>/dev/null)" ]; then
    echo "test failed: ensure_mihomo left temporary files behind in $test_bin" >&2
    exit 1
  fi
}

test_tool_is_ready_verifies_sidecar_sha256() {
  local test_bin="$TMP_DIR/tool-ready-bin"
  mkdir -p "$test_bin"
  cat > "$test_bin/sing-box" <<'EOF'
#!/usr/bin/env bash
echo "sing-box version 1.14.9"
EOF
  chmod +x "$test_bin/sing-box"

  if ( BIN_DIR="$test_bin" tool_is_ready sing-box 1.14.9 ); then
    echo "test failed: tool_is_ready should fail without .sha256 sidecar" >&2
    exit 1
  fi

  sha256_file "$test_bin/sing-box" > "$test_bin/sing-box.sha256"
  if ! ( BIN_DIR="$test_bin" tool_is_ready sing-box 1.14.9 ); then
    echo "test failed: tool_is_ready should succeed with matching .sha256 sidecar" >&2
    exit 1
  fi

  printf '0000000000000000000000000000000000000000000000000000000000000000\n' > "$test_bin/sing-box.sha256"
  if ( BIN_DIR="$test_bin" tool_is_ready sing-box 1.14.9 ); then
    echo "test failed: tool_is_ready should fail on mismatched .sha256 sidecar" >&2
    exit 1
  fi
}

test_list_rule_files_sorts_lists_only
test_list_rule_files_missing_dir_is_empty
test_write_if_changed_replaces_different_file
test_write_if_changed_removes_identical_source
test_write_if_nonempty_or_remove_moves_nonempty_source
test_write_if_nonempty_or_remove_deletes_empty_output_and_stale_target
test_common_source_has_no_tool_cache_side_effects
test_setup_tool_cache_creates_bin_and_updates_path_once
test_sha256_file_uses_python_fallback_without_sha256sum
test_parallel_downloads_preserve_failure_semantics
test_expected_tool_sha256_covers_all_supported_platforms
test_ensure_tool_rejects_sha256_mismatch_before_extract_or_exec
test_tool_is_ready_verifies_sidecar_sha256

echo "shell utility tests passed"
