// ai-hq job platform-launch-0016 (his words 2026-11-29: "What if we allowed partial access to upload photos, they're just
// not publicly visible until they get full access"): partial accounts save a photo that stays private until full
// access; the five safety rules; and the ?from= sign-up tag (counting only).
//   node --test tools/accounts-partial-photo-0016.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { world, ANN, BEN, CARA, EMAIL } from "./accounts-helpers.mjs";
import { exportConfirmed, fromTag } from "../lib/accounts/service.mjs";
import { handlePublic, resetForTests } from "../lib/accounts/listings.mjs";
const require = createRequire(import.meta.url);

function pngBytes(w = 160, h = 160) {
  const zlib = require("node:zlib");
  const crc = (b) => { let c, t = []; for (let n = 0; n < 256; n++) { c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
    let x = 0xffffffff; for (const v of b) x = t[(x ^ v) & 255] ^ (x >>> 8); return (x ^ 0xffffffff) >>> 0; };
  const chunk = (type, d) => { const len = Buffer.alloc(4); len.writeUInt32BE(d.length); const td = Buffer.concat([Buffer.from(type), d]);
    const c = Buffer.alloc(4); c.writeUInt32BE(crc(td)); return Buffer.concat([len, td, c]); };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  const raw = Buffer.concat(Array.from({ length: h }, () => Buffer.concat([Buffer.from([0]), Buffer.alloc(w * 3, 120)])));
  return new Uint8Array(Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk("IHDR", ihdr), chunk("IDAT", zlib.deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]));
}
const PNG = { headers: { "Content-Type": "image/png" } };

async function publicPhoto(w, key) {                       // the public route, no cache: what a visitor's browser gets
  resetForTests();
  const [npi, rest] = key.split("/");
  return (await handlePublic(new Request(`http://localhost/api/photo/${npi}-${rest}`), { backend: w.backend, noCache: true, now: () => w.clock.t })).status;
}
async function listing(w, npi, proc = "ufe") {
  resetForTests();
  const r = await handlePublic(new Request(`http://localhost/api/listings?procedure=${proc}`), { backend: w.backend, noCache: true, now: () => w.clock.t });
  return (await r.json()).people.find((p) => p.npi === npi);
}
const promote = (w, npi) => w.backend.data.update("accounts", { npi }, { level: "full", proof: "invite_owner" });   // as his hand-edit level tool
const keyOf = async (w, npi) => (await w.backend.data.one("profiles", { npi })).photo_key;

test("partial saves, replaces and deletes a photo; only its holder sees it", async () => {
  const w = world(), c = await w.signIn(ANN, EMAIL[ANN], undefined, ["ufe"]);
  const me = (await c.get("me")).body;
  assert.equal(me.account.level, "basic"); assert.equal(me.can.photo, true); assert.equal(me.can.photo_public, false);
  assert.equal((await c.call("POST", "photo", pngBytes(), PNG)).status, 200);
  const k1 = await keyOf(w, ANN);
  assert.equal((await c.call("POST", "photo", pngBytes(200, 200), PNG)).status, 200, "replace");
  const k2 = await keyOf(w, ANN);
  assert.notEqual(k1, k2);
  assert.equal((await c.get("photo")).status, 200, "the holder sees it");
  assert.equal((await w.client("10.77.0.9").get("photo")).status, 401, "signed out: nothing");
  assert.equal((await c.call("POST", "photo", new Uint8Array([0xff, 0xd8, 0xff, 0]), { headers: { "Content-Type": "image/jpeg" } })).status, 400, "same checks");
  assert.equal((await c.call("POST", "photo", pngBytes(), { headers: { "Content-Type": "image/gif" } })).status, 415, "same types");
  const del = await c.call("DELETE", "photo");
  assert.equal(del.status, 200); assert.equal(await keyOf(w, ANN), null);
  const e = (await c.get("edits")).body.edits.find((x) => x.field === "photo" && x.after === null);
  assert.equal(e.undoable, true);
  assert.equal((await c.post("undo", { edit_id: e.id })).status, 200, "partial may put its own photo back");
  assert.equal(await keyOf(w, ANN), k2);
});

test("partial keeps the 10-a-day photo limit", async () => {
  const w = world(), c = await w.signIn(ANN, EMAIL[ANN], undefined, ["ufe"]);
  for (let i = 0; i < 10; i++) assert.equal((await c.call("POST", "photo", pngBytes(), PNG)).status, 200, `upload ${i + 1}`);
  assert.equal((await c.call("POST", "photo", pngBytes(), PNG)).status, 429);
});

