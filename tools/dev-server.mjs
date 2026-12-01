// Local preview only: serves site/ like Cloudflare Pages (site/_redirects included) and runs functions/api/report.js
// against an in-memory KV.
//   node tools/dev-server.mjs [port] [--no-kv] [--accounts [--doximity] [--walkthrough-code=NNNNNN]]      (no install; Node 18+)
// Accounts (jobs 10 and 11): off by default, so /api/account/* answers 503 "not open yet", as on the dev site. With
// --accounts it runs lib/accounts/ against the local stand-ins and the made-up people in tools/fixtures/accounts.json:
// email lands in /__outbox, the ID check and Doximity are simulated pages (/__identity/, /__doximity/), and
// /__accounts shows the stored rows. Nothing leaves this machine.
import http from "node:http";
import { readFile, stat } from "node:fs/promises";
import { readFileSync } from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { fileURLToPath } from "node:url";
import { onRequestPost } from "../functions/api/report.js";
import { onRequestPost as tapPost } from "../functions/api/tap.js";
import { handle } from "../lib/accounts/http.mjs";
import { handlePublic } from "../lib/accounts/listings.mjs";
import { handleDoctor } from "../lib/directory.mjs";
import { handleCity } from "../lib/cities.mjs";
import { CITY_SLUGS } from "../lib/registry.mjs";
import { localBackend } from "../lib/accounts/local.mjs";
import { exportConfirmed, makeService } from "../lib/accounts/service.mjs";
import { sha256 } from "../lib/accounts/util.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(HERE, "..", "site");
const port = +process.argv.find((a) => /^\d+$/.test(a)) || 8787;
const noKV = process.argv.includes("--no-kv");
const withAccounts = process.argv.includes("--accounts");
const FIX = JSON.parse(readFileSync(path.join(HERE, "fixtures", "accounts.json"), "utf8"));
// --seed=<module>: a module whose seed() returns { backend, env, cookies } (made-up accounts for browser checks).
const seedArg = process.argv.find((a) => a.startsWith("--seed="));
const seeded = seedArg ? await (await import(path.resolve(seedArg.slice(7)))).seed() : null;
// ai-hq job platform-launch-0022: with --walkthrough-code the walkthrough's one real test doctor (his permission; his
// words, chat 2026-11-30) joins the made-up ones, in this in-memory stand-in only, with the test-only non-IR override.
const wcOn = withAccounts && !seeded && process.argv.some((a) => /^--walkthrough-code=\d{6}$/.test(a));
const TDOC = wcOn ? JSON.parse(readFileSync(path.join(HERE, "fixtures", "walkthrough-test-doctor.json"), "utf8")) : { nppes: {}, allow_non_ir: [] };
const backend = seeded ? seeded.backend : withAccounts ? localBackend({ nppes: { ...FIX.nppes, ...TDOC.nppes }, listings: FIX.listings, radiologists: FIX.radiologists, doximity: process.argv.includes("--doximity"), geocodes: FIX.geocodes, allowNonIr: TDOC.allow_non_ir }) : null;
const origin = `http://localhost:${port}`;
// ai-hq job platform-launch-0018 (patient walkthrough; local stand-in accounts only): a model patient cannot read email
// or pick a file. --walkthrough-code=NNNNNN makes typing that code on the code step count as typing the code last
// emailed to that address, and turns on /__partial (a partial account made by the real sign-up, optionally with
// procedures, a stand-in photo and a made-up office) and /__signed-in (sets that account's session cookie, then opens /account/).
const wcArg = process.argv.find((a) => a.startsWith("--walkthrough-code="));
const WCODE = wcArg && withAccounts && !seeded && /^\d{6}$/.test(wcArg.split("=")[1]) ? wcArg.split("=")[1] : "";
const lastCodeTo = (email) => {
  const m = [...(backend ? backend.email.outbox : [])].reverse().find((x) => x.to === email);
  return m ? ((/^(\d{6}) is your Every Option code/.exec(m.subject) || [])[1] || "") : "";
};
function grayPng(w, h) {     // a plain grey square: the stand-in headshot (as tools/accounts-stage2.test.mjs makes one)
  const crc = (b) => { let c = ~0; for (const x of b) { c ^= x; for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xedb88320 & -(c & 1)); } return ~c >>> 0; };
  const chunk = (t, d) => { const l = Buffer.alloc(4); l.writeUInt32BE(d.length); const td = Buffer.concat([Buffer.from(t), d]);
    const c = Buffer.alloc(4); c.writeUInt32BE(crc(td)); return Buffer.concat([l, td, c]); };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  const raw = Buffer.alloc((w * 3 + 1) * h, 0x9a); for (let y = 0; y < h; y++) raw[y * (w * 3 + 1)] = 0;
  return new Uint8Array(Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", ihdr),
    chunk("IDAT", zlib.deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]));
}
let wcIp = 0;
const slowArg = process.argv.find((a) => a.startsWith("--listings-slow="));
const SLOW = slowArg ? +slowArg.split("=")[1] : 0, DOWN = process.argv.includes("--listings-down");
const listingsDB = (b) => ({ ...b, data: { ...b.data, overlay: async () => {
  if (SLOW) await new Promise((r) => setTimeout(r, SLOW));
  if (DOWN) throw new Error("database down");
  return b.data.overlay();
} } });
const localAssets = { async fetch(req) {
  const p = path.join(ROOT, new URL(req.url).pathname);
  try { return new Response(await readFile(p), { status: 200 }); } catch (_) { return new Response("", { status: 404 }); }
} };
const REDIRECTS = new Map(readFileSync(path.join(ROOT, "_redirects"), "utf8").split("\n")
  .map((l) => l.trim().split(/\s+/)).filter((w) => w.length >= 2 && !w[0].startsWith("#")).map((w) => [w[0], [w[1], +(w[2] || 302)]]));
