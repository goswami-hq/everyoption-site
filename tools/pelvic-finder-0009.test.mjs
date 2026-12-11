// Job platform-directory-0009 (his go 2026-11-07: "Yes to both changes and the builder"): the pelvic vein finder on
// /chronic-pelvic-pain/, its home dropdown entry, the procedure tag on profiles, and four pelvic city pages, all noindex
// and out of the sitemap while the pelvic page is a draft. node --test tools/pelvic-finder-0009.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { handleCity, resetCities } from "../lib/cities.mjs";
import { handleDoctor, resetDirectory } from "../lib/directory.mjs";
import { CITIES } from "../lib/cities-data.mjs";
import { PROCS, PROC_LONG, DRAFT_PROCS } from "../lib/procedures.mjs";

const SITE = new URL("../site/", import.meta.url);
const read = (p) => readFileSync(new URL(p, SITE), "utf8");
const ASSETS = { async fetch(req) {
  try { return new Response(readFileSync(new URL("." + new URL(req.url).pathname, SITE)), { status: 200 }); }
  catch (_) { return new Response("", { status: 404 }); }
} };
const env = { backend: null, noCache: true, ASSETS };
const city = async (path) => { resetCities(); resetDirectory(); const r = await handleCity(new Request(`http://localhost${path}`), env); return { status: r.status, html: await r.text() }; };
const doctor = async (path) => { resetDirectory(); const r = await handleDoctor(new Request(`http://localhost${path}`), env); return { status: r.status, html: await r.text() }; };
const PELVIC = JSON.parse(read("data/pelvic.json"));
const DIR = JSON.parse(read("data/directory.json")).people;
// Washington DC, Philadelphia and Baltimore fell under the bar of 8 within 25 miles when the large-system profile-list
// listings came off (ai-hq job platform-directory-0103, his "Yes except B" 2026-12-10); they return when they reach it.
const SLUGS = ["new-york-city-area", "chicago-il"];
const sitemaps = () => readdirSync(SITE).filter((f) => /^sitemap.*\.xml$/.test(f)).map((f) => read(f)).join("\n");

test("pelvic is one more procedure, plain words, public since launch day", () => {
  assert.ok(PROCS.includes("pelvic"));   // its place in the list is the registry's (job platform-directory-0032)
  assert.equal(PROC_LONG.pelvic, "Pelvic vein embolization and stenting");   // his words 2026-11-14 00:38 CT: "Put the procedures together"
  assert.ok(!DRAFT_PROCS.includes("pelvic"));   // public since launch day, 2026-11-18 (his words 13:27 CT)
  assert.equal(PELVIC.procedure, "pelvic");
  assert.ok(PELVIC.people.length >= 100, "the exported list");
  for (const p of PELVIC.people) { assert.ok(!("grade" in p) && !("evidence" in p), "no grades or quotes published"); }
  assert.ok(!PELVIC.people.some((p) => p.npi === "1023058641"), "Brian Schwartz is off (his word 2026-11-07)");
  const politi = PELVIC.people.find((p) => p.npi === "1508067745");
  assert.deepEqual([politi.city, politi.state], ["Meriden", "CT"], "Politi in central Connecticut (his word 2026-11-07)");
});

test("the pelvic page has the ZIP finder, keeps its intro, links the city pages, and is indexed", () => {
  const page = read("chronic-pelvic-pain/index.html");
  assert.doesNotMatch(page, /name="robots"/);
  assert.match(page, /<div id="finder" data-procedure="pelvic" data-learn="#options">/);
  assert.match(page, /<p class="lede">Long-term pelvic pain can have many causes\./, "the page's own intro stays");
  assert.match(page, /Pelvic vein embolization and stenting work through a tiny skin nick, without surgery\. Nothing is cut out of your body\.<br><strong>About 8 out of 10 women<\/strong> have less pain after embolization\.<\/p>\n<p class="find-links"><a href="#embolization">How it works<\/a><a class="find-compare" href="\/chronic-pelvic-pain\/every-option\/">Deep dive, every option<\/a><\/p>/);   // the compare link since job platform-condition-pages-0023; words his call 8 (2026-11-14, job platform-directory-0038)
  assert.match(page, /<a class="btn" href="#finder">Find a doctor for pelvic vein embolization and stenting<\/a>/);
  assert.match(page, /Enter your ZIP code to see doctors near you, nearest first\./);
  for (const s of SLUGS) assert.ok(page.includes(`href="/chronic-pelvic-pain/doctors/${s}/"`), s);
  assert.ok(page.includes('href="/chronic-pelvic-pain/doctors/"'), "the city list");
  assert.ok(sitemaps().includes("/chronic-pelvic-pain/"), "in the sitemap");   // public since launch day, 2026-11-18 (his words 13:27 CT)
});

test("the finder script shows the same Confirmed by physician box for any procedure", () => {
  const js = read("assets/finder.js");
  assert.match(js, /Confirmed by physician: 0 nearby\./);
  assert.match(js, /"\/account\/\?procedure=" \+ encodeURIComponent\(PROC\)/);
});

