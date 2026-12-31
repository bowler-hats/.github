#!/usr/bin/env bash
# Applies the organization's repository settings that GitHub keeps per repository (no organization-level default
# exists for them), then reads them back. The settings are the file repo-settings.json beside this script and nowhere
# else: it is the body of the call that sets them, and the organization's control compares every repository to it. Run it
# once for every new repository, right after creating it, and again whenever the control reports a gap. Idempotent.
#
# Usage: kit/repo-settings.sh [--create public|private] <repo> [<repo>...]
#        kit/repo-settings.sh --create public|private --description <text> <repo>
#   --create  creates the repository in the organization first (skipped when it already exists with that visibility), with
#             a first commit (README) so that its default branch exists and its first content arrives by pull request, as the
#             rulesets require. A name that a renamed repository left behind is free: it is created, and the redirect ends
#   --description  the line GitHub shows under the name: the first sentence of the README
# Without --create, an old name is refused: the settings would go to the repository that left it.
# Environment: ORG (default bowler-hats), GH (default gh). Needs an organization owner's gh: GitHub sets
# the deletion of merged branches only for an owner (the read-back catches a call accepted without effect). A cloud
# session can only create a private repository; a public one, or a setting to change, takes the owner's own machine.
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
about=""
if [ "${1:-}" = "--description" ]; then
  if [ -z "$visibility" ] || [ $# -ne 3 ] || [ -z "$2" ] || [[ "$2" == *[[:cntrl:]]* ]]; then
    echo "usage: $0 --create public|private --description <one line> <repo>" >&2; exit 2
  fi
  about=${2//\\/\\\\}; about="\"description\": \"${about//\"/\\\"}\", "
  shift 2
fi
[ $# -ge 1 ] || { echo "usage: $0 [--create public|private] <repo>..." >&2; exit 2; }
for repo in "$@"; do
  # GitHub's repository names; a leading dash or any other character (/, ?, #...) would address something else
  if [[ ! "$repo" =~ ^[A-Za-z0-9._][A-Za-z0-9._-]*$ ]] || [ "$repo" = . ] || [ "$repo" = .. ]; then
    echo "$repo: not a repository name" >&2; exit 2
  fi
done

lower() { printf %s "$1" | tr '[:upper:]' '[:lower:]'; }  # macOS ships bash 3.2, without ${x,,}

status=0
for repo in "$@"; do
  # GitHub answers for a renamed or transferred repository under its old name too: the name it gives back tells them apart.
  if found=$("$GH" api "repos/$ORG/$repo" --jq '"\(.full_name) \(.visibility)"' 2>&1); then
    full_name="${found% *}"
    if [ "$(lower "$full_name")" != "$(lower "$ORG/$repo")" ]; then
      if [ -z "$visibility" ]; then
        echo "$repo: old name of $full_name, nothing changed" >&2; status=1; continue
      fi
      create=1
    elif [ -n "$visibility" ] && [ "${found##* }" != "$visibility" ]; then
      echo "$repo: already exists as ${found##* }, not $visibility; nothing changed" >&2; status=1; continue
    else
      create=""  # already there: only the settings are applied
    fi
  elif [[ "$found" == *"HTTP 404"* ]]; then
    if [ -z "$visibility" ]; then echo "$repo: settings not applied, no such repository" >&2; status=1; continue; fi
    create=1
  else
    echo "$repo: cannot tell whether it exists: $found" >&2; status=1; continue
  fi
  if [ -n "$create" ]; then
    # The settings go with the creation: a cloud session may create a private repository, not change one afterwards. A
    # private one is asked for with `private` alone, the only form such a session is allowed.
    if [ "$visibility" = private ]; then ask='"private": true'; else ask='"visibility": "public"'; fi
    if ! printf '{"name": "%s", %s, "auto_init": true, %s%s' "$repo" "$ask" "$about" "${wanted#*\{}" |
      "$GH" api -X POST "orgs/$ORG/repos" --input - --jq .id >/dev/null; then
      echo "$repo: creation failed" >&2; status=1; continue
    fi
    if [ "$("$GH" api "repos/$ORG/$repo" --jq "$READ" 2>/dev/null)" = ok ]; then
      echo "$repo: settings applied and read back"; continue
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
