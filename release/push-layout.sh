#!/usr/bin/env bash
# Publishes an image built and scanned by another job, as it is (image.yml): the OCI layout that platforms.sh wrote is
# copied to the registry with its attestations, digests unchanged. Nothing of it is run or built here: it is data.
# Its index must be the digest the build announced (DIGEST), read again from the registry after the copy. A version is
# published once: REF already there with another digest is refused; with the same digest, an earlier attempt of this run
# pushed it, and the steps that follow (attestation, moving tags) go on.
# Usage: REF=<name:version> DIGEST=sha256:... push-layout.sh <layout>
set -euo pipefail
layout=${1:?directory of the OCI layout}
: "${REF:?REF: name:version}" "${DIGEST:?DIGEST: digest the build announced}"
[[ $DIGEST =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "::error::push: no digest ('$DIGEST')" >&2; exit 1; }
index=$(jq -r '[.manifests[].digest] | join(" ")' "$layout/index.json")
[ "$index" = "$DIGEST" ] || { echo "::error::push: the archive holds '$index', the build announced $DIGEST" >&2; exit 1; }
# The name of a blob is its digest, but nothing has checked it yet: read it before the copy, not only after (the blobs
# this index lists are checked by skopeo as it reads them).
sha256sum --status -c <<<"${DIGEST#sha256:}  $layout/blobs/sha256/${DIGEST#sha256:}" ||
  { echo "::error::push: the index of the archive is not $DIGEST" >&2; exit 1; }
published() { docker buildx imagetools inspect "$REF" --format '{{json .Manifest}}'; }
if out=$(published 2>&1); then
  got=$(jq -r .digest <<<"$out")
  [ "$got" = "$DIGEST" ] || { echo "::error::$REF is already on GHCR ($got): a version is published once" >&2; exit 1; }
  echo "$REF is already there with this digest: an earlier attempt pushed it"
  exit 0
fi
grep -qiE 'not found|manifest unknown' <<<"$out" || { echo "::error::cannot tell whether $REF exists: $out" >&2; exit 1; }
skopeo copy --all --preserve-digests --retry-times 3 "oci:$layout" "docker://$REF"
got=$(published | jq -r .digest)
[ "$got" = "$DIGEST" ] || { echo "::error::$REF is $got on the registry, not $DIGEST" >&2; exit 1; }
echo "Published: $REF@$DIGEST"