const store = new Map();
export const kv = {
  async get(k) { const v = store.get(k); return v && (!v.exp || v.exp > Date.now()) ? v.val : null; },
  async put(k, val, o = {}) { store.set(k, { val, exp: o.expirationTtl ? Date.now() + o.expirationTtl * 1000 : 0 }); },
};
const TYPES = { ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".json": "application/json", ".txt": "text/plain", ".svg": "image/svg+xml" };
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

const TEST_EMAIL = /^agoswami\.assistant\+eo21-[0-9a-z]{4,20}@gmail\.com$/;
function testOp(op, npi) {
  if (!/^\d{10}$/.test(npi)) return { error: "npi" };
  const T = backend.data.tables, rows = (n) => T.get(n) || [];
  const ids = new Set(rows("accounts").filter((a) => a.npi === npi || a.claim_npi === npi || a.lost_npi === npi || TEST_EMAIL.test(a.email || "")).map((a) => a.id));
  const emails = new Set(rows("accounts").filter((a) => ids.has(a.id) && a.email).map((a) => a.email));
  const mine = (r) => ids.has(r.account_id) || r.npi === npi || ids.has(r.id) || ids.has(r.inviter_account_id) || ids.has(r.used_by)
    || emails.has(r.email) || TEST_EMAIL.test(r.email || "");
  if (op === "promote") {
    const a = rows("accounts").filter((x) => x.npi === npi && TEST_EMAIL.test(x.email || ""));
    a.forEach((x) => { x.level = "full"; });
    return { promoted: a.length };
  }
  if (op === "owner") {        // job platform-launch-0010: stands in for his hand-edit tool's `owner NPI` (one owner at most)
    const a = rows("accounts").filter((x) => x.npi === npi);
    if (a.length !== 1 || rows("accounts").some((x) => x.is_owner && x.npi !== npi)) return { owner: false };
    a[0].is_owner = true;
    return { owner: true };
  }
  if (op === "hide" || op === "unhide") {   // job platform-launch-0011: stands in for his hand-edit tool's hide / unhide NPI
    return makeService(backend, { origin: "http://localhost" }).handHide(npi, op === "hide").then((r) => ({ hidden: r.hidden, changed: r.changed }));
  }
  // ai-hq job platform-launch-0016: stand-ins for his hand-edit tool's `revoke NPI` (the one-step inviter revoke) and
  // `invite NPI` (his full-access invitation, here only to take a held NPI over in the partial-photo checks).
  if (op === "revoke") return makeService(backend, { origin: "http://localhost" }).revokeInviter(npi).then((r) => ({ revoked: (r.revoked || []).length }));
  if (op === "invite") return makeService(backend, { origin: `http://localhost:${port}` }).createInvite({ kind: "owner", npi }).then((r) => ({ url: r.url }));
  if (op === "photos") return { photos: [...backend.photos.store.keys()].filter((k) => k.startsWith(npi + "/")).length };
  if (op === "expire") {       // job platform-launch-0009: the unused invitations this NPI's account made lapse now
    const by = new Set(rows("accounts").filter((a) => a.npi === npi).map((a) => a.id));
    const hit = rows("invitations").filter((r) => by.has(r.inviter_account_id) && !r.used_at);
    hit.forEach((r) => { r.expires_at = new Date(Date.now() - 1000).toISOString(); });
    return { expired: hit.length };
  }
  const counts = {};
  for (const [name, list] of T) {
    if (name === "radiologist_names") continue;
    counts[name] = list.filter(mine).length;
    if (op === "reset") T.set(name, list.filter((r) => !mine(r)));
  }
  return op === "reset" ? { deleted: counts } : { remaining: counts };
}

