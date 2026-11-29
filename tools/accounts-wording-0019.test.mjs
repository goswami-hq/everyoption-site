// ai-hq job platform-launch-0019 (his list item 3, walkthrough 2026-11-29): "Sign in" in the email-in-use line opens the
// sign-in box. This proves what the server does after that sign-in: the invitation is refused for that account (it does
// not hold the invited listing), it stays unused, and the same link then works with an email no account uses.
// The page (src-assets/account.js inviteUnused) says so; tools/e2e/accounts_e2e.py wording_0019 checks the page. Fixture NPIs only.
import test from "node:test";
import assert from "node:assert/strict";
import { world, BEN, EMAIL } from "./accounts-helpers.mjs";

const NED = "1999000189";

test("an invitation whose email another account uses stays unused after that account signs in", async () => {
  const w = world();
  const ben = await w.signIn(BEN, EMAIL[BEN]);                       // Ben's account holds the email (and his own NPI)
  const tok = await w.invite(NED, "owner");
  const n = w.outbox.length;
  const out = await w.client("10.19.0.1").post("invite/accept", { token: tok, agree: true, email: EMAIL[BEN] }, { raw: true });
  assert.equal(out.status, 409); assert.equal(out.body.error, "email_in_use");
  // Signed in as that account (the sign-in the link opens), the same invitation is still refused, and no code is sent.
  const signed = await ben.post("invite/accept", { token: tok, agree: true, email: EMAIL[BEN] }, { raw: true });
  assert.equal(signed.status, 409); assert.equal(signed.body.error, "email_in_use");
  assert.equal(w.outbox.length, n, "no code sent");
  const inv = (await w.backend.data.many("invitations")).find((x) => x.npi === NED);
  assert.equal(inv.used_at, null, "the invitation is not used");
  assert.equal((await w.backend.data.many("accounts", { npi: NED })).length, 0, "no account for the invited listing");
  assert.equal((await ben.get("me")).body.account.npi, BEN, "the signed-in account is unchanged");
  // With an email no account uses, the same link works (what the page offers: sign out, open it again).
  const ok = await w.client("10.19.0.2").post("invite/accept", { token: tok, agree: true, email: "ned@home.example" });
  assert.equal(ok.status, 200); assert.equal(ok.body.level, "full");
});
