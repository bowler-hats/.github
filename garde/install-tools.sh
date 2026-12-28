#!/usr/bin/env bash
# Installs the guard's pinned tools in the directory given as $1: a Python virtual environment from hashed requirements
# (PyYAML, zizmor), and the gitleaks, actionlint and shellcheck binaries checked against the SHA-256 of their release (tools.env).
# With --python-only as $2, only the environment (job juge, and verrou in the former three-job form, which run no tool). With --gitleaks, the
# environment and gitleaks for this computer (linux or macOS, x64 or arm64): the plugin's hook before a push (GH-69).
set -euo pipefail
dir=$1
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$dir"
# -I: neither the PYTHON* variables, the user's site-packages nor a module in the current folder load (GH-86)
python3 -I -m venv "$dir/venv"
"$dir/venv/bin/python" -I -m pip install --disable-pip-version-check --quiet --no-deps --only-binary :all: \
  --require-hashes -r "$here/requirements.txt"
[ "${2:-}" = "--python-only" ] && exit 0
# shellcheck source=garde/tools.env
. "$here/tools.env"
fetch() { # name url sha256 [folder of the archive that holds it]
  curl -fsSL --retry 3 -o "$dir/$1.tgz" "$2"
  if command -v sha256sum >/dev/null; then
    echo "$3  $dir/$1.tgz" | sha256sum -c --quiet -
  else
    echo "$3  $dir/$1.tgz" | shasum -a 256 -c --quiet -
  fi
  if [ -n "${4:-}" ]; then
    tar xzf "$dir/$1.tgz" -C "$dir" --strip-components=1 "$4/$1"
  else
    tar xzf "$dir/$1.tgz" -C "$dir" "$1"
  fi
  rm "$dir/$1.tgz"
}
if [ "${2:-}" = "--gitleaks" ]; then
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) platform=linux_x64 sum=$GITLEAKS_SHA256 ;;
    Linux-aarch64 | Linux-arm64) platform=linux_arm64 sum=$GITLEAKS_SHA256_linux_arm64 ;;
    Darwin-x86_64) platform=darwin_x64 sum=$GITLEAKS_SHA256_darwin_x64 ;;
    Darwin-arm64) platform=darwin_arm64 sum=$GITLEAKS_SHA256_darwin_arm64 ;;
    *) echo "no pinned gitleaks for $(uname -s) $(uname -m)" >&2; exit 1 ;;
  esac
  fetch gitleaks "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_${platform}.tar.gz" "$sum"
  mkdir -p "$dir/no-ignore"
  exit 0
fi
fetch gitleaks "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" "$GITLEAKS_SHA256"
fetch actionlint "https://github.com/rhysd/actionlint/releases/download/v${ACTIONLINT_VERSION}/actionlint_${ACTIONLINT_VERSION}_linux_amd64.tar.gz" "$ACTIONLINT_SHA256"
fetch shellcheck "https://github.com/koalaman/shellcheck/releases/download/v${SHELLCHECK_VERSION}/shellcheck-v${SHELLCHECK_VERSION}.linux.x86_64.tar.gz" "$SHELLCHECK_SHA256" "shellcheck-v${SHELLCHECK_VERSION}"
mkdir -p "$dir/no-ignore" # empty: gitleaks reads no .gitleaksignore of the pull request
