// One place for the insurance status words (his words, ai-hq HQ chat 2026-12-09: "let's have one location where this type of
// labeling and words etc lives so if something changes in one spot, it's changed everywhere it is seen").
// content/insurance/labels.toml holds each status's label, meaning and date word. These tests fail when any page that shows
// a status says something else, so a change there reaches every page or the build stops. node --test tools/labels.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { statusLabels } from "./labels.lib.mjs";
import { CITIES } from "../lib/cities-data.mjs";

const L = statusLabels();
const KEYS = Object.keys(L);
const LABELS = KEYS.map((k) => L[k].label);
const SITE = new URL("../site/", import.meta.url).pathname;
const read = (p) => readFileSync(path.join(SITE, p, "index.html"), "utf8");
const COVERAGE = ["fibroids/insurance", "enlarged-prostate/insurance", "knee-arthritis/insurance", "hemorrhoids/insurance", "chronic-pelvic-pain/insurance"];
const unesc = (s) => s.replace(/&#x27;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, "&");
const DATE = "[A-Z][a-z]+ \\d{1,2}, \\d{4}";

test("labels.toml: six statuses, each with a label, meaning, date word and payer-table name, none repeated", () => {
  assert.deepEqual(KEYS, ["conditions", "covered", "not_covered", "no_policy", "case_by_case", "not_checked"]);
  for (const k of KEYS) for (const f of ["label", "meaning", "date_word", "csv"]) assert.ok(L[k][f], `${k}.${f}`);
  assert.equal(new Set(LABELS).size, LABELS.length);
  // his yes 2026-11-08 19:19 CT: "Not yet checked" beside "Checked <date>" reads as a contradiction
  assert.notEqual(L.not_checked.date_word, "Checked");
});

test("every insurer card: its chip shows the label for its status, its meaning line matches, its date uses that status's word", () => {
  let n = 0;
  for (const p of COVERAGE) {
    for (const card of read(p).match(/<article class="card ins-card"[\s\S]*?<\/article>/g)) {
      const key = card.match(/class="ins-chip ins-([a-z_]+)"/)[1];
      assert.ok(L[key], `${p}: unknown status ${key}`);
      assert.ok(card.includes(`</svg>${L[key].label}</span>`), `${p}: chip words for ${key}`);
      assert.ok(unesc(card).includes(`<strong>${L[key].label}:</strong> ${L[key].meaning}</p>`), `${p}: meaning line for ${key}`);
      assert.match(card, new RegExp(`<p class="ins-meta">${L[key].date_word} ${DATE} · `), `${p}: date word for ${key}`);
      n++;
    }
  }
  assert.ok(n >= 72, `cards read: ${n}`);
});

test("the hub: every row's chip and date word, and the key, come from labels.toml", () => {
  const hub = read("insurance");
  const rows = hub.match(/<div class="ins-row">[\s\S]*?<\/dd><\/div>/g);
  assert.ok(rows.length >= 60);
  for (const r of rows) {
    const key = r.match(/class="ins-chip ins-([a-z_]+)"/)[1];
    assert.ok(r.includes(`</svg>${L[key].label}</span>`), key);
    assert.match(r, new RegExp(`<span class="ins-sep"> · </span>${L[key].date_word} ${DATE}</span>`), key);
  }
  const key = hub.match(/<dl class="ins-legend">[\s\S]*?<\/dl>/)[0];
  for (const [k, v] of Object.entries(L)) if (key.includes(`ins-${k}"`)) assert.ok(unesc(key).includes(`</svg>${v.label}</span></dt><dd>${v.meaning}</dd>`), k);
  for (const line of hub.match(/<p class="ins-meta ins-hub-checked">[^<]*<\/p>/g) || []) assert.match(line, new RegExp(`>${L.conditions.date_word} ${DATE}`));
});

test("the December summary table and chart show only the current labels, all six (rebuild them in ai-hq if this fails)", () => {
  const block = readFileSync(new URL("../content/insurance/summary-2026-12.html", import.meta.url), "utf8");
  const head = block.match(/<thead><tr><th>Procedure<\/th>(.*?)<\/tr><\/thead>/)[1];
  assert.deepEqual([...head.matchAll(/<th>([^<]+)<\/th>/g)].map((m) => m[1]).sort(), [...LABELS].sort());
  for (const m of block.matchAll(/data-label="([^"]+)"/g)) assert.ok(LABELS.includes(m[1]), m[1]);
  for (const m of block.matchAll(/<li><strong>([^<:]+):<\/strong>/g)) if (/covered|policy|case|checked/i.test(m[1]) && !m[1].includes('"')) assert.ok(LABELS.includes(m[1]), m[1]);
  const svg = readFileSync(path.join(SITE, "assets/media/chart1-status-by-procedure.svg"), "utf8");
  const legend = [...svg.matchAll(/<text x="[\d.]+" y="(?:62|80)" font-size="12" fill="#191919">([^<]+)<\/text>/g)].map((m) => m[1]);
  assert.deepEqual([...legend].sort(), [...LABELS].sort());
  for (const m of svg.matchAll(/<title>[^<:]+: ([^,<]+), \d+ of 12<\/title>/g)) assert.ok(LABELS.includes(m[1]), m[1]);
});

test("city notes: no status typed by hand; a row with a status shows the current label", () => {
  const raw = JSON.parse(readFileSync(new URL("../content/city-notes.json", import.meta.url), "utf8"));
  const rows = [];
  const walk = (o, out) => { if (Array.isArray(o)) o.forEach((x) => walk(x, out)); else if (o && typeof o === "object") { if ("says" in o) out.push(o); else Object.values(o).forEach((x) => walk(x, out)); } };
  walk(raw, rows);
  assert.ok(rows.length > 0);
  for (const r of rows) {
    for (const lab of LABELS) assert.ok(!r.says.startsWith(`${lab}:`), `type "status" instead of "${lab}:" in: ${r.says.slice(0, 60)}`);
    if (r.status) assert.ok(L[r.status], r.status);
  }
  const built = [];
  walk(CITIES.notes, built);
  assert.equal(built.length, rows.length);
  rows.forEach((r, i) => assert.equal(built[i].says, r.status ? `${L[r.status].label}: ${r.says}` : r.says));
});

test("card words never type a multi-word status label by hand; they write {status:<key>}", () => {
  const toml = readFileSync(new URL("../content/insurance/coverage-2026-11.toml", import.meta.url), "utf8");
  const pages = readFileSync(new URL("../content/insurance/pages.toml", import.meta.url), "utf8");
  for (const lab of LABELS.filter((l) => l.includes(" ") && l !== L.not_covered.label)) {
    for (const line of toml.split("\n").filter((l) => /^(text|after|short|items) = /.test(l))) assert.ok(!line.includes(lab), `write {status:...} for "${lab}" in: ${line.slice(0, 80)}`);
    for (const line of pages.split("\n").filter((l) => !l.trim().startsWith("#"))) assert.ok(!line.includes(lab), `pages.toml: write {status:...} for "${lab}" in: ${line.trim().slice(0, 80)}`);
  }
  for (const m of pages.matchAll(/\{status:([a-z_]+)\}/g)) assert.ok(L[m[1]], m[1]);
  for (const m of toml.matchAll(/\{status:([a-z_]+)\}/g)) assert.ok(L[m[1]], m[1]);
  for (const p of COVERAGE.concat("insurance")) assert.doesNotMatch(read(p), /\{status:/, p);
  assert.ok(read("insurance").includes(`some say &quot;${L.not_checked.label}.&quot;`) || read("insurance").includes(`some say "${L.not_checked.label}."`), "hub method line names the label");
});
