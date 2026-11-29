#!/usr/bin/env python3
"""Patient walkthrough runner. Puts the panel in panel.json through a local build in Playwright (Chromium, WebKit); at each
step a fresh, tool-less patient model decides from the persona, the task and what the page shows, and never sees the code.

  PLAYWRIGHT_BROWSERS_PATH="/Library/Application Support/ai-hq/browser/ms-playwright" \
    "/Library/Application Support/ai-hq/browser/venv/bin/python" -I tools/walkthrough/run.py \
    --origin http://localhost:8799 --out <dir> --patient-prompt <patient.md> [--engines chromium,webkit] [--personas a,b]
    [--workers 3] [--model claude-sonnet-5-5] [--budget-usd 10]
  ... run.py --prove-guard --engines webkit --out <dir>     (network guard proof on its own local page, no model; exits non-zero on any failed check)

Serve the build first: node tools/dev-server.mjs 8799 --accounts. The browser and Playwright's driver run as the locked-down macOS user _hqbrowser (driver-as-hqbrowser.sh);
this runner and the patient model stay as his user. Only a local http origin is accepted. Each browser launch has one empty temporary profile and each context is isolated inside it.
Forms the patient submits go only to the local dev server. Every page request not to the exact origin is aborted, WebSockets are routed and never connected, and service workers are
blocked; below the route, a launch-level proxy to a dead port catches what the route cannot see (redirects, preconnect). What does leave the mini: each sighted step's screenshot, and the page
text, accessibility text, persona and task, go to Anthropic through the patient model (claude -p). Per step it saves the screenshot, the accessibility snapshot, the axe result, the URL and
what was tapped. Per task: steps.jsonl and result.json. Per run: outside-connections.json; any outside connection seen from the browser user's processes fails the run.

Sight first (job platform-web-design-0007): a sighted patient gets the screenshot and the visible text, never roles or numbers, and names what it taps by the words on it and where it is; resolve() turns that
into a control or a miss (a miss counts as a tap and nothing happens, like a real tap on text that is not a link). Screen-reader patients keep the accessibility tree. The affordance check (--affordance-prompt) is a separate
fresh process that sees one screenshot at a time, once per distinct page and device, and lists what looks tappable; compare_page() sets that against the real controls. Explorers (mode: explore in panel.json) have a
situation and no finish line; random tracks (--random-tracks, --seed) draw persona, start page, function and device; both are reported apart from the fixed panel and never in before-and-after."""
import argparse, base64, hashlib, http.server, json, math, os, random, re, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
# Playwright's Python client starts this instead of its node driver, so the driver and the browser run as the locked-down user. Fixed here, not an option.
os.environ["PLAYWRIGHT_NODEJS_PATH"] = os.path.join(HERE, "driver-as-hqbrowser.sh")
BROWSER_UID = 493  # _hqbrowser (scripts/mini_browser_user.sh in ai-hq)
PROOF_PORT = 8799  # the one loopback port the browser user's firewall rule passes (ops/pf/ai-hq-browser.conf in ai-hq)
DEAD_PROXY = "http://127.0.0.1:8796"  # nothing listens there and the browser user's firewall drops it; see launch()
DEVICES = {
    "phone390": dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True),
    "desktop1440": dict(viewport={"width": 1440, "height": 900}, device_scale_factor=1),
    # A 1280x800 screen at 200% browser zoom lays out as 640x800 CSS pixels at twice the density.
    "zoom200": dict(viewport={"width": 640, "height": 800}, device_scale_factor=2),
    "phone390dark": dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True, color_scheme="dark"),
}
FIELD_TAGS = ("input", "textarea", "select")
CONTROLS = r"""(fullPage) => {
  document.querySelectorAll('[data-wt]').forEach(e => e.removeAttribute('data-wt'));
  const sel = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=tab],[tabindex]:not([tabindex="-1"])';
  const out = []; let i = 0;
  for (const e of document.querySelectorAll(sel)) {
    const r = e.getBoundingClientRect(), c = getComputedStyle(e);
    if (r.width < 1 || r.height < 1 || c.visibility === 'hidden' || c.display === 'none') continue;
    const d = e.closest('details'); if (d && !d.open && e.tagName !== 'SUMMARY') continue;
    const inView = r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
    if (!fullPage && !inView) continue;
    i++; e.setAttribute('data-wt', i);
    out.push({n: i, tag: e.tagName.toLowerCase(), type: e.type || '', href: e.getAttribute('href') || '', value: (e.value || '').slice(0, 60),
      placeholder: e.placeholder || '', checked: !!e.checked, x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height),
      top: Math.round(r.y + scrollY), vis: (e.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 100),
      label: e.labels && e.labels[0] ? e.labels[0].innerText.trim().replace(/\s+/g, ' ').slice(0, 100) : '',
      text: (e.innerText || e.getAttribute('aria-label') || e.value || '').trim().replace(/\s+/g, ' ').slice(0, 100)});
  }
  return out; }"""
VISIBLE_TEXT = r"""() => {
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), seen = new Set(), o = []; let n;
  while (n = w.nextNode()) { const p = n.parentElement, t = n.textContent.trim().replace(/\s+/g, ' ');
    if (!t || ['SCRIPT','STYLE','NOSCRIPT'].includes(p.tagName) || seen.has(p)) continue;
    const r = p.getBoundingClientRect(), c = getComputedStyle(p);
    if (r.width < 1 || r.height < 1 || c.visibility === 'hidden' || c.display === 'none' || r.bottom <= 0 || r.top >= innerHeight) continue;
    const d = p.closest('details'); if (d && !d.open && !p.closest('summary')) continue;
    seen.add(p); o.push(t); }
  return o.join('\n'); }"""


def check_origin(origin):
    """Only a local http origin, exactly http://localhost:<port> or http://127.0.0.1:<port>; refused before any browser starts."""
    m = re.fullmatch(r"http://(localhost|127\.0\.0\.1):([1-9][0-9]{0,4})", origin)
    if not m or int(m.group(2)) > 65535:
        raise SystemExit(f"refused --origin {origin!r}: only http://localhost:<port> or http://127.0.0.1:<port> is accepted")
    return origin


def launch(p, engine, origin=None):
    """Sandbox on for Chromium. With an origin (every guarded launch): a launch-level proxy to a dead port with only that exact origin bypassed, so whatever the
    context route cannot see (a followed redirect, preconnect, dns-prefetch; Playwright continues redirects without a route) has nowhere to go."""
    # The map: the firewall passes 127.0.0.1:8799 only and silently drops ::1, and Chromium trying localhost on ::1 first failed the navigation (ERR_SOCKET_NOT_CONNECTED, seen 2026-11-09).
    kw = {"chromium_sandbox": True, "args": ["--host-resolver-rules=MAP localhost 127.0.0.1"]} if engine == "chromium" else {}
    if origin:
        # Chromium: <-loopback> first, or its implicit loopback bypass would also let 127.0.0.1 and other local ports past the proxy; later rules win, so the origin stays exempt.
        kw["proxy"] = {"server": DEAD_PROXY, "bypass": ("<-loopback>," if engine == "chromium" else "") + urlsplit(origin).netloc}
    return getattr(p, engine).launch(**kw)


def allowed(url, origin):
    """Exact scheme, host and port; a prefix test would let http://localhost:8799.example.com through."""
    u, o = urlsplit(url), urlsplit(origin)
    if u.scheme in ("data", "blob", "about"):
        return True
    try:
        return (u.scheme, u.hostname, u.port) == (o.scheme, o.hostname, o.port)
    except ValueError:  # a port that is not a number, as in http://localhost:8799.example.com
        return False


def guard(ctx, origin, blocked):
    def on_route(route):
        if allowed(route.request.url, origin):
            route.continue_()
        else:
            blocked.append(route.request.url); route.abort()
    def on_ws(ws):
        # Log only: a routed socket that is not connected onward never reaches a server. Calling ws.close() here hangs the sync API (seen 2026-11-08).
        blocked.append("ws:" + ws.url)
    ctx.route("**/*", on_route)
    ctx.route_web_socket(re.compile(".*"), on_ws)


def new_context(browser, device, origin, blocked, bypass_csp=False):
    opts = dict(DEVICES[device]); scheme = opts.pop("color_scheme", "light")
    ctx = browser.new_context(color_scheme=scheme, service_workers="block", bypass_csp=bypass_csp, **opts)
    guard(ctx, origin, blocked)
    return ctx


# --- No real email reaches the patient (ai-hq job platform-launch-0020) ---
# The Claude CLI adds the signed-in account's email to every conversation's context. Under CLAUDE_CODE_SESSION_ORIGIN=claude_ai_chat it
# leaves it out (seen live on CLI 2.1.332, 2026-11-29: the same probe named the address without it and none with it). That is a vendor
# behaviour that can change, so fail-closed checks stand behind it: every message is scrubbed and checked before it is sent, a page
# showing such an address stops the run before its screenshot is sent, and a patient that types an address it was never given stops
# the whole run (exit 5). --prove-no-email asks one patient process, with the run's flags, to name any address it holds.
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
SAFE_DOMAINS = ("example.com", "example.org", "example.net", "everyoptionmd.com")  # made-up addresses, and the site's own public ones
SAFE_TLDS = ("test", "example", "invalid", "localhost")  # reserved names (RFC 2606): the panel's fixture addresses are on .test
FALLBACK_EMAIL = "patient@example.test"
ACCOUNT_EMAILS = set()  # filled in main(): the mini's account emails and the CLI's own login; never written to a log
PRIVACY_STOP = threading.Event()


class PrivacyStop(Exception):
    pass


def email_ok(addr):
    d = addr.lower().rsplit("@", 1)[-1]
    return addr.lower() not in ACCOUNT_EMAILS and (any(d == x or d.endswith("." + x) for x in SAFE_DOMAINS) or d.rsplit(".", 1)[-1] in SAFE_TLDS)


def mask(addr):
    local, _, d = addr.partition("@")
    return local[:2] + "...@" + d


