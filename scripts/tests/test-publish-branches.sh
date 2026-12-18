#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

REMOTE="$TMP_DIR/remote.git"
REPO="$TMP_DIR/repo"
SEED="$TMP_DIR/seed"
BRANCHES=(surge quanx egern sing-box mihomo)
TEMPLATE_DIR="$ROOT/config/branch-readmes"
published_tree_description="分支里只有 \`README.md\`、\`domain/\` 和 \`ip/\`"


LICENSE_FRAGMENT="$TEMPLATE_DIR/_license.md"
[ -f "$LICENSE_FRAGMENT" ] || {
  echo "test failed: missing shared license fragment $LICENSE_FRAGMENT" >&2
  exit 1
}
grep -F '## 许可与来源' "$LICENSE_FRAGMENT" >/dev/null
grep -F '[MIT License](https://github.com/KuGouGo/Rules/blob/main/LICENSE)' "$LICENSE_FRAGMENT" >/dev/null
grep -F '[主 README 的许可与来源](https://github.com/KuGouGo/Rules/blob/main/README.md#许可与来源)' "$LICENSE_FRAGMENT" >/dev/null
grep -F 'v2fly/domain-list-community' "$LICENSE_FRAGMENT" >/dev/null
grep -F 'https://github.com/v2fly/domain-list-community/blob/master/LICENSE' "$LICENSE_FRAGMENT" >/dev/null

for branch in "${BRANCHES[@]}"; do
  template="$TEMPLATE_DIR/$branch.md"
  [ -f "$template" ] || {
    echo "test failed: missing README template for $branch" >&2
    exit 1
  }
  grep -F '每日随' "$template" >/dev/null
  grep -F '重新构建' "$template" >/dev/null
  grep -F "$published_tree_description" "$template" >/dev/null
  grep -F '## 规则说明' "$template" >/dev/null
  grep -F '## 配置示例' "$template" >/dev/null
  grep -F '<!-- artifact-table -->' "$template" >/dev/null
  grep -F '<!-- license-footer -->' "$template" >/dev/null
  case "$branch" in
    surge|quanx) extension=.list ;;
    egern) extension=.yaml ;;
    sing-box) extension=.srs ;;
    mihomo) extension=.mrs ;;
  esac
  grep -F "\`$extension\`" "$template" >/dev/null
done

grep -F '# Rules / Quantumult X' "$TEMPLATE_DIR/quanx.md" >/dev/null
if grep -F 'QuanX' "$TEMPLATE_DIR/quanx.md" >/dev/null; then
  echo 'test failed: Quantumult X template exposes the QuanX abbreviation' >&2
  exit 1
fi

git init --bare "$REMOTE" >/dev/null
git init -q "$SEED"
git -C "$SEED" config user.name test
git -C "$SEED" config user.email test@example.com
printf 'seed\n' > "$SEED/README.md"
git -C "$SEED" add README.md
git -C "$SEED" commit -m seed >/dev/null
git -C "$SEED" branch -M main
git -C "$SEED" remote add origin "$REMOTE"
git -C "$SEED" push origin main >/dev/null 2>&1
git --git-dir="$REMOTE" symbolic-ref HEAD refs/heads/main
SOURCE_SHA="$(git -C "$SEED" rev-parse HEAD)"

mkdir -p "$REPO"
cp -R scripts config "$REPO/"
mkdir -p \
  "$REPO/.output/domain/surge" "$REPO/.output/ip/surge" \
  "$REPO/.output/domain/quanx" "$REPO/.output/ip/quanx" \
  "$REPO/.output/domain/egern" "$REPO/.output/ip/egern" \
  "$REPO/.output/domain/sing-box" "$REPO/.output/ip/sing-box" \
  "$REPO/.output/domain/mihomo" "$REPO/.output/ip/mihomo"

printf 'DOMAIN-SUFFIX,example.com\n' > "$REPO/.output/domain/surge/test.list"
printf 'IP-CIDR,192.0.2.0/24,no-resolve\n' > "$REPO/.output/ip/surge/test.list"
printf 'HOST-SUFFIX,example.com,test\n' > "$REPO/.output/domain/quanx/test.list"
printf 'IP-CIDR,192.0.2.0/24,test\n' > "$REPO/.output/ip/quanx/test.list"
printf "domain_suffix_set:\n  - 'example.com'\n" > "$REPO/.output/domain/egern/test.yaml"
printf "no_resolve: true\nip_cidr_set:\n  - '192.0.2.0/24'\n" > "$REPO/.output/ip/egern/test.yaml"
printf 'srs-domain\n' > "$REPO/.output/domain/sing-box/test.srs"
printf 'srs-ip\n' > "$REPO/.output/ip/sing-box/test.srs"
printf 'mrs-domain\n' > "$REPO/.output/domain/mihomo/test.mrs"
printf 'mrs-ip\n' > "$REPO/.output/ip/mihomo/test.mrs"
mkdir -p "$REPO/.output/.canonical/domain" "$REPO/.output/.canonical/ip"
printf 'DOMAIN-SUFFIX,example.com\nDOMAIN-KEYWORD,skipme\nDOMAIN-REGEX,^foo[0-9]+\\.example\\.com$\nDOMAIN-REGEX,^[^.]+\\.lan$\n' > "$REPO/.output/.canonical/domain/test.list"
printf 'IP-CIDR,192.0.2.0/24,no-resolve\n' > "$REPO/.output/.canonical/ip/test.list"

