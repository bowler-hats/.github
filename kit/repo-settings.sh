#!/usr/bin/env bash
# Applies the organization's repository settings that GitHub keeps per repository (no organization-level default
# exists for them), then reads them back. The settings are the file repo-settings.json beside this script and nowhere
# else: it is the body of the call that sets them, and the organization's control compares every repository to it. Run it
# once for every new repository, right after creating it, and again whenever the control reports a gap. Idempotent.
#
# Usage: kit/repo-settings.sh [--create public|private] <repo> [<repo>...]
#   --create  creates the repository in the organization first (skipped when it already exists), with a first commit
#             (README) so that its default branch exists and its first content arrives by pull request, as the rulesets require
# Environment: ORG (default bowler-hats), GH (default gh). Needs an organization owner's gh: GitHub sets
# the deletion of merged branches only for an owner (the read-back catches a call accepted without effect).
# Exit codes: 0 every repository applied and read back; 1 at least one failed (named on stderr); 2 usage.
set -uo pipefail

ORG="${ORG:-bowler-hats}"
GH="${GH:-gh}"
SETTINGS="$(dirname "${BASH_SOURCE[0]}")/repo-settings.json"
if ! wanted=$(cat "$SETTINGS") || [ -z "$wanted" ]; then echo "$SETTINGS: not readable" >&2; exit 2; fi
# Evaluated by gh itself (no jq needed): "ok", or each setting read back with another value.
READ="$wanted as \$wanted | . as \$got | [\$wanted | to_entries[] | select(\$got[.key] != .value) | \"\\(.key)=\\(\$got[.key])\"]
  | if (\$wanted | length) == 0 then \"no setting\" elif length == 0 then \"ok\" else join(\", \") end"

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
      if ! "$GH" api -X POST "orgs/$ORG/repos" -f name="$repo" -f visibility="$visibility" -F auto_init=true --jq .id >/dev/null; then
        echo "$repo: creation failed" >&2; status=1; continue
      fi
    else
      echo "$repo: cannot tell whether it exists: $err" >&2; status=1; continue
    fi
  fi
  if ! "$GH" api -X PATCH "repos/$ORG/$repo" --input "$SETTINGS" --jq .id >/dev/null; then
    echo "$repo: settings not applied" >&2; status=1; continue
  fi
  if ! got=$("$GH" api "repos/$ORG/$repo" --jq "$READ"); then
    echo "$repo: settings not read back" >&2; status=1; continue
  fi
  if [ "$got" = ok ]; then
    echo "$repo: settings applied and read back"
  else
    echo "$repo: read back with another value than $SETTINGS: $got" >&2; status=1
  fi
done
exit "$status"
