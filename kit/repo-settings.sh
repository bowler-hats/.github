#!/usr/bin/env bash
# Applies the organization's repository settings that GitHub keeps per repository (no organization-level default
# exists for them), then reads them back. The settings are the file repo-settings.json beside this script and nowhere
# else: it is the body of the call that sets them, and the organization's control compares every repository to it. Run it
# whenever the control reports a gap; ticking the same boxes in the repository's settings does as well. Idempotent.
#
# Usage: kit/repo-settings.sh <repo> [<repo>...]
# The owner creates a repository in the browser, with the prefilled form kit/README.md gives: a cloud session is refused
# the creation as well as these settings (tried on 2026-12-31). Nothing waits for them.
# An old name, which GitHub still answers for, is refused: the settings would go to the repository that left it.
# Environment: ORG (default bowler-hats), GH (default gh). Needs an organization owner's gh, on the owner's machine: GitHub
# sets the deletion of merged branches only for an owner (the read-back catches a call accepted without effect).
# Exit codes: 0 every repository applied and read back; 1 at least one failed (named on stderr); 2 usage.
set -uo pipefail

ORG="${ORG:-bowler-hats}"
GH="${GH:-gh}"
SETTINGS="$(dirname "${BASH_SOURCE[0]}")/repo-settings.json"
if ! wanted=$(cat "$SETTINGS") || [ -z "$wanted" ]; then echo "$SETTINGS: not readable" >&2; exit 2; fi
# Evaluated by gh itself (no jq needed): "ok", or each setting read back with another value.
READ="$wanted as \$wanted | . as \$got | [\$wanted | to_entries[] | select(\$got[.key] != .value) | \"\\(.key)=\\(\$got[.key])\"]
  | if (\$wanted | length) == 0 then \"no setting\" elif length == 0 then \"ok\" else join(\", \") end"

[ $# -ge 1 ] || { echo "usage: $0 <repo>..." >&2; exit 2; }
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
  if ! full_name=$("$GH" api "repos/$ORG/$repo" --jq .full_name 2>&1); then
    echo "$repo: settings not applied, repository not read: $full_name" >&2; status=1; continue
  fi
  if [ "$(lower "$full_name")" != "$(lower "$ORG/$repo")" ]; then
    echo "$repo: old name of $full_name, nothing changed" >&2; status=1; continue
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
