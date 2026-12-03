// node --test tools/arrivals.test.mjs   (2026-12-01: count home-page arrivals by ?src=; ai-hq job platform-marketing-0046)
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { onRequest, sourceOf, count, SOURCES } from "../functions/index.js";
import { PAGE_SECURITY, withPageHeaders } from "../lib/page-headers.mjs";

const UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1";
const PAGE = "<!doctype html><html><body>Every Option home</body></html>";
function db() {
  const hits = new Map(), arrivals = [];
  return { hits, arrivals,
    async hit(key, win, max) { const k = key + "@" + win; const n = (hits.get(k) || 0) + 1; hits.set(k, n); return n <= max; },
    async arrival(src) { arrivals.push(src); } };
}
// One request through the function. The static page stands in for Cloudflare's asset (context.next()).
async function visit(env, query = "", { ip = "1.2.3.4", ua = UA, method = "GET", headers = {}, waitUntil = true } = {}) {
  const pending = [];
  let nextCalls = 0;
  const ctx = { env, request: new Request("https://everyoptionmd.com/" + query, { method,
      headers: { "CF-Connecting-IP": ip, ...(ua ? { "User-Agent": ua } : {}), ...headers } }),
    next: async () => { nextCalls++; return new Response(method === "HEAD" ? null : PAGE, { status: 200,
      headers: { "Content-Type": "text/html; charset=utf-8", "X-Static": "1" } }); },
    ...(waitUntil ? { waitUntil: (p) => pending.push(p) } : {}) };
  const res = await onRequest(ctx);
  await Promise.all(pending);
  return { res, nextCalls };
}

test("each listed code is counted once, and the page is the static page", async () => {
  for (const src of SOURCES) {
    const env = { __arrivalDb: db() };
    const { res, nextCalls } = await visit(env, `?src=${encodeURIComponent(src)}`);
    assert.equal(nextCalls, 1);
    assert.equal(res.status, 200); assert.equal(res.headers.get("X-Static"), "1");
    assert.equal(await res.text(), PAGE);
    assert.deepEqual(env.__arrivalDb.arrivals, [src], src);
  }
});

test("the page body is byte-identical with and without src, and no cookie is set", async () => {
  const env = { __arrivalDb: db() };
  const a = await visit(env, "");
  const b = await visit(env, "?src=ig");
  const c = await visit(env, "?src=nope");
  const bytes = async (r) => Buffer.from(await r.arrayBuffer());
  const [x, y, z] = [await bytes(a.res), await bytes(b.res), await bytes(c.res)];
  assert.ok(x.equals(y) && x.equals(z));
  for (const r of [a.res, b.res, c.res]) assert.equal(r.headers.get("Set-Cookie"), null);
  assert.deepEqual([...a.res.headers], [...b.res.headers]);
});

test("not counted: no src, unknown or near-miss codes, crawlers, link previews, prefetch, no user agent", async () => {
  const env = { __arrivalDb: db() };
  for (const q of ["", "?src=", "?src=IG", "?src=ig2", "?src=pad-im2", "?src=%3Cscript%3E", "?from=ig", "?src=ig%20"]) await visit(env, q);
  for (const ua of ["Googlebot/2.1 (+http://www.google.com/bot.html)", "facebookexternalhit/1.1", "Twitterbot/1.0",
    "WhatsApp/2.23", "TelegramBot (like TwitterBot)", "Mozilla/5.0 (compatible; bingbot/2.0)", "curl/8.4.0",
    "meta-externalagent/1.1", "Slackbot-LinkExpanding 1.0", "Mozilla/5.0 HeadlessChrome/120", "python-requests/2.31", ""])
    await visit(env, "?src=ig", { ua });
  await visit(env, "?src=ig", { headers: { "Sec-Purpose": "prefetch;prerender" } });
  await visit(env, "?src=ig", { headers: { Purpose: "prefetch" } });
  assert.deepEqual(env.__arrivalDb.arrivals, []);
  assert.equal(env.__arrivalDb.hits.size, 0, "no limit rows written for requests that are not counted");
});