test("safety a: a partial photo is never served by the public route, the live listings or the export", async () => {
  const w = world(), c = await w.signIn(ANN, EMAIL[ANN], undefined, ["ufe"]);
  await c.call("POST", "photo", pngBytes(), PNG);
  const k = await keyOf(w, ANN);
  assert.ok(k);
  assert.equal(await publicPhoto(w, k), 404, "public route refuses a partial photo");
  const card = await listing(w, ANN);
  assert.ok(card, "the partial card is listed"); assert.equal(card.confirmed, false); assert.equal(card.photo, "", "no photo on a partial card");
  const ex = (await exportConfirmed(w.backend)).find((x) => x.npi === ANN);
  assert.equal(ex.confirmed, false); assert.equal(ex.photo, "", "export carries no partial photo");
});

test("safety b: on approval to full the photo shows with no re-upload", async () => {
  const w = world(), c = await w.signIn(ANN, EMAIL[ANN], undefined, ["ufe"]);
  await c.call("POST", "photo", pngBytes(), PNG);
  const k = await keyOf(w, ANN);
  await promote(w, ANN);
  assert.equal(await keyOf(w, ANN), k, "same photo, no upload");
  assert.equal(await publicPhoto(w, k), 200, "public route serves it at full");
  const card = await listing(w, ANN);
  assert.equal(card.confirmed, true); assert.equal(card.photo, `/api/photo/${k.replace("/", "-")}`);
  assert.equal((await exportConfirmed(w.backend)).find((x) => x.npi === ANN).photo, k);
});

test("safety c: a proven doctor's takeover deletes the old account's photo from storage; nothing carried over or undone back", async () => {
  const w = world();
  const squat = await w.signIn(ANN, "squatter@home.example", "10.61.0.1", ["ufe"]);
  await squat.call("POST", "photo", pngBytes(), PNG);
  await squat.call("POST", "photo", pngBytes(200, 200), PNG);          // two stored copies (a replaced one kept for undo)
  const stored = () => [...w.backend.photos.store.keys()].filter((x) => x.startsWith(ANN + "/"));
  assert.equal(stored().length, 2);
  const real = w.client("10.61.0.2");
  const s = await real.post("signup", { specialty: "ir", npi: ANN, email: EMAIL[ANN], agree: true, procedures: ["gae"] });
  await real.post("code", { challenge: s.body.challenge, code: w.lastCode(EMAIL[ANN]) });
  assert.equal((await w.idCheck(real)).takeover, true);
  assert.equal(await keyOf(w, ANN), null, "the card has no photo");
  assert.deepEqual(stored(), [], "every stored copy under the NPI is deleted");
  assert.equal((await real.get("photo")).status, 404);
  const edits = (await real.get("edits")).body.edits.filter((x) => x.field === "photo" && x.before && !x.after);
  assert.ok(edits.length >= 1);
  for (const e of edits) {
    const r = await real.post("undo", { edit_id: e.id });
    assert.notEqual(r.status, 200, "the new holder cannot undo the squatter's photo back");
  }
  assert.equal(await keyOf(w, ANN), null);
  assert.equal((await exportConfirmed(w.backend)).find((x) => x.npi === ANN).photo, "");
});

test("safety c: his invitation that takes a held NPI over also deletes the old account's photo", async () => {
  const w = world();
  const squat = await w.signIn(ANN, "squatter@home.example", "10.62.0.1", ["ufe"]);
  await squat.call("POST", "photo", pngBytes(), PNG);
  const c = w.client("10.62.0.2");
  const r = await c.post("invite/accept", { token: await w.invite(ANN, "owner"), agree: true, procedures: ["ufe"], email: EMAIL[ANN] });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.deepEqual([...w.backend.photos.store.keys()].filter((x) => x.startsWith(ANN + "/")), []);
  assert.equal(await keyOf(w, ANN), null);
});

test("safety c: a storage failure never blocks the takeover and is recorded", async () => {
  const w = world();
  const squat = await w.signIn(ANN, "squatter@home.example", "10.63.0.1", ["ufe"]);
  await squat.call("POST", "photo", pngBytes(), PNG);
  w.backend.photos.removeAll = async () => { throw new Error("storage down"); };
  const real = w.client("10.63.0.2");
  const s = await real.post("signup", { specialty: "ir", npi: ANN, email: EMAIL[ANN], agree: true, procedures: ["gae"] });
  await real.post("code", { challenge: s.body.challenge, code: w.lastCode(EMAIL[ANN]) });
  assert.equal((await w.idCheck(real)).takeover, true);
  assert.equal(await keyOf(w, ANN), null, "no photo on the card");
  assert.ok((await w.backend.data.many("exceptions", { npi: ANN })).some((x) => x.kind === "photo_delete_failed"));
});

