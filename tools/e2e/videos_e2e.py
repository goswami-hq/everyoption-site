#!/usr/bin/env python3
"""Videos in a real browser (ai-hq job platform-web-design-0019), on the local build:
- no request leaves the local origin before a tap (home and /videos/, 390 and 1440, light and dark);
- a tap swaps the still for the youtube-nocookie.com player in the same box (same size) and nothing else moves;
- layout shift on load (CLS from the browser's layout-shift entries) stays under 0.01 on both pages;
- the words fold opens; the header icons have names.
YouTube itself is never reached: requests to it are recorded, then aborted.

  node tools/dev-server.mjs 8797 &
  PLAYWRIGHT_BROWSERS_PATH="/Library/Application Support/ai-hq/browser/ms-playwright" \
    "/Library/Application Support/ai-hq/browser/venv/bin/python" -I tools/e2e/videos_e2e.py [--origin http://localhost:8797]
Skips the tap checks when the build shows no film (then /videos/ must not exist). Exits non-zero on any failure.
"""
import argparse, sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

n = fails = 0
CLS_JS = """() => new Promise(r => { let s = 0; try { new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) s += e.value; })
  .observe({ type: 'layout-shift', buffered: true }); } catch (e) {} setTimeout(() => r(s), 800); })"""


def check(name, ok, detail=""):
    global n, fails
    n += 1
    if not ok:
        fails += 1
        print("FAIL", name, detail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--origin", default="http://localhost:8797")
    a = ap.parse_args()
    o = urlsplit(a.origin)
    if o.scheme != "http" or o.hostname not in ("localhost", "127.0.0.1"):
        sys.exit("local http origin only")
    with sync_playwright() as p:
        b = p.chromium.launch()
        for w, h, scheme in ((390, 844, "light"), (1440, 900, "light"), (390, 844, "dark")):
            ctx = b.new_context(viewport={"width": w, "height": h}, color_scheme=scheme)
            outside = []

            def route(rt):
                u = urlsplit(rt.request.url)
                if u.hostname in ("localhost", "127.0.0.1"):
                    rt.continue_()
                else:
                    outside.append(rt.request.url)
                    rt.abort()
            ctx.route("**/*", route)
            pg = ctx.new_page()
            tag = f"{w}-{scheme}"
            pg.goto(a.origin + "/", wait_until="networkidle")
            pg.mouse.wheel(0, 4000)
            pg.wait_for_timeout(400)
            check(f"{tag} home: no outside request before a tap", not outside, outside[:3])
            cls = pg.evaluate(CLS_JS)
            check(f"{tag} home: layout shift under 0.01", cls < 0.01, cls)
            for nm in ("YouTube", "TikTok", "Instagram", "X"):
                el = pg.get_by_role("link", name=f"Every Option on {nm}")
                check(f"{tag} header icon {nm} named", el.count() == 1, el.count())
            check(f"{tag} home: four channel buttons", pg.locator(".watch .chan").count() == 4)
            has_film = pg.locator(".watch a.vcard").count() == 1
            home_frame = None
            if has_film:   # job platform-web-design-0027: the home film is the Videos page card and opens the same film box
                check(f"{tag} home: film card shows no description or words fold", pg.locator(".watch-film .vcard-li details, .watch-film > p").count() == 0)
                pg.locator(".watch a.vcard").click()
                pg.wait_for_timeout(400)
                hd = pg.locator(".watch dialog.vsheet[open]")
                check(f"{tag} home: card opens the film box", hd.count() == 1)
                if hd.count():
                    check(f"{tag} home: box holds the words fold", hd.locator("details.vid-words").count() == 1)
                    home_frame = hd.locator(".vsheet-frame").evaluate("e => Math.round(e.getBoundingClientRect().width)")
                    hd.locator("a.vsheet-close").click()
                    pg.wait_for_timeout(300)
                    check(f"{tag} home: close stops the film", pg.locator(".watch iframe.vid-player").count() == 0)
                outside.clear()
            r = pg.goto(a.origin + "/videos/", wait_until="networkidle")
            if not has_film:
                check(f"{tag} /videos/ absent with no film", r.status == 404, r.status)
                ctx.close()
                continue
            check(f"{tag} /videos/ loads", r.status == 200, r.status)
            pg.mouse.wheel(0, 4000)
            pg.wait_for_timeout(400)
            check(f"{tag} /videos/: no outside request before a tap", not outside, outside[:3])
            cls = pg.evaluate(CLS_JS)
            check(f"{tag} /videos/: layout shift under 0.01", cls < 0.01, cls)
            # Calmer layout (job platform-web-design-0021): cards open a sheet; chips filter; nothing jumps.
            cards = pg.locator("a.vcard")
            nc = cards.count()
            check(f"{tag} cards listed", nc >= 1, nc)
            chips = pg.locator(".vchips")
            # the chips show only once there are at least 3 topics (outside feedback batch, his yes 2026-11-30)
            topics = len(set(pg.eval_on_selector_all(".vcard-li", "els => els.map(e => e.getAttribute('data-cond'))")))
            if chips.count() and topics < 3:
                check(f"{tag} chips hidden with fewer than 3 topics", not chips.is_visible(), topics)
            elif chips.count():
                check(f"{tag} chips shown with JavaScript", chips.is_visible())
                cond = pg.locator(".vchip").nth(1)
                want = cond.get_attribute("data-cond")
                cond.click()
                vis = pg.locator(".vcard-li:not([hidden])")
                check(f"{tag} a chip filters to its condition", vis.count() >= 1 and all(
                    vis.nth(i).get_attribute("data-cond") == want for i in range(vis.count())), want)
                check(f"{tag} chip pressed state", cond.get_attribute("aria-pressed") == "true")
                pg.locator('.vchip[data-cond="all"]').click()
                check(f"{tag} All shows every card", pg.locator(".vcard-li:not([hidden])").count() == nc)
            # a sheet opened by address shows the still; pressing play loads the player in the same box
            first = pg.locator("a.vcard").first
            sid = first.get_attribute("data-sheet")
            pg.goto(a.origin + f"/videos/#{sid}", wait_until="networkidle")
            dlg = pg.locator(f"dialog#{sid}")
            check(f"{tag} sheet opens from its address", dlg.evaluate("d => d.open"))
            if home_frame is not None:   # the home box is the Videos page box, player size included (reviewer, 2026-12-02)
                vf = dlg.locator(".vsheet-frame").evaluate("e => Math.round(e.getBoundingClientRect().width)")
                check(f"{tag} home box player as wide as the Videos page box", abs(vf - home_frame) <= 1, (home_frame, vf))
            check(f"{tag} no outside request with the sheet open", not outside, outside[:3])
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(200)
            check(f"{tag} Escape closes the sheet", not dlg.evaluate("d => d.open"))
            pg.goto(a.origin + "/videos/", wait_until="networkidle")
            pg.goto(a.origin + f"/videos/#{sid}", wait_until="networkidle")
            pg.wait_for_timeout(300)
            check(f"{tag} sheet opens again from its address", dlg.evaluate("d => d.open"))
            fold = dlg.locator("details.vid-words")
            fold.locator("summary").click()
            check(f"{tag} words fold opens", fold.evaluate("d => d.open") and "everyoptionmd.com" in fold.inner_text())
            play = dlg.locator("a.vid-play")
            box = dlg.locator(".vsheet-frame").bounding_box()
            below = dlg.locator(".vsheet-text").bounding_box()
            gap0 = below["y"] - box["y"], below["x"] - box["x"]   # text against the player box: page scroll cancels out
            play.click()
            pg.wait_for_timeout(300)
            fr = dlg.locator("iframe.vid-player")
            check(f"{tag} tap loads the player", fr.count() == 1)
            src = fr.get_attribute("src") or ""
            check(f"{tag} player is youtube-nocookie.com", src.startswith("https://www.youtube-nocookie.com/embed/"), src)
            fb = dlg.locator(".vsheet-frame").bounding_box()
            pb = fr.bounding_box()
            check(f"{tag} player fills the box", pb and abs(pb["width"] - fb["width"]) < 1 and abs(pb["height"] - fb["height"]) < 1, (fb, pb))
            check(f"{tag} player keeps the still's box", fb and abs(fb["width"] - box["width"]) < 1 and abs(fb["height"] - box["height"]) < 1, (box, fb))
            nb = dlg.locator(".vsheet-text").bounding_box()
            gap1 = nb["y"] - fb["y"], nb["x"] - fb["x"]
            check(f"{tag} nothing below moves on tap", abs(gap1[0] - gap0[0]) < 1 and abs(gap1[1] - gap0[1]) < 1, (gap0, gap1))
            check(f"{tag} the outside request comes only after the tap", any("youtube-nocookie.com" in u for u in outside), outside[:3])
            check(f"{tag} no other outside origin", all(urlsplit(u).hostname == "www.youtube-nocookie.com" for u in outside), outside[:5])
            dlg.locator("a.vsheet-close").click()   # focus is in the player frame, where Escape belongs to YouTube
            pg.wait_for_timeout(200)
            check(f"{tag} Close shuts the sheet and stops the film", not dlg.evaluate("d => d.open") and dlg.locator("iframe").count() == 0)
            # a card press opens the sheet and starts the film; Close puts focus back on the card
            outside.clear()
            pg.goto(a.origin + "/videos/", wait_until="networkidle")
            c0 = pg.locator("a.vcard").first
            c0.focus()
            pg.keyboard.press("Enter")
            pg.wait_for_timeout(300)
            dlg = pg.locator(f"dialog#{sid}")
            check(f"{tag} Enter on a card opens and plays", dlg.evaluate("d => d.open") and dlg.locator("iframe.vid-player").count() == 1)
            dlg.locator("a.vsheet-close").click()
            pg.wait_for_timeout(200)
            check(f"{tag} Close returns focus to the card", pg.evaluate("() => document.activeElement && document.activeElement.classList.contains('vcard')"))
            # the condition page row: same cards, nothing outside before a tap
            outside.clear()
            for slug in ("fibroids",):
                rr = pg.goto(a.origin + f"/{slug}/", wait_until="networkidle")
                if pg.locator(".cond-films").count():
                    pg.locator(".cond-films").scroll_into_view_if_needed()
                    pg.wait_for_timeout(300)
                    check(f"{tag} /{slug}/ films row, no outside request", not outside, outside[:3])
                    check(f"{tag} /{slug}/ films row has cards", pg.locator(".cond-films a.vcard").count() >= 1)
            ctx.close()
        ctx = b.new_context(viewport={"width": 390, "height": 844}, java_script_enabled=False)
        ctx.route("**/*", lambda rt: rt.continue_() if urlsplit(rt.request.url).hostname in ("localhost", "127.0.0.1") else rt.abort())
        pg = ctx.new_page()
        if pg.goto(a.origin + "/videos/").status == 200:
            check("no-JS: every card listed", pg.locator("a.vcard").count() == pg.locator("dialog.vsheet").count() >= 1)
            check("no-JS: chips hidden", not pg.locator(".vchips").is_visible())
            pg.locator("a.vcard").first.click()
            pg.wait_for_timeout(200)
            sid = pg.locator("a.vcard").first.get_attribute("data-sheet")
            check("no-JS: a card shows its sheet", pg.locator(f"dialog#{sid}").is_visible())
        ctx.close()
        b.close()
    print(f"videos e2e: {n - fails} of {n} passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
