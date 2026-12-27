// Owner approval page of the guard (garde/approval.py checks what it produces). Three modes, read from the fragment:
//   #v=1&repo=<owner/name>&rid=<repository id>&pr=<number>&sha=<40 hex>  signs that pull request at that commit
//   #register                                                          creates the passkey, shows its public part
//   no fragment                       lists the organization's pull requests waiting for a signature (public ones only)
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

// The list: the open pull requests of the organization whose guard's lock (check run `verrou`) failed on their current
// head, or whose judge (`juge`) failed asking for the owner's approval (GH-100), read from GitHub's REST API without a
// token, so public repositories only, and nothing kept. Few calls (the anonymous limit is 60 an hour per address): one
// search, one list of open pull requests per repository found, one read of the check runs per pull request, and one of
// the annotations of a failed judge. Every value from the API is shown as text, never as markup; a Sign
// link is built only from values held to the same forms as a signing link.
const ORG = "bowler-hats";
const API = "https://api.github.com";
const MAX = 15;                        // pull requests read at most, the most recently updated first

class Limited extends Error {}

async function get(path) {
  const r = await fetch(API + path, { credentials: "omit", headers: { Accept: "application/vnd.github+json" } });
  if (r.status === 429 || (r.status === 403 && r.headers.get("x-ratelimit-remaining") === "0")) {
    const reset = Number(r.headers.get("x-ratelimit-reset"));
    const at = reset ? new Date(reset * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
    throw new Limited("GitHub's limit of anonymous requests is reached (60 an hour from this address)" +
      (at ? `; it resets at ${at}.` : ".") + " Use the approval link posted on the pull request meanwhile.");
  }
  if (r.status === 403) throw new Limited("GitHub refused the anonymous read (403), perhaps its secondary rate limit: " +
    "try again in a few minutes, or use the approval link posted on the pull request.");
  if (!r.ok) throw new Error(`GitHub answered ${r.status} to ${path.split("?")[0]}`);
  return r.json();
}

function signLink(repo, rid, pr, sha) {
  if (!/^[A-Za-z0-9-]+\/[A-Za-z0-9._-]+$/.test(repo) || !/^[1-9]\d*$/.test(String(rid)) ||
      !/^[1-9]\d*$/.test(String(pr)) || !/^[0-9a-f]{40}$/.test(sha)) return null;
  return "#" + new URLSearchParams({ v: "1", repo, rid: String(rid), pr: String(pr), sha }).toString();
}

function item(p) {
  const li = document.createElement("li");
  const name = document.createElement("p");
  name.className = "item";
  const strong = document.createElement("strong");
  strong.textContent = `${p.repo} #${p.number}`;
  name.append(strong, document.createElement("br"));
  const title = document.createElement("span");
  title.textContent = p.title;
  name.append(title);
  const sha = document.createElement("p");
  sha.className = "note";
  sha.textContent = `head ${p.sha.slice(0, 12)}`;
  const a = document.createElement("a");
  a.className = "button";
  a.href = p.link;
  a.textContent = `Sign ${p.repo} #${p.number}`;
  li.append(name, sha, a);
  return li;
}

async function waiting() {
  // A Sign link only changes the fragment: start again from it, nothing of the list kept. Only in this mode: the
  // signing and register modes behave as before.
  window.addEventListener("hashchange", () => location.reload());
  $("list").hidden = false;
  const status = (t) => { $("status").textContent = t; };
  status("Reading the organization's open pull requests…");
  try {
    const q = encodeURIComponent(`org:${ORG} is:pr is:open`);
    const found = await get(`/search/issues?q=${q}&sort=updated&order=desc&per_page=${MAX}`);
    const wanted = new Map();          // repository -> numbers of its open pull requests found by the search
    for (const i of found.items || []) {
      const m = /^https:\/\/api\.github\.com\/repos\/([^/]+\/[^/]+)$/.exec(i.repository_url || "");
      if (!m || !m[1].toLowerCase().startsWith(ORG.toLowerCase() + "/")) continue;
      if (!wanted.has(m[1])) wanted.set(m[1], new Set());
      wanted.get(m[1]).add(i.number);
    }
    const pulls = [];
    for (const [repo, numbers] of wanted) {
      for (const p of await get(`/repos/${repo}/pulls?state=open&per_page=100`)) {
        if (numbers.has(p.number)) pulls.push({ repo, number: p.number, title: String(p.title || ""),
                                                 sha: String((p.head || {}).sha || ""),
                                                 rid: ((p.base || {}).repo || {}).id });
      }
    }
    const list = [];
    for (const p of pulls) {
      p.link = signLink(p.repo, p.rid, p.number, p.sha);
      if (!p.link) continue;
      const runs = (await get(`/repos/${p.repo}/commits/${p.sha}/check-runs?per_page=100`)).check_runs || [];
      // Jobs of GitHub Actions only: a check of another app could take the guard's job names.
      const latest = (name) => runs.filter((r) => r.head_sha === p.sha && r.name === name &&
                                                  (r.app || {}).slug === "github-actions")
        .sort((x, y) => String(y.started_at).localeCompare(String(x.started_at)) || y.id - x.id)[0];
      const failed = (r) => r && r.status === "completed" && r.conclusion === "failure";
      if (failed(latest("verrou"))) { list.push(p); continue; }
      // A judged pull request waits when its judge failed asking for the owner's approval (GH-100), told by the
      // annotation it raised; not when it failed on a draft that was not asked yet.
      const judge = latest("juge");
      if (!failed(judge)) continue;
      const notes = await get(`/repos/${p.repo}/check-runs/${judge.id}/annotations?per_page=20`);
      if ((notes || []).some((n) => n.title === "garde juge" &&
          /needs the owner's approval of its head commit$/.test(String(n.message || "")))) list.push(p);
    }
    $("items").replaceChildren(...list.map(item));
    const more = (found.total_count || 0) > MAX ?
      ` Only the ${MAX} most recently updated of ${found.total_count} open pull requests were read.` : "";
    status((list.length ? `${list.length} pull request(s) wait for your signature at their current head.`
                        : `No pull request waits for your signature (${pulls.length} open, public, read).`) + more);
  } catch (e) {
    status("");
    fail(e instanceof Limited ? e.message : "The list could not be read: " + e.message);
  }
}

const fragment = location.hash.slice(1);
if (fragment === "register") register();
else if (fragment === "") waiting();
else sign(new URLSearchParams(fragment));
