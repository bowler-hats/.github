#!/usr/bin/env bash
# Installs the guard's pinned tools in the directory given as $1: a Python virtual environment from hashed requirements
# (PyYAML, zizmor), and the gitleaks and actionlint binaries checked against the SHA-256 of their release (tools.env).
# With --python-only as $2, only the environment (jobs juge and verrou, which run no tool).
set -euo pipefail
dir=$1
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$dir"
python3 -m venv "$dir/venv"
"$dir/venv/bin/python" -m pip install --disable-pip-version-check --quiet --no-deps --only-binary :all: \
  --require-hashes -r "$here/requirements.txt"
[ "${2:-}" = "--python-only" ] && exit 0
# shellcheck source=garde/tools.env
. "$here/tools.env"
fetch() { # name url sha256
  curl -fsSL --retry 3 -o "$dir/$1.tgz" "$2"
  echo "$3  $dir/$1.tgz" | sha256sum -c --quiet -
  tar xzf "$dir/$1.tgz" -C "$dir" "$1"
  rm "$dir/$1.tgz"
}
fetch gitleaks "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" "$GITLEAKS_SHA256"
fetch actionlint "https://github.com/rhysd/actionlint/releases/download/v${ACTIONLINT_VERSION}/actionlint_${ACTIONLINT_VERSION}_linux_amd64.tar.gz" "$ACTIONLINT_SHA256"
mkdir -p "$dir/no-ignore" # empty: gitleaks reads no .gitleaksignore of the pull request
