#!/usr/bin/env python3
"""ai-hq job platform-launch-0020: no real email reaches the patient, confirm boxes, and the per-task step cap.
The unit tests need only the standard library; the live tests drive a stub page in Playwright's Chromium with a scripted
patient (no model is called) and are skipped when Chromium cannot start. Run with the install's python, as test_run_origin.py says."""
import http.server, json, os, socketserver, sys, tempfile, threading, types, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run

REAL = "someone.real@gmail.com"   # stands in for an account email; not a real account


class Email(unittest.TestCase):
    def setUp(self):
        run.ACCOUNT_EMAILS.clear(); run.ACCOUNT_EMAILS.add(REAL); run.PRIVACY_STOP.clear()

    def tearDown(self):
        run.ACCOUNT_EMAILS.clear(); run.PRIVACY_STOP.clear()

    def test_made_up_and_site_addresses_pass(self):
        for e in ("gil.fourtest@example.test", "a@example.com", "x@sub.example.org", "errors@everyoptionmd.com", "p@foo.invalid"):
            self.assertTrue(run.email_ok(e), e)

    def test_real_and_unknown_fail(self):
        for e in (REAL, REAL.upper(), "everyoptionmd@gmail.com", "x@everyoptionmd.com.evil.net", "a@example.com.co"):
            self.assertFalse(run.email_ok(e), e)

    def test_account_email_replaced_with_task_address(self):
        task = {"goal": "Your login email is gil.fourtest@example.test. Go."}
        self.assertEqual(run.task_email(task), "gil.fourtest@example.test")
        self.assertEqual(run.scrub(f"Signed in as {REAL}.", run.task_email(task)), "Signed in as gil.fourtest@example.test.")
        self.assertFalse(run.PRIVACY_STOP.is_set())

    def test_fallback_address(self):
        self.assertEqual(run.task_email({"goal": "no address here"}), run.FALLBACK_EMAIL)

    def test_unknown_address_stops_the_run(self):
        with self.assertRaises(run.PrivacyStop) as cm:
            run.scrub("write to stranger@gmail.com")
        self.assertTrue(run.PRIVACY_STOP.is_set())
        self.assertNotIn("stranger@", str(cm.exception))   # masked in what is logged

    def test_ask_patient_refuses_before_any_process(self):
        calls = []
        real = run.subprocess.run
        run.subprocess.run = lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("process started"))
        try:
            with self.assertRaises(run.PrivacyStop):
                run.ask_patient("sys", "contact stranger@gmail.com", None, "m", ".", run.Spend(1))
            with self.assertRaises(run.PrivacyStop):   # once stopped, nothing else is sent
                run.ask_patient("sys", "fine", None, "m", ".", run.Spend(1))
        finally:
            run.subprocess.run = real
        self.assertEqual(calls, [])

    def test_patient_env(self):
        os.environ["CLAUDE_TEST_X"] = "1"; os.environ["AI_AGENT_X"] = "1"
        try:
            env = run.patient_env()
        finally:
            del os.environ["CLAUDE_TEST_X"]; del os.environ["AI_AGENT_X"]
        self.assertEqual(env["CLAUDE_CODE_SESSION_ORIGIN"], "claude_ai_chat")
        self.assertNotIn("CLAUDE_TEST_X", env); self.assertNotIn("AI_AGENT_X", env)
        self.assertEqual(sorted(k for k in env if k.startswith("CLAUDE")), ["CLAUDE_CODE_SESSION_ORIGIN"])

    def test_patient_flags_unchanged(self):
        cmd = run.patient_cmd("m", "sys")
        for f in ("--tools", "--strict-mcp-config", "--setting-sources", "--disable-slash-commands", "--no-session-persistence", "--system-prompt"):
            self.assertIn(f, cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], ""); self.assertEqual(cmd[cmd.index("--setting-sources") + 1], "")

    def test_missing_account_list_stops(self):
        with self.assertRaises(SystemExit):
            run.load_account_emails("/nonexistent/accounts.md")

    def test_bad_addresses(self):
        self.assertEqual(run.bad_addresses("x errors@everyoptionmd.com a@example.test"), [])
        self.assertEqual(run.bad_addresses("Signed in as " + REAL), ["so...@gmail.com"])

    def test_load_account_emails(self):
        d = tempfile.mkdtemp(); f = os.path.join(d, "accounts.md")
        open(f, "w").write("| a.b@gmail.com | x |\n| errors@everyoptionmd.com |\n")
        got = run.load_account_emails(f)
        self.assertIn("a.b@gmail.com", got); self.assertNotIn("errors@everyoptionmd.com", got)