git -C "$REPO" init -q
git -C "$REPO" remote add origin "$REMOTE"
git -C "$REPO" fetch origin '+refs/heads/*:refs/remotes/origin/*' >/dev/null 2>&1

printf '%s\n' "$SOURCE_SHA" > "$REPO/.output/SOURCE_SHA"

PUBLISH_DRY_RUN=1 ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/dry-run.log" 2>&1 || {
    echo "test failed: publish dry-run failed" >&2
    cat "$TMP_DIR/dry-run.log" >&2
    exit 1
  }
for branch in "${BRANCHES[@]}"; do
  if git --git-dir="$REMOTE" rev-parse --verify "refs/heads/$branch" >/dev/null 2>&1; then
    echo "test failed: dry-run must not create remote branch $branch" >&2
    exit 1
  fi
done

ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/publish.log" 2>&1 || {
    echo "test failed: first publish failed" >&2
    cat "$TMP_DIR/publish.log" >&2
    exit 1
  }
grep -F 'publishing branches atomically: surge quanx egern sing-box mihomo' "$TMP_DIR/publish.log" >/dev/null

for branch in "${BRANCHES[@]}"; do
  case "$branch" in
    surge|quanx) extension=list ;;
    egern) extension=yaml ;;
    sing-box) extension=srs ;;
    mihomo) extension=mrs ;;
  esac
  git --git-dir="$REMOTE" cat-file -e "refs/heads/$branch:README.md" || {
    echo "test failed: $branch missing README.md" >&2
    exit 1
  }
  rendered_readme="$(git --git-dir="$REMOTE" show "refs/heads/$branch:README.md")"
  grep -F '## 许可与来源' <<<"$rendered_readme" >/dev/null || {
    echo "test failed: $branch README missing expanded license footer" >&2
    exit 1
  }
  if grep -F '<!-- license-footer -->' <<<"$rendered_readme" >/dev/null; then
    echo "test failed: $branch README left unexpanded license-footer marker" >&2
    exit 1
  fi
  git --git-dir="$REMOTE" cat-file -e "refs/heads/$branch:domain/test.$extension" || {
    echo "test failed: $branch missing domain/test.$extension" >&2
    exit 1
  }
  git --git-dir="$REMOTE" cat-file -e "refs/heads/$branch:ip/test.$extension" || {
    echo "test failed: $branch missing ip/test.$extension" >&2
    exit 1
  }
  tree_files="$(git --git-dir="$REMOTE" ls-tree -r --name-only "$branch")"
  if grep -q -v -E '^(README\.md|domain/|ip/)' <<<"$tree_files"; then
    echo "test failed: $branch publish tree contains unexpected files" >&2
    exit 1
  fi
done

git --git-dir="$REMOTE" show refs/heads/sing-box:README.md | grep -Fx '| domain/test.srs | 4 |' >/dev/null || {
  echo "test failed: sing-box README missing accurate domain/test.srs entry count" >&2
  git --git-dir="$REMOTE" show refs/heads/sing-box:README.md >&2
  exit 1
}
git --git-dir="$REMOTE" show refs/heads/mihomo:README.md | grep -Fx '| domain/test.mrs | 2 |' >/dev/null || {
  echo "test failed: mihomo README missing accurate filtered domain/test.mrs entry count" >&2
  git --git-dir="$REMOTE" show refs/heads/mihomo:README.md >&2
  exit 1
}
git --git-dir="$REMOTE" show refs/heads/mihomo:README.md | grep -Fx '| ip/test.mrs | 1 |' >/dev/null || {
  echo "test failed: mihomo README missing ip/test.mrs entry count" >&2
  git --git-dir="$REMOTE" show refs/heads/mihomo:README.md >&2
  exit 1
}

ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/skip.log" 2>&1 || {
    echo "test failed: unchanged publish run failed" >&2
    cat "$TMP_DIR/skip.log" >&2
    exit 1
  }
grep -F 'all publish branches unchanged, skip push' "$TMP_DIR/skip.log" >/dev/null

printf 'DOMAIN-SUFFIX,updated.example\n' >> "$REPO/.output/domain/surge/test.list"
ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/republish.log" 2>&1 || {
    echo "test failed: republish failed" >&2
    cat "$TMP_DIR/republish.log" >&2
    exit 1
  }
grep -F 'publishing branches atomically' "$TMP_DIR/republish.log" >/dev/null

