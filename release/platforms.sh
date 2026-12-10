#!/usr/bin/env bash
# Every platform of an image built and scanned before anything is published (image-build.yml, image.yml): `docker load`
# takes one platform per image, so each platform of PLATFORMS (linux/amd64,linux/arm64...) is built on its own with the
# job's buildx builder (QEMU for a foreign platform) and loaded as <IMAGE>:test-<platform with / as ->; `scan` hands
# them all to trivy.sh, which scans each in turn. The published multi-platform build that follows, on the same builder
# with the same context, Dockerfile and build arguments, reuses their layers through the builder's cache: a second
# build, not the same artifact (a layer evicted from the cache, or an `ADD <url>`, is built again).
# build: CONTEXT, FILE (optional, default <CONTEXT>/Dockerfile), BUILD_ARGS (one NAME=value per line), IMAGE, PLATFORMS.
# scan: IMAGE, PLATFORMS, and what trivy.sh reads (TRIVY_IMAGE, TRIVY_IGNORE, TRIVY_ROOT).
# Usage: platforms.sh build|scan
set -euo pipefail
here=$(dirname "$0")
: "${IMAGE:?IMAGE: image name}" "${PLATFORMS:?PLATFORMS: platforms separated by commas}"
[[ $IMAGE =~ ^[a-z0-9]+([._-][a-z0-9]+)*$ ]] || { echo "::error::platforms: image name '$IMAGE' refused" >&2; exit 1; }
[[ $PLATFORMS =~ ^[a-z0-9._/-]+(,[a-z0-9._/-]+)*$ ]] || { echo "::error::platforms: '$PLATFORMS' refused" >&2; exit 1; }
IFS=, read -r -a platforms <<<"$PLATFORMS"
tags=()
for platform in "${platforms[@]}"; do
  tags+=("$IMAGE:test-${platform//\//-}")
done

case "${1:-}" in
  build)
    : "${CONTEXT:?CONTEXT: build context}"
    args=()
    [ -z "${FILE:-}" ] || args+=(--file "$FILE")
    while IFS= read -r line; do
      line="${line#"${line%%[![:space:]]*}"}"; line="${line%"${line##*[![:space:]]}"}"
      # build-push-action reads build-args as CSV and unquotes them: a quote would make the scanned build differ from
      # the published one, so a line with a quote is refused rather than read two ways.
      [[ $line != *[\"$'\r']* ]] || { echo "::error::platforms: a build argument with a double quote or a carriage return is refused" >&2; exit 1; }
      [ -z "$line" ] || args+=(--build-arg "$line")
    done <<<"${BUILD_ARGS:-}"
    for i in "${!platforms[@]}"; do
      echo "== ${platforms[$i]} -> ${tags[$i]}"
      # Attestations belong to the published build; the loaded image only feeds Trivy.
      docker buildx build --platform "${platforms[$i]}" --load --provenance=false --sbom=false \
        --tag "${tags[$i]}" ${args[@]+"${args[@]}"} -- "$CONTEXT"
    done
    ;;
  scan)
    bash "$here/trivy.sh" "${tags[@]}"
    ;;
  *)
    echo "usage: platforms.sh build|scan" >&2; exit 2
    ;;
esac