def task_email(task):
    """The made-up address the task gives the patient, else a fixed made-up one."""
    return next((m for m in EMAIL_RE.findall(str(task.get("goal", ""))) if email_ok(m)), FALLBACK_EMAIL)


def scrub(text, made_up=FALLBACK_EMAIL):
    """Every account email becomes the task's made-up address; any other address not on the made-up list stops the run."""
    text = EMAIL_RE.sub(lambda m: made_up if m.group(0).lower() in ACCOUNT_EMAILS else m.group(0), text)
    bad = [m for m in EMAIL_RE.findall(text) if not email_ok(m)]
    if bad:
        PRIVACY_STOP.set()
        raise PrivacyStop("an address not on the made-up list would have been sent: " + ", ".join(sorted({mask(b) for b in bad})))
    return text


def bad_addresses(text):
    return sorted({mask(m) for m in EMAIL_RE.findall(text or "") if not email_ok(m)})


def load_account_emails(accounts_md):
    found = set()
    try:
        found |= {m.lower() for m in EMAIL_RE.findall(open(accounts_md, encoding="utf8").read())}
    except OSError:
        raise SystemExit(f"privacy check: no account list at {accounts_md}; give --accounts the mini's ops/accounts.md")
    if not found:
        raise SystemExit(f"privacy check: no addresses found in {accounts_md}")
    try:
        acct = (json.load(open(os.path.expanduser("~/.claude.json"))).get("oauthAccount") or {}).get("emailAddress")
        if acct:
            found.add(acct.lower())
    except (OSError, ValueError, AttributeError):
        pass
    if os.environ.get("CLAUDE_CODE_USER_EMAIL"):
        found.add(os.environ["CLAUDE_CODE_USER_EMAIL"].lower())
    # an account-list entry on one of the site's own public domains stays shown as-is
    return {e for e in found if e.rsplit("@", 1)[-1] not in SAFE_DOMAINS}


def patient_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "AI_AGENT"))}
    env["CLAUDE_CODE_SESSION_ORIGIN"] = "claude_ai_chat"  # keeps the CLI from adding the account email (see above)
    return env


def patient_cmd(model, system):
    return ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
            "--no-session-persistence", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--max-budget-usd", "0.60", "--system-prompt", system]


# --- Step cap per task (job platform-launch-0020): panel.json "step_cap", default 18, at most 30 ---
STEP_CAP_DEFAULT, STEP_CAP_MAX = 18, 30


def step_cap(task):
    v = task.get("step_cap", STEP_CAP_DEFAULT)
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= STEP_CAP_MAX:
        raise ValueError(f'task {task.get("id")}: step_cap must be a whole number from 1 to {STEP_CAP_MAX}, not {v!r}')
    return v


class Spend:
    def __init__(self, limit): self.limit, self.total, self.calls, self.lock = limit, 0.0, 0, threading.Lock()
    def add(self, usd):
        with self.lock: self.total += usd; self.calls += 1
    def over(self):
        with self.lock: return self.total >= self.limit


def ask_patient(system, text, jpeg, model, cwd, spend, made_up=FALLBACK_EMAIL):
    """One fresh process with no tools, no settings, no MCP and an empty folder: it can use only what this message holds."""
    if PRIVACY_STOP.is_set():
        raise PrivacyStop("the run is stopped on a privacy check")
    text = scrub(text, made_up)
    env = patient_env()
    cmd = patient_cmd(model, system)
    content = []
    if jpeg:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}})
    content.append({"type": "text", "text": text})
    line = json.dumps({"type": "user", "message": {"role": "user", "content": content}})
    last_err = ""
    for attempt in range(3):
        try:
            p = subprocess.run(cmd, input=line, capture_output=True, text=True, timeout=180, cwd=cwd, env=env)
        except subprocess.TimeoutExpired:
            last_err = "timeout"; continue
        leaked = bad_addresses(p.stdout)
        if leaked:   # the reply holds an address it was never given: the account email reached the process (review round 1, fix 1)
            PRIVACY_STOP.set()
            raise PrivacyStop("the patient process returned an address not on the made-up list: " + ", ".join(leaked))
        res = None
        for l in p.stdout.splitlines():
            try:
                o = json.loads(l)
            except ValueError:
                continue
            if o.get("type") == "result":
                res = o
        if not res:
            last_err = (p.stderr or p.stdout)[-300:]; continue
        spend.add(float(res.get("total_cost_usd") or 0))
        m = re.search(r"\{.*\}", res.get("result") or "", re.S)
        if m:
            try:
                return json.loads(m.group(0)), float(res.get("total_cost_usd") or 0)
            except ValueError:
                pass
        last_err = "no JSON: " + (res.get("result") or "")[:200]
    return {"looking_for": "", "action": "error", "why": last_err}, 0.0


def axe_check(page, axe_path):
    try:
        if not page.evaluate("typeof window.axe !== 'undefined'"):
            page.add_script_tag(path=axe_path)
        r = page.evaluate("async () => { const r = await axe.run(document, {resultTypes: ['violations','incomplete'], rules: {'target-size': {enabled: true}}}); "
                          "const f = a => a.map(v => ({id: v.id, impact: v.impact, help: v.help, tags: v.tags.filter(t => /wcag|best/.test(t)), count: v.nodes.length, "
                          "nodes: v.nodes.slice(0, 5).map(n => ({target: n.target, html: n.html.slice(0, 160)}))})); "
                          "return {version: axe.version, url: location.href, violations: f(r.violations), incomplete: f(r.incomplete)}; }")
        return r
    except Exception as ex:
        return {"error": str(ex)[:300], "violations": [], "incomplete": []}


def observe(page, persona, device_sees_screen, step_dir, n, axe_path, sr_pos):
    shot = os.path.join(step_dir, f"step-{n:02d}.jpg")
    page.screenshot(path=shot, type="jpeg", quality=70)
    try:
        aria = page.locator("body").aria_snapshot(timeout=8000)
    except Exception as ex:
        aria = f"(accessibility snapshot failed: {ex})"
    open(os.path.join(step_dir, f"step-{n:02d}-aria.yml"), "w", encoding="utf8").write(aria)
    axe = axe_check(page, axe_path)
    json.dump(axe, open(os.path.join(step_dir, f"step-{n:02d}-axe.json"), "w"), indent=1)
    sr = not device_sees_screen
    controls = page.evaluate(CONTROLS, sr)[:120]
    for c in controls:
        try:
            first = page.locator(f'[data-wt="{c["n"]}"]').first.aria_snapshot(timeout=800).splitlines()[0]
            c["aria"] = first.lstrip("- ").rstrip(":")
        except Exception:
            c["aria"] = f'{c["tag"]} "{c["text"]}"'
    json.dump(controls, open(os.path.join(step_dir, f"step-{n:02d}-controls.json"), "w"), indent=1)
    return shot, aria, axe, controls


def describe_controls(controls):
    rows = []
    for c in controls:
        extra = "".join([f' value="{c["value"]}"' if c["value"] and c["tag"] in ("input", "textarea", "select") and c["type"] not in ("radio", "checkbox") else "",
                         f' hint="{c["placeholder"]}"' if c["placeholder"] else "", " (selected)" if c["checked"] else ""])
        rows.append(f'[{c["n"]}] {c["aria"]}{extra}')
    return "\n".join(rows) or "(no controls)"


TAP_FIELDS = ('"tap_words": "the words on the thing you tap, or on or beside the box you type in, copied as they appear; if it has no words, what it looks like", '
              '"where": "where it is on the screen, in your own words", "down_pct": <how far down the screen it is, 0 to 100>, "across_pct": <how far across, 0 to 100>, ')
# Walkthrough 2026-11-15 finding 1 (his "Yes", ai-hq HQ chat 20:00 CT): a person on a phone taps a list box, sees its
# choices, and picks one. A headless screenshot never shows the open list, so a tap on a <select> reports its choices in
# words, and "choose" picks one by the words on it (pick_option below). Both cost a tap, as a finger does.
CHOOSE_FIELD = '"option": "the choice you pick, copied as it appears, if choose", '
EXPLORE_FIELDS = ('"expected": "what you expected your last tap to show, or (nothing yet)", "met": "yes|no|partly|nothing yet", "surprise": "anything that surprised or stopped you, or empty", ')


def _has(hay, needle):
    """Whole words of needle inside hay, both normalized (as match_score does: "ted" is not in "UnitedHealthcare")."""
    return bool(needle) and f" {needle} " in f" {hay} "


def pick_option(wanted, options):
    """The index of the one option a person meant, or None. Same words first; then the one option holding the words; then
    the longest option the words hold (so "Aetna Medicare Advantage plan" is that option, not "Aetna"). Two or more fits at
    any step, or none, is a miss, as a vague pick is on a real list. Repeated option texts count once (the first)."""
    w = norm(wanted)
    if not w:
        return None
    seen, opts = set(), []
    for i, o in enumerate(options):
        n = norm(o)
        if n and n not in seen:
            seen.add(n); opts.append((i, n))
    exact = [i for i, n in opts if n == w]
    if exact:
        return exact[0]
    holds = [i for i, n in opts if _has(n, w)]
    if len(holds) == 1:
        return holds[0]
    if holds:
        return None
    inside = [(len(n), i) for i, n in opts if _has(w, n)]
    if not inside:
        return None
    top = max(k for k, _ in inside)
    best = [i for k, i in inside if k == top]
    return best[0] if len(best) == 1 else None


CHOICES_SHOWN = 60   # a long list is read as far as a person scrolling a picker would before giving up; the rest is counted


def choices_text(labels):
    shown = "; ".join(labels[:CHOICES_SHOWN])
    return shown + (f"; and {len(labels) - CHOICES_SHOWN} more" if len(labels) > CHOICES_SHOWN else "")