FP="$(printf 'a%.0s' $(seq 1 64))"
printf '%s\n' "$FP" > "$REPO/.output/INPUTS_FINGERPRINT"
ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/fp-publish.log" 2>&1 || {
    echo "test failed: fingerprint-only publish failed" >&2
    cat "$TMP_DIR/fp-publish.log" >&2
    exit 1
  }
grep -F 'surge artifact tree unchanged, inputs fingerprint changed' "$TMP_DIR/fp-publish.log" >/dev/null
for branch in "${BRANCHES[@]}"; do
  if ! git --git-dir="$REMOTE" log -1 --format=%B "refs/heads/$branch" | grep -F "[inputs $FP]" >/dev/null; then
    echo "test failed: $branch publish commit missing inputs fingerprint tag" >&2
    exit 1
  fi
done
git --git-dir="$REMOTE" log -1 --format=%B refs/heads/surge \
  | python3 "$REPO/scripts/tools/inputs_fingerprint.py" extract | grep -Fx "$FP" >/dev/null || {
    echo "test failed: inputs_fingerprint.py extract did not return the recorded fingerprint" >&2
    exit 1
  }
ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/fp-skip.log" 2>&1 || {
    echo "test failed: unchanged fingerprint publish run failed" >&2
    cat "$TMP_DIR/fp-skip.log" >&2
    exit 1
  }
grep -F 'all publish branches unchanged, skip push' "$TMP_DIR/fp-skip.log" >/dev/null
printf 'not-a-fingerprint\n' > "$REPO/.output/INPUTS_FINGERPRINT"
if ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/fp-bad.log" 2>&1; then
  echo "test failed: publish accepted an invalid INPUTS_FINGERPRINT" >&2
  exit 1
fi
grep -F 'invalid INPUTS_FINGERPRINT' "$TMP_DIR/fp-bad.log" >/dev/null
rm -f "$REPO/.output/INPUTS_FINGERPRINT"

before_stale="$(git --git-dir="$REMOTE" rev-parse refs/heads/surge)"
if ARTIFACT_SOURCE_SHA="0000000000000000000000000000000000000000" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/stale.log" 2>&1; then
  echo "test failed: publish accepted a source SHA that is not current main" >&2
  exit 1
fi
grep -F 'refusing stale publication' "$TMP_DIR/stale.log" >/dev/null
after_stale="$(git --git-dir="$REMOTE" rev-parse refs/heads/surge)"
if [ "$before_stale" != "$after_stale" ]; then
  echo "test failed: rejected stale publication still moved surge" >&2
  exit 1
fi

rm "$REPO/.output/domain/sing-box/test.srs"
if ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/missing.log" 2>&1; then
  echo "test failed: publish accepted missing sing-box domain artifacts" >&2
  exit 1
fi
grep -F 'no supported artifacts found in domain/sing-box' "$TMP_DIR/missing.log" >/dev/null
printf 'srs-domain\n' > "$REPO/.output/domain/sing-box/test.srs"

printf 'deadbeefdeadbeefdeadbeefdeadbeefdeadbeef\n' > "$REPO/.output/SOURCE_SHA"
if ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/mismatch-sha.log" 2>&1; then
  echo "test failed: publish accepted mismatched .output/SOURCE_SHA" >&2
  exit 1
fi
grep -F 'refusing mismatched artifact SOURCE_SHA' "$TMP_DIR/mismatch-sha.log" >/dev/null
printf '%s\n' "$SOURCE_SHA" > "$REPO/.output/SOURCE_SHA"

# Verify auth extraheader is passed transiently via -c and never persisted in .git/config
FAKE_BIN="$TMP_DIR/fake-bin"
mkdir -p "$FAKE_BIN"
REAL_GIT="$(command -v git)"
cat > "$FAKE_BIN/git" <<EOF
#!/usr/bin/env bash
if [ "\${1:-}" = "-C" ] && [ "\${3:-}" = "remote" ] && [ "\${4:-}" = "get-url" ]; then
  printf 'https://github.com/example/rules.git\n'
  exit 0
fi
for arg in "\$@"; do
  if [ "\$arg" = "ls-remote" ] || [ "\$arg" = "push" ]; then
    if [ -f .git/config ] && grep -qi 'extraheader' .git/config; then
      echo "found extraheader persisted in .git/config" >&2
      exit 99
    fi
    exit 0
  fi
done
exec "$REAL_GIT" "\$@"
EOF
chmod +x "$FAKE_BIN/git"
printf 'DOMAIN-SUFFIX,auth-check.example\n' >> "$REPO/.output/domain/surge/test.list"
PATH="$FAKE_BIN:$PATH" GITHUB_TOKEN="test-secret-token" ARTIFACT_SOURCE_SHA="$SOURCE_SHA" \
  "$REPO/scripts/commands/publish-branches.sh" >"$TMP_DIR/auth-check.log" 2>&1 || {
    echo "test failed: auth header check failed" >&2
    cat "$TMP_DIR/auth-check.log" >&2
    exit 1
  }

echo "publish branches tests passed"
