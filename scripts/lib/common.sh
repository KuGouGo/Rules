#!/usr/bin/env bash

: "${ROOT:=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
: "${BIN_DIR:=$ROOT/.bin}"

SING_BOX_VERSION="1.14.8"
MIHOMO_VERSION="1.19.34"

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

tool_is_ready() { [ -x "$BIN_DIR/$1" ] && probe_matches_version "$1" "$(tool_version_probe "$1" "$BIN_DIR/$1")" "$2"; }

ensure_tool() {
  local tool="$1" version="$2" repo="$3" pattern="$4" fmt="$5"
  local os arch platform asset archive temp_bin pkg="" probe
  setup_tool_cache
  os="$(require_non_windows_shell)"
  if [ "$os" != "linux" ]; then echo "binary tools only ship linux assets: $tool on $os is unsupported" >&2; return 1; fi
  arch="$(detect_arch)"
  platform="${os}-${arch}"
  if tool_is_ready "$tool" "$version"; then return 0; fi
  asset="${pattern//\{version\}/$version}"
  asset="${asset//\{platform\}/$platform}"
  archive="$BIN_DIR/$tool.download.$fmt"
  temp_bin="$BIN_DIR/$tool.download"
  discard_dl() { rm -f "$temp_bin" "$archive"; if [ -n "$pkg" ]; then rm -rf "${BIN_DIR:?}/$pkg"; fi; }
  if ! download_file "https://github.com/${repo}/releases/download/v${version}/${asset}" "$archive"; then discard_dl; return 1; fi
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
  discard_dl
}

ensure_sing_box() { ensure_tool sing-box "$SING_BOX_VERSION" SagerNet/sing-box 'sing-box-{version}-{platform}.tar.gz' tar.gz; }
ensure_mihomo() {
  local pat='mihomo-{platform}-compatible-v{version}.gz'
  if [ "$(detect_arch)" = "arm64" ]; then pat='mihomo-{platform}-v{version}.gz'; fi
  ensure_tool mihomo "$MIHOMO_VERSION" MetaCubeX/mihomo "$pat" gz
}