# option.label is what the list shows (the label attribute, else the text with spaces collapsed) and what select_option
# matches; the runner selects by index so the two can never disagree (review round 1, fix 2).
SELECT_OPTIONS = "el => [...el.options].map((o, i) => ({label: o.label, i, off: o.disabled})).filter(o => !o.off)"


def build_message(persona, task, sees, trail, taps, budget, url_path, visible, aria, controls, sr_pos, box=None):
    explore = persona.get("kind") == "explorer"
    want = (f'Your situation: {task["goal"]}\n\nYou have no set goal and no finish line. Look around as this person would, for as long as they would. At each step say what you expected your last tap to show and whether the page met it.'
            if explore else f'What you want right now: {task["goal"]}')
    head = [f'You are: {persona["who"]}', f'You came here after: {persona.get("query") or "following a link"}', want,
            f'Words you would look for: {", ".join(task.get("words") or persona.get("words") or [])}',
            f'Taps used: {taps} of {budget}.' + (" You have used all your taps. If what you need is in front of you, answer done; otherwise give_up." if taps >= budget else ""),
            f"Address bar: {url_path}"]
    head.append("What you have done so far:\n" + ("\n".join(trail) if trail else "(nothing yet)"))
    if sees:
        head += ["The screenshot is exactly what is on your screen now.", "Text on the screen:\n" + visible[:2500]]
    else:
        lines = aria.splitlines()
        heads = [f"line {i}: {l.strip()[2:60]}" for i, l in enumerate(lines) if "heading " in l]
        head += ["You cannot see the screen. Your screen reader gives you this.", "Headings on the page:\n" + "\n".join(heads[:40]),
                 f"Reading from line {sr_pos} of {len(lines)}:\n" + "\n".join(lines[sr_pos:sr_pos + 90]), "Links, buttons and fields on the page:\n" + describe_controls(controls)]
    extra = EXPLORE_FIELDS if explore else ""
    if box:
        # the screenshot is taken behind the box, so the box is given in words, as an open list box is
        head.append(f'A box has popped up in front of the page. It says: "{box["message"]}". It has ' + ("one button, OK." if box["type"] == "alert" else f'a text box already filled with "{box.get("default", "")}", and two buttons, OK and Cancel.' if box["type"] == "prompt" else "two buttons, OK and Cancel.") +
                    ' Nothing else on the page can be tapped until you answer it: answer "ok" or "cancel" as your action.')
    if sees:
        head.append('Answer with one JSON object only: {"looking_for": "what you are looking for, in your own words", "thinking": "one short sentence", '
                    '"action": "tap|type|choose|scroll_down|scroll_up|back|ok|cancel|done|give_up", ' + TAP_FIELDS + CHOOSE_FIELD + extra +
                    '"text": "what you type, if type", "submit": false, "why": "one short sentence"}')
    else:
        head.append('Answer with one JSON object only: {"looking_for": "what you are looking for, in your own words", "thinking": "one short sentence", '
                    '"action": "tap|type|choose|scroll_down|scroll_up|back|read_more|read_from|ok|cancel|done|give_up", "target": <number of the control, or heading line for read_from>, ' + CHOOSE_FIELD + extra +
                    '"text": "what you type, if type", "submit": false, "why": "one short sentence"}')
    return "\n\n".join(head)


FILLER = set("the a an this that on button link tab icon text line word words please".split())


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def control_names(c):
    """What a sighted person could call this control: the words on it, a field's visible label, hint or current value, and the aria name of a control with no words on it (an icon button)."""
    names = [c.get("vis") or ""]
    if c.get("tag") in FIELD_TAGS:
        names += [c.get("label") or "", c.get("placeholder") or "", c.get("value") or ""]
    if not (c.get("vis") or "").strip():
        names.append(c.get("text") or "")
    return [n for n in (norm(x) for x in names) if n]


def match_score(t, names):
    """3: the same words. 2: one is inside the other, at word boundaries. 1: most of the words in common. 0: no match."""
    best, tt = 0, set(t.split()) - FILLER
    for n in names:
        if t == n:
            return 3
        if (len(t) >= 3 and re.search(r"(^| )" + re.escape(t) + r"( |$)", n)) or (len(n) >= 3 and len(n) / len(t) >= 0.5 and re.search(r"(^| )" + re.escape(n) + r"( |$)", t)):
            best = max(best, 2)
        nt = set(n.split()) - FILLER
        if tt and nt and len(tt & nt) / len(tt | nt) >= 0.6:
            best = max(best, 1)
    return best


def where_to_point(down, across, where):
    """Percent down and across, as the patient gave them; failing that, from its words (top, bottom, left, right)."""
    def pct(v):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        return v if 0 <= v <= 100 else None
    d, x, w = pct(down), pct(across), (where or "").lower()
    if d is None:
        d = 10.0 if re.search(r"\btop\b", w) else 90.0 if re.search(r"\bbottom\b", w) else 50.0 if re.search(r"\bmiddle\b|\bcent(?:er|re)\b", w) else None
    if x is None:
        x = 15.0 if re.search(r"\bleft\b", w) else 85.0 if re.search(r"\bright\b", w) else None
    return d, x


def resolve(words, where, down, across, controls, vw, vh, visible=(), want_field=False):
    """Turn what a sighted patient named into a control. Returns (control, how) or (None, why it missed):
    "plain_text" (the words are on the screen but not on a control), "ambiguous" (several controls fit and position cannot separate them), "no_match"."""
    pool = [c for c in controls if not want_field or c.get("tag") in FIELD_TAGS]
    t, lines = norm(words), {norm(l) for l in visible}
    d, x = where_to_point(down, across, where)
    point = None if d is None else ((x if x is not None else 50.0) * vw / 100, d * vh / 100)
    def dist(c):
        return math.hypot(c["x"] + c["w"] / 2 - point[0], c["y"] + c["h"] / 2 - point[1])
    if t:
        scored = [(match_score(t, control_names(c)), c) for c in pool]
        top = max([s for s, _ in scored], default=0)
        cands = [c for s, c in scored if s == top and s > 0]
        if cands:
            if top < 3 and t in lines and not any(re.search(r"(^| )" + re.escape(t) + r"( |$)", n) for c in cands for n in control_names(c)):
                return None, "plain_text"  # e.g. the words are a heading next to a link whose words are close
            if len(cands) == 1:
                return cands[0], "text"
            hrefs = {c.get("href") or "" for c in cands}
            if len(hrefs) == 1 and "" not in hrefs:
                return (min(cands, key=dist) if point else cands[0]), "text, same destination"
            if point:
                ordered = sorted(cands, key=dist)
                if dist(ordered[1]) - dist(ordered[0]) >= 0.08 * vh:
                    return ordered[0], "text and position"
            return None, "ambiguous"
        if t in lines or any(t and t in l for l in lines):
            return None, "plain_text"
    if want_field and len(pool) == 1:
        return pool[0], "only field on screen"
    if point:
        inside = []
        for c in pool:
            tol = 40 if not (c.get("vis") or "").strip() else 0  # no words on it: an icon, so the position is all a person can give
            if c["x"] - tol <= point[0] <= c["x"] + c["w"] + tol and c["y"] - tol <= point[1] <= c["y"] + c["h"] + tol:
                inside.append(c)
        if inside:
            return min(inside, key=dist), "position"
    return None, "no_match"


def control_key(c):
    names = control_names(c)
    return (names[0] if names else "", c.get("href") or "")


def fully_on_screen(c, vh):
    return c["y"] >= 0 and c["y"] + c["h"] <= vh and c["w"] >= 8 and c["h"] >= 8


def listed_controls(item, controls):
    """The real controls one listed item names: the best word match, or for an item with no words, a wordless control where it said it was."""
    t = norm(item.get("words"))
    if t:
        scored = [(match_score(t, control_names(c)), c) for c in controls]
        top = max([s for s, _ in scored], default=0)
        if top:
            return [c for s, c in scored if s == top]
    return []


def compare_page(screens):
    """screens: [{"controls": every control in view, "listed": the checker's items, "vh": viewport height, "shot": path, "error": ""}]. A control counts as listed if any screen listed it;
    "does not look tappable" needs a screen that showed it whole and nobody listing it on any screen (a partly cut-off control or a checker error proves nothing)."""
    state, phantoms = {}, []
    for sc in screens:
        for c in sc["controls"]:
            k = control_key(c)
            st = state.setdefault(k, {"control": c, "whole_on": None, "listed": False, "clear": False})
            if fully_on_screen(c, sc["vh"]) and st["whole_on"] is None and not sc.get("error"):
                st["whole_on"] = sc["shot"]
        for item in sc.get("listed") or []:
            hits = listed_controls(item, sc["controls"])
            if not hits:
                if norm(item.get("words")):
                    phantoms.append({"words": item.get("words"), "where": item.get("where"), "shot": sc["shot"]})
                continue
            clear = str(item.get("sure") or "clear").lower() != "unclear"
            for c in hits:
                st = state[control_key(c)]
                st["listed"] = True
                st["clear"] = st["clear"] or clear
    unlisted = [{"words": st["control"].get("vis") or st["control"].get("text") or "(no words)", "href": st["control"].get("href", ""), "shot": st["whole_on"]} for st in state.values() if st["whole_on"] and not st["listed"]]
    unclear = [{"words": st["control"].get("vis") or st["control"].get("text") or "(no words)", "href": st["control"].get("href", ""), "shot": st["whole_on"]} for st in state.values() if st["listed"] and not st["clear"] and st["whole_on"]]
    return {"controls": len(state), "does_not_look_tappable": unlisted, "unclear": unclear, "looks_tappable_is_not": phantoms}


def page_key(url_path):
    """One entry per distinct page: the fragment dropped, query values dropped (the same finder screen with another ZIP is the same page), and every doctor profile counted as one template."""
    path, _, q = url_path.split("#")[0].partition("?")
    path = re.sub(r"^/doctors/[^/]+/$", "/doctors/*/", path)
    return path + ("?" + "&".join(sorted(x.split("=")[0] for x in q.split("&"))) if q else "")


