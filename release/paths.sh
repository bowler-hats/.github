#!/usr/bin/env bash
# Paths that the calling repository gives the shared workflows (image workflows: build context, Dockerfile, Trivy policy):
# each is relative, has no `..`, and stays inside the repository's checkout once its links are resolved, so that a link
# cannot make Docker or Trivy read a file of the runner (its credentials).
# Usage: paths.sh <checkout> <path>...       (an empty path is skipped)
set -euo pipefail
root=$(realpath -e "${1:?checkout}"); shift
fail() { echo "::error::paths: $*" >&2; exit 1; }
for p in "$@"; do
  [ -n "$p" ] || continue
  [[ $p =~ ^[A-Za-z0-9._/-]+$ ]] || fail "'$p': letters, digits, . _ - / only"
  [[ $p != /* ]] || fail "'$p' is absolute: give it relative to the repository"
  [[ /$p/ != */../* ]] || fail "'$p' climbs out (..)"
  real=$(realpath -e "$root/$p" 2>/dev/null) || fail "'$p' does not exist in the repository"
  [ "$real" = "$root" ] || [[ $real == "$root"/* ]] || fail "'$p' leads outside the repository (a link)"
done