test("a second arrival from the same connection and source the same day is not counted", async () => {
  const env = { __arrivalDb: db() };
  await visit(env, "?src=tt"); await visit(env, "?src=tt");
  assert.deepEqual(env.__arrivalDb.arrivals, ["tt"]);
  await visit(env, "?src=yt");                     // another source still counts
  await visit(env, "?src=tt", { ip: "5.6.7.8" });  // and another connection
  assert.deepEqual(env.__arrivalDb.arrivals, ["tt", "yt", "tt"]);
});

test("the hourly limit stops counting from one connection", async () => {
  const env = { __arrivalDb: db() };
  env.__arrivalDb.hit = async (key) => !key.startsWith("arr_hour:");
  await visit(env, "?src=fb");
  assert.deepEqual(env.__arrivalDb.arrivals, []);
});

test("nothing about the visitor reaches storage: only the code", async () => {
  const env = { __arrivalDb: db() };
  await visit(env, "?src=pad-im1&utm=abc", { ip: "203.0.113.9" });
  assert.deepEqual(env.__arrivalDb.arrivals, ["pad-im1"]);
  for (const k of env.__arrivalDb.hits.keys()) assert.ok(!k.includes("203.0.113.9") && !k.includes("abc"), "address hashed, other query dropped");
});

test("HEAD and other methods pass through uncounted", async () => {
  const env = { __arrivalDb: db() };
  for (const method of ["HEAD", "POST", "PUT", "DELETE", "OPTIONS"]) {
    const { res, nextCalls } = await visit(env, "?src=ig", { method });
    assert.equal(nextCalls, 1, method); assert.equal(res.status, 200, method);
  }
  assert.deepEqual(env.__arrivalDb.arrivals, []);
});

test("no database, or a failing database: the page is served and nothing breaks", async () => {
  for (const env of [{}, undefined, { SUPABASE_URL: "https://x.supabase.co" }]) {
    const { res } = await visit(env, "?src=ig");
    assert.equal(res.status, 200); assert.equal(await res.text(), PAGE);
  }
  const down = { __arrivalDb: { async hit() { throw new Error("down"); }, async arrival() { throw new Error("down"); } } };
  const { res } = await visit(down, "?src=ig");
  assert.equal(await res.text(), PAGE);
  const slow = { __arrivalDb: { async hit() { return true; }, async arrival() { throw new Error("relation arrivals does not exist"); } } };
  assert.equal(await count(new Request("https://everyoptionmd.com/?src=ig", { headers: { "User-Agent": UA } }), slow, "ig"), false);
});

test("the count does not hold up the page: the answer comes before the database replies", async () => {
  let release; const gate = new Promise((r) => { release = r; });
  const env = { __arrivalDb: { async hit() { await gate; return true; }, async arrival() {} } };
  const pending = [];
  const res = await onRequest({ env, waitUntil: (p) => pending.push(p),
    request: new Request("https://everyoptionmd.com/?src=ig", { headers: { "User-Agent": UA } }),
    next: async () => new Response(PAGE) });
  assert.equal(await res.text(), PAGE);
  assert.equal(pending.length, 1);
  release(); await Promise.all(pending);
});

test("sourceOf reads only the src parameter", () => {
  const req = (u, h = { "User-Agent": UA }) => new Request(u, { headers: h });
  assert.equal(sourceOf(req("https://everyoptionmd.com/?src=x")), "x");
  assert.equal(sourceOf(req("https://everyoptionmd.com/?a=1&src=card-im1")), "card-im1");
  assert.equal(sourceOf(req("https://everyoptionmd.com/?SRC=ig")), null);
});