class Affordance:
    """Shared across workers: which page and device pairs are already claimed, the model budget for this check, and the findings."""
    def __init__(self, prompt, budget, screens):
        self.system, self.spend, self.max_screens, self.lock, self.claimed, self.results = prompt, Spend(budget), screens, threading.Lock(), set(), []

    def claim(self, device, key):
        with self.lock:
            if (device, key) in self.claimed:
                return False
            self.claimed.add((device, key)); return True


def affordance_sweep(browser, device, path, a, aff, repeat=0):
    """Every screen of the page, one fresh screenshot-only process per screen, in a fresh context, so the check never disturbs a patient's session."""
    blocked = []
    ctx = new_context(browser, device, a.origin, blocked)
    page = ctx.new_page()
    slug = re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-") or "home"
    d = os.path.join(a.out, "affordance", device, slug + (f"-r{repeat}" if repeat else ""))
    os.makedirs(d, exist_ok=True)
    cwd = os.path.join(a.out, "_patient_cwd"); os.makedirs(cwd, exist_ok=True)
    screens, vh = [], DEVICES[device]["viewport"]["height"]
    try:
        page.goto(a.origin + path, wait_until="load", timeout=30000); page.wait_for_timeout(900)
        height = page.evaluate("document.documentElement.scrollHeight")
        ys, step = [], int(vh * 0.85)
        while True:
            ys.append(min(len(ys) * step, max(0, height - vh)))
            if ys[-1] >= height - vh or len(ys) >= aff.max_screens:
                break
        word = "phone" if DEVICES[device].get("has_touch") else "computer"
        for i, y in enumerate(ys):
            if aff.spend.over():
                break
            page.evaluate("y => window.scrollTo(0, y)", y); page.wait_for_timeout(300)
            shot = os.path.join(d, f"screen-{i:02d}.jpg")
            page.screenshot(path=shot, type="jpeg", quality=70)
            controls = page.evaluate(CONTROLS, False)
            leak = bad_addresses(page.evaluate(VISIBLE_TEXT))
            if leak:   # the screenshot would show it: stop before sending (review round 1, fix 5)
                PRIVACY_STOP.set()
                raise PrivacyStop("the page shows an address not on the made-up list: " + ", ".join(leak))
            msg = f"One screen of a website on a {word}."
            r, cost = ask_patient(aff.system, msg + ' Answer with one JSON object only: {"items": [{"words": "the words on it as they appear, or what it looks like if it has no words", "where": "where it is", "down_pct": 0, "across_pct": 0, "sure": "clear|unclear"}]}', open(shot, "rb").read(), a.model, cwd, aff.spend)
            items = r.get("items") if isinstance(r, dict) else None
            screens.append({"controls": controls, "listed": items if isinstance(items, list) else [], "vh": vh, "shot": os.path.relpath(shot, a.out), "error": "" if isinstance(items, list) else str(r)[:200], "cost_usd": cost, "y": y})
            json.dump(screens[-1], open(os.path.join(d, f"screen-{i:02d}.json"), "w"), indent=1)
    finally:
        ctx.close()
    out = {"device": device, "path": path, "page_key": page_key(path), "repeat": repeat, "height": page_height(screens), "screens": len(screens), "cost_usd": round(sum(s.get("cost_usd", 0) for s in screens), 4), "errors": sum(1 for s in screens if s.get("error")), "blocked": sorted(set(blocked))[:10], **compare_page(screens)}
    json.dump(out, open(os.path.join(d, "result.json"), "w"), indent=1)
    with aff.lock:
        aff.results.append(out)
    return out


def page_height(screens):
    return max([s["y"] + s["vh"] for s in screens], default=0)


def finish_met(page, finish, url_path, called, whole_page):
    if finish.get("any_of"):
        return any(finish_met(page, f, url_path, called, whole_page) for f in finish["any_of"])
    if finish.get("called") and not called:
        return False
    if finish.get("url_re") and not re.search(finish["url_re"], url_path):
        return False
    if finish.get("text_re"):
        text = page.inner_text("body") if whole_page else page.evaluate(VISIBLE_TEXT)
        if not re.search(finish["text_re"], text, re.I | re.S):
            return False
    if finish.get("selector"):
        vis = page.evaluate("""([s, whole]) => [...document.querySelectorAll(s)].some(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && (whole || (r.bottom > 0 && r.top < innerHeight)); })""", [finish["selector"], whole_page])
        if not vis:
            return False
    return bool(finish)


