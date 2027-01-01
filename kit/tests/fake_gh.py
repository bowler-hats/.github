#!/usr/bin/env python3
"""A stand-in for `gh`, for the tests of tools/pret.sh: answers the REST calls the script makes from a JSON state
file (FAKE_STATE), reads pushed heads from the bare origin (FAKE_ORIGIN), and logs every call (FAKE_LOG)."""

import base64
import datetime
import json
import os
import re
import signal
import subprocess
import sys

state_path = os.environ["FAKE_STATE"]
state = json.load(open(state_path))
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")


def save():
    json.dump(state, open(state_path, "w"))


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def head_of(branch):
    out = subprocess.run(["git", "--git-dir", os.environ["FAKE_ORIGIN"], "rev-parse", "refs/heads/" + branch],
                         capture_output=True, text=True)
    return out.stdout.strip()


def pull(n):
    p = dict(state["pulls"][str(n)])
    p.setdefault("state", "open")
    p["head"] = {"ref": p["branch"], "sha": head_of(p["branch"]) if p.get("live") else p.get("sha", "0" * 40)}
    p["base"] = {"ref": "main", "repo": {"id": 4242}}
    p["head"]["repo"] = {"id": 99 if p.get("fork") else 4242}
    login = p.get("author", "someone")
    p["user"] = {"login": login, "type": "Bot" if login.endswith("[bot]") else "User"}
    p.setdefault("title", "A change")
    p.setdefault("draft", False)
    p.setdefault("created_at", "2020-01-01T00:00:00Z")
    p["number"] = int(n)
    if "body_when_ready" in state and not p.get("draft"):  # edited while the checks ran
        p["body"] = state["body_when_ready"]
    return p


def out(obj):
    print(json.dumps(obj))
    sys.exit(0)


if args[:2] == ["pr", "ready"]:
    if "--undo" in args and state.pop("stopped_on_undo", False):  # the session stops the script at that moment
        save()
        os.kill(os.getppid(), signal.SIGTERM)
        sys.exit(1)
    if state.get("pr_ready_fails") or ("--undo" in args and state.get("draft_refused")):
        sys.exit(1)
    state["pulls"][args[2]]["draft"] = "--undo" in args
    if "--undo" not in args:
        state["pulls"][args[2]]["ready_at"] = now()
        if state.get("event_late"):  # the event of this change is listed after a few reads
            state["pulls"][args[2]]["event_after"] = state["event_late"]
        for other in state.pop("ready_meanwhile", []):  # another session marks its own ready at the same time
            state["pulls"][other]["draft"] = False
    save()
    sys.exit(0)

if args[0] != "api":
    sys.exit("fake gh: unexpected " + " ".join(args))
method, rest, fields = "GET", [], {}
i = 1
while i < len(args):
    if args[i] == "-X":
        method = args[i + 1]
        i += 2
    elif args[i] == "-f":
        k, v = args[i + 1].split("=", 1)
        fields[k] = v
        i += 2
    else:
        rest.append(args[i])
        i += 1
path = rest[0]
if method == "GET" and re.fullmatch(r"repos/[^/]+/[^/]+/rules/branches/main\?per_page=100", path):
    if state.get("rules") == "down":
        sys.stderr.write("HTTP 502: Bad Gateway\n")
        sys.exit(1)
    print(json.dumps(state.get("rules", [])))
    sys.exit(0)
if method == "GET" and re.fullmatch(r"repos/[^/]+/[^/]+", path):
    if state.get("visibility_fails"):
        sys.exit(1)
    vis = state.get("visibility", "private")
    if "--jq" in rest:  # only `--jq .visibility` is used
        print(vis)
        sys.exit(0)
    out({"default_branch": "main", "visibility": vis, "id": state.get("repo_id", 4242), "full_name": state.get("full_name", path[len("repos/"):])})
if method == "GET" and path == "repos/bowler-hats/.github/contents/garde/approvers.json":
    if "approvers" not in state:
        sys.stderr.write("HTTP 404: Not Found\n")
        sys.exit(1)
    raw = base64.b64encode(json.dumps(state["approvers"]).encode()).decode()
    out({"encoding": "base64", "content": "\n".join(raw[i:i + 60] for i in range(0, len(raw), 60)) + "\n"})
m = re.fullmatch(r"repos/[^/]+/[^/]+/(.*)", path)
route = m.group(1)

if method == "GET" and route.startswith("pulls?"):
    if state.get("list_fails"):
        sys.stderr.write("HTTP 502: Bad Gateway\n")
        sys.exit(1)
    head = re.search(r"head=[^:&]+:([^&]+)", route)
    found = [pull(n) for n in state["pulls"]]
    found = [p for p in found if p["state"] == "open" and (not head or p["head"]["ref"] == head.group(1))]
    if state.get("list_odd"):
        out([{"draft": False, "number": "x", "user": None}, 3])
    for n in state.pop("closed_meanwhile", []):  # someone merges or closes it right after this answer
        state["pulls"][n]["state"] = "closed"
        save()
    out(found)
