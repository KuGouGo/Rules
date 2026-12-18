#!/usr/bin/env bash

: "${ROOT:=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
: "${BIN_DIR:=$ROOT/.bin}"

SING_BOX_VERSION="1.14.9"
SING_BOX_SHA256_LINUX_AMD64="24cadd90f6907ea0c5786a7dd61a3bfc1aa6b6fd0c4455fcf8737b57f6018f33"
SING_BOX_SHA256_LINUX_ARM64="4b5430e10694163a03abe0781213a4e1d9120394c21b65edcd6337d1b3a0d505"
SING_BOX_SHA256_DARWIN_AMD64="fd04b6a862e146e63d0669d2f94d390e128023a6a0290f25a16f243457d1a4c6"
SING_BOX_SHA256_DARWIN_ARM64="eabde74438348b7e4566515eb76a7b575578fd38578189ecbd98586e50c462b5"
MIHOMO_VERSION="1.19.35"
MIHOMO_SHA256_LINUX_AMD64="798912cbd19709af3851cfa774870c60750f6475d78dbf3379b56c68cd81ed6f"
MIHOMO_SHA256_LINUX_ARM64="c905e5b269be631c0b0335ea23e26693d168f01ffc6bedcd818f6e7fa86fcf94"
MIHOMO_SHA256_DARWIN_AMD64="59d6ff6d2e9d38ea5716e430edb400c3492eafb4e9e3eda6b3d933dd5f6f6147"
MIHOMO_SHA256_DARWIN_ARM64="82964a173f0c8741e22cf361dd9b78da1e8840c02ec0a1af6b5aa849a684aed7"

export GIT_HTTP_LOW_SPEED_LIMIT=${GIT_HTTP_LOW_SPEED_LIMIT:-1000}
export GIT_HTTP_LOW_SPEED_TIME=${GIT_HTTP_LOW_SPEED_TIME:-60}

setup_tool_cache() {
  mkdir -p "$BIN_DIR"
  case ":$PATH:" in *":$BIN_DIR:"*) ;; *) export PATH="$BIN_DIR:$PATH" ;; esac
}

write_if_changed() {
  if [ -f "$2" ] && cmp -s "$1" "$2"; then rm -f "$1"; else mv "$1" "$2"; fi
}

write_if_nonempty_or_remove() {
  if [ ! -s "$1" ]; then rm -f "$1" "$2"; else write_if_changed "$1" "$2"; fi
}

list_files_by_extension() {
  if [ -d "$1" ]; then find "$1" -maxdepth 1 -type f -name "*.${2}" | sort; fi
}

list_rule_files() { list_files_by_extension "$1" list; }

detect_os() {
  local raw
  raw="$(uname -s)"
  case "$raw" in MINGW*|MSYS*|CYGWIN*) printf 'windows' ;; *) printf '%s' "$raw" | tr '[:upper:]' '[:lower:]' ;; esac
}

detect_arch() {
  local arch
  arch="$(uname -m)"
  case "$arch" in
    x86_64) printf 'amd64' ;;
    arm64|aarch64) printf 'arm64' ;;
    *) echo "unsupported architecture: $arch" >&2; return 1 ;;
  esac
}

require_non_windows_shell() {
  local os
  os="$(detect_os)"
  if [ "$os" = "windows" ]; then
    echo "local Windows builds are not supported; use GitHub Actions or a non-Windows shell environment" >&2
    return 1
  fi
  printf '%s' "$os"
}

download_file() {
  local out_dir tmp
  out_dir="$(dirname "$2")"
  mkdir -p "$out_dir"
  tmp="$(mktemp "${out_dir}/.download.$(basename "$2").XXXXXX")"
  if curl --retry 3 --retry-all-errors --connect-timeout 20 --max-time 300 -fL "$1" -o "$tmp"; then
    mv "$tmp" "$2"
  else
    rm -f "$tmp"
    return 1
  fi
}

download_files_parallel() {
  if [ $(( $# % 3 )) -ne 0 ]; then echo "parallel download expects groups of: label url output" >&2; return 2; fi
  local log_dir="${RULES_DOWNLOAD_LOG_DIR:-${WORK_TMP_DIR:-}}"
  if [ -z "$log_dir" ]; then echo "parallel download log directory is not configured" >&2; return 2; fi
  mkdir -p "$log_dir"
  local -a labels=() outputs=() pids=() logs=()
  local i=0 failed=0
  while [ "$#" -gt 0 ]; do
    labels+=("$1")
    outputs+=("$3")
    logs+=("$log_dir/download-${i}.log")
    download_file "$2" "$3" >"$log_dir/download-${i}.log" 2>&1 &
    pids+=("$!")
    i=$((i + 1))
    shift 3
  done
  for i in "${!labels[@]}"; do
    if wait "${pids[$i]}"; then
      cat "${logs[$i]}"
    else
      cat "${logs[$i]}" >&2
      rm -f "${outputs[$i]}"
      echo "required download failed: ${labels[$i]}" >&2
      failed=1
    fi
    rm -f "${logs[$i]}"
  done
  [ "$failed" -eq 0 ]
}

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d ' ' -f 1
  else
    python3 -c 'import hashlib,sys; h=hashlib.sha256(); f=open(sys.argv[1],"rb"); [h.update(c) for c in iter(lambda:f.read(65536),b"")]; f.close(); print(h.hexdigest())' "$1"
  fi
}

tool_version_probe() {
  local out
  case "$1" in
    sing-box) out="$("$2" version 2>&1)" || return 1 ;;
    mihomo) out="$("$2" -v 2>&1)" || return 1 ;;
    *) return 1 ;;
  esac
  printf '%s' "${out%%$'\n'*}"
}