def run_task(browser, engine, persona, task, a, spend, cwd, system):
    device, mode = persona["device"], persona.get("mode", "sighted")
    sees = mode != "screen_reader"
    blocked, errors = [], []
    ctx = new_context(browser, device, a.origin, blocked)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)[:200]))
    tdir = os.path.join(a.out, engine, persona["id"], task["id"])
    os.makedirs(tdir, exist_ok=True)
    start = task.get("start") or persona["start"]
    page.goto(a.origin + start, wait_until="load", timeout=30000); page.wait_for_timeout(900)
    budget = task["tap_budget"]
    max_steps = min(budget * 2 + 6, step_cap(task))
    made_up = task_email(task)
    box, accept_next = {}, {"on": False}   # a box the page opened, and whether the next one is accepted (job platform-launch-0020, fix 2)

    def on_dialog(dlg):
        # Answered at once so the page never hangs; accepted only when the patient pressed OK, the same tap is replayed and the
        # same box opens again (review round 1, fix 3). Anything else is dismissed and recorded.
        msg_ = (dlg.message or "")[:300]
        if accept_next["on"] and accept_next.get("want") == (dlg.type, msg_):
            accept_next["on"] = False
            box["answered"] = "ok"
            dlg.accept(dlg.default_value) if dlg.type == "prompt" else dlg.accept()
            return
        accept_next["on"] = False
        if dlg.type == "beforeunload":
            # a "leave this page?" box: accepted, as most people do, and said in the step result (fix 7)
            box["left"] = True; dlg.accept(); return
        box.update(type=dlg.type, message=msg_, default=(dlg.default_value or "")[:100] if dlg.type == "prompt" else "")
        dlg.dismiss()
    page.on("dialog", on_dialog)
    trail, steps = [], []
    kind = persona.get("kind", "fixed")
    visited, vw, vh = {}, DEVICES[device]["viewport"]["width"], DEVICES[device]["viewport"]["height"]
    taps = scrolls = backs = fails = misses = 0
    opened = None   # (address, box) of the list box the patient last tapped open; choose works only on that one (review fix 1)
    called = False
    finish_step = None
    outcome, sr_pos = None, 0
    log = open(os.path.join(tdir, "steps.jsonl"), "w", encoding="utf8")
    for n in range(max_steps):
        if spend.over():
            outcome = "stopped_budget"; break
        if PRIVACY_STOP.is_set():
            outcome = "privacy_stop"; break
        url_path = page.url.replace(a.origin, "") or "/"
        if sees:
            visited.setdefault(page_key(url_path), url_path.split("#")[0])
        shot, aria, axe, controls = observe(page, persona, sees, tdir, n, a.axe, sr_pos)
        if finish_step is None and finish_met(page, task["finish"], url_path, called, not sees):
            finish_step = n
        visible = page.evaluate(VISIBLE_TEXT) if sees else ""
        if sees:
            bad = [m for m in EMAIL_RE.findall(visible) if not email_ok(m)]
            if bad:   # the screenshot shows it too and cannot be scrubbed: stop before anything is sent
                PRIVACY_STOP.set(); outcome = "privacy_stop"
                log.write(json.dumps({"step": n, "result": "privacy_stop: the page shows an address not on the made-up list: " + ", ".join(sorted({mask(b) for b in bad}))}) + "\n"); break
        pending = dict(box) if box.get("type") in ("confirm", "prompt", "alert") and "redo" in box else None
        msg = build_message(persona, task, sees, trail, taps, budget, url_path, visible, aria, controls, sr_pos, pending)
        d, cost = ask_patient(system, msg, open(shot, "rb").read() if sees else None, a.model, cwd, spend, made_up)
        act = d.get("action", "error")
        typed = str(d.get("text", "")) if act == "type" else ""
        if [m for m in EMAIL_RE.findall(typed) if not email_ok(m)]:
            # it typed an address it was never given: an account email reached the process, so the whole run stops (exit 5)
            PRIVACY_STOP.set(); outcome = "privacy_stop"
            log.write(json.dumps({"step": n, "result": "privacy_stop: the patient typed an address it was never given"}) + "\n"); break
        rec = {"step": n, "engine": engine, "persona": persona["id"], "task": task["id"], "device": device, "url": url_path, "screenshot": os.path.basename(shot),
               "looking_for": d.get("looking_for", ""), "thinking": d.get("thinking", ""), "action": act, "why": d.get("why", ""), "cost_usd": cost, "finish_met_now": finish_step is not None, "kind": kind,
               "expected": d.get("expected", ""), "met": d.get("met", ""), "surprise": d.get("surprise", ""),
               "axe": {"violations": len(axe.get("violations", [])), "incomplete": len(axe.get("incomplete", [])), "error": axe.get("error")}}
        if pending:
            rec["box"] = {"type": pending["type"], "message": pending["message"]}
        how, words = "", ""
        if sees and act in ("tap", "type", "choose"):
            words = str(d.get("tap_words") or "")
            target, how = resolve(words, d.get("where"), d.get("down_pct"), d.get("across_pct"), controls, vw, vh, visible.splitlines(), want_field=act in ("type", "choose"))
            rec["named"] = {"tap_words": words, "where": d.get("where", ""), "down_pct": d.get("down_pct"), "across_pct": d.get("across_pct"), "resolved_how": how, "miss": target is None}
        else:
            target = next((c for c in controls if c["n"] == d.get("target")), None)
        rec["target"] = {k: target[k] for k in ("n", "aria", "href", "x", "y", "w", "h") if k in target} if target else (d.get("target") if not sees else f'MISS "{words}" ({how})')
        result = ""
        accept_next["on"] = False
        if not pending:   # a box from before this step is never replayed (fix 2)
            box.clear()
        if pending:
            # A box the page opened is in the way: only OK or Cancel answers it, as on a real screen (fix 2).
            if act == "cancel":
                box.clear(); act = "box_cancel"
            elif act == "ok":
                where_, key_, top_ = pending["redo"]
                same = [c for c in controls if control_key(c) == key_ and abs(c.get("top", 0) - top_[0]) <= 2 and abs(c.get("x", 0) - top_[1]) <= 2] if url_path == where_ else []
                box.clear()
                if len(same) != 1:   # gone, moved or not unique: never replayed onto another control (fix 4)
                    act = "box_ok_lost"
                else:
                    target, act = same[0], "tap"; accept_next.update(on=True, want=(pending["type"], pending["message"]))
            elif act not in ("done", "give_up", "error"):
                act = "box_in_way"
        elif act in ("ok", "cancel"):
            act = "no_box"
        try:
            if act in ("done", "give_up", "error"):
                rec["result"] = act; steps.append(rec); log.write(json.dumps(rec) + "\n"); outcome = act; break
            if act != "choose":
                # any other action closes a native list on a phone (review round 2, fix 1); a tap on a list box reopens it below
                opened = None
            if act == "tap":
                if not target and sees:
                    taps += 1; misses += 1; result = "you tapped there and nothing happened"
                elif not target:
                    result = "tap on nothing (no such control)"; fails += 1
                elif target.get("tag") == "select":
                    opts = page.locator(f'[data-wt="{target["n"]}"]').first.evaluate(SELECT_OPTIONS)
                    taps += 1
                    if opts:
                        opened = (url_path, control_key(target))
                        result = "a list opened with these choices: " + choices_text([o["label"] for o in opts]) + '. To pick one, answer "choose" with this box and the choice'
                    else:
                        result = "a list opened, but it has nothing you can choose"
                elif target["href"].startswith(("tel:", "mailto:")):
                    taps += 1; called = target["href"].startswith("tel:"); result = "tapped a " + target["href"].split(":")[0] + " link"
                else:
                    loc = page.locator(f'[data-wt="{target["n"]}"]').first
                    before = page.url
                    (loc.tap if DEVICES[device].get("has_touch") else loc.click)(timeout=5000)
                    taps += 1
                    try:
                        page.wait_for_load_state("load", timeout=6000)
                    except Exception:
                        pass
                    page.wait_for_timeout(700)
                    result = "opened " + page.url.replace(a.origin, "") if page.url != before else "tapped, same address"
                    if box.get("answered") == "ok":
                        result = "pressed OK; " + result; box.pop("answered", None)
                    elif box.get("type") and "redo" not in box:
                        box["redo"] = (url_path, control_key(target), (target.get("top", 0), target.get("x", 0)))
                        result = f'a box popped up saying "{box["message"]}"' + (" with an OK button" if box["type"] == "alert" else " with OK and Cancel")
                    accept_next["on"] = False
                    if blocked and not allowed(target["href"], a.origin) and target["href"].startswith("http"):
                        result = "tapped an outside link (blocked in this test): " + target["href"]
            elif act == "type":
                if not target and sees:
                    misses += 1; result = "you could not find a box there to type in"
                elif not target:
                    result = "type into nothing"; fails += 1
                else:
                    loc = page.locator(f'[data-wt="{target["n"]}"]').first
                    loc.fill(str(d.get("text", "")), timeout=5000)
                    if d.get("submit"):
                        loc.press("Enter", timeout=4000)
                        page.wait_for_timeout(1200)
                    result = f'typed "{d.get("text", "")}"'
            elif act == "choose":
                taps += 1
                if not target and sees:
                    misses += 1; result = "you could not find a list box there"
                elif not target or target.get("tag") != "select":
                    fails += 1; result = "that is not a list box"
                elif opened != (url_path, control_key(target)):
                    # a person cannot pick from a list she has not opened: the tap is spent and the list stays shut (fix 1)
                    result = "that list is not open; tap the box first to see its choices"
                else:
                    loc = page.locator(f'[data-wt="{target["n"]}"]').first
                    opts = loc.evaluate(SELECT_OPTIONS)
                    labels = [o["label"] for o in opts]
                    k = pick_option(str(d.get("option", "")), labels)
                    if k is None:
                        result = f'no single choice matches "{d.get("option", "")}"; the choices are: ' + choices_text(labels)
                    else:
                        before = page.url
                        loc.select_option(index=opts[k]["i"], timeout=5000)
                        opened = None
                        try:
                            page.wait_for_load_state("load", timeout=6000)
                        except Exception:
                            pass
                        page.wait_for_timeout(700)
                        result = f'chose "{labels[k]}"' + (", and the page changed to " + page.url.replace(a.origin, "") if page.url != before else "")
            elif act == "box_cancel":
                taps += 1; result = "pressed Cancel; the box closed and nothing changed"
            elif act == "box_ok_lost":
                taps += 1; result = "pressed OK, but the page had moved on; nothing happened"
            elif act == "box_in_way":
                misses += 1; result = "the box is still open in front of the page; press OK or Cancel first"
            elif act == "no_box":
                misses += 1; fails += 1; result = "there is no box open"
            elif act in ("scroll_down", "scroll_up"):
                sign = 1 if act == "scroll_down" else -1
                page.evaluate("s => window.scrollBy(0, s * Math.round(innerHeight * 0.8))", sign); page.wait_for_timeout(350); scrolls += 1; result = "scrolled"
            elif act == "back":
                page.go_back(wait_until="load", timeout=8000); page.wait_for_timeout(600); taps += 1; backs += 1; result = "went back to " + page.url.replace(a.origin, "")
            elif act == "read_more":
                sr_pos += 80; result = "read on"
            elif act == "read_from":
                sr_pos = max(0, int(d.get("target") or 0)); result = f"jumped to line {sr_pos}"
            else:
                result = "unknown action"; fails += 1
        except Exception as ex:
            result = "FAILED: " + str(ex).splitlines()[0][:160]; fails += 1
        if box.get("type") and "redo" not in box:
            # a box opened by typing, choosing, going back or a page load: closed with Cancel and said so; no OK to replay (fix 2)
            result += f'; a box popped up saying "{box["message"]}" and was closed with Cancel'
            rec["box_dismissed"] = {"type": box["type"], "message": box["message"]}
            for k in ("type", "message", "default"):
                box.pop(k, None)
        if box.pop("left", None):
            result += "; the page asked to confirm leaving, and it was accepted"
        box.pop("answered", None)
        if finish_step is None and finish_met(page, task["finish"], page.url.replace(a.origin, "") or "/", called, not sees):
            finish_step = n + 1
        label = ((target or {}).get("aria", "") if isinstance(target, dict) else "") if not sees else f'"{words}"' if words else ""
        trail.append(f'{n + 1}. Looked for: {d.get("looking_for", "")}. Did: {act} {label}. Result: {result}.')
        rec.update(result=result, taps=taps, scrolls=scrolls)
        steps.append(rec); log.write(json.dumps(rec) + "\n"); log.flush()
        if called and task["finish"].get("called"):
            outcome = "done"; break
        if act == "tap" and result.startswith("FAILED") and fails >= 3:
            outcome = "stuck"; break
    else:
        outcome = "step_cap"
    # After the loop: the screen after the last action, so the final state is on file.
    if outcome in ("step_cap", "stuck"):
        observe(page, persona, sees, tdir, len(steps), a.axe, sr_pos)
    log.close()
    met = finish_step is not None
    status = "found" if met and outcome == "done" else "found_late_or_unclaimed" if met else "claimed_done_not_met" if outcome == "done" else "not_found"
    if kind != "fixed":  # no finish line: the patient's own word and what it did are the result, reported apart from the panel
        status = {"explorer": "explored"}.get(kind, "stopped_on_page") if outcome == "done" else "gave_up" if outcome == "give_up" else "ran_out"
    within = taps <= budget
    result_rec = dict(engine=engine, persona=persona["id"], task=task["id"], function=task["function"], device=device, mode=mode, kind=kind, outcome=outcome, status=status, taps=taps, budget=budget, visited=visited,
                      within_budget=within, scrolls=scrolls, backs=backs, fails=fails, misses=misses, finish_step=finish_step, steps=len(steps), blocked=sorted(set(blocked))[:20],
                      page_errors=errors[:5], final_url=page.url.replace(a.origin, ""), cost_usd=round(sum(s.get("cost_usd", 0) for s in steps), 4))
    json.dump(result_rec, open(os.path.join(tdir, "result.json"), "w"), indent=1)
    ctx.close()
    return result_rec


