#!/usr/bin/env bash
# Trivy on local or pulled images (reusable workflow image.yml), without lending the Docker socket to the scanner: the
# Trivy image is pinned by version and digest (TRIVY_IMAGE), each image is exported as an archive and mounted read-only.
# Fails on a CRITICAL vulnerability that has a fix; HIGH and CRITICAL ones are listed in the log. TRIVY_IGNORE: an
# optional Rego policy of the calling repository that leaves out findings which cannot concern it, each with its
# reason: a regular file inside TRIVY_ROOT (the repository's checkout), run in the scanner's container, which receives no
# token. The scanner runs as the calling user, so that its cache stays removable.
# Usage: trivy.sh <image>...
set -euo pipefail
: "${TRIVY_IMAGE:?TRIVY_IMAGE: Trivy image pinned by version and digest}"
[[ $TRIVY_IMAGE =~ @sha256:[0-9a-f]{64}$ ]] || { echo "::error::trivy: TRIVY_IMAGE is not pinned by digest" >&2; exit 1; }
policy=()
if [ -n "${TRIVY_IGNORE:-}" ]; then
  # A regular file of the calling repository's checkout (TRIVY_ROOT), never a link: Docker would mount what it points at.
  root=$(realpath -e "${TRIVY_ROOT:?TRIVY_ROOT: checkout of the calling repository}")
  [ -f "$TRIVY_IGNORE" ] && [ ! -L "$TRIVY_IGNORE" ] || { echo "::error::trivy: $TRIVY_IGNORE is missing or not a regular file" >&2; exit 1; }
  real=$(realpath -e "$TRIVY_IGNORE")
  [[ $real == "$root"/* ]] || { echo "::error::trivy: $TRIVY_IGNORE is outside the repository" >&2; exit 1; }
  policy=(-v "$real:/ignore.rego:ro")
fi
workdir=$(mktemp -d); trap 'rm -rf "$workdir"' EXIT
mkdir -p "$workdir/cache"
failures=0
for image in "$@"; do
  docker save -o "$workdir/image.tar" "$image"
  trivy() { docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$workdir/image.tar:/image.tar:ro" \
    -v "$workdir/cache:/cache" ${policy[@]+"${policy[@]}"} "$TRIVY_IMAGE" image --cache-dir /cache --quiet \
    ${policy[@]+--ignore-policy /ignore.rego} --input /image.tar "$@"; }
  echo "== $image"
  trivy --severity HIGH,CRITICAL --format table || true
  trivy --severity CRITICAL --ignore-unfixed --exit-code 1 --format table >/dev/null ||
    { echo "::error::trivy: critical vulnerability fixed upstream in $image"; failures=$((failures + 1)); }
done
[ "$failures" -eq 0 ]
