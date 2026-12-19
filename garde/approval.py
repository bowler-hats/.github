"""The owner's approval of a sensitive pull request, checked by the lock (garde.py, mode verrou).

A session posts the line, but the approval it carries is a WebAuthn assertion that only the owner's passkey makes: the
approval page (`garde/approve/index.html`, served from its own origin) asks the passkey to sign a challenge computed from
the repository, the pull request and its head commit, and gives back one line:

    Owner-approval: <head sha> gA1.<authenticatorData>.<clientDataJSON>.<signature>.<credential id>

(each part base64url, without padding). The lock recomputes the challenge from the event and checks the signature
with a public key of `approvers.json` (read from `main`), the origin and relying party recorded beside it, and the
user presence and verification flags; who posted the line does not matter. A line without that part counts only when
an account of `logins` typed it itself (see `typed_by_owner`): that list is empty since GH-53, so the fallback is off
and the signature is the only approval (a session on the owner's computer could post the line with the owner's own
sign-in). The path stays, driven by the data, for an approver account signed in nowhere a session runs.
"""
import base64
import hashlib
import json
import re

VERSION = "gA1"
LINE = re.compile(r"^Owner-approval: ([0-9a-f]{40})(?: (%s\.[A-Za-z0-9_.-]+))?$" % VERSION)
LOOSE = re.compile(r"^Owner-approval:\s*([0-9a-f]{40})(?![0-9a-f])", re.I)          # meant as one, well formed or not
UP, UV = 0x01, 0x04


def b64u(text):
    if not re.fullmatch(r"[A-Za-z0-9_-]*", text):
        raise ValueError("not base64url")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def challenge(repo_id, repo, number, sha):
    """What the passkey signs: the repository (id and name), the pull request and its head commit, nothing else."""
    text = "garde-approval/v1\n%d\n%s\n%d\n%s" % (int(repo_id), repo.lower(), int(number), sha)
    return hashlib.sha256(text.encode()).digest()


def public_key(entry):
    """A P-256 public key from its coordinates (`x`, `y`, base64url), as the approval page reads them at registration."""
    from cryptography.hazmat.primitives.asymmetric import ec   # here: the guard's analysis runs without cryptography
    x, y = b64u(entry["x"]), b64u(entry["y"])
    if len(x) != 32 or len(y) != 32:
        raise ValueError("a P-256 coordinate is 32 bytes")
    return ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"),
                                         ec.SECP256R1()).public_key()                  # refuses a point off the curve


def fingerprint(entry):
    """What the owner compares, before approving the pull request that adds a passkey, between the approval page that
    created it and the guard's summary: the first 8 bytes of SHA-256(x || y), in hex groups of four (approve.js)."""
    digest = hashlib.sha256(b64u(entry["x"]) + b64u(entry["y"])).hexdigest()[:16]
    return " ".join(digest[i:i + 4] for i in range(0, 16, 4))


def verify(blob, passkeys, repo_id, repo, number, sha):
    """None when `blob` is the owner's passkey signing this pull request at this head, otherwise the reason."""
    parts = blob.split(".")
    if len(parts) != 5 or parts[0] != VERSION:
        return "not a %s approval" % VERSION
    try:
        auth, client, signature, cred = (b64u(p) for p in parts[1:])
        data = json.loads(client.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return "an approval part does not decode"
    if not isinstance(data, dict):
        return "clientDataJSON is not an object"
    entry = next((k for k in passkeys if isinstance(k, dict) and k.get("id") == parts[4] and cred), None)
    if entry is None:
        return "the passkey is not one of approvers.json"
    origin, rp_id = entry.get("origin"), entry.get("rp_id")
    if not (isinstance(origin, str) and origin and isinstance(rp_id, str) and rp_id):
        return "the passkey's origin or relying party is missing in approvers.json"
    if data.get("type") != "webauthn.get":
        return "not an assertion"
    if ("crossOrigin" in data and data["crossOrigin"] is not False) or "topOrigin" in data:
        return "signed in a frame of another origin"
    if data.get("origin") != origin:
        return "signed on %r, not on the approval page" % data.get("origin")
    try:
        if b64u(str(data.get("challenge", ""))) != challenge(repo_id, repo, number, sha):
            return "signed for another repository, pull request or commit"
    except ValueError:
        return "the challenge does not decode"
    if len(auth) < 37 or auth[:32] != hashlib.sha256(rp_id.encode()).digest():
        return "signed for another relying party"
    if auth[32] & (UP | UV) != (UP | UV):
        return "the passkey did not check the owner's presence and identity (flags UP and UV)"
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    try:
        public_key(entry).verify(signature, auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return "the signature does not verify"
    return None


def typed_by_owner(comment, logins):
    """The fallback: a comment the owner typed himself on GitHub (web or mobile). The GitHub App through which cloud
    sessions act on his behalf marks its comments (not his own command line: README, Limits) (`performed_via_github_app`); an edited comment does not count, since its
    first text is what the mark describes."""
    user = comment.get("user") or {}
    return (str(user.get("login", "")).lower() in logins and user.get("type") == "User"
            and comment.get("author_association") in ("OWNER", "MEMBER")
            and comment.get("performed_via_github_app") is None
            and comment.get("created_at") and comment.get("created_at") == comment.get("updated_at"))


def link(approvers, repo_id, repo, number, sha):
    """The approval page's link for this pull request at this head, or None while `page` is not set."""
    page = approvers.get("page") if isinstance(approvers, dict) else None
    if not (isinstance(page, str) and page.startswith("https://")):
        return None
    return "%s#v=1&repo=%s&rid=%d&pr=%d&sha=%s" % (page, repo, int(repo_id), int(number), sha)


def typed_fallback(approvers):
    """Whether a typed line can count at all: only while `logins` lists an account."""
    logins = approvers.get("logins") if isinstance(approvers, dict) else None
    return isinstance(logins, list) and len(logins) > 0


def find(comments, approvers, repo_id, repo, number, sha):
    """(comment, how) for the first comment that approves this head, or (None, reasons of the lines that did not)."""
    logins, passkeys = approvers.get("logins"), approvers.get("passkeys")
    logins = {str(x).lower() for x in logins} if isinstance(logins, list) else set()
    passkeys = passkeys if isinstance(passkeys, list) else []
    refused = []
    for c in comments:
        for line in (c.get("body") or "").splitlines():
            loose = LOOSE.match(line.strip())
            if not loose or loose.group(1).lower() != sha:
                continue
            m = LINE.match(line.strip())
            if not m:
                refused.append("a malformed line (the exact form: `Owner-approval: <sha>`, then the signed part if any)")
                continue
            if m.group(2):
                why = verify(m.group(2), passkeys, repo_id, repo, number, sha)
                if why is None:
                    return c, "signed by the owner's passkey"
                refused.append(why)
            elif typed_by_owner(c, logins):
                return c, "typed by %s on GitHub" % (c.get("user") or {}).get("login")
            elif not logins:
                refused.append("a line without signature: the typed fallback is off (no account in `logins`), only "
                               "the line the approval page gives once the owner has signed it counts")
            else:
                refused.append("a line without signature, not typed by an approver himself (posted through an app, "
                               "or edited)")
    return None, refused