async function toRequest(req, url) {
  const chunks = []; for await (const c of req) chunks.push(c);
  const headers = new Headers(); for (const [k, v] of Object.entries(req.headers)) headers.set(k, String(v));
  // Job 31: local only. A browser test may name a made-up address per window (X-Test-IP, documentation ranges), so
  // many made-up doctors can sign up under the 3-an-hour limit per connection. Cloudflare sets the real header.
  const testIp = /^(203\.0\.113|198\.51\.100|192\.0\.2)\.\d{1,3}$/.test(String(req.headers["x-test-ip"] || "")) ? req.headers["x-test-ip"] : "";
  headers.delete("x-test-ip");
  // ai-hq job platform-launch-0018: with --walkthrough-code each browser window (its own cookie jar) counts as its own
  // connection, so parallel model patients do not share the per-connection limits; each still meets them alone.
  const wt = WCODE && /(?:^|;\s*)eo_wt=([0-9a-f]{6})(?:;|$)/.exec(String(req.headers.cookie || ""));
  const wtIp = wt ? `10.${parseInt(wt[1].slice(0, 2), 16)}.${parseInt(wt[1].slice(2, 4), 16)}.${parseInt(wt[1].slice(4), 16)}` : "";
  headers.set("CF-Connecting-IP", testIp || wtIp || req.socket.remoteAddress || "127.0.0.1");
  return new Request(url, { method: req.method, headers, body: ["GET", "HEAD"].includes(req.method) ? undefined : Buffer.concat(chunks) });
}
async function send(res, r) {
  const h = {}; r.headers.forEach((v, k) => { if (k !== "set-cookie") h[k] = v; });
  const sc = r.headers.getSetCookie(); if (sc.length) h["set-cookie"] = sc;
  res.writeHead(r.status, h); res.end(Buffer.from(await r.arrayBuffer()));
}
const page = (res, body) => { res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }); res.end(`<!doctype html><meta charset="utf-8"><title>Local stand-in</title><body style="font:18px system-ui;max-width:40em;margin:40px auto">${body}`); };
const asJSON = (res, x) => { res.writeHead(200, { "Content-Type": "application/json" }); res.end(JSON.stringify(x, null, 1)); };