if method == "POST" and route == "pulls":
    if state.get("create_fails") or not head_of(fields["head"]):
        sys.stderr.write("Validation Failed (HTTP 422)\n")
        sys.exit(1)
    state["pulls"]["8"] = {"branch": fields["head"], "live": True, "draft": False, "title": fields["title"], "body": fields["body"]}
    save()
    if state.get("create_answer_lost"):
        sys.stderr.write("HTTP 502: Bad Gateway\n")
        sys.exit(1)
    out(pull(8))
if method == "GET" and re.fullmatch(r"pulls/\d+", route):
    out(pull(route.split("/")[1]))
if method == "GET" and re.fullmatch(r"issues/\d+/events\?per_page=100", route):
    if state.get("events_fail"):
        sys.stderr.write("HTTP 502: Bad Gateway\n")
        sys.exit(1)
    asked = state["pulls"][route.split("/")[1]]
    at = asked.get("ready_at")
    if at and asked.get("event_after"):
        asked["event_after"] -= 1
        save()
        at = asked.get("earlier_ready_at")
    out([{"event": "assigned", "created_at": now()}] + ([{"event": "ready_for_review", "created_at": at}] if at else []))
if method == "GET" and re.fullmatch(r"pulls/\d+/files\?.*", route):
    out([{"filename": f} for f in state["files"].get(route.split("/")[1], [])])
if method == "POST" and re.fullmatch(r"pulls/\d+/ccr/ready_for_review", route):
    state["pulls"][route.split("/")[1]].update(draft=False, ready_at=now())
    save()
    out({})
if method == "POST" and re.fullmatch(r"pulls/\d+/ccr/convert_to_draft", route):
    if state.get("draft_refused", 0) > 0:
        state["draft_refused"] -= 1
        save()
        sys.exit(1)
    state["pulls"][route.split("/")[1]]["draft"] = True
    save()
    out({})



def advance(r):
    if r.get("complete_after") is not None:
        r["complete_after"] -= 1
        if r["complete_after"] <= 0:
            r.update(status="completed", conclusion=state.get("complete_as", "failure"), completed_at=now())
            del r["complete_after"]


if method == "GET" and re.fullmatch(r"commits/[0-9a-f]+/check-runs\?.*", route):
    for r in state["check_runs"]:  # a running check run ends after a few reads (`complete_after`)
        advance(r)
    # A rerun job shows its new check run only after a few reads (`after`), as on GitHub.
    for p in list(state.get("new_runs", [])):  # runs started by marking the pull request ready
        if not state["pulls"]["7"].get("draft"):
            p["after"] -= 1
            if p["after"] <= 0:
                state["check_runs"].append(dict(p["run"], started_at=now()))
                state["new_runs"].remove(p)
    for p in list(state.get("pending_reruns", [])):
        p["after"] -= 1
        if p["after"] <= 0:
            if state.get("keep_old"):  # the old run stays listed next to the new one
                state["check_runs"].append(p["new"])
            else:
                state["check_runs"] = [p["new"] if r["id"] == p["old"] else r for r in state["check_runs"]]
            state["pending_reruns"].remove(p)
    save()
    out({"total_count": len(state["check_runs"]), "check_runs": state["check_runs"]})
if method == "GET" and re.fullmatch(r"actions/runs\?head_sha=[0-9a-f]+&.*", route):
    for w in state.get("workflow_runs", []):  # a running workflow run ends after a few reads (`complete_after`)
        w.setdefault("status", "completed")
        w.setdefault("id", w.get("check_suite_id"))
        imposed = w["path"].split("@")[0] == ".github/workflows/garde.yml"  # by the organization, unless the test says it
        w.setdefault("workflow_url", "https://api.github.com/repos/o/r/actions/%s/1" % ("required_workflows" if imposed else "workflows"))
        if w.get("complete_after") is not None:
            w["complete_after"] -= 1
            if w["complete_after"] <= 0:
                w["status"] = "completed"
                del w["complete_after"]
    save()
    out({"total_count": len(state.get("workflow_runs", [])), "workflow_runs": state.get("workflow_runs", [])})
if method == "GET" and re.fullmatch(r"actions/artifacts\?name=before-after(-to-check)?\.html&.*", route):
    if state.get("artifacts") == "down":
        sys.exit("fake gh: HTTP 503")
    head = subprocess.run(["git", "-C", os.environ["FAKE_ORIGIN"], "rev-parse", "feature"], capture_output=True, text=True).stdout.strip()
    out({"artifacts": [dict(a, workflow_run=dict(a["workflow_run"], head_sha=a["workflow_run"]["head_sha"].replace("HEAD", head)))
                       for a in state.get("artifacts", []) if a["name"] == route.split("=")[1].split("&")[0]]})
