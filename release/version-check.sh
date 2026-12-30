#!/usr/bin/env bash
# Check of the version a pull request carries (reusable workflow version-check.yml), run inside the calling
# repository's checkout. When the pull request changes a delivered path (every path that NOT_DELIVERED of tools/pret.conf
# AT THE BASE does not match: a pull request does not choose what it delivers), its version must have been computed by
# changie, never typed:
#   1. a "Release vX.Y.Z" commit (written by tools/pret.sh: `changie batch auto`, `changie merge`) that no later commit
#      reverted, which changes nothing but .changes/ and CHANGELOG.md;
#   2. nothing delivered, and no changie file, changed after it;
#   3. written on the base: the base is an ancestor of the commit before it;
#   4. changie's inputs before it are the base's: the pull request only adds fragments under .changes/unreleased/, one at least, each with a text (when
#      the base has no .changie.yaml, it adds the starter kit's files as they are); the number it names is the one
#      changie computes again, and its .changes/ and CHANGELOG.md are what `changie batch auto` and `changie merge`
#      write again there (dates aside);
#   5. at the head: no fragment left, CHANGELOG.md opens on that version, `.changes/<version>.md` holds its notes, and
#      nothing under .changes/ nor CHANGELOG.md is a link (the release job publishes them);
#   6. above the version of the base.
# A merge queue's squash leaves no release commit: with --squashed, only 5 and 6 are checked (the pull request's own
# run checked the others). When no delivered path changes, the version must not change either,
# and no fragment is added.
# Usage: version-check.sh [--squashed] <base sha> <head sha>     (CHANGIE: changie command; prints the version, if any)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
squashed=
if [ "${1:-}" = --squashed ]; then squashed=1; shift; fi
base=${1:?base sha}; head=${2:?head sha}
CHANGIE=${CHANGIE:-changie}

fail() { echo "::error::version: $*" >&2; exit 1; }
say() { echo "version: $*" >&2; }

kit="$here/../kit/template"