test("schema and migration agree; only the fixed codes fit; no visitor columns", () => {
  const schema = readFileSync(new URL("../supabase/schema.sql", import.meta.url), "utf8");
  const mig = readFileSync(new URL("../supabase/migrations/2026-12-01-arrivals.sql", import.meta.url), "utf8");
  const cols = (s) => /create table (?:if not exists )?arrivals \(([\s\S]*?)\n\);/.exec(s)[1].replace(/\s+/g, " ").trim();
  assert.equal(cols(schema), cols(mig));
  assert.match(cols(mig), new RegExp(`check \\(src in \\(${SOURCES.map((s) => `'${s}'`).join(", ")}\\)\\)`));
  assert.ok(!/ip|agent|cookie|referr/i.test(cols(mig)));
  for (const s of [schema, mig]) {
    assert.match(s, /on conflict \(day, src\) do update set n = arrivals\.n \+ 1/);
    assert.match(s, /revoke all on function eo_arrival\(text\) from public, anon, authenticated;/);
  }
  assert.match(mig, /alter table arrivals force row level security;/);
  assert.match(mig, /revoke all on arrivals from anon, authenticated;/);
  assert.match(schema, /'contact_taps','arrivals'\] loop/);
});

test("the home page, and only the home page, is routed to the function (built site/_routes.json)", () => {
  const py = readFileSync(new URL("./directory.py", import.meta.url), "utf8");
  assert.match(py, /"include": \["\/", "\/api\/\*", "\/doctors\/\*"\]/);
  const built = new URL("../site/_routes.json", import.meta.url);
  assert.ok(existsSync(built), "site/_routes.json is built");
  const routes = JSON.parse(readFileSync(built, "utf8"));
  assert.ok(routes.include.includes("/"), "the home page runs functions/index.js");
  assert.ok(!routes.include.includes("/*"), "not every page");
  assert.ok(routes.include.length + routes.exclude.length <= 100, "Cloudflare allows 100 rules");
});

test("the page keeps the security headers site/_headers gives static pages (Functions skip _headers)", async () => {
  const hdr = readFileSync(new URL("../site/_headers", import.meta.url), "utf8");
  const block = /^\/\*\n((?:  .+\n)+)/m.exec(hdr)[1];
  const fromFile = Object.fromEntries(block.trim().split("\n").map((l) => { const i = l.indexOf(":"); return [l.slice(0, i).trim(), l.slice(i + 1).trim()]; }));
  assert.deepEqual(fromFile, PAGE_SECURITY);
  const { res } = await visit({}, "?src=ig");
  for (const [k, v] of Object.entries(PAGE_SECURITY)) assert.equal(res.headers.get(k), v, k);
  assert.equal(res.headers.get("X-Robots-Tag"), null, "the live host is indexable");
  const pv = await onRequest({ env: {}, request: new Request("https://staging.everyoption-site.pages.dev/"), next: async () => new Response(PAGE) });
  assert.equal(pv.headers.get("X-Robots-Tag"), "noindex");
  const kept = withPageHeaders(new Response(PAGE, { headers: { "X-Frame-Options": "SAMEORIGIN" } }), "https://everyoptionmd.com/");
  assert.equal(kept.headers.get("X-Frame-Options"), "SAMEORIGIN", "a header Cloudflare already set is left alone");
});

test("a database that never answers is given up on", async () => {
  const hung = { __arrivalDb: { hit: () => new Promise(() => {}), async arrival() {} } };
  const t0 = Date.now();
  assert.equal(await count(new Request("https://everyoptionmd.com/?src=ig", { headers: { "User-Agent": UA } }), hung, "ig"), false);
  assert.ok(Date.now() - t0 < 6000);
});

test("no page script or cookie is added for this", () => {
  const fn = readFileSync(new URL("../functions/index.js", import.meta.url), "utf8").replace(/^\s*\/\/.*$/gm, "");
  assert.ok(!/cookie|Set-Cookie|<script/i.test(fn));
});