test("safety d: the one-step inviter revoke stops the photo showing at once; the doctor keeps it privately", async () => {
  const w = world();
  const inviter = await w.full(CARA, EMAIL[CARA], ["ufe"]);
  const inv = await inviter.post("invite/create", { npi: ANN });
  assert.ok(inv.body.ok, JSON.stringify(inv.body));
  const tok = /#invite=([0-9a-f]{64})$/.exec(inv.body.url)[1];
  const c = w.client("10.64.0.2");
  assert.equal((await c.post("invite/accept", { token: tok, agree: true, procedures: ["ufe"], email: EMAIL[ANN] })).status, 200);
  assert.equal((await c.get("me")).body.account.level, "full");
  await c.call("POST", "photo", pngBytes(), PNG);
  const k = await keyOf(w, ANN);
  assert.equal(await publicPhoto(w, k), 200, "shown while full");
  const rv = await w.svc().revokeInviter(CARA);
  assert.ok(rv.ok);
  assert.equal((await w.backend.data.one("accounts", { npi: ANN })).level, "basic");
  assert.equal(await publicPhoto(w, k), 404, "public route refuses at once (uncached read)");
  const card = await listing(w, ANN);
  assert.ok(!card || card.photo === "", "no photo on the live card");
  assert.equal((await exportConfirmed(w.backend)).find((x) => x.npi === ANN).photo, "");
  assert.equal((await c.get("photo")).status, 200, "the doctor still sees their own photo");
});

test("safety e: a hidden profile's photo stays refused, at full and after his hide", async () => {
  const w = world(), c = await w.full(ANN, EMAIL[ANN], ["ufe"]);
  await c.call("POST", "photo", pngBytes(), PNG);
  const k = await keyOf(w, ANN);
  assert.equal(await publicPhoto(w, k), 200);
  assert.equal((await c.post("hide", {})).status, 200);
  assert.equal(await publicPhoto(w, k), 404, "doctor's own hide");
  assert.equal((await c.post("show", {})).status, 200);
  assert.equal(await publicPhoto(w, k), 200);
  await w.svc().handHide(ANN, true);
  assert.equal(await publicPhoto(w, k), 404, "his hide");
  const b = await w.signIn(BEN, EMAIL[BEN], undefined, ["ufe"]);          // a partial photo, then hidden by him, then full
  await b.call("POST", "photo", pngBytes(), PNG);
  const kb = await keyOf(w, BEN);
  await w.svc().handHide(BEN, true);
  await promote(w, BEN);
  assert.equal(await publicPhoto(w, kb), 404, "hidden stays refused even once full");
});

test("source tag: a short lowercase word is stored at sign-up; anything else is dropped; it grants nothing", async () => {
  assert.equal(fromTag("sir"), "sir"); assert.equal(fromTag("SIR"), null); assert.equal(fromTag("s"), null);
  assert.equal(fromTag("sir connect"), null); assert.equal(fromTag("a".repeat(21)), null); assert.equal(fromTag(5), null);
  const w = world(), c = w.client("10.65.0.1");
  const s = await c.post("signup", { specialty: "ir", npi: ANN, email: EMAIL[ANN], agree: true, from: "sir" });
  await c.post("code", { challenge: s.body.challenge, code: w.lastCode(EMAIL[ANN]) });
  const a = await w.backend.data.one("accounts", { npi: ANN });
  assert.equal(a.signup_from, "sir"); assert.equal(a.level, "basic", "the tag grants nothing");
  const d = w.client("10.65.0.2");
  const s2 = await d.post("signup", { specialty: "ir", npi: BEN, email: EMAIL[BEN], agree: true, from: "<script>" });
  await d.post("code", { challenge: s2.body.challenge, code: w.lastCode(EMAIL[BEN]) });
  const b = await w.backend.data.one("accounts", { npi: BEN });
  assert.ok(!("signup_from" in b) || b.signup_from == null, "a bad tag is not stored");
  const g = w.client("10.65.0.3");                                        // a claimant keeps it too
  const s3 = await g.post("signup", { specialty: "ir", npi: ANN, email: "claim@home.example", agree: true, from: "sir" });
  await g.post("code", { challenge: s3.body.challenge, code: w.lastCode("claim@home.example") });
  assert.equal((await w.backend.data.one("accounts", { email: "claim@home.example" })).signup_from, "sir");
  const ex = JSON.stringify(await exportConfirmed(w.backend));
  assert.doesNotMatch(ex, /signup_from/, "never exported");
});

test("the account page: partial sees the photo uploader with the private line; the partial card preview shows no photo", () => {
  const js = readFileSync(new URL("../src-assets/account.js", import.meta.url), "utf8");
  assert.match(js, /Only you can see your photo for now\. It will show on your card once we confirm your profile\./);
  assert.doesNotMatch(js, /photo-locked/);
  assert.match(js, /var img = full && p\.photo_key \? el\("img", \{ "class": "photo"/, "card preview: photo only at full");
  assert.match(js, /You can edit everything here\. Your card shows under Likely performs\./);
});
