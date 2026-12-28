#!/usr/bin/env bash
# An image built once for every platform, then scanned, before anything is published (image-build.yml, image.yml).
# `build`: one build of all PLATFORMS (linux/amd64,linux/arm64...) with the job's buildx builder (QEMU for a foreign
# platform), with its SBOM and its provenance (mode max), written as an OCI layout, the directory LAYOUT (nothing is
# pushed nor loaded); the digest of its index goes to GITHUB_OUTPUT (`digest`). `scan` hands each platform's image of
# that layout, by its manifest, to trivy.sh: what is scanned is what push-layout.sh publishes, byte for byte.
# build: CONTEXT, FILE (optional, default <CONTEXT>/Dockerfile), BUILD_ARGS (one NAME=value per line), PLATFORMS, LAYOUT.
# scan: PLATFORMS, LAYOUT, and what trivy.sh reads (TRIVY_IMAGE, TRIVY_IGNORE, TRIVY_ROOT).
# Usage: platforms.sh build|scan
set -euo pipefail
here=$(dirname "$0")
: "${PLATFORMS:?PLATFORMS: platforms separated by commas}" "${LAYOUT:?LAYOUT: directory of the OCI layout}"
[[ $PLATFORMS =~ ^[a-z0-9._/-]+(,[a-z0-9._/-]+)*$ ]] || { echo "::error::platforms: '$PLATFORMS' refused" >&2; exit 1; }
IFS=, read -r -a platforms <<<"$PLATFORMS"

case "${1:-}" in
  build)
    : "${CONTEXT:?CONTEXT: build context}"
    args=()
    [ -z "${FILE:-}" ] || args+=(--file "$FILE")
    while IFS= read -r line; do
      line="${line#"${line%%[![:space:]]*}"}"; line="${line%"${line##*[![:space:]]}"}"
      # A quote would reach the build as part of the value, where Docker's own action would have removed it: refused.
      [[ $line != *[\"$'\r']* ]] || { echo "::error::platforms: a build argument with a double quote or a carriage return is refused" >&2; exit 1; }
      [ -z "$line" ] || args+=(--build-arg "$line")
    done <<<"${BUILD_ARGS:-}"
    [ ! -e "$LAYOUT" ] || { echo "::error::platforms: $LAYOUT already exists" >&2; exit 1; }
    builder="${GITHUB_SERVER_URL:-}/${GITHUB_REPOSITORY:-}/actions/runs/${GITHUB_RUN_ID:-}/attempts/${GITHUB_RUN_ATTEMPT:-}"
    docker buildx build --platform "$PLATFORMS" --output "type=oci,tar=false,dest=$LAYOUT" \
      --provenance "mode=max,builder-id=$builder" --sbom=true ${args[@]+"${args[@]}"} -- "$CONTEXT"
    digest=$(jq -r 'if (.manifests | length) == 1 then .manifests[0].digest else empty end' "$LAYOUT/index.json")
    [[ $digest =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "::error::platforms: $LAYOUT does not hold one image" >&2; exit 1; }
    echo "Built: $digest"
    echo "digest=$digest" >> "${GITHUB_OUTPUT:-/dev/null}"
    ;;
  scan)
    index=$(jq -r '.manifests[0].digest' "$LAYOUT/index.json")
    # An image index lists the image of each platform, then their attestations (SBOM, provenance), which are not images.
    mapfile -t manifests < <(jq -c '.manifests[] | select(.annotations["vnd.docker.reference.type"] != "attestation-manifest")' \
      "$LAYOUT/blobs/sha256/${index#sha256:}")
    [ "${#manifests[@]}" -eq "${#platforms[@]}" ] ||
      { echo "::error::platforms: ${#manifests[@]} images in $LAYOUT for the platforms '$PLATFORMS'" >&2; exit 1; }
    views=$(mktemp -d "$LAYOUT.scan.XXXXXX"); trap 'rm -rf "$views"' EXIT
    for manifest in "${manifests[@]}"; do
      # The same blobs (hard links) under an index that names this platform's manifest alone: Trivy reads one image.
      view="$views/$(jq -r '.platform | [.os, .architecture, .variant // empty] | join("-")' <<<"$manifest")"
      mkdir "$view"
      cp -al "$LAYOUT/blobs" "$LAYOUT/oci-layout" "$view/"
      jq -n --argjson m "$manifest" '{schemaVersion: 2, manifests: [$m]}' > "$view/index.json"
    done
    bash "$here/trivy.sh" "$views"/*
    ;;
  *)
    echo "usage: platforms.sh build|scan" >&2; exit 2
    ;;
esac