class StepCap(unittest.TestCase):
    def test_default_and_limits(self):
        self.assertEqual(run.step_cap({}), 18)
        self.assertEqual(run.step_cap({"step_cap": 30}), 30)
        for bad in (0, 31, 12.5, "20", True, None):
            with self.assertRaises(ValueError):
                run.step_cap({"id": "t", "step_cap": bad})

    def test_panel_is_valid(self):
        panel = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel.json")))
        tasks = {t["id"]: t for p in panel["personas"] for t in run.expand_persona(p)["tasks"]}
        for t in tasks.values():
            run.step_cap(t)
        self.assertEqual(run.step_cap(tasks["office-insurance"]), 30)


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Stub</title></head><body><main>
<h1>Procedures</h1><p id="state">UFE on</p>
<button id="rm" onclick="if (confirm('Remove UFE from your profile?')) document.getElementById('state').textContent = 'UFE removed'">Remove UFE</button>
<button id="hi" onclick="alert('Saved')">Save</button>
<p>Contact: errors@everyoptionmd.com</p>
<div style="position:absolute;top:600px;left:20px"><label for="pick">Plan</label> <select id="pick" onchange="confirm('Switch plan?')"><option>One</option><option>Two</option></select></div>
<button style="position:absolute;top:400px;left:20px" onclick="confirm('Delete A?') && (document.getElementById('state').textContent='A gone')">Delete</button>
<button style="position:absolute;top:400px;left:700px" onclick="confirm('Delete B?') && (document.getElementById('state').textContent='B gone')">Delete</button>
<button style="position:absolute;top:500px;left:20px" id="two" onclick="confirm('First?') && confirm('Second?') && (document.getElementById('state').textContent='UFE removed')">Two boxes</button>
</main></body></html>"""
LEAK = "<!doctype html><html lang='en'><head><title>Leak</title></head><body><main><h1>Signed in as someone.real@gmail.com</h1></main></body></html>"


class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("PLAYWRIGHT_NODEJS_PATH", None)
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise unittest.SkipTest("no Playwright")
        cls.dir = tempfile.mkdtemp()
        open(os.path.join(cls.dir, "index.html"), "w").write(PAGE)
        open(os.path.join(cls.dir, "leak.html"), "w").write(LEAK)
        handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=cls.dir, **k)
        http.server.SimpleHTTPRequestHandler.log_message = lambda *a: None
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.origin = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as ex:
            cls.pw.stop(); raise unittest.SkipTest(f"Chromium will not start here: {ex}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.pw.stop(); cls.httpd.shutdown()

    def setUp(self):
        run.ACCOUNT_EMAILS.clear(); run.ACCOUNT_EMAILS.add(REAL); run.PRIVACY_STOP.clear()

    def tearDown(self):
        run.ACCOUNT_EMAILS.clear(); run.PRIVACY_STOP.clear()

    def walk(self, script, start="/index.html", cap=None, budget=8):
        out = tempfile.mkdtemp()
        moves, seen = iter(script), []
        real = run.ask_patient
        def fake(system, text, *a, **k):
            seen.append(text)
            return next(moves, {"action": "give_up"}), 0.0
        run.ask_patient = fake
        try:
            a = types.SimpleNamespace(origin=self.origin, out=out, axe="/nonexistent-axe.js", model="stub")
            persona = {"id": "p", "device": "desktop1440", "mode": "sighted", "start": start, "who": "x"}
            task = {"id": "t", "function": "claim a profile", "goal": "Your login email is gil.fourtest@example.test.", "tap_budget": budget, "finish": {"text_re": "UFE removed"}, "words": []}
            if cap is not None:
                task["step_cap"] = cap
            res = run.run_task(self.browser, "chromium", persona, task, a, run.Spend(1), out, "system")
        finally:
            run.ask_patient = real
        with open(os.path.join(out, "chromium", "p", "t", "steps.jsonl")) as fh:
            return [json.loads(l) for l in fh], res, seen

    RM = dict(tap_words="Remove UFE", where="top", down_pct=12, across_pct=5)

    def test_confirm_cancel_then_ok(self):
        steps, res, seen = self.walk([
            dict(action="tap", **self.RM),        # 0 box opens
            dict(action="tap", **self.RM),        # 1 page tapped with the box open: in the way
            dict(action="cancel"),                # 2 cancel: nothing changes
            dict(action="ok"),                    # 3 no box open
            dict(action="tap", **self.RM),        # 4 box again
            dict(action="ok"),                    # 5 OK: replayed and accepted
            dict(action="done"),
        ])
        r = [s.get("result", "") for s in steps]
        self.assertEqual(r[0], 'a box popped up saying "Remove UFE from your profile?" with OK and Cancel')
        self.assertIn("box is still open", r[1])
        self.assertEqual(steps[1]["box"]["message"], "Remove UFE from your profile?")
        self.assertIn("pressed Cancel", r[2])
        self.assertEqual(r[3], "there is no box open")
        self.assertTrue(r[5].startswith("pressed OK; "), r[5])
        self.assertEqual(res["status"], "found")
        self.assertIn('A box has popped up in front of the page. It says: "Remove UFE from your profile?"', seen[1])
        self.assertNotIn("A box has popped up", seen[3])
        self.assertEqual([s["taps"] for s in steps[:6]], [1, 1, 2, 2, 3, 4])

    def test_box_from_choose_is_closed_not_replayed(self):
        sel = dict(tap_words="Plan", where="middle", down_pct=67, across_pct=5)
        steps, _, _ = self.walk([dict(action="tap", **sel), dict(action="choose", option="Two", **sel), dict(action="tap", tap_words="Save", where="top", down_pct=12, across_pct=10), dict(action="ok"), dict(action="give_up")])
        self.assertIn('a box popped up saying "Switch plan?" and was closed with Cancel', steps[1]["result"])
        self.assertIn("with an OK button", steps[2]["result"])    # the Save alert, not the old box
        self.assertNotIn("Switch plan", steps[2]["result"])

    def test_same_name_buttons_never_replayed_elsewhere(self):
        steps, _, _ = self.walk([dict(action="tap", tap_words="Delete", where="middle left", down_pct=45, across_pct=2), dict(action="ok"), dict(action="give_up")])
        self.assertIn("popped up", steps[0]["result"])
        self.assertTrue(steps[1]["result"].startswith("pressed OK; "), steps[1]["result"])   # same name, but same place: the one tapped
        self.assertIn('"Delete A?"', steps[0]["result"])
        self.assertEqual(steps[1]["box"]["message"], "Delete A?")

    def test_ok_accepts_only_the_box_seen(self):
        steps, res, _ = self.walk([dict(action="tap", tap_words="Two boxes", where="middle", down_pct=56, across_pct=3), dict(action="ok"), dict(action="give_up")])
        self.assertIn('"First?"', steps[0]["result"])
        self.assertIn('a box popped up saying "Second?" and was closed with Cancel', steps[1]["result"])
        self.assertNotEqual(res["status"], "found")

    def test_reply_naming_an_account_email_stops_the_run(self):
        real = run.subprocess.run
        run.subprocess.run = lambda *a, **k: types.SimpleNamespace(stdout='{"type":"result","result":"{\\"why\\": \\"' + REAL + '\\"}","total_cost_usd":0}', stderr="")
        try:
            with self.assertRaises(run.PrivacyStop) as cm:
                run.ask_patient("sys", "hello", None, "m", ".", run.Spend(1))
        finally:
            run.subprocess.run = real
        self.assertNotIn(REAL, str(cm.exception)); self.assertTrue(run.PRIVACY_STOP.is_set())

    def test_alert(self):
        steps, _, seen = self.walk([dict(action="tap", tap_words="Save", where="top", down_pct=12, across_pct=10), dict(action="ok"), dict(action="give_up")])
        self.assertIn("with an OK button", steps[0]["result"])
        self.assertIn("one button, OK.", seen[1])

    def test_step_cap(self):
        steps, res, _ = self.walk([dict(action="scroll_down")] * 40, budget=18, cap=22)
        self.assertEqual(res["outcome"], "step_cap"); self.assertEqual(len(steps), 22)
        steps, res, _ = self.walk([dict(action="scroll_down")] * 40, budget=18)
        self.assertEqual(len(steps), 18)

    def test_typed_real_email_stops_the_run(self):
        steps, res, _ = self.walk([dict(action="type", text=REAL, tap_words="Remove UFE", where="top", down_pct=12, across_pct=5), dict(action="done")])
        self.assertEqual(res["outcome"], "privacy_stop"); self.assertTrue(run.PRIVACY_STOP.is_set())
        self.assertNotIn(REAL, json.dumps(steps))

    def test_page_showing_real_email_is_never_sent(self):
        steps, res, seen = self.walk([dict(action="done")], start="/leak.html")
        self.assertEqual(res["outcome"], "privacy_stop"); self.assertEqual(seen, [])
        self.assertNotIn(REAL, json.dumps(steps))

    def test_site_address_on_page_is_fine(self):
        _, res, seen = self.walk([dict(action="done")])
        self.assertEqual(res["outcome"], "done"); self.assertIn("errors@everyoptionmd.com", seen[0])


if __name__ == "__main__":
    unittest.main()
