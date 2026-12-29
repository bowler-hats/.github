#!/usr/bin/env python3
"""Session guard at session start: says, in one line, when the npm of this machine would not hold back packages
younger than the configured delay (`min-release-age`, read by npm 11.10.0 and later; an older npm ignores it without a
word). Silent when npm is absent, when the check passes, and when npm cannot be read; never blocks (exit code 0
always). Standard library only.

Test: `python3 -I npm_age.py` prints nothing, or the line.
"""

import re
import shutil
import subprocess

MINIMUM = (11, 10)


def run(npm, *args):
    try:
        p = subprocess.run([npm, *args], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def check():
    npm = shutil.which("npm")
    if not npm:
        return None
    version = run(npm, "--version")
    m = re.match(r"(\d+)\.(\d+)", version or "")
    if not m:
        return None
    if (int(m[1]), int(m[2])) < MINIMUM:
        return (f"garde: npm {version} ignores min-release-age (npm 11.10.0 or later reads it): packages younger "
                "than the delay can be installed; say so to the user before any npm install.")
    age = run(npm, "config", "get", "min-release-age")
    if age is None:
        return None
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", age) or float(age) <= 0:
        return (f"garde: npm {version} has no min-release-age (read: {age[:40] or 'empty'}): packages younger than a "
                "delay can be installed; say so to the user before any npm install.")
    return None


def main():
    try:
        line = check()
    except Exception:  # an observer never fails the session
        line = None
    if line:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
