// ai-hq job platform-launch-0018: the dev server's walkthrough stand-ins (--walkthrough-code, /__partial, /__signed-in).
// Local stand-in accounts only. Needs site/ (python3 tools/build.py), as every dev-server test does.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
async function serve(port, extra) {
  const p = spawn(process.execPath, [path.join(HERE, "dev-server.mjs"), String(port), "--accounts", ...extra], { stdio: "ignore" });
  for (let i = 0; i < 50; i++) {
    try { await fetch(`http://localhost:${port}/__accounts`); return p; } catch (_) { await new Promise((r) => setTimeout(r, 100)); }
  }
  p.kill(); throw new Error("dev server did not start");
}
const post = (port, route, body) => fetch(`http://localhost:${port}/api/account/${route}`, { method: "POST",
  headers: { "Content-Type": "application/json", Origin: `http://localhost:${port}` }, body: JSON.stringify(body) });

test("walkthrough code stands in for the emailed code; /__partial makes a private-photo partial account", async () => {
  const port = 8861, srv = await serve(port, ["--walkthrough-code=246810"]);
  try {
    const s = await (await post(port, "signup", { npi: "1999000163", email: "lou.partthree@example.test", specialty: "ir", agree: true, from: "sir" })).json();
    assert.ok(s.challenge);
    const wrong = await post(port, "code", { challenge: s.challenge, code: "111111" });
    assert.equal(wrong.status, 400);
    const ok = await post(port, "code", { challenge: s.challenge, code: "246810" });
    assert.equal(ok.status, 200);
    assert.match(ok.headers.get("set-cookie") || "", /^eo_session=[0-9a-f]{64};/);
    const p = await (await fetch(`http://localhost:${port}/__partial?npi=1999000155&email=kim.parttwo@example.test&procs=ufe&photo=1&office=1`)).json();
    assert.equal(p.level, "basic");
    assert.match(p.url, /^\/__signed-in\?t=[0-9a-f]{64}$/);
    const go = await fetch(`http://localhost:${port}${p.url}`, { redirect: "manual" });
    assert.equal(go.status, 302);
    assert.equal(go.headers.get("location"), "/account/");
    const t = await (await fetch(`http://localhost:${port}/__accounts`)).json();
    assert.equal(t.accounts.find((a) => a.npi === "1999000163").signup_from, "sir");
    const prof = t.profiles.find((x) => x.npi === "1999000155");
    assert.ok(prof.photo_key);
    assert.equal(prof.offices.length, 1);
    const l = await (await fetch(`http://localhost:${port}/api/listings?procedure=ufe`)).json();
    const card = l.people.find((x) => x.npi === "1999000155");
    assert.equal(card.confirmed, false);
    assert.equal(card.photo, "");      // the partial photo stays private
  } finally { srv.kill(); }
});

test("without --walkthrough-code the stand-ins are off and the code is not accepted", async () => {
  const port = 8862, srv = await serve(port, []);
  try {
    assert.equal((await fetch(`http://localhost:${port}/__partial?npi=1999000155&email=k@example.test`)).status, 404);
    const s = await (await post(port, "signup", { npi: "1999000163", email: "lou.partthree@example.test", specialty: "ir", agree: true })).json();
    assert.equal((await post(port, "code", { challenge: s.challenge, code: "246810" })).status, 400);
  } finally { srv.kill(); }
});

test("with --walkthrough-code each browser window has its own per-connection limit, and still meets it", async () => {
  const port = 8863, srv = await serve(port, ["--walkthrough-code=246810"]);
  try {
    const first = await fetch(`http://localhost:${port}/`);
    assert.match(first.headers.get("set-cookie") || "", /^eo_wt=[0-9a-f]{6}; Path=\//);
    const su = (cookie, i) => fetch(`http://localhost:${port}/api/account/signup`, { method: "POST", headers: { "Content-Type": "application/json",
      Origin: `http://localhost:${port}`, Cookie: cookie }, body: JSON.stringify({ npi: "1999000163", email: `w${i}@example.test`, specialty: "ir", agree: true }) });
    const a = [];
    for (let i = 0; i < 4; i++) a.push((await su("eo_wt=0a0b0c", i)).status);
    assert.deepEqual(a.slice(0, 3), [202, 202, 202]);
    assert.equal(a[3], 429);                                   // the same window meets the limit
    assert.equal((await su("eo_wt=0d0e0f", 9)).status, 202);   // another window does not share it
  } finally { srv.kill(); }
});
