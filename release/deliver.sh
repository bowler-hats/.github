#!/usr/bin/env bash
# Writes a published version's deploy files as one commit on the deploy branch that Dockhand follows (reusable workflow
# deliver.yml): the compose as given (its images pinned by digest, rendered by the calling repository), a `.env.example` made
# from its env.example (dotenv.py: every recommended value active, no secret), the seccomp profiles the compose names
# (seccomp_profiles.py: each under a name that carries its digest), and a README saying what the branch is.
# Never a file named `.env`: the organization's push rules refuse it in a private repository, and it reads as a leaked
# secret; the Dockhand stack reads `.env.example` as its Additional env file.
# Before writing, gitleaks scans the files produced, and the compose must pin every image by digest. Through the Git
# data API (GH_TOKEN, contents: write, checks: write): no credential in a checkout. The branch keeps its history (fast-forward only);
# nothing is written when it already holds these files, and an older version never replaces a newer one (an old run
# started again). The commit gets the check `delivered` before the branch moves to it: the organization can then require
# that check, from GitHub Actions alone, on a deploy branch, so that no one pushes to it directly.
# Settings: DEPLOY_BRANCH (deploy; never the default branch), KEEP_COMMENTED (names left commented), DEPLOY_HEADER (first
# lines of the `.env.example`), GITLEAKS (gitleaks binary), GITLEAKS_CONFIG, GITLEAKS_NO_IGNORE (an empty folder), PYTHON (an
# interpreter with PyYAML, the guard's), GITHUB_REPOSITORY.
# Usage: deliver.sh <folder holding docker-compose.yml and, optionally, env.example and seccomp profiles> <version>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
dir=${1:?folder}; v=${2:?version}; repo=${GITHUB_REPOSITORY:?owner/repo}; branch=${DEPLOY_BRANCH:-deploy}
fail() { echo "::error::deliver: $*" >&2; exit 1; }

