// The insurance pages (job platform-condition-pages-0005; his rules, 2026-11-08): not public until launch, every card dated
// and linked, words and a shape on every label, the required lines present, no pelvic or Medicaid data.
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { statusLabels } from "./labels.lib.mjs";

const SITE = new URL("../site/", import.meta.url).pathname;
const PAGES = ["fibroids/insurance", "enlarged-prostate/insurance", "knee-arthritis/insurance", "hemorrhoids/insurance", "chronic-pelvic-pain/insurance", "insurance"];   // hemorrhoids: fix F, 2026-11-15; pelvic: job 0024, 2026-11-25
const read = (p) => readFileSync(path.join(SITE, p, "index.html"), "utf8");
const PLAN = "Your plan may differ. Plans run directly by your employer (self-funded plans) and Medicare Advantage plans can set their own rules. Check with your plan.";
const DATED = new RegExp(`(?:${[...new Set(Object.values(statusLabels()).map((v) => v.date_word))].join("|")}) [A-Z][a-z]+ \\d{1,2}, 2026`);   // each status's date word, labels.toml
const CHIPS = Object.values(statusLabels()).map((v) => v.label);   // content/insurance/labels.toml, the one place

function htmlFiles(dir, out = []) {
  for (const n of readdirSync(dir)) {
    const f = path.join(dir, n);
    if (statSync(f).isDirectory()) htmlFiles(f, out);
    else if (n.endsWith(".html")) out.push(f);
  }
  return out;
}

test("the insurance pages are indexed and in the pages sitemap since launch day (2026-11-18)", () => {
  const sm = readFileSync(path.join(SITE, "sitemap-pages.xml"), "utf8");
  for (const p of PAGES) {
    assert.doesNotMatch(read(p), /name="robots"/, p);
    assert.ok(sm.includes(`https://everyoptionmd.com/${p}/<`), p);
  }
});