# NOT_DELIVERED of tools/pret.conf at the base, read as data (one line `NOT_DELIVERED='...'`; the file is never run),
# else the starter kit's.
not_delivered() {
  local text line where
  for where in base kit; do
    if [ $where = base ]; then
      text=$(content "$base" tools/pret.conf) || return 1
      [ -n "$text" ] || continue
    else
      text=$(cat "$kit/tools/pret.conf" 2>/dev/null) || continue
    fi
    line=$(grep -E "^NOT_DELIVERED='[^']*'[[:space:]]*$" <<<"$text" | tail -n 1 || true)
    if [ -n "$line" ]; then
      line=${line#NOT_DELIVERED=\'}
      printf '%s\n' "${line%\'*}"
      return 0
    fi
    grep -qE '^[[:space:]]*NOT_DELIVERED=' <<<"$text" && fail "tools/pret.conf ($where): NOT_DELIVERED must be one line, single-quoted"
  done
  fail "no NOT_DELIVERED in tools/pret.conf of the base nor in the starter kit"
}

# Content of a file at a commit, empty when the commit has none; a file git cannot read fails (GH-96).
content() {
  local entry
  entry=$(git ls-tree "$1" -- "$2") || fail "git cannot read the files of $1"
  [ -z "$entry" ] || git cat-file blob "$1:$2" || fail "git cannot read $2 at $1"
}

# Version that CHANGELOG.md opens on at a commit (`## vX.Y.Z (YYYY-MM-DD)`), empty when it has none.
latest() {
  local text
  text=$(content "$1" CHANGELOG.md) || return 1
  sed -nE 's/^## (v[0-9]+\.[0-9]+\.[0-9]+) \([0-9]{4}-[0-9]{2}-[0-9]{2}\)[[:space:]]*$/\1/p' <<<"$text" | head -n 1
}

# a > b for two vX.Y.Z (b may be empty).
above() {
  [ -z "$2" ] && return 0
  [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "${1#v}" "${2#v}" | sort -V | tail -n 1)" = "${1#v}" ]
}

# The text of a fragment (standard input): its body, on one line or several, without quotes, marks or comment.
fragment_text() {
  awk '/^body:/ {on = 1; sub(/^body:/, " ")} on && /^[^ \t]/ {exit}
       on {sub(/^[ \t]+/, ""); sub(/[ \t]#.*/, ""); if ($0 !~ /^(#|null[ \t]*$)/) print}' | grep '[[:alnum:]]' || true
}

git cat-file -e "$base^{commit}" 2>/dev/null || fail "base $base is not in the checkout"
git cat-file -e "$head^{commit}" 2>/dev/null || fail "head $head is not in the checkout"
nd=$(not_delivered)
rc=0; printf '' | grep -Eq "$nd" 2>/dev/null || rc=$?
[ "$rc" -le 1 ] || fail "NOT_DELIVERED is not a valid extended regex"
# A failed comparison must not read as "nothing changed" (GH-96): no common ancestor, or any other error of git.
fork=$(git merge-base "$base" "$head") || fail "$head shares no history with the base $base: nothing to compare"
changed=$(git -c core.quotePath=false diff --no-renames --name-only "$base...$head") || fail "git cannot compare $head with the base $base"
delivered=$(grep -Ev "$nd" <<<"$changed" | sed '/^$/d' || true)
vbase=$(latest "$base"); vhead=$(latest "$head")

if [ -z "$delivered" ]; then
  # Against the commit the branch left the base at: a branch behind a release of the base changes no version itself.
  vfork=$(latest "$fork")
  [ "$vfork" = "$vhead" ] || fail "the version changes ($vfork -> $vhead) but no delivered path does"
  stray=$(git diff --no-renames --diff-filter=d --name-only "$base...$head" -- .changes/unreleased) || fail "git cannot compare $head with the base $base"
  stray=$(grep -v '/\.gitkeep$' <<<"$stray" | sed '/^$/d' || true)
  [ -z "$stray" ] || fail "no delivered path changed, so no fragment: the next version would announce it ($(tr '\n' ' ' <<<"$stray"))"
  say "no delivered path changed: no version"
  exit 0
fi
say "delivered paths changed: $(tr '\n' ' ' <<<"$delivered")"

# 5 and 6, at the head.
[ -n "$vhead" ] || fail "delivered paths changed but CHANGELOG.md has no version: run tools/pret.sh"
left=$(git ls-tree --name-only "$head" .changes/unreleased/) || fail "git cannot read .changes/unreleased at $head"
left=$(grep -v '/\.gitkeep$' <<<"$left" || true)
[ -z "$left" ] || fail "fragments left in .changes/unreleased: $(tr '\n' ' ' <<<"$left")(run tools/pret.sh)"
git cat-file -e "$head:.changes/$vhead.md" 2>/dev/null || fail ".changes/$vhead.md is missing"
links=$(git ls-tree -r "$head" -- .changes CHANGELOG.md | awk '$1 != "100644" && $1 != "100755" {print $4}')
[ -z "$links" ] || fail "not regular files (links, submodules) under .changes/ or as CHANGELOG.md: $(tr '\n' ' ' <<<"$links")"
above "$vhead" "$vbase" || fail "version $vhead is not above $vbase, the version of the base"

if [ -n "$squashed" ]; then
  say "$vhead (squashed: release commit checked in the pull request)"
  echo "$vhead"
  exit 0
fi

# 1. The newest release commit that no later commit reverted.
reverted=$(git log --format=%b "$base..$head" | sed -n 's/^This reverts commit \([0-9a-f]\{40\}\)\..*/\1/p')
rel=$(git log --format='%H %s' "$base..$head" |
  awk '$2 == "Release" && $3 ~ /^v[0-9]+\.[0-9]+\.[0-9]+$/ && NF == 3 {print $1}' |
  { if [ -n "$reverted" ]; then grep -vxF "$reverted" || true; else cat; fi; } | head -n 1)
[ -n "$rel" ] || fail "delivered paths changed but the branch has no \"Release vX.Y.Z\" commit: run tools/pret.sh"
v=$(git log -1 --format=%s "$rel" | cut -d' ' -f2)
[ "$(git rev-list --count --min-parents=2 "$rel^!")" = 0 ] || fail "release commit $rel is a merge"
outside=$(git diff --no-renames --name-only "$rel^" "$rel") || fail "git cannot read the release commit $rel"
outside=$(grep -Ev '^(\.changes/|CHANGELOG\.md$)' <<<"$outside" | sed '/^$/d' || true)
[ -z "$outside" ] || fail "release commit $rel changes more than .changes/ and CHANGELOG.md: $(tr '\n' ' ' <<<"$outside")"

# 2. Nothing delivered, and no changie file, after it.
since=$(git diff --no-renames --name-only "$rel" "$head")
after=$({ grep -Ev "$nd" <<<"$since" || true; grep -E '^(\.changes/|CHANGELOG\.md$|\.changie\.yaml$)' <<<"$since" || true; } |
  sed '/^$/d' | sort -u)
[ -z "$after" ] || fail "changed after the release commit $rel: $(tr '\n' ' ' <<<"$after")(run tools/pret.sh again)"

# 3. Written on the base.
git merge-base --is-ancestor "$base" "$rel^" || fail "release commit $rel was written on an older base: run tools/pret.sh again"

# 4. Changie's inputs before the release commit are the base's, then the number and the files it writes again there.
adopts= own=
if [ -z "$(git ls-tree "$base" -- .changie.yaml)" ]; then adopts=1; fi
while IFS=$'\t' read -r status path; do
  [ -n "$path" ] || continue
  if [[ $status = A && $path == .changes/unreleased/* ]] && [ "$(git ls-tree "$rel^" -- "$path" | cut -d' ' -f1)" = 100644 ]; then
    if [[ $path == *.yaml ]]; then
      own=1
      text=$(content "$rel^" "$path")
      [ -n "$(fragment_text <<<"$text")" ] || fail "$path has no text"
    fi
    continue
  fi
  if [ -n "$adopts" ] && [ "$status" = A ] && [[ $path != .changes/v* ]] && [ -f "$kit/$path" ] &&
    git cat-file blob "$rel^:$path" | cmp -s - "$kit/$path"; then
    continue
  fi
  fail "$path changes ($status) before the release commit $rel: changie's configuration and versions are the base's, a pull request adds fragments only (change them in one that delivers nothing)"
done < <(git diff --name-status --no-renames "$base" "$rel^" -- .changie.yaml .changes)
# Its own text: a fragment the base already held describes another change.
[ -n "$own" ] || fail "delivered paths changed but the branch adds no fragment of its own"
work=$(mktemp -d)
trap 'git worktree remove --force "$work" >/dev/null 2>&1 || rm -rf "$work"' EXIT
git worktree add --quiet --detach "$work" "$rel^"
next=$(cd "$work" && "$CHANGIE" next auto 2>/dev/null) || fail "changie cannot compute a version before $rel (no fragment?)"
[ "$next" = "$v" ] || fail "release commit $rel names $v, changie computes $next"
[ "$v" = "$vhead" ] || fail "release commit $rel names $v, CHANGELOG.md opens on $vhead"
(cd "$work" && "$CHANGIE" batch auto >/dev/null && "$CHANGIE" merge >/dev/null) || fail "changie cannot batch the fragments before $rel"
git -C "$work" add -A .changes CHANGELOG.md
undated() { sed -E '/^index [0-9a-f]+\.\.[0-9a-f]+/d; s/[0-9]{4}-[0-9]{2}-[0-9]{2}/DATE/g'; }
if ! diff <(git -C "$work" diff --cached --no-renames --no-ext-diff --text | undated) \
  <(git diff --no-renames --no-ext-diff --text "$rel^" "$rel" | undated) >&2; then
  fail "release commit $rel is not what changie writes from the fragments before it (notes edited by hand?): run tools/pret.sh again"
fi
say "$v, computed by changie"
echo "$v"