test("home: the condition card opens the finder with its count, and the ZIP dropdown offers it", () => {
  const home = read("index.html");
  assert.match(home, new RegExp(`<li class="t-cpp"><a href="/chronic-pelvic-pain/" data-compare='/chronic-pelvic-pain/every-option/'><strong>Chronic pelvic pain</strong>(?:<span class="benefit">[^<]*</span>)?<span class="proc">Pelvic vein embolization and stenting</span><span class="count">${PELVIC.people.length} doctors listed</span>`));
  const opts = [...home.matchAll(/<option value="([^"]+)">([^<]+)<\/option>/g)].map((m) => [m[1], m[2]]);
  assert.deepEqual(opts[3], ["/chronic-pelvic-pain/", "Chronic pelvic pain"]);   // hemorrhoids after it since job 0029
  assert.equal(opts.length, 5);
  // the pelvic card no longer says "Doctor list coming"
  assert.doesNotMatch(home, /<li class="t-cpp">(?:(?!<\/li>).)*Doctor list coming/);
});

test("the pelvic city pages at the bar stay, by the bar of 8 within 25 miles, each indexed with the 0 confirmed box", async () => {
  // The four first pages stay; more cities join as they reach the bar (counts not frozen, his words 2026-11-10).
  for (const s of SLUGS) assert.ok(CITIES.metros.pelvic.some((m) => m.slug === s), s);
  assert.ok(!CITIES.draft.includes("pelvic"));   // public since launch day, 2026-11-18 (his words 13:27 CT)
  const hub = await city("/chronic-pelvic-pain/doctors/");
  assert.equal(hub.status, 200);
  assert.match(hub.html, /<h1>Where can I get pelvic congestion syndrome treatment\?<\/h1>/);
  assert.doesNotMatch(hub.html, /name="robots"/);
  for (const s of SLUGS) {
    const { status, html } = await city(`/chronic-pelvic-pain/doctors/${s}/`);
    assert.equal(status, 200, s);
    // robots: the test host is not production, so the metro page sends noindex here whatever the stage (lib/cities.mjs
    // the draft rule is covered by CITIES.draft above. Was: assert.match noindex, s
    assert.match(html, /<h1>Who treats pelvic congestion syndrome near [^<]+\?<\/h1>/, s);
    assert.match(html, /Confirmed by physician: 0 nearby\./, s);
    assert.match(html, /href="\/account\/\?procedure=pelvic"/, s);
    assert.match(html, /<a href="\/chronic-pelvic-pain\/">Read about your chronic pelvic pain treatment options<\/a>/, s);
    assert.ok((html.match(/class="card/g) || []).length >= 8, `${s}: at least 8 cards`);
    assert.doesNotMatch(html, /\(pelvic vein embolization and stenting\)|\(\)/, `${s}: no empty or doubled abbreviation`);
    assert.doesNotMatch(html, /Schwartz/, s);
  }
});

test("other city pages link to the pelvic page for the same metro; pelvic pages link back", async () => {
  const ufe = await city("/fibroids/doctors/new-york-city-area/");
  assert.match(ufe.html, /<a href="\/chronic-pelvic-pain\/doctors\/new-york-city-area\/">\d+ doctors near New York City are listed for pelvic vein embolization and stenting<\/a>/);
  const pel = await city("/chronic-pelvic-pain/doctors/new-york-city-area/");
  assert.match(pel.html, /<a href="\/fibroids\/doctors\/new-york-city-area\/">/);
});

test("profiles: the pelvic tag links the pelvic page; a pelvic-only profile is indexed and in the sitemap", async () => {
  const both = DIR.find((p) => p.l.split(" ").includes("pelvic") && p.l.split(" ").includes("ufe"));
  const b = await doctor(both.p);
  assert.equal(b.status, 200);
  assert.match(b.html, /<a href="\/chronic-pelvic-pain\/">Pelvic vein embolization and stenting<\/a>/);
  assert.doesNotMatch(b.html, /name="robots"/, "indexed for its UFE listing");
  const only = DIR.find((p) => p.l === "pelvic");
  const o = await doctor(only.p);
  assert.equal(o.status, 200);
  assert.match(o.html, /Likely performs:[\s\S]*<a href="\/chronic-pelvic-pain\/">Pelvic vein embolization and stenting<\/a>/);
  assert.doesNotMatch(o.html, /name="robots"/);
  assert.ok(sitemaps().includes(only.p), "pelvic-only profile in the sitemap");   // public since launch day, 2026-11-18 (his words 13:27 CT)
  assert.ok(sitemaps().includes(both.p));
  const nyc = PELVIC.people.find((p) => CITIES.metro_of.pelvic[p.npi] === "new-york-city-area");
  const rec = DIR.find((p) => p.p.endsWith(`-${nyc.npi}/`));
  assert.match((await doctor(rec.p)).html, /<a href="\/chronic-pelvic-pain\/doctors\/new-york-city-area\/">Other pelvic vein embolization and stenting doctors near New York City<\/a>/);
});

test("profile search knows the pelvic list (live removals apply to it too)", () => {
  const js = read("assets/directory.js");
  assert.ok(js.includes(`var PROCS = ${JSON.stringify(PROCS).replace(/,/g, ", ")}`) && PROCS.includes("pelvic"));   // from the registry
  assert.ok(DIR.some((p) => p.l.split(" ").includes("pelvic")));
});