// Job platform-condition-pages-0013 (his words 2026-11-08 21:35 CT): live pages link here, placed from patient walkthroughs.
// The links must keep the coverage page's own H1 as their text. The pelvic pages link too since job 0024 (2026-11-25).
test("the coverage links land where the walkthroughs put them, with the target page's words", () => {
  // job platform-directory-0032: the procedures declaring a coverage page are the ones content/insurance/pages.toml builds
  const procs = JSON.parse(readFileSync(new URL("../content/procedures.json", import.meta.url), "utf8"));
  const COV = procs.filter((p) => p.parts && p.parts.coverage).map((p) => ({ key: p.key, coverage: p.parts.coverage }));
  const toml = readFileSync(new URL("../content/insurance/pages.toml", import.meta.url), "utf8");
  assert.deepEqual(COV.map((p) => p.coverage.path), [...toml.matchAll(/^slug = "([^"]+)"/gm)].map((m) => `/${m[1]}/insurance/`));
  assert.ok(COV.length > 0);
  for (const p of COV) {
    const page = read(p.coverage.path.slice(1, -1));
    const h1 = page.match(/<h1[^>]*>([^<]+)<\/h1>/)[1].replace(/&#x27;/g, "'");
    assert.equal(p.coverage.link, h1, `${p.key}: link text matches the page's H1`);
    const slug = p.coverage.path.split("/")[1];
    const link = `<p class="cov-link"><a href="${p.coverage.path}">${h1}</a></p>`;
    assert.ok(read(slug).includes(link), `${slug}: under the lead option's button`);
    const deep = read(`${slug}/every-option`);
    assert.ok(deep.includes(link), `${slug} every-option: under the lead option's button`);
    assert.ok(deep.includes(`<li class="toc-out"><a href="${p.coverage.path}">${h1}</a></li>`), `${slug} every-option: contents list`);
  }
  assert.ok(read("").includes('<p class="cov-link home-cov"><a href="/insurance/">Will insurance cover it?</a></p>'), "home line");
  for (const p of ["", "fibroids", "doctors", "how-we-know"]) {
    assert.match(read(p).split('<footer class="site">')[1], /<a href="\/insurance\/">Insurance coverage<\/a>/, `${p}: footer`);
    assert.match(read(p).split("</header>")[0], /<a href="\/insurance\/">Insurance<\/a>/, `${p}: menu`);
  }
  assert.ok(COV.some((p) => p.key === "pelvic"), "pelvic has its coverage page (walkthrough v2 item 1, W24)");
});

test("every procedure page has 12 cards in the fixed order, each with a chip, a date, and a link", () => {
  const order = ["medicare", "uhc", "uhc-ma", "anthem", "aetna", "aetna-ma", "cigna", "humana", "hcsc", "ambetter", "molina", "kaiser"];
  for (const [p, key] of [["fibroids/insurance", "ufe"], ["enlarged-prostate/insurance", "pae"], ["knee-arthritis/insurance", "gae"], ["hemorrhoids/insurance", "hae"]]) {
    const t = read(p);
    const ids = [...t.matchAll(new RegExp(`<article class="card ins-card" id="${key}-([a-z-]+)"`, "g"))].map((m) => m[1]);
    assert.deepEqual(ids, order, p);
    for (const c of t.split('<article class="card ins-card"').slice(1)) {
      const card = c.split("</article>")[0];
      assert.match(card, /class="ins-chip ins-[a-z_]+"><svg/, "chip with a shape");
      assert.match(card, DATED, "date checked");
      assert.match(card, /<p class="ins-meta">.*<a href="https:/, "policy link");
      const label = card.match(/<\/svg>([^<]+)<\/span>/)[1];
      assert.ok(CHIPS.includes(label), label);
    }
  }
});

test("a bare Covered chip appears only on the Aetna PAE card", () => {
  for (const p of PAGES) {
    const n = [...read(p).matchAll(/ins-chip ins-covered"/g)].length;
    assert.ok(n <= (p.includes("prostate") ? 2 : p === "insurance" ? 2 : 0), `${p}: ${n}`);
  }
  const card = read("enlarged-prostate/insurance").split('id="pae-aetna"')[1].split("</article>")[0];
  assert.match(card, /no further conditions/);
});

test("required lines, sections, and data limits", () => {
  for (const p of PAGES) {
    const t = read(p);
    assert.ok(t.includes(PLAN), `${p}: header line`);
    assert.match(t, /Education, not medical advice/, p);
    assert.match(t, /Page last reviewed/, p);
    assert.doesNotMatch(t, /Medicaid plan/i, p);
    if (!/pelvic|^insurance$/.test(p)) assert.doesNotMatch(t, /pelvic vein|ovarian vein/i, p);   // pelvic data only on its page and the hub
  }
  for (const p of PAGES.slice(0, 5)) assert.match(read(p), /What if my insurer says no\?/, p);
  assert.doesNotMatch(read("fibroids/insurance") + read("enlarged-prostate/insurance") + read("knee-arthritis/insurance"), /id="hae-/);
});

test("the hub carries Dataset data, method, no next-check promise, and both dated changes", () => {
  const t = read("insurance");
  const ld = [...t.matchAll(/<script type="application\/ld\+json">(.*?)<\/script>/gs)].map((m) => JSON.parse(m[1]));
  assert.ok(ld.some((x) => x["@type"] === "Dataset"));
  assert.match(t, /December 1, 2026/);
  assert.match(t, /November 15, 2026/);
  assert.doesNotMatch(t, /Next check|February 2027/);   // his "A3 remove it" (2026-11-16)
  assert.match(t, /href="\/hemorrhoids\/insurance\/"/);   // fix F (2026-11-15): HAE has its own page now
  for (const c of ["/fibroids/insurance/", "/enlarged-prostate/insurance/", "/knee-arthritis/insurance/"]) assert.ok(t.includes(`href="${c}"`), c);
});

// ai-hq job platform-condition-pages-0031 (his "Yes do it", chat 2026-12-02): a payer change whose date has passed
// reads in the past tense, and the hub box no longer says "coming soon" for it.
test("insurance pages: passed payer changes read in the past tense", () => {
  const pages = ["insurance", "knee-arthritis/insurance", "hemorrhoids/insurance"];
  for (const p of pages) {
    const t = read(p);
    // date-dependent (reviewer round 1): a future change may still say "takes effect"; a passed one may not
    for (const m of t.matchAll(/(?:takes?|will take) effect (?:on )?([A-Z][a-z]+ \d{1,2}, \d{4})/g)) {
      assert.ok(new Date(m[1]) > new Date(), `${p}: "${m[0]}" has passed; write it in the past tense`);
    }
    for (const m of t.matchAll(/From ([A-Z][a-z]+ \d{1,2}, \d{4}), it adds/g)) {
      assert.ok(new Date(m[1]) > new Date(), `${p}: "${m[0]}" has passed; write it in the past tense`);
    }
  }
  assert.match(read("insurance"), /<h2 id="changes">Recent changes<\/h2>/);
  assert.match(read("insurance"), /a new policy took effect December 1, 2026/);
  for (const p of pages.slice(1)) {
    assert.match(read(p), /in a policy that took effect December 1, 2026\./, p);
    assert.match(read(p), /On December 1, 2026, it added an approval step/, p);
  }
});

// Phone-length job platform-condition-pages-0008 (his "Yes", 2026-11-08 11:15 CT).
const COVERAGE = [["fibroids/insurance", "ufe"], ["enlarged-prostate/insurance", "pae"], ["knee-arthritis/insurance", "gae"], ["hemorrhoids/insurance", "hae"]];

test("the jump list comes before the cards, in their order, with plain links and the says-no link", () => {
  for (const [p, key] of COVERAGE) {
    const t = read(p);
    const nav = t.split('<nav class="ins-jump"')[1].split("</nav>")[0];
    const jumps = [...nav.matchAll(/<li><a href="#([a-z-]+)">/g)].map((m) => m[1]);
    const cards = [...t.matchAll(new RegExp(`<article class="card ins-card" id="(${key}-[a-z-]+)"`, "g"))].map((m) => m[1]);
    assert.deepEqual(jumps, cards, p);
    assert.match(nav, /<a href="#if-no">What if my insurer says no\?<\/a>/, p);
    assert.ok(t.indexOf('class="ins-jump"') < t.indexOf('id="by-insurer"'), p);
    assert.match(t, /<h2 id="if-no">/, p);
  }
});

test("card details are native, closed in the HTML, with chip and first line in the summary and all text in the page", () => {
  for (const [p] of COVERAGE) {
    const t = read(p);
    for (const c of t.split('<article class="card ins-card"').slice(1)) {
      const card = c.split("</article>")[0];
      assert.match(card, /<details class="ins-more"><summary><span class="ins-chip [^"]+"><svg/, "chip in the summary");
      assert.match(card, /<span class="ins-lead">[^<]+<\/span><\/summary>/, "one line in the summary");
      assert.match(card.split("</summary>")[1], DATED, "date in the details");
    }
    assert.doesNotMatch(t, /<details class="ins-more" open/, p);
    assert.match(t, /<script src="\/assets\/insurance\.js[^"]*" defer><\/script>/, p);
  }
});

test("what decides coverage or hedges a firm line stays visible with the details closed", () => {
  const visible = (p, id) => read(p).split(`id="${id}"`)[1].split("</summary>")[0];
  for (const id of ["ufe-uhc", "ufe-uhc-ma"]) assert.match(visible("fibroids/insurance", id), /Not covered when the purpose is to preserve the ability to have children\./, id);
  const humana = visible("fibroids/insurance", "ufe-humana");
  assert.match(humana, /wants to keep the uterus/);
  assert.match(humana, /3 months or more/);
  assert.match(visible("knee-arthritis/insurance", "gae-anthem"), /appear to use/);
  assert.match(visible("enlarged-prostate/insurance", "pae-kaiser"), /only inside an approved device study/);
  assert.match(visible("knee-arthritis/insurance", "gae-molina"), /Medicare decision overrides this policy/);
});

// Fix F (his yes, 2026-11-15 19:01 CT): the HAE cards moved to /hemorrhoids/insurance/; the hub's every-insurer grid
// folds, closed, and keeps no card folds inside it; the hub's two-box picker is hidden until the script shows it.
test("the hub: no cards of its own, the dataset grid folded and closed, the picker present, the script loads", () => {
  const t = read("insurance");
  assert.equal((t.match(/<details class="ins-more">/g) || []).length, 0);
  assert.match(t, /insurance\.js/);
  assert.match(t, /<details class="ins-all ins-dataset"><summary><h2 id="dataset">/);
  const grid = t.slice(t.indexOf('id="dataset"'), t.indexOf('id="ask"'));
  assert.equal((grid.match(/<details/g) || []).length, 0);
  assert.match(t, /<form class="ins-pick ins-pick-hub" id="ins-pick-hub" hidden/);
  for (const k of ["hae-uhc-ma", "hae-anthem", "hae-aetna", "hae-molina"]) {
    const h = read("hemorrhoids/insurance");
    const card = h.slice(h.indexOf(`id="${k}"`), h.indexOf("</article>", h.indexOf(`id="${k}"`)));
    assert.match(card, /<span class="ins-lead">[^<]*\.\s+\S/, `${k}: whole text in the summary`);
  }
});

test("the source file is present",() => assert.ok(existsSync(new URL("../content/insurance/coverage-2026-11.toml", import.meta.url))));

test("the sources list is folded at every width, every source number points inside it, and the script opens it", () => {   // his "Collapse sources for sure", 2026-11-08
  for (const p of PAGES.slice(0, 5)) {
    const h = read(p);
    const fold = h.match(/<details class="ins-sources"><summary><h2 id="sources">Sources \((\d+)\)<\/h2><\/summary><ol class="refs">([\s\S]*?)<\/ol><\/details>/);
    assert.ok(fold, `${p}: sources folded in a closed details with a counted heading`);
    const items = (fold[2].match(/<li id="ref-\d+">/g) || []).length;
    assert.equal(items, Number(fold[1]), `${p}: count matches the list`);
    for (const m of h.matchAll(/href="#ref-(\d+)"/g)) assert.ok(fold[2].includes(`id="ref-${m[1]}"`), `${p}: ref-${m[1]} is inside the fold`);
  }
  const js = readFileSync(path.join(SITE, "assets", "insurance.js"), "utf8");
  assert.match(js, /tagName === "DETAILS"\) p\.open = true/);
});

test("the hub grid: every insurer has four rows in order, each with its full name, status, policy link and own date, plus one phone date line", () => {   // his "Yes", 2026-11-08 12:06 CT
  const t = read("insurance");
  const grid = t.slice(t.indexOf('class="ins-hub"'), t.indexOf('id="ask"'));
  const cards = grid.split('<section class="card ins-hub-card">').slice(1);
  assert.equal(cards.length, 12);
  for (const c of cards) {
    const rows = c.split('<div class="ins-row">').slice(1);
    const FULL = ["Fibroids (UFE)", "Enlarged prostate (PAE)", "Knee arthritis (GAE)", "Pelvic vein embolization", "Iliac vein stenting", "Hemorrhoids (HAE)"];
    assert.equal(rows.length, FULL.length);
    for (const [r, full] of rows.map((r, n) => [r, FULL[n]])) {
      assert.equal(r.split("</a>")[0].replace(/<[^>]+>/g, ""), full, "full name in the link for screen readers");
      assert.match(r, /class="ins-chip ins-[a-z_]+"><svg/, "status has a shape");
      assert.ok(CHIPS.includes(r.match(/<\/svg>([^<]+)<\/span>/)[1]), "status in words");
      assert.match(r, /<a href="https:[^"]+" rel="noopener" aria-label="[^"]+">Policy( list)?<\/a>/, "policy link");
      assert.match(r, /<span class="ins-row-date(?: ins-row-date-keep)?"><span class="ins-sep"> · <\/span>(?:Checked|Looked) [A-Z][a-z]+ \d{1,2}, 2026<\/span>/, "its own date");
    }
    const notChecked = rows.filter((r) => r.includes("ins-not_checked"));
    for (const r of notChecked) assert.match(r, /class="ins-row-date ins-row-date-keep"><span class="ins-sep"> · <\/span>Looked /, "a Not yet checked row keeps its date, worded Looked");
    const line = c.match(/<p class="ins-meta ins-hub-checked">([^<]+)<\/p>/);
    if (notChecked.length === 4) { assert.equal(line, null, "no lone Checked line under four Not yet checked rows"); continue; }
    const dates = rows.filter((r) => !r.includes("ins-not_checked")).map((r) => r.match(/ins-row-date"><span class="ins-sep"> · <\/span>Checked ([^<]+)</)[1]);
    if (new Set(dates).size === 1) assert.equal(line[1], `Checked ${dates[0]}`, "one date line stands for all the dates when they agree");
    else for (const d of dates) assert.ok(line[1].includes(d), "differing dates are each kept");
  }
});

test("each hub row links to that insurer's card for that procedure", () => {
  const t = read("insurance");
  const grid = t.slice(t.indexOf('class="ins-hub"'), t.indexOf('id="ask"'));
  for (const c of grid.split('<section class="card ins-hub-card">').slice(1)) {
    const hrefs = [...c.matchAll(/<dt><a href="([^"]+)"/g)].map((m) => m[1]);
    const i = hrefs[0].split("#ufe-")[1];
    assert.deepEqual(hrefs, [`/fibroids/insurance/#ufe-${i}`, `/enlarged-prostate/insurance/#pae-${i}`, `/knee-arthritis/insurance/#gae-${i}`,
      `/chronic-pelvic-pain/insurance/#pve-${i}`, `/chronic-pelvic-pain/insurance/#ivs-${i}`, `/hemorrhoids/insurance/#hae-${i}`]);
  }
});

// Fix F (his yes, ai-hq HQ chat 2026-11-15 19:01 CT): each coverage page asks for the insurer. The picker is hidden in the
// HTML (no script: the page as before), lists every card in order plus "My insurer isn't listed", every card says what its
// label means, and the full list sits in one fold that is open in the HTML.
test("coverage pages: hidden insurer picker matching the cards, labels explained in each card, every card in one open fold", () => {
  for (const [p, key] of COVERAGE) {
    const t = read(p);
    const pick = t.split('<div class="ins-pick" id="ins-pick" hidden>')[1];
    assert.ok(pick, `${p}: picker hidden in the HTML`);
    const sel = pick.split("</select>")[0];
    assert.match(sel, /<option value="" disabled selected>Select your insurer<\/option>/, p);
    const vals = [...sel.matchAll(/<option value="([a-z-]+)">/g)].map((m) => m[1]);
    const cards = [...t.matchAll(new RegExp(`<article class="card ins-card" id="(${key}-[a-z-]+)"`, "g"))].map((m) => m[1]);
    assert.deepEqual(vals, [...cards, "none"], p);
    assert.ok(t.indexOf('id="ins-pick"') < t.indexOf('class="ins-jump"'), `${p}: picker above the jump list`);
    assert.match(t, /<details class="ins-all" id="ins-all" open><summary><h2 id="by-insurer">See every insurer<\/h2><\/summary>/, p);
    assert.doesNotMatch(t, /class="ins-legend"/, `${p}: no key above the cards`);
    for (const c of t.split('<article class="card ins-card"').slice(1)) assert.match(c.split("</article>")[0], /<p class="ins-means"><strong>[^<]+:<\/strong> [^<]+<\/p>/, `${p}: label explained`);
    assert.match(t, /<h2 id="ask">/, p);
  }
});

// His note (HQ chat 2026-11-15 21:51 CT): the hub's route and the condition page's route ended on different screens,
// because the address used the card's own id (#ufe-aetna) and the browser opened the folded list at that card. The picker
// writes and the hub sends "#pick-<insurer>", and an old card-id link is turned into the picker's answer.
test("picker addresses use #pick-, never a card id; old card-id links are taken over", () => {
  const js = readFileSync(path.join(SITE, "assets", "insurance.js"), "utf8");
  assert.match(js, /replaceState\(null, "", "#pick-" \+ v\)/);
  assert.match(js, /"#pick-none" : w \? "#pick-" \+ key \+ "-" \+ w/);
  assert.match(js, /if \(all\) all\.open = false;/);
  for (const [p, key] of COVERAGE) assert.doesNotMatch(read(p), new RegExp(`id="pick-${key}-`), `${p}: no element owns a #pick- address`);
});

// Job platform-condition-pages-0024 (his words 2026-11-25 22:23 CT: "Pelvic insurance page is a to do, need to build it
// soon"): the pelvic coverage page shows two treatments as two card groups, each with every insurer in the fixed order; the
// picker shows the chosen insurer's card from both groups (data-pick), and each card names its treatment.
test("the pelvic coverage page: two groups, 12 cards each in order, one picker value per insurer, both cards picked", () => {
  const order = ["medicare", "uhc", "uhc-ma", "anthem", "aetna", "aetna-ma", "cigna", "humana", "hcsc", "ambetter", "molina", "kaiser"];
  const t = read("chronic-pelvic-pain/insurance");
  assert.ok(t.indexOf('id="by-pve"') > 0 && t.indexOf('id="by-pve"') < t.indexOf('id="by-ivs"'), "embolization group, then stenting");
  for (const k of ["pve", "ivs"]) {
    const ids = [...t.matchAll(new RegExp(`<article class="card ins-card" id="${k}-([a-z-]+)" data-pick="pelvic-([a-z-]+)"`, "g"))];
    assert.deepEqual(ids.map((m) => m[1]), order, k);
    assert.deepEqual(ids.map((m) => m[2]), order, `${k}: picker value per insurer`);
  }
  for (const c of t.split('<article class="card ins-card"').slice(1)) {
    const card = c.split("</article>")[0];
    assert.match(card, /<p class="ins-for">(Pelvic vein embolization|Iliac vein stenting[^<]*)<\/p>/, "card names its treatment");
    assert.match(card, /<details class="ins-more"><summary><span class="ins-chip [^"]+"><svg/, "chip in the summary");
    assert.match(card.split("</summary>")[1], DATED, "date in the details");
    assert.match(card, /<p class="ins-meta">.*<a href="https:/, "policy link");
  }
  const sel = t.split('<div class="ins-pick" id="ins-pick" hidden>')[1].split("</select>")[0];
  assert.deepEqual([...sel.matchAll(/<option value="([a-z-]+)">/g)].map((m) => m[1]), [...order.map((i) => `pelvic-${i}`), "none"]);
  const jumps = [...t.split('<nav class="ins-jump"')[1].split("</nav>")[0].matchAll(/<li><a href="#([a-z-]+)">/g)].map((m) => m[1]);
  assert.deepEqual(jumps, order.map((i) => `pve-${i}`));
  const js = readFileSync(path.join(SITE, "assets", "insurance.js"), "utf8");
  assert.match(js, /querySelectorAll\('\[data-pick="' \+ v \+ '"\]'\)/, "the picker clones every card with the value");
  assert.match(read("insurance"), /<option value="\/chronic-pelvic-pain\/insurance\/" data-key="pelvic">/, "hub picker sends pelvic to its page");
  assert.doesNotMatch(read("insurance"), /value="none" data-key="pelvic"/);
  for (const k of ["ivs-medicare", "pve-uhc"]) {   // the hedge stays visible with the details closed
    const v = t.split(`id="${k}"`)[1].split("</summary>")[0];
    assert.match(v, k === "ivs-medicare" ? /some states only/ : /not a promise to pay/, k);
  }
});

// His yes 2026-11-29 to the pelvic insurance list (ai-hq job platform-condition-pages-0029): rules, not counts.
test("hub phone date line: one 'Checked' date, pelvic entries named once, never a list of per-procedure dates", () => {
  const lines = [...read("insurance").matchAll(/<p class="ins-meta ins-hub-checked">([^<]*)<\/p>/g)].map((m) => m[1]);
  assert.ok(lines.length > 0);
  for (const l of lines) assert.match(l, /^Checked [A-Z][a-z]+ \d{1,2}, \d{4}(; pelvic vein entries [A-Z][a-z]+ \d{1,2}, \d{4})?$/, l);
});

test("no card says 'No policy does not mean...' (the label's own line under it says it); the trial line points at no cards", () => {
  for (const p of PAGES) {
    const h = read(p);
    assert.doesNotMatch(h, /No policy does not mean covered or not covered/, p);
    assert.doesNotMatch(h, /see the insurer cards above/, p);
  }
});

// The December 2026 coverage summary on the hub (ai-hq job platform-marketing-0074; his "Yes", chat 2026-12-07 22:40 CT).
// The words are the approved block, built in ai-hq and copied in whole; the page must carry it unchanged, once, with its
// PDF and both charts, each chart with a text description. No other insurance page carries it.
test("the hub carries the approved December 2026 summary block, its PDF and both charts", () => {
  const block = readFileSync(new URL("../content/insurance/summary-2026-12.html", import.meta.url), "utf8");
  const hub = read("insurance");
  assert.equal(hub.split(block).length, 2, "the block appears once, byte for byte");
  assert.ok(hub.indexOf('id="ask"') < hub.indexOf('id="summary-2026-12"') && hub.indexOf('id="summary-2026-12"') < hub.indexOf('id="method"'));
  assert.doesNotMatch(block, /draft/i);
  const files = [...block.matchAll(/(?:href|src)="(\/assets\/media\/[^"]+)"/g)].map((m) => m[1]);
  assert.deepEqual(files.map((f) => path.extname(f)).sort(), [".pdf", ".svg", ".svg"]);
  for (const f of files) assert.ok(statSync(path.join(SITE, f)).size > 5000, f);
  assert.equal([...block.matchAll(/<figure[\s\S]*?<img [^>]*alt="[^"]{20,}"[\s\S]*?<figcaption>Text description: [^<]{200,}<\/figcaption><\/figure>/g)].length, 2);
  for (const p of PAGES.filter((p) => p !== "insurance")) assert.ok(!read(p).includes("summary-2026-12"), p);
});
