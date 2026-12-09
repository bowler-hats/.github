// Owner approval page of the guard (garde/approval.py checks what it produces). Two modes, read from the fragment:
//   #v=1&repo=<owner/name>&rid=<repository id>&pr=<number>&sha=<40 hex>  signs that pull request at that commit
//   #register                                                          creates the passkey, shows its public part
// The passkey signs SHA-256("garde-approval/v1\n<rid>\n<repo, lowercase>\n<pr>\n<sha>"); nothing is sent anywhere,
// the result is copied by hand. No third-party code: the page's Content-Security-Policy allows its own files only.
"use strict";

const $ = (id) => document.getElementById(id);
const b64u = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes)))
  .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

function fail(text) {
  $("error").textContent = text;
  $("error").hidden = false;
}

function show(label, text) {
  $("outlabel").textContent = label;
  $("result").value = text;
  $("out").hidden = false;
}

// What the owner compares with the guard's summary of the pull request that adds the key (approval.py, fingerprint).
async function fingerprint(x, y) {
  const raw = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new Uint8Array([...raw(x), ...raw(y)])));
  const hex = [...digest.slice(0, 8)].map((b) => b.toString(16).padStart(2, "0")).join("");
  return hex.match(/.{4}/g).join(" ");
}

async function challenge(rid, repo, pr, sha) {
  const text = `garde-approval/v1\n${rid}\n${repo.toLowerCase()}\n${pr}\n${sha}`;
  return new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
}

// A minimal CBOR reader, enough for an attestation object and a COSE key (maps, byte and text strings, integers).
function cbor(bytes) {
  let i = 0;
  const length = (info) => {
    if (info < 24) return info;
    const n = { 24: 1, 25: 2, 26: 4 }[info];
    if (!n) throw new Error("unsupported CBOR length");
    let v = 0;
    for (let k = 0; k < n; k++) v = v * 256 + bytes[i++];
    return v;
  };
  const item = () => {
    const head = bytes[i++];
    const major = head >> 5;
    const n = length(head & 31);
    switch (major) {
      case 0: return n;
      case 1: return -1 - n;
      case 2: { const v = bytes.slice(i, i + n); i += n; return v; }
      case 3: { const v = new TextDecoder().decode(bytes.slice(i, i + n)); i += n; return v; }
      case 4: { const a = []; for (let k = 0; k < n; k++) a.push(item()); return a; }
      case 5: { const m = new Map(); for (let k = 0; k < n; k++) { const key = item(); m.set(key, item()); } return m; }
      default: throw new Error("unsupported CBOR type " + major);
    }
  };
  const value = item();
  return { value, end: i };
}

function publicKey(attestationObject) {
  const auth = cbor(new Uint8Array(attestationObject)).value.get("authData");
  if (!(auth[32] & 0x40)) throw new Error("no credential data in the attestation");
  const idLength = (auth[53] << 8) | auth[54];
  const key = cbor(auth.slice(55 + idLength)).value;
  if (key.get(1) !== 2 || key.get(3) !== -7 || key.get(-1) !== 1) throw new Error("the passkey is not ES256 (P-256)");
  return { x: b64u(key.get(-2)), y: b64u(key.get(-3)) };
}

async function register() {
  $("register").hidden = false;
  $("create").onclick = async () => {
    try {
      const cred = await navigator.credentials.create({ publicKey: {
        rp: { id: location.hostname, name: "Owner approval" },
        user: { id: crypto.getRandomValues(new Uint8Array(16)), name: "owner", displayName: "Owner approval" },
        challenge: crypto.getRandomValues(new Uint8Array(32)),
        pubKeyCredParams: [{ type: "public-key", alg: -7 }],
        authenticatorSelection: { residentKey: "required", userVerification: "required" },
        attestation: "none",
      } });
      const key = publicKey(cred.response.attestationObject);
      const entry = { id: b64u(cred.rawId), x: key.x, y: key.y, origin: location.origin, rp_id: location.hostname };
      $("fingerprint").textContent = await fingerprint(key.x, key.y);
      $("printed").hidden = false;
      show("Send this to the session, which adds it to garde/approvers.json:", JSON.stringify(entry));
    } catch (e) {
      fail("The passkey was not created: " + e.message);
    }
  };
}

async function describe(repo, pr, sha) {
  // A public repository: its title and current head, read without a token. A private one answers 404: say so.
  try {
    const r = await fetch(`https://api.github.com/repos/${repo}/pulls/${pr}`, { credentials: "omit" });
    if (!r.ok) {
      $("title").textContent = "Private repository (or not found): its title cannot be shown here.";
      return;
    }
    const p = await r.json();
    $("title").textContent = "“" + p.title + "”";
    if (p.head && p.head.sha !== sha) {
      $("warn").textContent = "This is not the pull request's current head commit: a newer push needs a new approval.";
      $("warn").hidden = false;
    }
  } catch (e) {
    $("title").textContent = "The title could not be read.";
  }
}

async function sign(q) {
  const repo = q.get("repo") || "", rid = q.get("rid") || "", pr = q.get("pr") || "", sha = q.get("sha") || "";
  if (!/^[A-Za-z0-9-]+\/[A-Za-z0-9._-]+$/.test(repo) || !/^[1-9]\d*$/.test(rid) || !/^[1-9]\d*$/.test(pr) ||
      !/^[0-9a-f]{40}$/.test(sha)) {
    fail("This link is not a valid approval link.");
    return;
  }
  $("repo").textContent = repo;
  $("pr").textContent = pr;
  $("sha").textContent = sha;
  $("commit").href = `https://github.com/${repo}/commit/${sha}`;
  $("pull").href = `https://github.com/${repo}/pull/${pr}`;
  $("sign").hidden = false;
  describe(repo, pr, sha);
  $("go").onclick = async () => {
    try {
      const a = await navigator.credentials.get({ publicKey: {
        challenge: await challenge(rid, repo, pr, sha), rpId: location.hostname, userVerification: "required",
      } });
      const r = a.response;
      const blob = ["gA1", b64u(r.authenticatorData), b64u(r.clientDataJSON), b64u(r.signature), b64u(a.rawId)];
      show(`Approval of ${repo} #${pr}: copy it and send it in the conversation.`,
           `Owner-approval: ${sha} ${blob.join(".")}`);
    } catch (e) {
      fail("Nothing was signed: " + e.message);
    }
  };
}

$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("result").value);
    $("copy").textContent = "Copied";
  } catch (e) {
    $("result").select();
  }
};

const fragment = location.hash.slice(1);
if (fragment === "register") register();
else sign(new URLSearchParams(fragment));