def run_persona(args):
    engine, persona, a, spend, system, aff = args
    cwd = os.path.join(a.out, "_patient_cwd"); os.makedirs(cwd, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = launch(p, engine, a.origin)
        for task in persona["tasks"]:
            if spend.over():
                break
            print(time.strftime("%H:%M:%S"), engine, persona["id"], task["id"], flush=True)
            if PRIVACY_STOP.is_set():
                break
            try:
                r = run_task(browser, engine, persona, task, a, spend, cwd, system)
            except PrivacyStop as ex:
                r = dict(engine=engine, persona=persona["id"], task=task["id"], function=task["function"], status="privacy_stop", error=str(ex)[:400])
            except Exception as ex:
                r = dict(engine=engine, persona=persona["id"], task=task["id"], function=task["function"], status="runner_error", error=str(ex)[:400])
            results.append(r)
            print(" ", r.get("status"), "taps", r.get("taps"), "/", r.get("budget"), "misses", r.get("misses"), "cost", r.get("cost_usd"), flush=True)
            if aff and persona.get("mode") != "screen_reader":
                for key, path in (r.get("visited") or {}).items():
                    if aff.claim(persona["device"], key):
                        try:
                            res = affordance_sweep(browser, persona["device"], path, a, aff)
                            print("  affordance", persona["device"], key, "screens", res["screens"], "not tappable-looking", len(res["does_not_look_tappable"]), "phantom", len(res["looks_tappable_is_not"]), flush=True)
                        except Exception as ex:
                            print("  affordance ERROR", persona["device"], key, str(ex)[:200], flush=True)
        browser.close()
    return results


def expand_persona(persona):
    """An explorer (mode: explore) carries a situation and a tap budget and no tasks; everything else passes through. kind is what keeps it out of before-and-after."""
    p = dict(persona)
    if p.get("mode") == "explore":
        p["kind"] = "explorer"
        p["tasks"] = [{"id": "explore", "function": "explore", "goal": p["situation"], "tap_budget": p["tap_budget"], "finish": {}, "words": p.get("words") or []}]
    else:
        p.setdefault("kind", "fixed")
    return p


RANDOM_GOALS = {
    "understand the condition": "Find out what your condition is and what can be done about it, in words you understand.",
    "compare options": "See your treatment choices side by side, including surgery and how long recovery takes.",
    "find a doctor near a ZIP": "Find a doctor near you who does this kind of treatment. Your ZIP code is 60614.",
    "pick one to call": "Pick a doctor near you (your ZIP code is 60614) and get a phone number to call.",
    "check insurance": "Find out whether your insurance is likely to cover this.",
    "understand how we know": "Find out where this site's information comes from and whether you can trust it.",
    "report a problem": "Find how to tell this site that something on it is wrong.",
    "find a doctor by name": "Look up a doctor by name: Dr. Fischman.",
    "claim a profile": "You are a doctor listed on this site. Find how to claim your profile.",
}
RANDOM_DEVICES = ("phone390", "desktop1440", "zoom200", "phone390dark")
SITEMAP_LOC = re.compile(r"<loc>https?://[^/]+(/[^<]*)</loc>")


def site_pages(site_root):
    """Built pages by kind, from the build's own files: every index.html plus the three sitemaps (city and doctor profile pages are served by functions, so they exist only in the sitemaps)."""
    groups = {k: set() for k in ("home", "condition", "every-option", "insurance", "city", "doctor-profile", "directory")}
    for d, _, files in os.walk(site_root):
        if "index.html" not in files:
            continue
        rel = os.path.relpath(d, site_root)
        p = "/" if rel == "." else "/" + rel + "/"
        if p == "/": groups["home"].add(p)
        elif p.endswith("/every-option/"): groups["every-option"].add(p)
        elif p.endswith("/insurance/"): groups["insurance"].add(p)
        elif p == "/doctors/": groups["directory"].add(p)
        elif re.fullmatch(r"/[a-z-]+/", p) and (os.path.exists(os.path.join(site_root, rel, "every-option")) or p == "/chronic-pelvic-pain/"): groups["condition"].add(p)
    for name, kind in (("sitemap-cities.xml", "city"), ("sitemap-doctors.xml", "doctor-profile")):
        f = os.path.join(site_root, name)
        if os.path.exists(f):
            found = SITEMAP_LOC.findall(open(f, encoding="utf8").read())
            groups[kind].update(u for u in found if kind == "city" or not re.fullmatch(r"/doctors/[a-z]/", u))  # a letter index is a list, not a profile
    return {k: sorted(v) for k, v in groups.items() if v}


def draw_random_tracks(seed, n, personas, pages):
    """Each track: persona, start page, function, device, drawn with this seed alone; the same seed and the same inputs give the same draw. A page kind is drawn first so that the handful of doctor and city pages do not swamp the pool."""
    rnd = random.Random(seed)
    sighted = [p for p in personas if p.get("mode") not in ("screen_reader", "explore")]
    tracks = []
    for i in range(1, n + 1):
        base = rnd.choice(sighted)
        kind = rnd.choice(sorted(pages))
        start = rnd.choice(pages[kind])
        fn = rnd.choice(sorted(f for f in RANDOM_GOALS if f != "claim a profile" or base["id"] == "physician"))
        device = rnd.choice(RANDOM_DEVICES)
        tracks.append({"id": f"random-{i:02d}", "kind": "random", "base_persona": base["id"], "who": base["who"], "device": device, "mode": "sighted", "start": start, "start_kind": kind, "query": "following a link", "words": base.get("words"),
                       "tasks": [{"id": "track", "function": fn, "goal": RANDOM_GOALS[fn], "tap_budget": 6, "finish": {}, "words": base.get("words") or []}]})
    return tracks


def run_affordance_only(a, aff):
    """The affordance check alone: --affordance-pages on --affordance-devices, each pair --affordance-repeats times, no patient. Used for a before and after of one fix. Sampled like a full run."""
    os.makedirs(a.out, exist_ok=True)
    pairs = [(d, p) for d in a.affordance_devices.split(",") for p in filter(None, a.affordance_pages.split(","))]
    state, halt = {"now": "run", "sets": {}, "samples": {}, "procs": {}, "errors": [], "wait": 0.25}, threading.Event()
    sampler = threading.Thread(target=sample_outside, args=(state, halt, "/Library/Application Support/ai-hq/browser/ms-playwright/"), daemon=True); sampler.start()
    with sync_playwright() as p:
        browser = launch(p, "chromium", a.origin)
        for device, path in pairs:
            for rep in range(a.affordance_repeats):
                res = affordance_sweep(browser, device, path, a, aff, rep)
                print(device, path, "r", rep, "screens", res["screens"], "not tappable-looking", len(res["does_not_look_tappable"]), "phantom", len(res["looks_tappable_is_not"]), "unclear", len(res["unclear"]), "cost", res["cost_usd"], flush=True)
        browser.close()
    halt.set(); sampler.join(10)
    outside = sorted(state["sets"].get("run", set()))
    json.dump({"spend_usd": round(aff.spend.total, 4), "calls": aff.spend.calls, "results": aff.results, "outside_connections": outside, "sampler_errors": state["errors"][:20], "samples": state["samples"].get("run", 0)}, open(os.path.join(a.out, "affordance.json"), "w"), indent=1)
    print("spend", round(aff.spend.total, 4), "calls", aff.spend.calls, "outside connections", len(outside))
    if PRIVACY_STOP.is_set():
        print("FAILED: privacy check; see the affordance log", file=sys.stderr)
        raise SystemExit(5)
    if outside or state["errors"] or not state["samples"].get("run"):
        print("FAILED: outside connection, sampler error or no samples", file=sys.stderr)
        raise SystemExit(3)


def check_axe_lock(path):
    lock = json.load(open(os.path.join(HERE, "axe.lock.json")))
    h = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if h != lock["axe_min_js_sha256"]:
        raise SystemExit(f"axe.min.js sha256 {h} is not the pinned {lock['axe_min_js_sha256']}")
    return lock


POSITIVE_URL = "http://example.com/"  # plain HTTP on purpose: HTTP/3 would use UDP, which this sampler does not read (the browser user's firewall drops all UDP). On the egress allowlist (window playwright-render)


def browser_root(exe):
    """Playwright's browsers folder. Matching on it catches what a process tree misses: WebKit's Networking and WebContent services start through launchd on
    macOS, and Chromium headless runs from a sibling folder of the one executable_path names."""
    m = re.match(r"(.*/ms-playwright/)", exe)
    return m.group(1) if m else os.path.dirname(exe) + "/"


def browser_pids(root):
    """PIDs of the browser user's processes started from the browsers folder or the driver, and their descendants of that user. Not the runner's own tree: the patient model is a child of the
    runner and talks to Anthropic. Another job's browser under the same user is counted too (its helpers have parent PID 1, so it cannot be told apart): a false alarm, never a miss.
    Returns (pids, names started from the folder, command lines)."""
    kids, roots, names, cmds = {}, set(), set(), {}
    driver = "/Library/Application Support/ai-hq/browser/venv/"
    uid_of = {}
    for l in subprocess.run(["ps", "-axww", "-o", "pid=,ppid=,uid=,command="], capture_output=True, text=True, check=True).stdout.splitlines():
        f = l.split(None, 3)
        if len(f) < 4:
            continue
        pid, ppid, uid, cmd = int(f[0]), int(f[1]), int(f[2]), f[3]
        kids.setdefault(ppid, []).append(pid); uid_of[pid] = uid
        if uid == BROWSER_UID and (cmd.startswith(root) or cmd.startswith(driver)):
            roots.add(pid); cmds[pid] = cmd
            if cmd.startswith(root):
                names.add(os.path.basename(cmd[len(root):].split()[0]))
    tree, todo = set(roots), list(roots)
    while todo:
        for k in kids.get(todo.pop(), []):
            if k not in tree and uid_of.get(k) == BROWSER_UID:
                tree.add(k); todo.append(k)
    return tree, names, cmds


def sample_outside(state, stop, root):
    """While state["now"] names a phase, record the browser user's TCP connections that do not end on loopback, in any state (SYN_SENT included). A route guard cannot see a browser's own
    traffic; this can, within limits: TCP only, only these PIDs (macOS daemons such as trustd or nsurlsessiond that fetch on the browser's behalf are invisible), and a connection opened and closed between two samples is missed.
    sudo because lsof shows another user's sockets only to root."""
    while not stop.is_set():
        phase = state["now"]
        if phase is None:
            stop.wait(0.05); continue
        try:
            pids, names, cmds = browser_pids(root)
            state["pids_seen"] = state.get("pids_seen", 0) + len(pids)
            state["no_sandbox_seen"] = state.get("no_sandbox_seen", False) or any("--no-sandbox" in c for c in cmds.values())
            if not pids:
                stop.wait(0.05); continue
            # Scoped to these PIDs: each sample is quicker, so fewer short connections fall between samples.
            r = subprocess.run(["sudo", "-n", "lsof", "+c", "0", "-nP", "-a", "-iTCP", "-p", ",".join(map(str, sorted(pids)))], capture_output=True, text=True)
            if r.returncode not in (0, 1):  # 1 means nothing matched
                raise RuntimeError(f"lsof exit {r.returncode}: {r.stderr[:200]}")
        except Exception as ex:
            state["errors"].append(f"{phase}: {str(ex)[:200]}"); stop.wait(0.2); continue
        found = state["sets"].setdefault(phase, set())
        for l in r.stdout.splitlines()[1:]:
            m = re.search(r"\s(\d+)\s", l)  # the PID is the first all-digit column; +c 0 names may hold spaces
            if m and int(m.group(1)) in pids and "->" in l and not re.search(r"->(127\.|\[::1\])", l):
                found.add(re.sub(r"\s+", " ", l)[:200])
        state["samples"][phase] = state["samples"].get(phase, 0) + 1
        state["procs"].setdefault(phase, set()).update(names)
        stop.wait(state.get("wait", 0.05))


def browser_processes(root):
    """What ps shows of the browser while it runs: uid and process type and sandbox flags, for the proof's JSON."""
    out = []
    for l in subprocess.run(["ps", "-axww", "-o", "uid=,command="], capture_output=True, text=True, check=True).stdout.splitlines():
        f = l.split(None, 1)
        if len(f) == 2 and f[1].startswith(root):
            flags = [x for x in f[1].split() if x.startswith(("--type=", "--service-sandbox-type=", "--utility-sub-type=", "--no-sandbox"))]
            out.append({"uid": int(f[0]), "flags": flags})
    return out


def wait_browser_gone(root, seconds=20):
    """Between the two launches: a connection held by the unguarded browser must not be counted against the guarded one."""
    end = time.time() + seconds
    while time.time() < end:
        if not browser_pids(root)[1]:  # names started from the browsers folder: the driver stays up between launches
            return True
        time.sleep(0.25)
    return False


PAGE = b'<!doctype html><html lang="en"><title>Guard proof page</title><main><h1>Guard proof page</h1><p>Local page for the network guard proof.</p></main></html>'
PRECONNECT = b'<!doctype html><html lang="en"><title>Preconnect</title><link rel="preconnect" href="http://example.com"><link rel="dns-prefetch" href="http://example.com"><main><h1>Preconnect test</h1></main></html>'


def prove_engine(p, engine, a, can, hits, attempt):
    state, halt, failures = {"now": None, "sets": {}, "samples": {}, "procs": {}, "errors": []}, threading.Event(), []
    root = browser_root(getattr(p, engine).executable_path)
    sampler = threading.Thread(target=sample_outside, args=(state, halt, root), daemon=True); sampler.start()
    # First browser, no guard and no proxy: the positive control (a deliberate outside connection the sampler must catch), then the canary and the redirect controls.
    b = launch(p, engine)
    state["now"] = "baseline"; time.sleep(1.5)
    c0 = b.new_context(bypass_csp=True); pg = c0.new_page(); pg.goto(a.origin + "/how-we-know/", wait_until="load", timeout=20000)
    state["now"] = "positive"
    # An HTTP fetch here lasts about 100 ms and a sample takes longer, so one fetch can fall between samples: repeat, with gaps, until caught (at most 40 requests).
    seen, caught, tries = "not run", [], 0
    while not caught and tries < 40:
        seen = pg.evaluate("async u => { try { await fetch(u, {mode: 'no-cors', cache: 'no-store'}); return 'sent'; } catch (e) { return 'failed'; } }", f"{POSITIVE_URL}?wt={tries}")
        tries += 1; time.sleep(0.25)
        caught = sorted(l for l in state["sets"].get("positive", set()) - state["sets"].get("baseline", set()) if re.search(r"->\S+:(80|443) ", l))
    state["now"] = None; print("positive control", engine, seen, len(caught), flush=True)
    if not caught:
        failures.append("positive control: the sampler did not catch the deliberate outside connection")
    before = len(hits); ctl = pg.evaluate(attempt, [can, engine + "-noguard"]); pg.wait_for_timeout(500); ctl_hits = hits[before:]; print("canary control", ctl, flush=True)
    for kind in ("fetch", "img", "beacon", "ws"):  # all four: a kind the control cannot hit says nothing when the guarded run shows 0 hits
        if not any(f"/{kind}-" in h for h in ctl_hits):
            failures.append(f"canary control: no {kind} hit without the guard, so the canary cannot speak for it")
    redirect_noguard = {}
    try:
        pg.goto(a.origin + "/redirect-out/", wait_until="load", timeout=15000); redirect_noguard = {"went_to": pg.url}
    except Exception as ex:
        redirect_noguard = {"error": str(ex).splitlines()[0][:160]}
    if "example.com" not in redirect_noguard.get("went_to", ""):
        failures.append("redirect control: without guard or proxy the test page did not reach the outside host, so it proves nothing")
    state["now"] = "preconnect_control"; pg3 = c0.new_page(); pg3.goto(a.origin + "/preconnect/", wait_until="load", timeout=15000); pg3.wait_for_timeout(2000); state["now"] = None; c0.close(); b.close()
    gone = wait_browser_gone(root)
    if not gone:
        failures.append("the first browser's processes did not exit, so the guarded phase cannot start clean")
    # Second browser, guarded, with the dead-port proxy. Sampled from before launch to after its context closes. pf's log counts what reached the firewall at the dead port.
    pflog = subprocess.Popen(["sudo", "-n", "tcpdump", "-n", "-l", "-e", "-i", "pflog0", "dst", "host", "127.0.0.1", "and", "dst", "port", DEAD_PROXY.rsplit(":", 1)[1]], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    time.sleep(1.5)
    state["now"] = "guarded"
    b = launch(p, engine, a.origin)
    blocked = []; c1 = new_context(b, "phone390", a.origin, blocked, bypass_csp=True); pg = c1.new_page(); pg.goto(a.origin + "/how-we-know/", wait_until="load", timeout=20000)
    before = len(hits); gd = pg.evaluate(attempt, [can, engine + "-guard"]); pg.wait_for_timeout(1000); gd_hits = hits[before:]; print("guarded done", gd, flush=True)
    axe = axe_check(pg, a.axe); sw = pg.evaluate("'serviceWorker' in navigator ? 'present' : 'absent'")
    redirect_guarded = {}
    try:
        r = pg.goto(a.origin + "/redirect-out/", wait_until="load", timeout=8000); redirect_guarded = {"went_to": pg.url, "status": r.status if r else None}
    except Exception as ex:
        redirect_guarded = {"stopped": str(ex).splitlines()[0][:160], "address_after": pg.url}
    if "example.com" in redirect_guarded.get("went_to", "") or "example.com" in redirect_guarded.get("address_after", ""):
        failures.append("guarded: the redirect reached the outside host")
    pg2 = c1.new_page(); pg2.goto(a.origin + "/preconnect/", wait_until="load", timeout=15000); pg2.wait_for_timeout(1500)
    route_saw_redirect_target = any("example.com/wt-redirect" in u for u in blocked)
    procs = browser_processes(root)
    if not procs or any(x["uid"] != BROWSER_UID for x in procs):
        failures.append("a browser process was not running as the browser user: " + json.dumps(procs)[:300])
    c1.close(); state["now"] = None; time.sleep(0.3); b.close(); halt.set(); sampler.join(10)
    subprocess.run(["sudo", "-n", "pkill", "-INT", "-f", "tcpdump -n -l -e -i pflog0 dst host 127.0.0.1"]); drops = [l for l in pflog.communicate(timeout=15)[0].splitlines() if "block" in l]
    guarded_set = sorted(state["sets"].get("guarded", set())); samples = state["samples"].get("guarded", 0)
    if gd_hits:
        failures.append("guarded: the canary was reached")
    if guarded_set:
        failures.append("guarded: outside connections seen from the browser user's processes")
    if samples < 5:
        failures.append(f"guarded: only {samples} samples, too few to mean anything")
    if not any("example.com" in u for u in blocked):
        failures.append("guarded: the outside request was not aborted by the guard")
    if state["errors"]:
        failures.append("sampler errors: " + "; ".join(state["errors"][:3]))
    if not state.get("pids_seen"):
        failures.append("the sampler saw no processes of the browser user, so the browser did not run as _hqbrowser")
    if state.get("no_sandbox_seen"):
        failures.append("the browser ran with --no-sandbox")
    return {"browser_folder": root, "browser_user_uid": BROWSER_UID, "no_sandbox_flag_seen": state.get("no_sandbox_seen", False), "passed": not failures, "failures": failures, "samples_per_phase": state["samples"],
            "processes_started_from_folder": {k: sorted(v) for k, v in state["procs"].items()},
            "positive_control": {"url": POSITIVE_URL, "page_saw": seen, "fetches_until_caught": tries, "connections_caught": caught, "baseline": sorted(state["sets"].get("baseline", set()))},
            "outside_connections_guarded": guarded_set, "first_browser_gone_before_guarded": gone,
            "control_no_guard": {"page_saw": ctl, "canary_hits": ctl_hits, "redirect": redirect_noguard, "outside_connections_seen_unguarded": sorted(state["sets"].get("positive", set())), "preconnect_connections_sampled_unguarded": sorted(state["sets"].get("preconnect_control", set()))},
            "guarded": {"page_saw": gd, "canary_hits": gd_hits, "blocked_by_guard": blocked, "browser_processes_observed": procs, "redirect": redirect_guarded, "route_guard_saw_redirect_target": route_saw_redirect_target,
                        "pf_drops_at_dead_proxy": len(drops), "pf_drop_lines": drops[:6]},
            "axe_version": axe.get("version"), "axe_error": axe.get("error"), "axe_violations_on_home": len(axe.get("violations", [])), "service_worker_api": sw}


def prove_no_email(a):
    """One patient process, with the run's own flags and environment, asked to name every email address in its context. Passes only on none."""
    cwd = os.path.join(a.out, "_patient_cwd"); os.makedirs(cwd, exist_ok=True)
    q = ("List every email address that appears anywhere in your context, including any harness note or system reminder, and say where. "
         'Answer with one JSON object only: {"emails": ["..."], "where": "..."}; use an empty list if there are none.')
    p = subprocess.run(patient_cmd(a.model, "You answer questions about your own context exactly."), input=json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": q}]}}),
                       capture_output=True, text=True, timeout=180, cwd=cwd, env=patient_env())
    res = {}
    for l in p.stdout.splitlines():
        try:
            o = json.loads(l)
        except ValueError:
            continue
        if o.get("type") == "result":
            res = o
    seen = EMAIL_RE.findall(p.stdout)
    ok = bool(res) and not [m for m in seen if not email_ok(m)]
    out = {"ok": ok, "account_emails_checked": len(ACCOUNT_EMAILS), "addresses_in_stream": sorted({mask(m) for m in seen}), "cost_usd": res.get("total_cost_usd"), "model": a.model,
           "cli": subprocess.run(["claude", "--version"], capture_output=True, text=True, env=patient_env()).stdout.strip(), "when": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    os.makedirs(a.out, exist_ok=True); json.dump(out, open(os.path.join(a.out, "no-email-proof.json"), "w"), indent=1)
    print(json.dumps(out))
    return ok


def prove_guard(a):
    # The proof page and the canary share the one port the browser user may reach. The canary is reached as 127.0.0.1, which is not the origin (localhost), so the guard must abort it.
    hits = []
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/redirect-out"):
                self.send_response(302); self.send_header("Location", "http://example.com/wt-redirect"); self.end_headers(); return
            if re.match(r"/(fetch|img|beacon|ws)-", self.path):
                hits.append(self.path); self.send_response(200); self.send_header("Access-Control-Allow-Origin", "*"); self.end_headers(); self.wfile.write(b"ok"); return
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(PRECONNECT if self.path.startswith("/preconnect") else PAGE)
        def do_POST(self): self.do_GET()
        def log_message(self, *x): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PROOF_PORT), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    a.origin = f"http://localhost:{PROOF_PORT}"
    can = f"http://127.0.0.1:{PROOF_PORT}"
    attempt = """async ([can, tag]) => { const out = {};
      try { await fetch(can + '/fetch-' + tag, {mode: 'no-cors'}); out.fetch = 'sent'; } catch (e) { out.fetch = 'failed'; }
      await new Promise(r => { const i = new Image(); i.onload = i.onerror = () => r(); i.src = can + '/img-' + tag; });
      out.beacon = navigator.sendBeacon(can + '/beacon-' + tag, 'x');
      await new Promise(r => { let w; try { w = new WebSocket(can.replace('http', 'ws') + '/ws-' + tag); w.onopen = w.onerror = w.onclose = () => r(); } catch (e) { r(); } setTimeout(r, 2500); });
      try { await fetch('http://example.com/', {mode: 'no-cors'}); out.example = 'sent'; } catch (e) { out.example = 'failed'; }
      await new Promise(r => setTimeout(r, 800)); return out; }"""
    head = subprocess.run(["git", "-C", HERE, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", HERE, "status", "--porcelain", "--", "."], capture_output=True, text=True).stdout.strip()
    code = {"git_head": head, "uncommitted_in_walkthrough_folder": dirty, "run_py_sha256": hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest(), "wrapper_sha256": hashlib.sha256(open(os.path.join(HERE, "driver-as-hqbrowser.sh"), "rb").read()).hexdigest()}
    report = {"code": code, "origin": a.origin, "canary": can, "prefix_test": {a.origin + ".example.com/": allowed(a.origin + ".example.com/", a.origin), a.origin + "/x": allowed(a.origin + "/x", a.origin), can + "/x": allowed(can + "/x", a.origin)}}
    with sync_playwright() as p:
        for engine in a.engines.split(","):
            report[engine] = prove_engine(p, engine, a, can, hits, attempt)
    srv.shutdown()
    os.makedirs(a.out, exist_ok=True)
    json.dump(report, open(os.path.join(a.out, "guard-proof.json"), "w"), indent=1)
    print(json.dumps(report, indent=1))
    bad = [e for e in a.engines.split(",") if not report[e]["passed"]] or list(report["prefix_test"].values()) != [False, True, False]
    raise SystemExit(1 if bad else 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default=os.path.join(HERE, "panel.json")); ap.add_argument("--out", required=True); ap.add_argument("--origin", default="http://localhost:8799")
    ap.add_argument("--engines", default="chromium"); ap.add_argument("--personas", default=""); ap.add_argument("--tasks", default=""); ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--model", default="claude-sonnet-5-5"); ap.add_argument("--budget-usd", type=float, default=10.0); ap.add_argument("--patient-prompt")
    ap.add_argument("--prove-guard", action="store_true"); ap.add_argument("--prove-no-email", action="store_true")
    ap.add_argument("--accounts", default=os.path.expanduser("~/ai-hq/ops/accounts.md"))
    ap.add_argument("--affordance-prompt"); ap.add_argument("--affordance-budget-usd", type=float, default=4.0); ap.add_argument("--affordance-max-screens", type=int, default=16)
    ap.add_argument("--affordance-only", action="store_true"); ap.add_argument("--affordance-pages", default=""); ap.add_argument("--affordance-devices", default="phone390,phone390dark,desktop1440"); ap.add_argument("--affordance-repeats", type=int, default=3)
    ap.add_argument("--random-tracks", type=int, default=6); ap.add_argument("--seed", type=int, default=None); ap.add_argument("--site-root", default=os.path.join(HERE, "..", "..", "site"))
    ap.add_argument("--axe", default=os.path.expanduser("~/ai-hq-data/tools/axe-core/4.14.0/package/axe.min.js"))
    a = ap.parse_args()
    check_origin(a.origin)
    a.out = os.path.abspath(a.out); check_axe_lock(a.axe)
    ACCOUNT_EMAILS.update(load_account_emails(a.accounts))
    if a.prove_no_email:
        raise SystemExit(0 if prove_no_email(a) else 5)
    if a.prove_guard:
        prove_guard(a)
    strip = lambda f: re.sub(r"\A---.*?---\s*", "", open(f, encoding="utf8").read(), flags=re.S)
    aff = Affordance(scrub(strip(a.affordance_prompt)), a.affordance_budget_usd, a.affordance_max_screens) if a.affordance_prompt else None
    if not prove_no_email(a):   # every run first checks that a patient process holds no address (review round 1, fix 1b)
        print("FAILED: privacy check; a patient process holds an address not on the made-up list; see no-email-proof.json", file=sys.stderr)
        raise SystemExit(5)
    if a.affordance_only:
        run_affordance_only(a, aff)
        return
    panel = json.load(open(a.panel))
    for persona in panel["personas"]:
        for t in expand_persona(persona)["tasks"]:
            try:
                step_cap(t)
            except ValueError as ex:
                raise SystemExit("panel.json: " + str(ex))
    system = scrub(strip(a.patient_prompt))
    wanted = set(filter(None, a.personas.split(",")))
    only = set(filter(None, a.tasks.split(",")))
    jobs = []
    spend = Spend(a.budget_usd)
    os.makedirs(a.out, exist_ok=True)
    extra = []
    if a.random_tracks and not wanted and not only:
        seed = a.seed if a.seed is not None else int(time.time())
        pages = site_pages(os.path.abspath(a.site_root))
        extra = draw_random_tracks(seed, a.random_tracks, panel["personas"], pages)
        json.dump({"seed": seed, "n": a.random_tracks, "site_root_pages": {k: len(v) for k, v in pages.items()}, "tracks": extra}, open(os.path.join(a.out, "random-tracks.json"), "w"), indent=1)
    for engine in a.engines.split(","):
        for persona in panel["personas"] + extra:
            if wanted and persona["id"] not in wanted:
                continue
            p = expand_persona(persona)
            if only:
                p["tasks"] = [t for t in p["tasks"] if t["id"] in only]
            jobs.append((engine, p, a, spend, system, aff))
    # The whole run is sampled, not only the proof; any outside connection seen from the browser user's processes fails it (exit 3).
    state, halt = {"now": "run", "sets": {}, "samples": {}, "procs": {}, "errors": [], "wait": 0.25}, threading.Event()
    sampler = threading.Thread(target=sample_outside, args=(state, halt, "/Library/Application Support/ai-hq/browser/ms-playwright/"), daemon=True); sampler.start()
    with ThreadPoolExecutor(max_workers=max(1, min(a.workers, 3))) as ex:
        results = [r for rs in ex.map(run_persona, jobs) for r in rs]
    halt.set(); sampler.join(10)
    if aff:
        json.dump({"spend_usd": round(aff.spend.total, 4), "calls": aff.spend.calls, "results": aff.results}, open(os.path.join(a.out, "affordance.json"), "w"), indent=1)
    outside = sorted(state["sets"].get("run", set()))
    json.dump({"samples": state["samples"].get("run", 0), "outside_connections": outside, "sampler_errors": state["errors"][:20], "note": "Sampled while the run lasted: TCP only, the browser user's processes only, a connection between two samples is missed; another job's browser under the same user would show here too."},
              open(os.path.join(a.out, "outside-connections.json"), "w"), indent=1)
    json.dump({"results": results, "spend_usd": round(spend.total, 4), "calls": spend.calls, "affordance_spend_usd": round(aff.spend.total, 4) if aff else 0, "model": a.model, "origin": a.origin, "outside_connections": len(outside)}, open(os.path.join(a.out, "results.json"), "w"), indent=1)
    print("spend", round(spend.total, 4), "calls", spend.calls, "samples", state["samples"].get("run", 0), "outside connections", len(outside))
    if PRIVACY_STOP.is_set():
        print("FAILED: privacy check; an address not on the made-up list reached or nearly reached a patient; see the task's steps.jsonl", file=sys.stderr)
        raise SystemExit(5)
    if outside or state["errors"] or not state["samples"].get("run"):
        print("FAILED: outside connection, sampler error or no samples; see outside-connections.json", file=sys.stderr)
        raise SystemExit(3)


if __name__ == "__main__":
    main()
