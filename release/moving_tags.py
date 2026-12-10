"""Moving tags of an image just published by image.yml: prints, one per line, the tags among `latest`, `X` and `X.Y`
that the new version X.Y.Z takes, each only when it is the highest version of its scope on the registry (all
versions for `latest`, those of X for `X`, those of X.Y for `X.Y`), so that a fix of an older line or a late run never
moves a tag backward; no `0` for a 0.x version (the 0.x lines are not compatible with one another). The versions are
the registry's X.Y.Z tags, read through its token endpoint and `tags/list`, page by page (`Link` header, the same
host only). Standard library only.
Run: GH_TOKEN=<token> python3 moving_tags.py ghcr.io/<owner>/<image> <vX.Y.Z | X.Y.Z>   (ACTOR: the token's user)"""

import base64
import json
import os
import re
import sys
import urllib.parse
import urllib.request

VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
MAX_PAGES = 1000


def parse(version):
    m = VERSION.fullmatch(version)
    return tuple(int(n) for n in m.groups()) if m else None


def plan(version, tags):
    """The moving tags `version` (X.Y.Z) takes, given the registry's tags (the new version among them or not)."""
    new = parse(version)
    if new is None:
        raise ValueError("version '%s' is not X.Y.Z" % version)
    known = {v for v in map(parse, tags) if v} | {new}
    out = []
    if new == max(known):
        out.append("latest")
    if new[0] > 0 and new == max(v for v in known if v[0] == new[0]):
        out.append("%d" % new[0])
    if new == max(v for v in known if v[:2] == new[:2]):
        out.append("%d.%d" % new[:2])
    return out


def next_page(link, host):
    """The `rel="next"` address of a `Link` header, on `host` only, or None."""
    m = re.search(r'<([^>]*)>\s*;\s*rel="next"', link or "")
    if not m:
        return None
    url = urllib.parse.urljoin("https://%s/" % host, m.group(1))
    if not url.startswith("https://%s/v2/" % host):
        raise ValueError("next page outside the registry: %s" % url)
    return url


def registry_tags(name, user, token, opener=urllib.request.urlopen):
    host, _, path = name.partition("/")
    query = urllib.parse.urlencode({"scope": "repository:%s:pull" % path, "service": host})
    basic = base64.b64encode(("%s:%s" % (user, token)).encode()).decode()
    with opener(urllib.request.Request("https://%s/token?%s" % (host, query),
                                       headers={"Authorization": "Basic " + basic}), timeout=30) as r:
        bearer = json.load(r)["token"]
    url, tags = "https://%s/v2/%s/tags/list?n=1000" % (host, path), []
    for _ in range(MAX_PAGES):
        with opener(urllib.request.Request(url, headers={"Authorization": "Bearer " + bearer}), timeout=30) as r:
            tags += json.load(r).get("tags") or []
            url = next_page(r.headers.get("Link"), host)
        if not url:
            return tags
    raise RuntimeError("more than %d pages of tags" % MAX_PAGES)


def main(argv):
    if len(argv) != 3 or not re.fullmatch(r"ghcr\.io/[a-z0-9-]+/[a-z0-9]+(?:[._-][a-z0-9]+)*", argv[1]):
        sys.exit("usage: moving_tags.py ghcr.io/<owner>/<image> <vX.Y.Z>")
    version = argv[2][1:] if argv[2].startswith("v") else argv[2]
    tags = registry_tags(argv[1], os.environ.get("ACTOR") or "token", os.environ["GH_TOKEN"])
    if version not in tags:
        sys.exit("%s:%s is not on the registry" % (argv[1], version))
    print("\n".join(plan(version, tags)))


if __name__ == "__main__":
    main(sys.argv)
