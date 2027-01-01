#!/usr/bin/env bash
# What site/build.py needs, pinned by hash: the site generator in the Python environment given as $1 (requirements.txt),
# the font and the diagram library beside this file (package-lock.json).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
python3 -I -m venv "$1"
"$1/bin/python" -I -m pip install --disable-pip-version-check --quiet --no-deps --only-binary :all: --require-hashes -r "$here/requirements.txt" &
pip=$!
(cd "$here" && npm ci --ignore-scripts --no-audit --no-fund --loglevel=error)
wait "$pip"
