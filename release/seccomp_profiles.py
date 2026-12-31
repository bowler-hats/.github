"""Seccomp profiles of a deploy compose (deliver.sh). Docker Compose reads `security_opt: seccomp=./name.json` on the
machine that runs it, next to the compose: the file has to be delivered with it. The compose is the list: each profile a
service names is copied from the artifact under a name that carries its digest (`name-<12 hex>.json`), and the compose
names it so, because Compose does not see a change of the content alone and would keep the old container. Refused: a
path that is not a plain `.json` name next to the compose, a variable in a seccomp option or in an option's name, a missing
file, a link, a file over 256 KiB, one that is not a JSON object with a `defaultAction`. A file of the artifact nothing names is said, never
delivered. Without a profile, the compose is copied as it is.
Prints the names delivered, one per line; exits 1 with the reason on stderr. Needs PyYAML (the guard's environment).
Usage: python3 seccomp_profiles.py <folder of the artifact> <folder to write to>"""
import hashlib
import json
import os
import re
import stat
import sys

import yaml

COMPOSE = "docker-compose.yml"
KNOWN = (COMPOSE, "env.example")
NAME = re.compile(r"(\./)?([A-Za-z0-9][A-Za-z0-9._-]*)\.json")
LIMIT = 256 * 1024


class Refused(Exception):
    pass


def cited(doc):
    """The paths of the profiles the services name."""
    out = set()
    for name, service in doc["services"].items():
        options = service.get("security_opt")
        if options is not None and not isinstance(options, list):
            raise Refused("service %s: security_opt is not a list" % name)
        for option in options or ():
            if not isinstance(option, str):
                raise Refused("service %s: %r in security_opt is not text" % (name, option))
            if re.match(r"\s*(seccomp\s*[=:].*\$|[^=:]*\$)", option, re.S):
                raise Refused("service %s: a variable in security_opt (%r), write its value" % (name, option))
            m = re.fullmatch(r"\s*seccomp\s*[=:](.*)", option, re.S)
            if m and m[1] not in ("builtin", "unconfined"):
                if not NAME.fullmatch(m[1]):
                    raise Refused("service %s: seccomp profile %r is not a .json file next to the compose" % (name, m[1]))
                out.add(m[1])
    return out


def profile(folder, path):
    """The bytes of a profile, once checked."""
    full = os.path.join(folder, path)
    try:
        info = os.lstat(full)
    except OSError:
        raise Refused("seccomp profile %s is not in the artifact" % path) from None
    if not stat.S_ISREG(info.st_mode):
        raise Refused("seccomp profile %s is not a regular file" % path)
    if info.st_size > LIMIT:
        raise Refused("seccomp profile %s is over %d bytes" % (path, LIMIT))
    with open(full, "rb") as f:
        data = f.read()
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise Refused("seccomp profile %s is not JSON in UTF-8" % path) from None
    if not isinstance(doc, dict) or not re.match("SCMP_ACT_", str(doc.get("defaultAction"))):
        raise Refused("seccomp profile %s has no defaultAction" % path)
    return data


def renamed(x, change, here=False):
    """The document with the names changed in `security_opt`, or in a block a service may take it from (`x-...`)."""
    if isinstance(x, dict):
        return {k: renamed(v, change, here or k == "security_opt" or str(k).startswith("x-")) for k, v in x.items()}
    if isinstance(x, list):
        return [renamed(v, change, here) for v in x]
    return change(x) if here and isinstance(x, str) else x


def deliver(folder, out):
    with open(os.path.join(folder, COMPOSE), "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8")
    doc = yaml.safe_load(text)
    files, names = {}, {}
    for path in sorted(cited(doc)):
        data = profile(folder, path)
        name = "%s-%s.json" % (NAME.fullmatch(path)[2], hashlib.sha256(data).hexdigest()[:12])
        files[name], names[path] = data, "./" + name
    if names:
        entry = re.compile(r"(seccomp\s*[=:])(%s)(?![A-Za-z0-9._/-])" % "|".join(map(re.escape, names)))

        def change(s):
            return entry.sub(lambda m: m[1] + names[m[2]], s)
        # The text is changed in place, never written again from YAML, then read back: it must say the same thing.
        new = change(text)
        again = yaml.safe_load(new)
        if again != renamed(doc, change):
            raise Refused("the seccomp profile's name cannot be changed in the compose: write `seccomp=./name.json` plainly")
        raw = new.encode("utf-8")
    files[COMPOSE] = raw
    for name, data in files.items():
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    left = sorted(set(os.listdir(folder)) - set(KNOWN) - {p.removeprefix("./") for p in names})
    if left:
        print("::notice::deliver: not delivered, the compose does not name it: %s" % ", ".join(map(ascii, left)),
              file=sys.stderr)
    return sorted(set(files) - {COMPOSE})


def main(folder, out):
    try:
        for name in deliver(folder, out):
            print(name)
    except (Refused, yaml.YAMLError, UnicodeDecodeError, RecursionError) as e:
        print(e or type(e).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
