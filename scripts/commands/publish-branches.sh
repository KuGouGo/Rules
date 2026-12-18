#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

# shellcheck source=/dev/null
source "$ROOT/scripts/commands/check-runtime.sh"

DRY_RUN="${PUBLISH_DRY_RUN:-0}"
ARTIFACT_ROOT="${RULES_ARTIFACT_ROOT:-$ROOT/.output}"
SOURCE_SHA="${ARTIFACT_SOURCE_SHA:-$(git -C "$ROOT" rev-parse HEAD)}"
DLC_SHORT=""
if [ -f "$ARTIFACT_ROOT/SOURCES.json" ]; then
  DLC_SHORT="$(python3 "$ROOT/scripts/tools/artifact_stats.py" read-dlc-commit "$ARTIFACT_ROOT/SOURCES.json")"
fi
INPUTS_FP=""
if [ -f "$ARTIFACT_ROOT/INPUTS_FINGERPRINT" ]; then
  INPUTS_FP="$(tr -d '[:space:]' < "$ARTIFACT_ROOT/INPUTS_FINGERPRINT")"
  if ! [[ "$INPUTS_FP" =~ ^[0-9a-f]{64}$ ]]; then echo "invalid INPUTS_FINGERPRINT: $INPUTS_FP" >&2; exit 1; fi
fi
CAPABILITY_REGISTRY="$(python3 "$ROOT/scripts/tools/platform_capabilities.py" shell-registry)"