[[ $v =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "version '$v' is not X.Y.Z"
v=v${v#v}
[[ $branch =~ ^[A-Za-z0-9._/-]+$ && $branch != *..* && $branch != refs/* ]] || fail "branch name '$branch' refused"
default=$(gh api "repos/$repo" --jq .default_branch) || fail "cannot read the default branch of $repo"
[[ -n $default && $branch != "$default" ]] || fail "the deploy branch cannot be the default branch ($default)"
[[ -f $dir/docker-compose.yml && ! -L $dir/docker-compose.yml ]] || fail "$dir/docker-compose.yml is missing"
# Every image of the compose pinned by digest, read as YAML: the branch names exactly what was published.
why=$("${PYTHON:-python3}" "$here/compose_images.py" "$dir/docker-compose.yml" 2>&1) ||
  fail "docker-compose.yml: images not pinned by digest, or more than images: $(tr '\n' ';' <<<"$why")"

out=$(mktemp -d); trap 'rm -rf "$out"' EXIT
# The compose, and next to it the seccomp profiles it names: nothing else of the artifact is delivered.
profiles=$("${PYTHON:-python3}" "$here/seccomp_profiles.py" "$dir" "$out") || fail "docker-compose.yml: its security_opt, or the seccomp profile it names, is refused"
if [ -e "$dir/env.example" ] || [ -L "$dir/env.example" ]; then
  [[ -f $dir/env.example && ! -L $dir/env.example ]] || fail "$dir/env.example is not a regular file"
  python3 "$here/dotenv.py" "$dir/env.example" --keep "${KEEP_COMMENTED:-}" --header "${DEPLOY_HEADER:-}" > "$out/.env.example"
fi
name=${repo#*/}
env_note=
if [ -f "$out/.env.example" ]; then
  env_note=", \`.env.example\` holds every variable at its recommended value (no secret): the Dockhand stack names it as its
Additional env file, and keeps its own values and secrets in its variables"
fi
profile_note=
[ -z "$profiles" ] || profile_note="
\`$(paste -sd" " <<<"$profiles")\`: seccomp profile the compose names, its digest in its name."
cat > "$out/README.md" <<EOF
# $name $v, as deployed

Written by the CI of this repository after each release: \`docker-compose.yml\` pins every image by digest$env_note.$profile_note
The Dockhand stack follows this branch. Never edited by hand.
EOF

if [ -n "${GITLEAKS:-}" ]; then
  "$GITLEAKS" dir --no-banner --redact --ignore-gitleaks-allow ${GITLEAKS_NO_IGNORE:+--gitleaks-ignore-path "$GITLEAKS_NO_IGNORE"} \
    ${GITLEAKS_CONFIG:+--config "$GITLEAKS_CONFIG"} --exit-code 1 "$out" >&2 || fail "gitleaks found a secret in the deploy files"
else
  fail "GITLEAKS is not set: the deploy files are scanned before they are written"
fi

blob() { jq -Rs '{content: ., encoding: "utf-8"}' < "$1" | gh api "repos/$repo/git/blobs" --input - --jq .sha; }
entries='[]'
for f in docker-compose.yml .env.example README.md $profiles; do # names checked: letters, digits, `.`, `_`, `-`
  [ -f "$out/$f" ] || continue
  sha=$(blob "$out/$f")
  [[ $sha =~ ^[0-9a-f]{40}$ ]] || fail "blob of $f not written: '$sha'"
  entries=$(jq --arg p "$f" --arg s "$sha" '. + [{path: $p, mode: "100644", type: "blob", sha: $s}]' <<<"$entries")
done
tree=$(jq '{tree: .}' <<<"$entries" | gh api "repos/$repo/git/trees" --input - --jq .sha)
[[ $tree =~ ^[0-9a-f]{40}$ ]] || fail "tree not written: '$tree'"

if parent=$(gh api "repos/$repo/git/ref/heads/$branch" --jq .object.sha 2>/dev/null); then
  if [ "$(gh api "repos/$repo/git/commits/$parent" --jq .tree.sha)" = "$tree" ]; then
    echo "$branch already holds $v: nothing to write"; exit 0
  fi
  # The version is the last word of the first line of the message this script gives its commits.
  message=$(gh api "repos/$repo/git/commits/$parent" --jq .message) || fail "cannot read the commit $branch holds"
  held=$(sed -nE '1s/^(.* )?(v[0-9]+\.[0-9]+\.[0-9]+)$/\2/p' <<<"$message")
  [[ -z $held || $(printf '%s\n' "$held" "$v" | sort -V | tail -n 1) == "$v" ]] ||
    fail "$branch holds $held, newer than $v: nothing is written (an old run started again?)"
  parents=$(jq -n --arg p "$parent" '[$p]')
else
  parent=; parents='[]'
fi
commit=$(jq -n --arg m "$name $v" --arg t "$tree" --argjson p "$parents" '{message: $m, tree: $t, parents: $p}' |
  gh api "repos/$repo/git/commits" --input - --jq .sha)
[[ $commit =~ ^[0-9a-f]{40}$ ]] || fail "commit not written: '$commit'"
gh api "repos/$repo/check-runs" -f name=delivered -f head_sha="$commit" -f status=completed -f conclusion=success \
  -f external_id="${GITHUB_RUN_ID:-}" >/dev/null || fail "the check 'delivered' was not written on $commit (checks: write)"
move() {
  if [ -n "$parent" ]; then
    gh api -X PATCH "repos/$repo/git/refs/heads/$branch" -f sha="$commit" -F force=false >/dev/null
  else
    gh api "repos/$repo/git/refs" -f ref="refs/heads/$branch" -f sha="$commit" >/dev/null
  fi
}
# A rule that requires the check may not see it at once (measured: up to 3 s, a few times in a hundred): try again.
moved=
for wait in 0 1 2 4 8; do
  sleep "$wait"
  if move; then moved=1; break; fi
done
[ -n "$moved" ] || fail "$branch could not be moved to $commit (see above)"
echo "$branch -> $commit ($v)"
