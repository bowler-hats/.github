"""`.env` of a deploy branch, made from a release's env.example (reusable workflow deliver.yml): every recommended value,
a `# NAME=value` line, becomes an active line, so that Dockhand, which reads the `.env` next to the compose, offers each
variable as a field and keeps following the file for a value left unchanged. Names in KEEP_COMMENTED stay commented
(an image override, for a rollback only). A header, when given, replaces the file's first line if it is a comment, or
goes on top. A secret never goes there: a name that looks like one (token, secret, password, key, PAT) must stay empty
or commented.
Usage: python3 dotenv.py <env.example> [--keep "NAME NAME"] [--header "text"] > .env"""
import argparse
import re
import sys

LINE = re.compile(r"^# ([A-Z][A-Z0-9_]*)=(.*)$")
ACTIVE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")    # as a dotenv reader may take it
SECRET_NAME = re.compile(r"(TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|(^|_)PASS(_|$)|(^|_)PAT(_|$)|(^|_)KEY(_|$)|APIKEY|"
                         r"ACCESSKEY|(^|_)AUTH(_|$)|PRIVATE|CREDENTIAL|COOKIE|SALT|DSN|JWT|BEARER)")
CREDENTIALS_IN_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^/\s@:]*:[^/\s@]+@")   # scheme://user:password@host
NOT_A_SECRET = re.compile(r"^(true|false|yes|no|on|off)$", re.I)     # a switch next to a secret's name (AUTH_ENABLED)


def dotenv(text, keep=(), header=""):
    lines = text.split("\n")
    out = []
    for line in lines:
        m = LINE.match(line)
        out.append("%s=%s" % (m.group(1), m.group(2)) if m and m.group(1) not in keep else line)
    if header:
        head = [h if h.startswith("#") else "# " + h for h in header.strip("\n").split("\n")]
        if out and out[0].startswith("#") and not LINE.match(out[0]):
            out[0:1] = head
        else:
            out[0:0] = head
    for line in out:
        m = ACTIVE.match(line)
        value = m.group(2).strip().strip("'\"") if m else ""
        if m and (SECRET_NAME.search(m.group(1).upper()) and value and not NOT_A_SECRET.match(value)
                  or CREDENTIALS_IN_URL.search(value)):
            raise ValueError("%s looks like a secret and has a value: leave it empty in env.example" % m.group(1))
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("example")
    p.add_argument("--keep", default="", help="names left commented, separated by spaces")
    p.add_argument("--header", default="")
    a = p.parse_args(argv)
    with open(a.example, encoding="utf-8") as f:
        text = f.read()
    try:
        sys.stdout.write(dotenv(text, set(a.keep.split()), a.header))
    except ValueError as e:
        print("::error::dotenv: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