copy_artifacts() {
  local src_dir="$1" dest_dir="$2" ext file copied=0
  local -a exts=()
  IFS=',' read -r -a exts <<< "$3"
  mkdir -p "$dest_dir"
  shopt -s nullglob
  for ext in "${exts[@]}"; do
    for file in "$ARTIFACT_ROOT/$src_dir"/*."$ext"; do cp "$file" "$dest_dir/"; copied=1; done
  done
  shopt -u nullglob
  if [ "$copied" -eq 0 ]; then echo "no supported artifacts found in $src_dir ($3)" >&2; exit 1; fi
}

assert_branch_layout() {
  if [ ! -f "README.md" ]; then echo "missing publish file: README.md" >&2; exit 1; fi
  local file rel exts ext ok
  local -a ext_arr=()
  while IFS= read -r -d '' file; do
    rel="${file#./}"
    if [[ "$rel" == domain/* ]]; then exts="$1"
    elif [[ "$rel" == ip/* ]]; then exts="$2"
    else echo "unexpected file in publish tree: $rel" >&2; exit 1; fi
    ok=0; IFS=',' read -r -a ext_arr <<< "$exts"
    for ext in "${ext_arr[@]}"; do if [[ "$rel" == *."$ext" ]]; then ok=1; break; fi; done
    if [ "$ok" -eq 0 ]; then echo "unexpected file in publish tree: $rel" >&2; exit 1; fi
  done < <(find domain ip -type f -print0)
}

prepare_branch() {
  local branch="$1" domain_dir="$2" ip_dir="$3" dom_ext="$4" ip_ext="$5"
  local template="$ROOT/templates/branch-readmes/${branch}.md" local_tree remote_tree remote_commit remote_message commit
  if [ ! -f "$template" ]; then echo "missing publish README template: $template" >&2; exit 1; fi

  git checkout --orphan "$branch" >/dev/null 2>&1
  git rm -rf . >/dev/null 2>&1 || true
  find . -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +

  copy_artifacts "$domain_dir" domain "$dom_ext"
  copy_artifacts "$ip_dir" ip "$ip_ext"
  python3 "$ROOT/scripts/tools/render-branch-readme.py" --platform "$branch" --artifact-root "$ARTIFACT_ROOT" --template "$template" --output README.md
  assert_branch_layout "$dom_ext" "$ip_ext"

  git add README.md domain ip
  local_tree="$(git write-tree)"
  remote_tree="$(git -C "$ROOT" rev-parse --verify "origin/$branch^{tree}" 2>/dev/null || true)"
  remote_commit="$(git -C "$ROOT" rev-parse --verify "origin/$branch^{commit}" 2>/dev/null || true)"
  remote_message=""
  if [ -n "$remote_commit" ]; then remote_message="$(git -C "$ROOT" log -1 --format=%B "$remote_commit" 2>/dev/null || true)"; fi

  if [ -n "$remote_tree" ] && [ "$local_tree" = "$remote_tree" ]; then
    if [ -n "$INPUTS_FP" ] && [[ "$remote_message" != *"[inputs ${INPUTS_FP}]"* ]]; then
      PUBLISH_COHORT_CHANGED=1
      echo "$branch artifact tree unchanged, inputs fingerprint changed"
    else
      echo "$branch artifact tree unchanged"
    fi
  else
    PUBLISH_COHORT_CHANGED=1
    echo "$branch artifact tree changed"
  fi

  commit="$(git commit-tree "$local_tree" -m "chore: publish ${branch} artifacts [source ${SOURCE_SHA}]${DLC_SHORT:+ [dlc ${DLC_SHORT}]}${INPUTS_FP:+ [inputs ${INPUTS_FP}]}")"
  git update-ref "refs/heads/$branch" "$commit"
  printf '%s\t%s\t%s\n' "$branch" "$commit" "$remote_commit" >> "$PUBLISH_QUEUE_FILE"
  if [ "$DRY_RUN" = "1" ]; then
    echo "=== ${branch} publish dry-run ==="
    echo "domain files: $(find domain -maxdepth 1 -type f | wc -l | tr -d ' ')"
    echo "ip files: $(find ip -maxdepth 1 -type f | wc -l | tr -d ' ')"
  fi
}

publish_queued_refs() {
  if [ "$DRY_RUN" = "1" ]; then return 0; fi
  if [ "$PUBLISH_COHORT_CHANGED" -eq 0 ]; then echo "all publish branches unchanged, skip push"; return 0; fi
  if [ ! -s "$PUBLISH_QUEUE_FILE" ]; then echo "publish cohort changed but no refs were prepared" >&2; return 1; fi

  local remote_url branch commit remote_commit expected b64
  local -a refspecs=() leases=() names=() git_auth_args=()
  remote_url="$(git -C "$ROOT" remote get-url origin)"
  git remote add origin "$remote_url"
  if [[ "$remote_url" == https://github.com/* ]] && [ -n "${GITHUB_TOKEN:-}" ]; then
    b64="$(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 | tr -d '\n')"
    if [ "${GITHUB_ACTIONS:-}" = "true" ]; then
      echo "::add-mask::$b64"
    fi
    git_auth_args=(-c "http.${remote_url}/.extraheader=AUTHORIZATION: basic ${b64}")
  fi
  git "${git_auth_args[@]}" ls-remote --exit-code origin HEAD >/dev/null

  while IFS=$'\t' read -r branch commit remote_commit; do
    if [ -z "$branch" ]; then continue; fi
    refspecs+=("${commit}:refs/heads/${branch}")
    leases+=("--force-with-lease=refs/heads/${branch}:${remote_commit}")
    names+=("$branch")
  done < "$PUBLISH_QUEUE_FILE"

  if [ "${#names[@]}" -ne "${#PUBLISH_BRANCH_NAMES[@]}" ]; then echo "publish cohort incomplete" >&2; return 1; fi
  for expected in "${PUBLISH_BRANCH_NAMES[@]}"; do
    case " ${names[*]} " in *" $expected "*) ;; *) echo "publish cohort missing branch: $expected" >&2; return 1 ;; esac
  done
  echo "publishing branches atomically: ${names[*]}"
  git "${git_auth_args[@]}" push --atomic "${leases[@]}" origin "${refspecs[@]}"
}

cleanup() {
  if [ -n "${PUBLISH_TMPDIR:-}" ]; then
    rm -rf "$PUBLISH_TMPDIR"
  fi
}

PUBLISH_TMPDIR="$(mktemp -d)"
PUBLISH_QUEUE_FILE="$PUBLISH_TMPDIR/publish-queue.tsv"
PUBLISH_COHORT_CHANGED=0
trap cleanup EXIT
trap 'exit 130' HUP INT TERM

mkdir -p "$PUBLISH_TMPDIR/worktree"
cd "$PUBLISH_TMPDIR/worktree"
git init -q
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
mkdir -p .git/objects/info
git -C "$ROOT" rev-parse --path-format=absolute --git-path objects > .git/objects/info/alternates
if [ "$(git -C "$ROOT" rev-parse --is-shallow-repository 2>/dev/null || echo false)" = "true" ]; then
  git -C "$ROOT" fetch -q --depth=1 origin '+refs/heads/*:refs/remotes/origin/*'
else
  git -C "$ROOT" fetch -q origin '+refs/heads/*:refs/remotes/origin/*'
fi

current_main_sha="$(git -C "$ROOT" rev-parse --verify 'origin/main^{commit}')"
if [ "$SOURCE_SHA" != "$current_main_sha" ]; then
  echo "refusing stale publication: source=${SOURCE_SHA}, current main=${current_main_sha}" >&2
  exit 1
fi

if [ -f "$ARTIFACT_ROOT/SOURCE_SHA" ]; then
  recorded_source_sha="$(tr -d '[:space:]' < "$ARTIFACT_ROOT/SOURCE_SHA")"
  if [ "$recorded_source_sha" != "$SOURCE_SHA" ]; then
    echo "refusing mismatched artifact SOURCE_SHA: recorded=${recorded_source_sha}, expected=${SOURCE_SHA}" >&2
    exit 1
  fi
fi

declare -A PUBLISH_BRANCH PUBLISH_DOMAIN_EXTENSION PUBLISH_IP_EXTENSION
declare -a PUBLISH_BRANCH_NAMES=()
while IFS=$'\t' read -r platform _ branch section ext _ _; do
  if [ -z "${PUBLISH_BRANCH[$platform]:-}" ]; then
    PUBLISH_BRANCH["$platform"]="$branch"
    PUBLISH_BRANCH_NAMES+=("$branch")
  fi
  if [ "$section" = domain ]; then PUBLISH_DOMAIN_EXTENSION["$platform"]="$ext"; else PUBLISH_IP_EXTENSION["$platform"]="$ext"; fi
done <<< "$CAPABILITY_REGISTRY"

while IFS=$'\t' read -r platform _ _ section _ _ _; do
  if [ "$section" != ip ]; then continue; fi
  prepare_branch "${PUBLISH_BRANCH[$platform]}" "domain/$platform" "ip/$platform" "${PUBLISH_DOMAIN_EXTENSION[$platform]}" "${PUBLISH_IP_EXTENSION[$platform]}"
done <<< "$CAPABILITY_REGISTRY"
python3 "$ROOT/scripts/tools/check-publish-regression.py" --repo "$ROOT" --artifacts "$ARTIFACT_ROOT"
publish_queued_refs
