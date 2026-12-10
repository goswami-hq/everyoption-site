// Job 43: four UFE doctors and four card phones on his word; Phoenix, Dallas-Fort Worth, St. Louis and Memphis pages.
// His words (2026-11-05 13:25 CT): "Yes" (ai-hq projects/platform/aeo/code-tab-prompt-job-43.md). node --test tools/cities-job43.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { handleCity, resetCities, metroList } from "../lib/cities.mjs";
import { resetDirectory } from "../lib/directory.mjs";
import { CITIES } from "../lib/cities-data.mjs";

const SITE = new URL("../site/", import.meta.url);
const read = (p) => readFileSync(new URL(p, SITE), "utf8");
const ASSETS = { async fetch(req) {
  try { return new Response(readFileSync(new URL("." + new URL(req.url).pathname, SITE)), { status: 200 }); }
  catch (_) { return new Response("", { status: 404 }); }
} };
const UFE = JSON.parse(read("data/ufe.json")).people;
const ROSTER = JSON.parse(read("data/ir-roster.json")).people;
const get = async (path) => {
  resetCities(); resetDirectory();
  const r = await handleCity(new Request(`http://localhost:8787${path}`), { backend: null, noCache: true, ASSETS });
  return { status: r.status, html: await r.text() };
};
const metro = (slug) => CITIES.metros.ufe.find((m) => m.slug === slug);
const DOCTORS = {   // npi: [name, metro, phone on the card ("" = none on his page)]
  "1437367042": ["William Fox", "houston-tx", "(713) 575-3686"],
  "1568416329": ["Chet Rees", "dallas-fort-worth-tx", "214-841-3004"],
  "1518345313": ["Kathleen Hibler", "dallas-fort-worth-tx", ""],
  "1306835020": ["Karen Garby", "phoenix-az", "(480) 863-9001"],
};
const PHONES = {
  "1487673448": ["Jonathan Levine", "chicago-il", "630-323-8690"],
  "1134388770": ["Saumil Shah", "chicago-il", "630-323-8690"],
  "1093780033": ["Murat Sor", "washington-dc", "571-500-8451"],
  "1073789749": ["Thomas Raggio", "washington-dc", "571-500-8451"],
};
const digits = (s) => s.replace(/\D/g, "");

