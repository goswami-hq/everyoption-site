// Security headers for static HTML pages that a Pages Function passes through (functions/index.js, the home page).
// site/_headers sets these for static files, but Cloudflare skips _headers on any response from a Function (job 27
// review; Cloudflare Pages headers docs, read 2026-12-01), so the Function adds the same ones. tools/arrivals.test.mjs
// checks this list against the "/*" block the build writes into site/_headers, so the two cannot drift.
export const PAGE_SECURITY = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "X-Frame-Options": "DENY",
  "Permissions-Policy": "geolocation=(), camera=(), microphone=(), interest-cohort=()",
  "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-src https://www.youtube-nocookie.com; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
};

// The same response with any missing page header added (a header already present is left as it is), and
// X-Robots-Tag: noindex on *.pages.dev hosts, as site/_headers does for static pages there.
export function withPageHeaders(res, url) {
  const out = new Response(res.body, res);
  for (const [k, v] of Object.entries(PAGE_SECURITY)) if (!out.headers.has(k)) out.headers.set(k, v);
  let host = "";
  try { host = new URL(url).hostname; } catch (_) { host = ""; }
  if (host.endsWith(".pages.dev") && !out.headers.has("X-Robots-Tag")) out.headers.set("X-Robots-Tag", "noindex");
  return out;
}