probe_matches_version() {
  case "$1" in
    sing-box) [[ "$2" == *"sing-box version ${3}"* ]] ;;
    mihomo) [[ "$2" == *"Mihomo Meta v${3}"* || "$2" == *"mihomo v${3}"* ]] ;;
    *) return 1 ;;
  esac
}

tool_is_ready() {
  local bin="$BIN_DIR/$1" sidecar="$BIN_DIR/$1.sha256" expected actual
  [ -x "$bin" ] && [ -f "$sidecar" ] || return 1
  expected="$(tr -d '[:space:]' < "$sidecar")"
  [ -n "$expected" ] || return 1
  actual="$(sha256_file "$bin")" || return 1
  [ "$actual" = "$expected" ] || return 1
  probe_matches_version "$1" "$(tool_version_probe "$1" "$bin")" "$2"
}

expected_tool_sha256() {
  local tool="$1" platform="$2" digest=""
  case "${tool}:${platform}" in
    sing-box:linux-amd64) digest="$SING_BOX_SHA256_LINUX_AMD64" ;;
    sing-box:linux-arm64) digest="$SING_BOX_SHA256_LINUX_ARM64" ;;
    sing-box:darwin-amd64) digest="$SING_BOX_SHA256_DARWIN_AMD64" ;;
    sing-box:darwin-arm64) digest="$SING_BOX_SHA256_DARWIN_ARM64" ;;
    mihomo:linux-amd64) digest="$MIHOMO_SHA256_LINUX_AMD64" ;;
    mihomo:linux-arm64) digest="$MIHOMO_SHA256_LINUX_ARM64" ;;
    mihomo:darwin-amd64) digest="$MIHOMO_SHA256_DARWIN_AMD64" ;;
    mihomo:darwin-arm64) digest="$MIHOMO_SHA256_DARWIN_ARM64" ;;
    *)
      echo "no pinned SHA-256 digest for $tool on $platform" >&2
      return 1
      ;;
  esac
  if [ -z "$digest" ]; then
    echo "empty pinned SHA-256 digest for $tool on $platform" >&2
    return 1
  fi
  printf '%s' "$digest"
}

ensure_tool() {
  local tool="$1" version="$2" repo="$3" pattern="$4" fmt="$5"
  local os arch platform asset archive temp_bin pkg="" probe expected_sha actual_sha
  setup_tool_cache
  os="$(require_non_windows_shell)"
  case "$os" in
    linux|darwin) ;;
    *) echo "binary tools only ship linux and darwin assets: $tool on $os is unsupported" >&2; return 1 ;;
  esac
  arch="$(detect_arch)"
  platform="${os}-${arch}"
  if tool_is_ready "$tool" "$version"; then return 0; fi
  asset="${pattern//\{version\}/$version}"
  asset="${asset//\{platform\}/$platform}"
  archive="$BIN_DIR/$tool.download.$fmt"
  temp_bin="$BIN_DIR/$tool.download"
  discard_dl() { rm -f "$temp_bin" "$archive"; if [ -n "$pkg" ]; then rm -rf "${BIN_DIR:?}/$pkg"; fi; }
  if ! download_file "https://github.com/${repo}/releases/download/v${version}/${asset}" "$archive"; then discard_dl; return 1; fi
  if ! expected_sha="$(expected_tool_sha256 "$tool" "$platform")"; then discard_dl; return 1; fi
  if ! actual_sha="$(sha256_file "$archive")"; then discard_dl; return 1; fi
  if [ "$actual_sha" != "$expected_sha" ]; then
    echo "SHA-256 mismatch for $tool ($asset): expected $expected_sha, got $actual_sha" >&2
    discard_dl
    return 1
  fi
  if [ "$fmt" = "tar.gz" ]; then
    pkg="${tool}-${version}-${platform}"
    rm -rf "${BIN_DIR:?}/$pkg"
    tar -xzf "$archive" -C "$BIN_DIR"
    mv "$BIN_DIR/$pkg/$tool" "$temp_bin"
  else
    gzip -dc "$archive" > "$temp_bin"
  fi
  chmod +x "$temp_bin"
  probe="$(tool_version_probe "$tool" "$temp_bin")"
  if ! probe_matches_version "$tool" "$probe" "$version"; then echo "unexpected $tool version probe: $probe" >&2; discard_dl; return 1; fi
  mv -f "$temp_bin" "$BIN_DIR/$tool"
  sha256_file "$BIN_DIR/$tool" > "$BIN_DIR/$tool.sha256.tmp"
  mv -f "$BIN_DIR/$tool.sha256.tmp" "$BIN_DIR/$tool.sha256"
  discard_dl
}

ensure_sing_box() { ensure_tool sing-box "$SING_BOX_VERSION" SagerNet/sing-box 'sing-box-{version}-{platform}.tar.gz' tar.gz; }
ensure_mihomo() {
  local pat='mihomo-{platform}-compatible-v{version}.gz'
  if [ "$(detect_arch)" = "arm64" ]; then pat='mihomo-{platform}-v{version}.gz'; fi
  ensure_tool mihomo "$MIHOMO_VERSION" MetaCubeX/mihomo "$pat" gz
}