test("15 city pages; the four new metros at or over the bar; Phoenix stays at the bar without Garby", () => {
  const slugs = CITIES.metros.ufe.map((m) => m.slug);
  assert.equal(slugs.length, 15);
  for (const s of ["phoenix-az", "dallas-fort-worth-tx", "st-louis-mo", "memphis-tn"]) assert.ok(slugs.includes(s), s);
  const n = (s, ppl = UFE) => metroList(ppl, metro(s)).length;
  assert.deepEqual([n("phoenix-az"), n("dallas-fort-worth-tx"), n("st-louis-mo"), n("memphis-tn"), n("houston-tx")],
    [10, 22, 15, 12, 24]);   // Pool listings (ai-hq job platform-directory-0099, his "Yes" 2026-12-09): Phoenix 9 to 10: Rahmi Oklu (Scottsdale); Dallas-Fort Worth 18 to 22: Suzanne Slonim (Dallas), Danny Yuen Chan, Jaryd Stein (Addison), Mohammad Halaibeh (Irving); St. Louis 10 to 15: Jennifer E Gould, Pavan Kumar Kavali, Sagine A Berry-Tony, Satvik Ramiah Hadigal, Stephanie Hewon Kim (Saint Louis); Memphis 11 to 12: Salil S Joshi (Memphis); Houston 16 to 24: Chadi Diab, Phillip Noah Parmet, Ross Taylor, Adrian Wong, Matthew Galfione, Michael David Richter (Houston), John H. Fischer, Mark F Brodie (Sugar Land). Houston 15 to 16: Kenny Sam (Houston), second-office cards (ai-hq job platform-directory-0089, his "Yes" 2026-12-08). Phoenix 8 to 9: Cole Mendenhall (Phoenix); Dallas-Fort Worth 16 to 18: Dev Batra (Dallas), Lauren Evans (Fort Worth); St. Louis 8 to 10: Kirubahara Vaheesan, Leah Anne Jensen (Saint Louis); Memphis 9 to 11: David Peeler (Memphis), Scott Baum (Germantown); Houston 12 to 15: Juri Bassuner, Rodrick Zvavanjanja, Alexander Shestopalov (Houston); access map re-grade listings (ai-hq job platform-directory-0086, his "Yes" 2026-12-08). Dallas-Fort Worth 15 to 16: Pauldeep Bahra (Fort Worth) back on UFE, re-read listings (ai-hq job platform-directory-0084, his "Yes" 2026-12-08). Dallas-Fort Worth 14 to 15: Aria Nazeri (Dallas) and Houston 11 to 12: Syed Raza (Houston), access map step 3 listings (ai-hq job platform-directory-0082, his "Yes" 2026-12-08). Dallas-Fort Worth 13 to 14: Rakesh Ahuja (Fort Worth) and Houston 10 to 11: Dean Chauvin (Katy), one-test listings (ai-hq job platform-directory-0077, his "Yes" 2026-12-08). Houston 11 to 10: Faraz Khan (NPI 1770087850) moves to Reston, VA, his real office; the Houston card was a namesake's (ai-hq job platform-directory-0071, his "4. Fixing doctors with shared names - approve" 2026-12-07 ~22:30 CT). Memphis 8 to 9: John Braun (West Memphis), new-rules listings (ai-hq job platform-directory-0064, his "Approve" 2026-11-24 20:46 CT). Dallas-Fort Worth 12 to 13: Ankit Mehta (Hurst), billing-only IRs batch (ai-hq job platform-directory-0061, his "Yes" 2026-11-24 10:07 CT). Earlier: Dallas-Fort Worth 12 to 11: Pauldeep Bahra off UFE (job platform-directory-0031, his "Yes" 2026-11-11); then 11 to 12 (Matthew Anderson) and Houston 10 to 11 (Divyang Ayar), re-read additions (job platform-directory-0041, his "yes" 2026-11-21)
  assert.equal(n("phoenix-az", UFE.filter((p) => p.npi !== "1306835020")), 9, "without Garby Phoenix is at the bar");   // 8 to 9: Rahmi Oklu (Scottsdale), pool listings (ai-hq job platform-directory-0099, his "Yes" 2026-12-09).   // 7 to 8: Cole Mendenhall (Phoenix), access map re-grade listings (ai-hq job platform-directory-0086, his "Yes" 2026-12-08)
  assert.equal(metro("phoenix-az").centers.map((c) => c.zip).join(), "85004", "center not moved");
  assert.equal(metro("dallas-fort-worth-tx").centers.map((c) => c.zip).join(), "75201,76102");
});

test("the four doctors are on the UFE list, off the nearby list, and on their city pages with JS off", async () => {
  for (const [npi, [name, slug, phone]] of Object.entries(DOCTORS)) {
    const p = UFE.find((x) => x.npi === npi);
    assert.ok(p, name); assert.equal(p.name, name); assert.equal(p.phone, phone, name);
    assert.ok(!ROSTER.some((x) => x.npi === npi), `${name} not also in the nearby list`);
    const r = await get(`/fibroids/doctors/${slug}/`);
    assert.equal(r.status, 200);
    assert.ok(r.html.includes(`-${npi}/">`), `${name} on ${slug}`);
    if (phone) assert.ok(digits(r.html).includes(digits(phone)), `${name} phone on ${slug}`);
  }
});

test("the four phones are on their cards and their city pages; the other Jonathan Levine gets nothing", async () => {
  for (const [npi, [name, slug, phone]] of Object.entries(PHONES)) {
    const p = UFE.find((x) => x.npi === npi);
    assert.equal(p.name, name); assert.equal(p.phone, phone, name);
    const r = await get(`/fibroids/doctors/${slug}/`);
    const i = r.html.indexOf(`-${npi}/">`);
    assert.ok(i > 0, `${name} on ${slug}`);
    const card = r.html.slice(i, r.html.indexOf("</li>", i));
    assert.ok(digits(card).includes(digits(phone)), `${name} phone on the ${slug} card`);
  }
  assert.ok(!UFE.some((x) => x.npi === "1003806654"), "NPI 1003806654 (Houston namesake) not on the list");
});
