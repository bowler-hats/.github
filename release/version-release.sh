#!/usr/bin/env bash
# Version of the default branch after a merge (reusable workflow version.yml), run inside the calling repository's
# checkout at the pushed commit:
#   plan     tells the version CHANGELOG.md opens on and whether it still has no tag (outputs `version`, `new`);
#   release  when it has none, publishes it: the tag `vX.Y.Z` on this commit and a GitHub release made from
#            `.changes/vX.Y.Z.md`, with the files of [assets folder] attached before it is published (an immutable
#            release cannot take a file afterwards); outputs `version`, `released`.
# A version that already has its tag is left as it is: a push that changes no version, or a run started again, does
# nothing. CHANGELOG.md and the notes are read from the commit (git cat-file), regular files only, never through the
# checkout, where a link could point at a file of the runner. The files attached are scanned by gitleaks first (GITLEAKS,
# GITLEAKS_CONFIG, GITLEAKS_NO_IGNORE, as deliver.sh). Once published, a release that GitHub did not make immutable is
# reported (the organization's setting). GH_TOKEN (contents: write for release), GITHUB_REPOSITORY, GITHUB_SHA;
# GITHUB_OUTPUT when set.
# Usage: version-release.sh plan | release [assets folder]
set -euo pipefail
mode=${1:?plan or release}; assets=${2:-}
repo=${GITHUB_REPOSITORY:?owner/repo}; sha=${GITHUB_SHA:?commit}
out=${GITHUB_OUTPUT:-/dev/stdout}

fail() { echo "::error::version: $*" >&2; exit 1; }
say() { echo "version: $*" >&2; }

case $mode in plan | release) ;; *) fail "unknown mode '$mode'" ;; esac
[ "$(git rev-parse HEAD)" = "$sha" ] || fail "the checkout is not at $sha"
# A file of the commit, read from git: empty when absent, refused when it is not a regular file (a link, a submodule).
blob() {
  local mode
  mode=$(git ls-tree "$sha" -- "$1" | cut -d' ' -f1)
  [ -z "$mode" ] && return 0
  [ "$mode" = 100644 ] || [ "$mode" = 100755 ] || fail "$1 is not a regular file in $sha (mode $mode)"
  git cat-file blob "$sha:$1"
}
v=$(blob CHANGELOG.md | sed -nE 's/^## (v[0-9]+\.[0-9]+\.[0-9]+) \([0-9]{4}-[0-9]{2}-[0-9]{2}\)[[:space:]]*$/\1/p' | head -n 1)
if [ -z "$v" ]; then
  say "CHANGELOG.md has no version yet: nothing to publish"
  { echo "version="; echo "new=false"; echo "released=false"; } >> "$out"
  exit 0
fi
n=$(gh api "repos/$repo/git/matching-refs/tags/$v" --jq "map(select(.ref == \"refs/tags/$v\")) | length")
[[ $n =~ ^[01]$ ]] || fail "cannot tell whether the tag $v exists ('$n')"
if [ "$n" = 1 ]; then
  say "$v already has its tag: nothing to publish"
  { echo "version=$v"; echo "new=false"; echo "released=false"; } >> "$out"
  exit 0
fi
if [ "$mode" = plan ]; then
  say "$v to publish"
  { echo "version=$v"; echo "new=true"; echo "released=false"; } >> "$out"
  exit 0
fi

notes=$(mktemp); trap 'rm -f "$notes"' EXIT
blob ".changes/$v.md" | sed '1{/^## /d;}' > "$notes"
[ -s "$notes" ] || fail ".changes/$v.md is missing or has no notes"
files=()
if [ -n "$assets" ]; then
  [ -d "$assets" ] && [ ! -L "$assets" ] || fail "assets folder $assets is missing"
  while IFS= read -r -d '' f; do files+=("$f"); done < <(find "$assets" -maxdepth 1 -type f -print0 | sort -z)
  [ "${#files[@]}" -gt 0 ] || fail "assets folder $assets is empty"
  [ -n "$(find "$assets" -mindepth 1 ! -type f -print -quit)" ] && fail "assets folder $assets holds more than files"
  [ -n "${GITLEAKS:-}" ] || fail "GITLEAKS is not set: the files are scanned before they are published"
  "$GITLEAKS" dir --no-banner --redact --ignore-gitleaks-allow ${GITLEAKS_NO_IGNORE:+--gitleaks-ignore-path "$GITLEAKS_NO_IGNORE"} \
    ${GITLEAKS_CONFIG:+--config "$GITLEAKS_CONFIG"} --exit-code 1 "$assets" >&2 || fail "gitleaks found a secret in the files to attach"
fi
# gh creates the release as a draft, uploads the files, then publishes it, which creates the tag on $sha.
gh release create "$v" --repo "$repo" --target "$sha" --title "$v" --notes-file "$notes" ${files[@]+"${files[@]}"}
say "$v published on $sha${files[*]:+ with ${#files[@]} file(s)}"
immutable=$(gh api "repos/$repo/releases/tags/$v" --jq '.immutable // false' 2>/dev/null || echo unknown)
[ "$immutable" = true ] || echo "::warning::version: release $v is not immutable ($immutable): the organization's setting \"immutable releases\" is off" >&2
{ echo "version=$v"; echo "new=true"; echo "released=true"; } >> "$out"
