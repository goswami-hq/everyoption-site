// Cloudflare Pages Function for the home page only ("/"; site/_routes.json includes "/" and nothing under it).
// Counts arrivals by source (ai-hq job platform-marketing-0046, his go 2026-12-01 22:53 CT): a bio link or a printed
// pad carries ?src=<code>; when the code is on the fixed list below, one arrival is counted, and the normal static page
// is served unchanged (context.next(); same body, plus the security headers site/_headers gives static pages,
// which Cloudflare skips for Function responses). The count runs after the answer has started (waitUntil), so the page never
// waits on the database.
// Same terms as the doctor-contact tap counter (functions/api/tap.js, his yes 2026-11-21): no cookie, no script,
// nothing about the visitor stored. Stored: one count per UTC day and source (supabase/migrations/
// 2026-12-01-arrivals.sql, function eo_arrival). A connection counts once per source per day and at most PER_HOUR
// times an hour; both limits live in rate_hits under a hashed key that eo_cleanup deletes within 2 days.
// Not counted, page served as always: no src, a code not on the list (never stored, so nobody can write text into the
// table), a known crawler or link-preview fetcher, a prefetch, HEAD or any method but GET, no database, any error.
import { connKey } from "../lib/accounts/util.mjs";
import { supabaseData } from "../lib/accounts/supabase.mjs";
import { withPageHeaders } from "../lib/page-headers.mjs";

// ig tt yt fb x: the five bio links; pad-im1 card-im1: the printed office pad and card. Keep in step with the
// migration's check constraint.
export const SOURCES = ["ig", "tt", "yt", "fb", "x", "pad-im1", "card-im1"];
const PER_HOUR = 20;
const COUNT_LIMIT_MS = 4000;   // the whole count gives up after this (it never holds up the page either way)
export const BOT = /bot|crawl|spider|slurp|preview|headless|lighthouse|externalhit|externalagent|facebookcatalog|whatsapp|embedly|pinterest|skypeuripreview|vkshare|bitlybot|curl|wget|python|node-fetch|go-http-client|okhttp|axios|java\//i;

async function sha256(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// The source code to count for this request, or null: GET only, a listed code, a browser that is not prefetching.
export function sourceOf(request) {
  if (request.method !== "GET") return null;
  let src;
  try { src = new URL(request.url).searchParams.get("src"); } catch (_) { return null; }
  if (!src || !SOURCES.includes(src)) return null;
  const ua = request.headers.get("User-Agent") || "";
  if (!ua || BOT.test(ua)) return null;
  const purpose = `${request.headers.get("Sec-Purpose") || ""} ${request.headers.get("Purpose") || ""}`;
  if (/prefetch|prerender/i.test(purpose)) return null;
  return src;
}

export async function count(request, env, src) {
  let timer;
  try {
    return await Promise.race([(async () => {
    const db = env.__arrivalDb || (env.SUPABASE_URL && env.SUPABASE_SERVICE_ROLE_KEY   // __arrivalDb: tests only
      ? supabaseData(env.SUPABASE_URL, env.SUPABASE_SERVICE_ROLE_KEY) : null);
    if (!db) return false;
    const who = (await sha256("eo-arrival:" + connKey(request.headers.get("CF-Connecting-IP") || "unknown"))).slice(0, 24);
    if (!(await db.hit(`arr_hour:${who}`, 3600, PER_HOUR))) return false;
    if (!(await db.hit(`arr_once:${who}:${src}`, 86400, 1))) return false;
    await db.arrival(src);
    return true;
  })(), new Promise((_, no) => { timer = setTimeout(() => no(new Error("count timed out")), COUNT_LIMIT_MS); })]);
  } catch (err) {
    console.error("arrival", (err && err.message ? err.message : String(err)).slice(0, 200));   // no address, no query
    return false;
  } finally {
    clearTimeout(timer);
  }
}

export async function onRequest(context) {
  const { request, env } = context;
  let src = null;
  try { src = sourceOf(request); } catch (_) { src = null; }
  if (src) {
    const job = count(request, env || {}, src);
    if (typeof context.waitUntil === "function") context.waitUntil(job);
    else await job;
  }
  // Pages Functions skip site/_headers, so the page's own security headers are added back (lib/page-headers.mjs).
  return withPageHeaders(await context.next(), request.url);
}
