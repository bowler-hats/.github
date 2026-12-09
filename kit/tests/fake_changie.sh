#!/usr/bin/env bash
# A stand-in for changie, for the tests of tools/pret.sh: the next version is the last one plus a minor (v0.1.0 first);
# batch writes .changes/<version>.md from the fragments and removes them; merge rebuilds CHANGELOG.md.
set -euo pipefail
echo "$*" >> "$FAKE_CHANGIE_LOG"
last=$(find .changes -maxdepth 1 -name 'v*.md' 2>/dev/null | sed 's#.*/##; s#\.md$##' | sort -V | tail -1)
next() {
  [ -z "$last" ] && { echo v0.1.0; return; }
  IFS=. read -r ma mi _ <<<"${last#v}"
  echo "v$ma.$((mi + 1)).0"
}
fragments() { find .changes/unreleased -name '*.yaml' 2>/dev/null; }
case "$1 ${2:-}" in
  "--version ") [ -z "${FAKE_CHANGIE_BROKEN:-}" ] || { echo "checksum mismatch" >&2; exit 1; }; echo "changie version v0.0.0-fake" ;;
  "next auto") [ -n "$(fragments)" ] || { echo "no unreleased changes found for automatic bumping" >&2; exit 1; }; next ;;
  "batch auto") v=$(next); { echo "## $v"; for f in $(fragments); do sed -n 's/^body: //p' "$f"; done; } > ".changes/$v.md"; fragments | xargs rm -f ;;
  "merge "*) { echo "# Changelog"; for f in $(find .changes -maxdepth 1 -name 'v*.md' | sort -rV); do echo; cat "$f"; done; } > CHANGELOG.md ;;
  "latest "*) echo "$last" ;;
  *) echo "fake changie: unexpected $*" >&2; exit 1 ;;
esac
