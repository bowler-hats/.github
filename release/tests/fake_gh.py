#!/usr/bin/env python3
"""A stand-in for `gh`, for the tests of the release scripts: answers the REST calls they make from a JSON state file
(FAKE_STATE: tags, refs, commits, trees) and logs every call with the body it read (FAKE_LOG)."""

import hashlib
import json
import os
import sys

state_path = os.environ["FAKE_STATE"]
with open(state_path) as f:
    state = json.load(f)
args = sys.argv[1:]
body = None
if "--input" in args and args[args.index("--input") + 1] == "-":
    body = json.load(sys.stdin)
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps({"args": args, "body": body}) + "\n")


def save():
    with open(state_path, "w") as f:
        json.dump(state, f)


def sha(obj):
    return hashlib.sha1(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def out(obj):
    jq = args[args.index("--jq") + 1] if "--jq" in args else None
    if jq == ".sha":
        print(obj["sha"])
    elif jq == ".object.sha":
        print(obj["object"]["sha"])
    elif jq == ".default_branch":
        print(obj["default_branch"])
    elif jq == ".message":
        print(obj["message"])
    elif jq == ".tree.sha":
        print(obj["tree"]["sha"])
    elif jq and jq.startswith("map(select(.ref =="):
        want = jq.split('"')[1]
        print(len([r for r in obj if r["ref"] == want]))
    else:
        print(json.dumps(obj))
    sys.exit(0)


if args[:2] == ["release", "create"]:
    state.setdefault("releases", []).append(args[2:])
    state.setdefault("tags", []).append(args[2])
    save()
    sys.exit(0)
if args[0] != "api":
    sys.exit("fake gh: unexpected " + " ".join(args))
method = args[args.index("-X") + 1] if "-X" in args else ("POST" if body is not None or "-f" in args else "GET")
path = next(a for a in args[1:] if a.startswith("repos/"))
if path.count("/") == 2:
    out({"default_branch": state.get("default_branch", "main")})
route = path.split("/", 3)[3]
fields = dict(args[i + 1].split("=", 1) for i, a in enumerate(args) if a in ("-f", "-F"))

if route.startswith("git/matching-refs/tags/"):
    name = route.rsplit("/", 1)[1]
    out([{"ref": "refs/tags/" + t} for t in state.get("tags", []) if t.startswith(name)])
if route.startswith("releases/tags/"):
    print("true" if state.get("immutable", True) else "false")
    sys.exit(0)
if route == "git/blobs":
    b = {"sha": sha(body)}
    state.setdefault("blobs", {})[b["sha"]] = body["content"]
    save()
    out(b)
if route == "git/trees":
    t = {"sha": sha(body)}
    state.setdefault("trees", {})[t["sha"]] = body["tree"]
    save()
    out(t)
if route == "git/commits":
    c = {"sha": sha(body)}
    state.setdefault("commits", {})[c["sha"]] = body
    save()
    out(c)
if route.startswith("git/commits/"):
    c = state["commits"][route.rsplit("/", 1)[1]]
    out({"tree": {"sha": c["tree"]}, "message": c["message"]})
if route == "check-runs":
    if state.get("checks_refused"):
        sys.stderr.write("HTTP 403: Resource not accessible by integration\n")
        sys.exit(1)
    state.setdefault("checks", {}).setdefault(fields["head_sha"], []).append(
        [fields["name"], fields["status"], fields["conclusion"], fields["external_id"]])
    save()
    out({})
if route.startswith("git/ref/heads/"):
    ref = route[len("git/ref/"):]
    if ref not in state.get("refs", {}):
        sys.stderr.write("HTTP 404: Not Found\n")
        sys.exit(1)
    out({"object": {"sha": state["refs"][ref]}})
if route.startswith("git/refs") and state.get("moves_refused"):
    state["moves_refused"] -= 1
    save()
    sys.stderr.write("HTTP 422: Repository rule violations found\n")
    sys.exit(1)
if route.startswith("git/refs/heads/") and method == "PATCH":
    assert fields.get("force") == "false", fields
    state["refs"][route[len("git/refs/"):]] = fields["sha"]
    save()
    out({})
if route == "git/refs":
    state.setdefault("refs", {})[fields["ref"][len("refs/"):]] = fields["sha"]
    save()
    out({})
sys.exit("fake gh: unexpected route " + route)