const tapDb = { taps: [], hits: new Map(),
  async hit(key, win, max) { const n = (this.hits.get(key) || 0) + 1; this.hits.set(key, n); return n <= max; },
  async tap(npi, proc, kind, src) { this.taps.push({ npi, proc, kind, src }); } };
http.createServer(async (req, res) => {
  // A path such as "//" is not a valid relative URL; read it as a path, so one odd request cannot stop the server.
  const url = new URL(req.url.replace(/^\/+/, "/"), origin);
  const wtNew = WCODE && !/(?:^|;\s*)eo_wt=[0-9a-f]{6}(?:;|$)/.test(String(req.headers.cookie || "")) ? `eo_wt=${Math.floor(Math.random() * 0xffffff).toString(16).padStart(6, "0")}; Path=/; SameSite=Lax` : "";
  if (wtNew) { req.headers.cookie = (req.headers.cookie ? req.headers.cookie + "; " : "") + wtNew.split(";")[0]; res.setHeader("Set-Cookie", wtNew); }
  // site/_redirects, exact paths only (all this site uses). The query string is kept, as the site expects of Cloudflare
  // (not proven live: the dev site is behind Access; check /claim/?npi=... there).
  const hop = REDIRECTS.get(url.pathname);
  if (hop) { res.writeHead(hop[1], { Location: hop[0] + url.search }); res.end(); return; }
  if (url.pathname === "/api/report") {
    const request = await toRequest(req, url);
    const r = req.method === "POST" ? await onRequestPost({ request, env: noKV ? {} : { CLAIMS: kv } })
      : new Response('{"error":"method"}', { status: 405 });
    await send(res, r);
    if (url.searchParams.has("dump")) console.log([...store.keys()]);
    return;
  }
  // 2026-11-21: doctor-contact taps, the same handler as functions/api/tap.js, counted in memory; GET /__taps lists them.
  if (url.pathname === "/api/tap") return send(res, req.method === "POST" ? await tapPost({ request: await toRequest(req, url), env: { __tapDb: tapDb } })
    : new Response(null, { status: 405 }));
  if (url.pathname === "/__taps") return asJSON(res, tapDb.taps);
  if (WCODE && req.method === "POST" && url.pathname === "/api/account/code") {
    const request = await toRequest(req, url);
    let body = null; try { body = await request.clone().json(); } catch (_) { body = null; }
    if (body && String(body.code || "").replace(/\s/g, "") === WCODE && /^[0-9a-f]{64}$/.test(String(body.challenge || ""))) {
      const ch = await sha256(body.challenge), row = (backend.data.tables.get("codes") || []).find((r) => r.challenge_hash === ch);
      const real = row ? lastCodeTo(row.email) : "";
      if (real) return send(res, await handle(new Request(url, { method: "POST", headers: request.headers, body: JSON.stringify({ ...body, code: real }) }), { backend, origin }));
    }
    return send(res, await handle(request, { backend, origin }));
  }
  if (WCODE && url.pathname === "/__partial") {
    const q = url.searchParams, npi = q.get("npi") || "", email = (q.get("email") || "").toLowerCase(), svc = makeService(backend, { origin });
    const ctx = { ip: "192.0.2." + (1 + (wcIp++ % 250)) };
    try {
      const s = await svc.signup({ npi, email, agree: true, ...(TDOC.allow_non_ir.includes(npi) ? { specialty: "other", specialty_other: "Endocrinology" } : { specialty: "ir" }), ...(q.get("from") ? { from: q.get("from") } : {}) }, ctx);
      if (!s.challenge || s.signin || s.npi_taken) return asJSON(res, { error: "not_a_new_signup" });
      const u = await svc.useCode({ challenge: s.challenge, code: lastCodeTo(email) }, ctx);
      const acct = await svc.session(u.session);
      const procs = (q.get("procs") || "").split(",").filter(Boolean);
      if (procs.length) await svc.attest(acct, { agree: true, procedures: procs });
      if (q.get("photo") === "1") await svc.uploadPhoto(acct, grayPng(320, 320), "image/png");
      if (q.get("office") === "1") await svc.editProfile(await svc.session(u.session), { offices: [{ practice: "Lakeshore Test IR", street: "100 Test Plaza",
        city: "Chicago", state: "IL", zip: "60611", phone: "3125550142" }] });
      return asJSON(res, { url: "/__signed-in?t=" + u.session, level: acct.level });
    } catch (e) { return asJSON(res, { error: e.code || e.message }); }
  }
  if (WCODE && url.pathname === "/__signed-in") {
    const t = url.searchParams.get("t") || "";
    if (!/^[0-9a-f]{64}$/.test(t)) { res.writeHead(400); res.end(); return; }
    res.writeHead(302, { "Set-Cookie": [`eo_session=${t}; Path=/api/account; HttpOnly; Secure; SameSite=Strict; Max-Age=7200`, ...(wtNew ? [wtNew] : [])], Location: "/account/" });
    res.end(); return;
  }
  if (url.pathname.startsWith("/api/account/")) return send(res, await handle(await toRequest(req, url), { backend, origin, ...(seeded ? { now: seeded.env.now } : {}) }));
  if (seeded && url.pathname === "/__seed") return asJSON(res, seeded.cookies);
  // Job 25: the live overlay and public photos. --listings-slow=<ms> and --listings-down play a slow or failed database.
  if (url.pathname === "/api/listings" || url.pathname.startsWith("/api/photo/")) return send(res, await handlePublic(await toRequest(req, url), {
    backend: backend && listingsDB(backend), origin, noCache: true, ASSETS: localAssets }));
  // Job 27: doctor profiles, the same handler as functions/doctors/[[path]].js.
  if (url.pathname.startsWith("/doctors/")) {
    const r = await handleDoctor(await toRequest(req, url), { backend: backend ? listingsDB(backend) : null, noCache: true, ASSETS: localAssets });
    if (r) return send(res, r);
  }
  // Job 42: city pages, the same handler as functions/fibroids/doctors/[[path]].js.
  if (CITY_SLUGS.some((s) => url.pathname === `/${s}/doctors` || url.pathname.startsWith(`/${s}/doctors/`))) {   // every condition with city pages (content/conditions.json)
    const r = await handleCity(await toRequest(req, url), { backend: backend ? listingsDB(backend) : null, noCache: true, ASSETS: localAssets });
    if (r) return send(res, r);
  }
  if (backend && url.pathname === "/__alerts") return asJSON(res, backend.alert.sent);
  if (backend && url.pathname === "/__outbox") return asJSON(res, backend.email.outbox);
  if (backend && url.pathname === "/__accounts") return asJSON(res, Object.fromEntries(backend.data.tables));
  if (backend && url.pathname === "/__confirmed") return asJSON(res, await exportConfirmed(backend));
  // Stand-ins for his two local commands (tools/invite.mjs, tools/revoke-inviter.mjs --dev).
  if (backend && url.pathname === "/__invite") {
    const q = url.searchParams;
    try { return asJSON(res, await makeService(backend, { origin }).createInvite({ kind: q.get("kind") || "owner", npi: q.get("npi"), email: q.get("email") || "", trainee: q.get("trainee") === "1" })); }
    catch (e) { return asJSON(res, { error: e.code || e.message }); }
  }
  if (backend && url.pathname === "/__revoke") {
    try { return asJSON(res, await makeService(backend, { origin }).revokeInviter(url.searchParams.get("who"))); }
    catch (e) { return asJSON(res, { error: e.code || e.message, ...(e.extra || {}) }); }
  }
  if (backend && url.pathname === "/__identity/") {        // stands in for the identity provider's hosted page
    const s = url.searchParams.get("session"), back = url.searchParams.get("return") || "/account/";
    const btn = (label, q) => `<p><a href="/__identity/done?session=${encodeURIComponent(s)}&${q}&return=${encodeURIComponent(back)}">${label}</a></p>`;
    return page(res, `<h1>Identity check (local stand-in)</h1><p>No ID or selfie is taken here.</p>` +
      btn("Pass, name matches", "status=verified&match=1") + btn("Pass, different name", "status=verified&first=Someone&last=Different") + btn("Fail", "status=failed"));
  }
  if (backend && url.pathname === "/__identity/done") {
    const s = url.searchParams.get("session"), q = url.searchParams;
    const row = (backend.data.tables.get("identity_checks") || []).find((r) => r.provider_session === s);
    const acct = row && (backend.data.tables.get("accounts") || []).find((a) => a.id === row.account_id);
    const [first, last] = q.get("match") && acct ? [acct.first_name, acct.last_name] : [q.get("first") || "", q.get("last") || ""];
    await handle(new Request(origin + "/api/account/identity/result", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session: s, status: q.get("status"), first, last }) }), { backend, origin });
    res.writeHead(302, { Location: q.get("return") || "/account/" }); res.end(); return;
  }
  if (backend && backend.doximity && url.pathname === "/__doximity/") {   // stands in for Doximity's sign-in page
    const st = url.searchParams.get("state");
    if (url.searchParams.get("first")) {
      const code = backend.doximity.grant({ id: url.searchParams.get("id") || "dx-local", first: url.searchParams.get("first"),
        last: url.searchParams.get("last"), credentials: "MD", specialty: url.searchParams.get("specialty") || "Radiology" });
      res.writeHead(302, { Location: `/api/account/doximity/callback?code=${code}&state=${encodeURIComponent(st)}` }); res.end(); return;
    }
    return page(res, `<h1>Doximity (local stand-in)</h1><form><input type="hidden" name="state" value="${esc(st)}">` +
      `<p><label>First <input name="first"></label> <label>Last <input name="last"></label> <label>Id <input name="id" value="dx-local"></label></p><button>Continue</button></form>`);
  }
  // Job 21: stand-ins for the test-only database functions (ai-hq projects/platform/accounts/job21/test-reset.sql), so
  // the live test's flow runs here first. Same rule: only one NPI (?npi=) and the test email pattern.
  if (backend && url.pathname.startsWith("/__test/")) return asJSON(res, await testOp(url.pathname.slice(8), url.searchParams.get("npi") || ""));
  if (url.pathname === "/__store") { res.writeHead(200, { "Content-Type": "application/json" }); res.end(JSON.stringify([...store.entries()].map(([k, v]) => [k, v.val]))); return; }
  let p = path.join(ROOT, decodeURIComponent(url.pathname));
  if (!p.startsWith(ROOT)) { res.writeHead(400); res.end(); return; }
  try { if ((await stat(p)).isDirectory()) p = path.join(p, "index.html"); } catch { p = path.join(ROOT, "404.html"); res.statusCode = 404; }
  try {
    let data = await readFile(p);
    const type = TYPES[path.extname(p)] || "application/octet-stream";
    const gz = /gzip/.test(req.headers["accept-encoding"] || "") && /text|json|javascript|css/.test(type);
    if (gz) data = zlib.gzipSync(data);
    res.setHeader("Content-Type", type); if (gz) res.setHeader("Content-Encoding", "gzip");
    res.end(data);
  } catch { res.writeHead(404); res.end("not found"); }
}).listen(port, "127.0.0.1", () => console.log(`${origin}${noKV ? " (no KV: form answers 503)" : ""}${backend ? " (accounts: local stand-ins, made-up people)" : " (accounts not open)"}`));