if method == "GET" and re.fullmatch(r"check-runs/\d+/annotations\?.*", route):
    for r in state["check_runs"]:
        if str(r["id"]) == route.split("/")[1]:
            out(r.get("annotations", []))
    sys.exit("fake gh: no check run " + route)
if method == "GET" and re.fullmatch(r"check-runs/\d+", route):
    for r in state["check_runs"]:
        if str(r["id"]) == route.split("/")[1]:
            advance(r)
            save()
            out(r)
    sys.exit("fake gh: no check run " + route)
if method == "GET" and re.fullmatch(r"commits/[0-9a-f]+/status", route):
    at = state.get("status_at", {}).get(route.split("/")[1])  # the statuses of one commit
    out(at or state.get("status", {"total_count": 0, "state": "pending", "statuses": []}))
if method == "GET" and re.fullmatch(r"actions/runs/\d+/jobs\?filter=all&per_page=100", route):
    run = route.split("/")[2]
    jobs = state.get("run_jobs", {}).get(run)  # by default the run's checks, each on a runner of GitHub
    if jobs == "down":
        sys.stderr.write("HTTP 502: Bad Gateway\n")
        sys.exit(1)
    if jobs is None:
        jobs = [{"name": r["name"], "id": r["id"], "run_attempt": 1, "runner_id": 1000000000 + r["id"], "runner_group_id": 0}
                for r in state["check_runs"] if str(r.get("check_suite", {}).get("id")) == run]
    out({"total_count": state.get("run_jobs_total", len(jobs)), "jobs": jobs})
if method == "POST" and re.fullmatch(r"actions/jobs/\d+/rerun", route):
    if state.get("rerun_busy", 0) > 0:
        state["rerun_busy"] -= 1
        save()
        sys.stderr.write("The workflow run containing this job is already running (HTTP 403)\n")
        sys.exit(1)
    old = int(route.split("/")[2])
    if any(r["id"] == old and r["status"] != "completed" for r in state["check_runs"]):
        sys.stderr.write("The workflow run containing this job is already running (HTTP 403)\n")
        sys.exit(1)
    for r in state["check_runs"]:
        if r["id"] == old:
            new = dict(r, id=old + 1000, started_at=now(), completed_at=now(),
                       **state.get("rerun_result", {"status": "completed", "conclusion": "success"}))
            state.setdefault("pending_reruns", []).append({"old": old, "new": new,
                                                           "after": state.get("rerun_after", 1)})
    save()
    out({})
if method == "GET" and re.fullmatch(r"issues/\d+/comments\?.*", route):
    if state.get("comments_fail"):
        sys.exit(1)
    comments = state.get("comments", {}).get(route.split("/")[1].split("?")[0], [])
    for i in range(0, max(len(comments), 1), 2):  # --paginate: one JSON array per page (pages of two here)
        print(json.dumps(comments[i:i + 2]))
    sys.exit(0)
if method == "POST" and re.fullmatch(r"issues/\d+/comments", route):
    if state.get("comment_fails"):
        sys.exit(1)
    state.setdefault("comments", {}).setdefault(route.split("/")[1], []).append({"body": fields["body"]})
    save()
    out({"id": 1})
if method == "PUT" and re.fullmatch(r"pulls/\d+/merge", route):
    n = route.split("/")[1]
    if state.get("merge_refusals", 0) > 0:
        state["merge_refusals"] -= 1
        if state.get("move_base"):  # another pull request merged meanwhile: main gets a commit
            g = ["git", "--git-dir", os.environ["FAKE_ORIGIN"]]
            c = subprocess.run(g + ["commit-tree", "main^{tree}", "-p", "main", "-m", "base moved"],
                               capture_output=True, text=True, check=True, env=dict(
                                   os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")).stdout.strip()
            subprocess.run(g + ["update-ref", "refs/heads/main", c], check=True)
        save()
        sys.stderr.write(state.get("merge_refusal", "Base branch was modified. Review and try the merge again.") + "\n")
        sys.exit(1)
    if fields.get("sha") != head_of(state["pulls"][n]["branch"]):
        sys.stderr.write("Head branch was modified.\n")
        sys.exit(1)
    state["merged"] = {"number": n, "sha": fields["sha"], "method": fields.get("merge_method"),
                       "title": fields.get("commit_title"), "message": fields.get("commit_message")}
    state["pulls"][n]["state"] = "closed"
    save()
    out({"sha": "f" * 40, "merged": True})
sys.exit("fake gh: no route for %s %s" % (method, path))
