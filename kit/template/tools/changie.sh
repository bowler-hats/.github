#!/usr/bin/env bash
# Runs changie at a pinned version: downloads its release once into a cache folder, checked against the SHA-256 that
# changie publishes (checksums.txt of the release), then runs it with the arguments given. Nothing to install by hand,
# the same version for every session and the CI. Bump: VERSION and the four sums, read from that release's checksums.txt.
# Non-interactive use (sessions, CI): `tools/changie.sh new --kind Fix --body "Two sentences."`.
set -euo pipefail
VERSION=1.27.0
case "$(uname -s)_$(uname -m)" in
  Linux_x86_64) platform=linux_amd64 sum=c913a4147606a1a4e692ae232b99af5b8c539416f5110d7e94cff431d0b3d685 ;;
  Linux_aarch64 | Linux_arm64) platform=linux_arm64 sum=e736a97c92c387d84761c7595e19589c487dd655a15f68d4ff88b803c13ef33e ;;
  Darwin_x86_64) platform=darwin_amd64 sum=b2ccd31fa71c61e85b84ef2a27b67f4faf206fbc5c6df137512835459498f795 ;;
  Darwin_arm64) platform=darwin_arm64 sum=4cda4f60b7b84266ee746fdb3cf57979340d48ccbf29c41bc2c0843431135ec0 ;;
  *) echo "changie.sh: no pinned build for $(uname -s) $(uname -m)" >&2; exit 1 ;;
esac
dir=${XDG_CACHE_HOME:-$HOME/.cache}/changie/$VERSION-$platform
if [ ! -x "$dir/changie" ]; then
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  curl -fsSL --retry 3 -o "$tmp/changie.tgz" \
    "https://github.com/miniscruff/changie/releases/download/v$VERSION/changie_${VERSION}_$platform.tar.gz"
  if command -v sha256sum >/dev/null; then got=$(sha256sum "$tmp/changie.tgz"); else got=$(shasum -a 256 "$tmp/changie.tgz"); fi
  [ "${got%% *}" = "$sum" ] || { echo "changie.sh: checksum mismatch for changie $VERSION $platform" >&2; exit 1; }
  tar xzf "$tmp/changie.tgz" -C "$tmp" changie
  mkdir -p "$dir"
  mv "$tmp/changie" "$dir/changie"
  rm -rf "$tmp"
  trap - EXIT
fi
# changie names a fragment to the second: a second one of the same kind would silently replace the first.
if [ "${1:-}" = new ]; then
  unreleased=$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.changes/unreleased
  while compgen -G "$unreleased/*-$(date +%Y%m%d-%H%M%S).yaml" >/dev/null; do sleep 0.2; done
fi
exec "$dir/changie" "$@"
