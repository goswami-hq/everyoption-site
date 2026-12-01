// ai-hq job platform-launch-0024 (his "Yes", HQ chat 2026-12-01): "Sign in" with an email no account uses sends one
// short "no account yet" email with the sign-up start (keeping ?from=), and the browser's answer stays the same.
//   node --test tools/accounts-noaccount-0024.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { world, ANN, EMAIL } from "./accounts-helpers.mjs";
import { NOACCT_SUBJECT, NOACCT_DAY, NOACCT_ALL_DAY, LIMITS } from "../lib/accounts/service.mjs";

const to = (w, addr) => w.outbox.filter((m) => m.to === addr);

test("no-account sign-in: exactly one 'no account' email, no code, same answer as an account", async () => {
  const w = world(); await w.signIn();
  const a = await w.client("10.0.0.3").post("login", { email: EMAIL[ANN] });
  const n = w.outbox.length;
  const b = await w.client("10.0.0.4").post("login", { email: "nobody@else.example" });
  assert.equal(a.status, 202); assert.equal(b.status, a.status);
  assert.deepEqual(Object.keys(b.body).sort(), Object.keys(a.body).sort());
  assert.equal(b.body.message, a.body.message);
  assert.match(b.body.challenge, /^[0-9a-f]{64}$/);
  assert.equal(w.outbox.length, n + 1, "one email");
  const [m] = to(w, "nobody@else.example");
  assert.equal(m.subject, NOACCT_SUBJECT);
  assert.doesNotMatch(m.subject + m.text, /\b\d{6}\b/, "no code in it");
  assert.match(m.text, /http:\/\/localhost:8787\/account\/\?start=1\n/, "absolute link to the sign-up start");
  assert.match(m.text, /different email, sign in with that one/);
  assert.match(m.text, /If this was not you, ignore this email/);
  // A typed code for the no-account challenge stays rejected.
  for (const code of ["000000", "123456", "246810"])
    assert.equal((await w.client("10.0.0.4").post("code", { challenge: b.body.challenge, code })).status, 400);
  assert.equal((await w.backend.data.one("accounts", { email: "nobody@else.example" })), null);
});

test("the ?from= tag is kept in the link; a bad tag is dropped", async () => {
  const w = world();
  await w.client("10.0.1.1").post("login", { email: "tagged@else.example", from: "sir" });
  assert.match(to(w, "tagged@else.example")[0].text, /\/account\/\?start=1&from=sir\n/);
  await w.client("10.0.1.2").post("login", { email: "bad@else.example", from: "<x>&y=1" });
  assert.match(to(w, "bad@else.example")[0].text, /\/account\/\?start=1\n/);
});

test("an account holder still gets only a code, no 'no account' email", async () => {
  const w = world(); await w.signIn();
  const n = to(w, EMAIL[ANN]).length;
  await w.client("10.0.0.5").post("login", { email: EMAIL[ANN] });
  const got = to(w, EMAIL[ANN]).slice(n);
  assert.equal(got.length, 1); assert.match(got[0].subject, /is your Every Option code/);
});

test("limits: the sign-in limits still apply; at most NOACCT_DAY per address a day from any connection", async () => {
  const w = world(), c = w.client("10.9.9.7");
  let last;
  for (let i = 0; i < LIMITS.login_email[1] + 1; i++) last = await c.post("login", { email: "same@x.example" });
  assert.equal(last.status, 429, "login_email per email and connection");
  assert.equal(to(w, "same@x.example").length, NOACCT_DAY);
  const r = await w.client("10.9.9.6").post("login", { email: "same@x.example" });
  assert.equal(r.status, 202, "another connection still gets the same answer");
  assert.equal(to(w, "same@x.example").length, NOACCT_DAY, "but no more emails that day");
  w.clock.t += 86400 * 1000 + 1000;
  await w.client("10.9.9.5").post("login", { email: "same@x.example" });
  assert.equal(to(w, "same@x.example").length, NOACCT_DAY + 1, "a new day sends again");
});

test("a full email cap never changes the answer", async () => {
  const w = world({ env: { emailDailyCap: 3 } });
  const before = await w.client("10.2.0.1").post("login", { email: "first@else.example" });
  for (let i = 0; i < 5; i++) await w.client(`10.2.1.${i}`).post("login", { email: `n${i}@else.example` });
  const r = await w.client("10.2.0.9").post("login", { email: "late@else.example" });
  assert.equal(r.status, 202); assert.equal(r.body.message, before.body.message);
  assert.equal(to(w, "late@else.example").length, 0, "nothing sent past the cap");
});

test("site-wide cap: made-up addresses cannot use up the email share sign-ups need", async () => {
  const w = world();
  for (let i = 0; i < NOACCT_ALL_DAY + 5; i++)
    assert.equal((await w.client(`10.3.${i}.1`).post("login", { email: `made${i}@up.example` })).status, 202);
  assert.equal(w.outbox.length, NOACCT_ALL_DAY);
  const s = await w.client("10.3.200.1").post("signup", { specialty: "ir", npi: ANN, email: EMAIL[ANN], agree: true });
  assert.equal(s.status, 202, "a sign-up still gets its code");
});
