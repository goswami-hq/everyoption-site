// ai-hq job platform-launch-0022: the walkthrough's one real test doctor (Ketan Goswami, NPI 1518055854, with his
// permission; his words, chat 2026-11-30) lives only in the local stand-in server. These tests fail if his NPI or name
// reaches the built site or any file the build reads, if the live backend could carry the non-IR override, or if the
// walkthrough could start without its stand-ins again (the 2026-11-30 failure). Needs site/ (python3 tools/build.py).
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawn, execFileSync } from "node:child_process";
import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { localBackend } from "../lib/accounts/local.mjs";
import { makeService } from "../lib/accounts/service.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(HERE, "..");
const TDOC = JSON.parse(readFileSync(path.join(HERE, "fixtures", "walkthrough-test-doctor.json"), "utf8"));
const NPI = "1518055854";
// The only files that may name him: his fixture, the walkthrough panel task, the dev server comment, and the tests.
const ALLOWED = new Set(["tools/fixtures/walkthrough-test-doctor.json", "tools/walkthrough/panel.json",
  "tools/walkthrough-test-doctor.test.mjs"]);

function walk(dir, out = []) {
  for (const n of readdirSync(dir)) {
    const p = path.join(dir, n), s = statSync(p);
    if (s.isDirectory()) walk(p, out); else out.push(p);
  }
  return out;
}

test("his NPI and name are in no built public page or file", () => {
  const hits = walk(path.join(ROOT, "site")).filter((f) => {
    const t = readFileSync(f).toString("latin1");
    return t.includes(NPI) || /Ketan\s+Goswami/i.test(t);
  });
  assert.deepEqual(hits.map((f) => path.relative(ROOT, f)), []);
});

test("his NPI is in no other tracked file (content, data the build reads, database seeds, live backend)", () => {
  const files = execFileSync("git", ["ls-files"], { cwd: ROOT, encoding: "utf8" }).split("\n").filter(Boolean)
    .filter((f) => !f.startsWith("site/") && !ALLOWED.has(f));
  const hits = files.filter((f) => { try { return readFileSync(path.join(ROOT, f)).toString("latin1").includes(NPI); } catch (_) { return false; } });
  assert.deepEqual(hits, []);
  assert.equal(TDOC.nppes[NPI].last, "Goswami");
  assert.deepEqual(TDOC.allow_non_ir, [NPI]);
});

test("the live backend never carries the non-IR override; a non-local backend ignores it", async () => {
  assert.doesNotMatch(readFileSync(path.join(ROOT, "lib", "accounts", "backend.mjs"), "utf8"), /testAllowNonIr|allowNonIr|walkthrough-test-doctor/);
  const mk = (allowNonIr) => localBackend({ nppes: TDOC.nppes, allowNonIr });
  const live = mk([NPI]); live.kind = "supabase";            // a backend that is not the local stand-in
  await assert.rejects(makeService(live, { origin: "http://localhost" }).createInvite({ kind: "owner", npi: NPI }), (e) => e.code === "not_radiologist");
  await assert.rejects(makeService(mk([]), { origin: "http://localhost" }).createInvite({ kind: "owner", npi: NPI }), (e) => e.code === "not_radiologist");
  const ok = await makeService(mk([NPI]), { origin: "http://localhost" }).createInvite({ kind: "owner", npi: NPI });
  assert.match(ok.url, /#invite=[0-9a-f]{64}$/);
});

async function serve(port, extra) {
  const p = spawn(process.execPath, [path.join(HERE, "dev-server.mjs"), String(port), "--accounts", ...extra], { stdio: "ignore" });
  for (let i = 0; i < 50; i++) {
    try { await fetch(`http://localhost:${port}/__accounts`); return p; } catch (_) { await new Promise((r) => setTimeout(r, 100)); }
  }
  p.kill(); throw new Error("dev server did not start");
}

test("with --walkthrough-code he signs up as a non-IR doctor through the test-only override; without it he is unknown", async () => {
  const on = await serve(8871, ["--walkthrough-code=246810"]);
  try {
    const p = await (await fetch(`http://localhost:8871/__partial?npi=${NPI}&email=ketan.walkthrough@example.test&procs=ufe&photo=1&office=1`)).json();
    assert.match(p.url || "", /^\/__signed-in\?t=[0-9a-f]{64}$/, JSON.stringify(p));
    const l = await (await fetch("http://localhost:8871/api/listings?procedure=ufe")).json();
    assert.ok(l.people.some((x) => x.npi === NPI && x.confirmed === false), "his partial card is in the local stand-in list");
    const out = await (await fetch("http://localhost:8871/__outbox")).json();
    assert.ok(out.every((m) => m.to.endsWith("@example.test")), "local outbox only, made-up address");
  } finally { on.kill(); }
  const off = await serve(8872, []);
  try {
    assert.equal((await (await fetch(`http://localhost:8872/__invite?kind=owner&npi=${NPI}`)).json()).error, "npi_not_individual");
  } finally { off.kill(); }
});

test("walk.sh always starts the stand-ins and runs on the panel invite_starts.py wrote", () => {
  const s = readFileSync(path.join(HERE, "walkthrough", "walk.sh"), "utf8");
  assert.match(s, /dev-server\.mjs \$PORT --accounts --walkthrough-code=\$CODE/);
  assert.match(s, /invite_starts\.py --origin http:\/\/localhost:\$PORT --out \$OUT\/panel-run\.json \|\|/);
  assert.match(s, /run\.py \\\n\s+--panel \$OUT\/panel-run\.json/);
  assert.match(s, /__signed-in\?t=bad/);
});
