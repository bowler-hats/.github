#!/usr/bin/env bash
# Applies the organization's repository settings that GitHub keeps per repository (no organization-level default
# exists for them), then reads them back. Run it once for every new repository, right after creating it, and again
# whenever the organization's control reports a FUSION gap. Idempotent.
#
# Usage: kit/repo-settings.sh [--create public|private] <repo> [<repo>...]
#   --create  creates the repository in the organization first (skipped when it already exists), with a first commit
#             (README) so that its default branch exists and its first content arrives by pull request, as the rulesets require
# Environment: ORG (default bowler-hats), GH (default gh). Needs an organization owner's gh: GitHub sets
# delete_branch_on_merge to true only for an owner (the read-back catches a call accepted without effect).
# Exit codes: 0 every repository applied and read back; 1 at least one failed (named on stderr); 2 usage.
set -uo pipefail

ORG="${ORG:-bowler-hats}"
GH="${GH:-gh}"
# The state the organization's control expects (keep both in step when it changes): head branches deleted after
# merge, squash only (the organization's ruleset also enforces it, but a repository it does not reach would keep
# GitHub's defaults), squash commit titled by the pull request and carrying its body (the handover blocks).
SETTINGS=(-F delete_branch_on_merge=true -F allow_squash_merge=true -F allow_merge_commit=false -F allow_rebase_merge=false
  -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=PR_BODY)
EXPECTED='true true false false PR_TITLE PR_BODY'
READ='"\(.delete_branch_on_merge) \(.allow_squash_merge) \(.allow_merge_commit) \(.allow_rebase_merge) \(.squash_merge_commit_title) \(.squash_merge_commit_message)"'

visibility=""
if [ "${1:-}" = "--create" ]; then
  visibility="${2:-}"
  case "$visibility" in public|private) ;; *) echo "usage: $0 [--create public|private] <repo>..." >&2; exit 2 ;; esac
  shift 2
fi
[ $# -ge 1 ] || { echo "usage: $0 [--create public|private] <repo>..." >&2; exit 2; }
for repo in "$@"; do
  # GitHub's repository names; a leading dash or any other character (/, ?, #...) would address something else
  if [[ ! "$repo" =~ ^[A-Za-z0-9._][A-Za-z0-9._-]*$ ]] || [ "$repo" = . ] || [ "$repo" = .. ]; then
    echo "$repo: not a repository name" >&2; exit 2
  fi
done

status=0
for repo in "$@"; do
  if [ -n "$visibility" ]; then
    if err=$("$GH" api "repos/$ORG/$repo" --jq .id 2>&1 >/dev/null); then
      :  # already there: only the settings are applied
    elif [[ "$err" == *"HTTP 404"* ]]; then
      if ! "$GH" api -X POST "orgs/$ORG/repos" -f name="$repo" -f visibility="$visibility" -F auto_init=true "${SETTINGS[@]}" --jq .id >/dev/null; then
        echo "$repo: creation failed" >&2; status=1; continue
      fi
    else
      echo "$repo: cannot tell whether it exists: $err" >&2; status=1; continue
    fi
  fi
  if ! "$GH" api -X PATCH "repos/$ORG/$repo" "${SETTINGS[@]}" --jq .id >/dev/null; then
    echo "$repo: settings not applied" >&2; status=1; continue
  fi
  if ! got=$("$GH" api "repos/$ORG/$repo" --jq "$READ"); then
    echo "$repo: settings not read back" >&2; status=1; continue
  fi
  if [ "$got" = "$EXPECTED" ]; then
    echo "$repo: $got"
  else
    echo "$repo: read back '$got', expected '$EXPECTED'" >&2; status=1
  fi
done
exit "$status"
