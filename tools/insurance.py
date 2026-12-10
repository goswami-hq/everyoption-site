#!/usr/bin/env python3
"""The insurance pages (ai-hq job platform-condition-pages-0005; his "Yes", 2026-11-08 09:00 CT): one coverage page per
procedure, /<condition>/insurance/, and the dataset hub, /insurance/. Data: content/insurance/coverage-YYYY-MM.toml,
copy: content/insurance/pages.toml. These pages stay noindex and out of the sitemap until launch (his word alone); live pages link to them since his
2026-11-08 21:35 words (job platform-condition-pages-0013, placements in ai-hq projects/platform/design/insurance-links-2026-11-08/). Cards, in a fixed order, never a table: phones come first."""
import datetime, html, json, pathlib, re, tomllib
import registry

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA, COPY = ROOT / "content/insurance/coverage-2026-11.toml", ROOT / "content/insurance/pages.toml"
LABELS = ROOT / "content/insurance/labels.toml"   # the one place for status words (his words, 2026-12-09); read by every page that shows a status
SUMMARY = ROOT / "content/insurance/summary-2026-12.html"   # the December 2026 coverage summary block on the hub (ai-hq job platform-marketing-0074)
ROBOTS = ''   # indexed since launch, 2026-11-18 (merge 13:20 CT; launch plan item 9, his yes 09:00 CT); was noindex before launch
CSS = ["/assets/insurance.css"]
JS = ["/assets/insurance.js", "/assets/deep-nav.js"]   # deep-nav pins the hub's contents list; it does nothing on pages without one   # opens the card details at 768 px and up; with no script the details still open on tap
# A shape for every label, so the meaning never rests on color. Text always says it too.
ICON = {
    "conditions": '<path d="M5 13l4 4 7-9"/><path d="M19 17h.01"/>', "covered": '<path d="M5 13l4 4 10-11"/>',
    "not_covered": '<path d="M6 6l12 12M18 6L6 18"/>', "no_policy": '<path d="M6 12h12"/>',
    "case_by_case": '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>', "not_checked": '<circle cx="12" cy="12" r="8" stroke-dasharray="3 4"/>'}


def e(s):
    return html.escape(s, quote=True)


def labels():
    """content/insurance/labels.toml: {key: {label, meaning, date_word, csv}}, in the hub key's order."""
    with open(LABELS, "rb") as fh:
        return tomllib.load(fh)["status"]


def load():
    with open(DATA, "rb") as a, open(COPY, "rb") as b:
        data, copy = tomllib.load(a), tomllib.load(b)
    status = labels()
    copy["chips"] = {k: v["label"] for k, v in status.items()}
    copy["legend"] = {k: v["meaning"] for k, v in status.items()}
    copy["date_word"] = {k: v["date_word"] for k, v in status.items()}
    # card words may name a status as {status:<key>}, so a sentence that uses a label follows labels.toml too
    fill = lambda t: re.sub(r"\{status:([a-z_]+)\}", lambda m: status[m.group(1)]["label"], t)
    for cells in data["cells"].values():
        for c in cells.values():
            for f in ("text", "after", "short"):
                if f in c:
                    c[f] = fill(c[f])
            if "items" in c:
                c["items"] = [fill(x) for x in c["items"]]
    def deep(o):   # page copy may name a status the same way (the hub's "How we checked" text)
        if isinstance(o, str):
            return fill(o)
        if isinstance(o, list):
            return [deep(x) for x in o]
        if isinstance(o, dict):
            return {k: deep(v) for k, v in o.items()}
        return o
    return data, deep(copy)


def dated(cell, copy):
    """"Checked <date>" or, for a status that means we have not read the rules, "Looked <date>" (labels.toml date_word)."""
    return f'{copy["date_word"][cell["chip"]]} {long_date(cell["checked"])}'


def long_date(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def chip(kind, copy):
    return (f'<span class="ins-chip ins-{kind}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICON[kind]}</svg>{e(copy["chips"][kind])}</span>')


def policy_line(cell, data, copy):
    p = data["policies"][cell["policy"]]
    bits = [dated(cell, copy), f'<a href="{e(p["link"])}" rel="noopener">{e(p["name"])}</a>']
    if p["dated"]:
        bits.append(e(p["dated"]))
    if cell.get("notice"):
        bits.append(f'<a href="{e(data["notice_url"])}" rel="noopener">{e(data["notice_label"])}</a>')
    return " · ".join(bits)


def split_lead(text):
    """(first sentence, the rest): the first sentence is the card's visible line on phones, except the cards in
    full_summary (pages.toml), whose whole text stays visible because the first sentence misleads alone. Nothing is reworded."""
    m = re.match(r"(.+?[.!?])\s+(?=[A-Z])(.*)$", text, re.S)
    return (m.group(1), m.group(2)) if m else (text, "")


def procs_of(p):
    """The procedures a coverage page shows. One for most pages; the pelvic page shows two, embolization and stenting, as
    two card groups (ai-hq job platform-condition-pages-0024). Each item: key (the cells section) and label (its group heading)."""
    return p.get("procs") or [{"key": p["key"], "label": ""}]


def card(key, proc, data, copy, fold=True, pick="", label=""):
    """A card. fold=True (the three coverage pages, phone-length job 0008): the chip and first sentence are the summary
    of a native <details>; all text stays in the HTML. fold=False: kept for callers that want an open card (the hub's HAE cards fold since 2026-11-08)."""
    c = data["cells"][proc][key]
    items = f'<ul>{"".join(f"<li>{e(i)}</li>" for i in c["items"])}</ul>' if c.get("items") else ""
    # `after`: a closing line under the list (Cigna stenting, his yes 2026-11-29, call 2 of the pelvic insurance list)
    items += f'<p>{e(c["after"])}</p>' if c.get("after") else ""
    meta = f'<p class="ins-meta">{policy_line(c, data, copy)}</p>'
    tag = f' data-pick="{pick}"' if pick else ""   # the picker shows every card that carries its value (two on the pelvic page)
    head = f'<article class="card ins-card" id="{proc}-{key}"{tag}><h3>{e(data["names"][key])}</h3>' + (f'<p class="ins-for">{e(label)}</p>' if label else "")
    if not fold:
        return f'{head}{chip(c["chip"], copy)}<p>{e(c["text"])}</p>{items}{meta}</article>'
    lead, rest = (c["text"], "") if f"{proc}-{key}" in copy["full_summary"] else split_lead(c["text"])   # see pages.toml
    more = f"<p>{e(rest)}</p>" if rest else ""
    # fix F (his yes, 2026-11-15 19:01 CT): the label explains itself inside the card; the key above the cards is gone
    means = f'<p class="ins-means"><strong>{e(copy["chips"][c["chip"]])}:</strong> {e(copy["legend"][c["chip"]])}</p>'
    return (f'{head}<details class="ins-more"><summary>{chip(c["chip"], copy)}<span class="ins-lead">{e(lead)}</span></summary>'
            f'{more}{items}{means}{meta}</details></article>')


def jump(p, data, copy):
    """Top of the coverage pages: tap your insurer, go to its card. Plain links in the cards' fixed order; no script."""
    links = "".join(f'<li><a href="#{procs_of(p)[0]["key"]}-{i}">{e(copy["jump_names"].get(i, data["names"][i]))}</a></li>' for i in data["insurers"])
    return (f'<nav class="ins-jump" aria-labelledby="ins-jump-label"><p id="ins-jump-label">{e(copy["jump_label"])}</p><ul>{links}</ul>'
            f'<p class="ins-jump-no"><a href="#if-no">What if my insurer says no?</a></p></nav>')


def picker(p, data, copy):
    """Fix F (his yes, 2026-11-15 19:01 CT): the condition is known on its own coverage page, so the page asks one thing.
    Hidden in the HTML; src-assets/insurance.js shows it, hides the jump list, and puts the chosen insurer's card under it
    (open), with the says-no and questions links. "My insurer isn't listed" shows the questions to ask. No script: today's page."""
    opts = "".join(f'<option value="{p["key"]}-{i}">{e(data["names"][i])}</option>' for i in data["insurers"])
    return (f'<div class="ins-pick" id="ins-pick" hidden><label for="ins-who">Your insurer</label>'
            f'<select id="ins-who"><option value="" disabled selected>Select your insurer</option>{opts}'
            '<option value="none">My insurer isn’t listed</option></select>'
            '<div class="ins-answer" id="ins-answer" aria-live="polite"></div></div>')


def legend(kinds, copy):
    rows = "".join(f'<div><dt>{chip(k, copy)}</dt><dd>{e(copy["legend"][k])}</dd></div>' for k in copy["chips"] if k in kinds)
    return f'<dl class="ins-legend">{rows}</dl>'


def header_notice(copy):
    return f'<div class="notice ins-notice"><p><strong>{e(copy["plan_line"])}</strong></p><p>{e(copy["advice_line"])}</p></div>'


def says_no(copy):
    """The shared section. Returns (html, references html): citations number in order of first use."""
    order, out = [], []
    def num(m):
        k = m.group(1)
        if k not in order:
            order.append(k)
        n = order.index(k) + 1
        return f'<sup class="ref"><a href="#ref-{n}" aria-label="Source {n}">{n}</a></sup>'
    for s in copy["says_no"]["steps"]:
        text = re.sub(r"\{ref:([a-z0-9]+)\}", num, s["text"])   # the only inline markup is a trusted link in pages.toml
        out.append(f'<h3>{e(s["heading"])}</h3><p>{text}</p>')
    refs = "".join(f'<li id="ref-{i}">{e(copy["sources"][k]["cite"])} <a href="{e(copy["sources"][k]["url"])}" rel="noopener">{e(copy["sources"][k]["url"])}</a></li>'
                   for i, k in enumerate(order, 1))
    unused = set(copy["sources"]) - set(order)
    if unused:
        raise ValueError(f"insurance: sources listed but never cited: {sorted(unused)}")
    return (f'<h2 id="if-no">What if my insurer says no?</h2><p>{e(copy["says_no"]["intro"])}</p>' + "".join(out),
            f'<details class="ins-sources"><summary><h2 id="sources">Sources ({len(order)})</h2></summary><ol class="refs">{refs}</ol></details>')


def crumbs(items):
    import trail   # fix B (2026-11-15): one trail builder for the site
    return trail.html_of(items)


def reviewed(copy, page=None):
    """A page's own reviewed date where it has one (the pelvic page and the hub, 2026-11-25, job 0024), else the shared one."""
    return f'<p class="small muted">Page last reviewed {long_date((page or {}).get("reviewed") or copy["reviewed"])}.</p>'


def procedure_body(p, data, copy):
    ps = procs_of(p)
    if len(ps) == 1:
        cards = f'<div class="ins-cards">{"".join(card(k, p["key"], data, copy, pick=p['key'] + '-' + k) for k in data["insurers"])}</div>'
    else:   # one group per procedure, each with its heading; the picker shows the insurer's card from every group
        cards = "".join(f'<h3 class="ins-group" id="by-{q["key"]}">{e(q["label"])}</h3><div class="ins-cards">'
                        + "".join(card(k, q["key"], data, copy, pick=f'{p["key"]}-{k}', label=q["label"]) for k in data["insurers"]) + "</div>"
                        for q in ps)
    no, refs = says_no(copy)
    asks = "".join(f'<li>{e(a["text"])}</li>' for a in copy["asks"])
    import trail   # fix A (2026-11-15): the condition strip, Insurance marked
    return (crumbs([("Home", "/"), (registry.BY_SLUG[p["slug"]]["label"], f'/{p["slug"]}/'), ("Insurance coverage", None)]) + trail.strip_html(p["slug"], "insurance") +
            f'<h1>{e(p["h1"])}</h1><p class="lede">{e(p["answer"])}</p>{picker(p, data, copy)}{header_notice(copy)}{jump(p, data, copy)}'
            # fix F: every card under one fold, open in the HTML (no script: today's page); insurance.js closes it
            f'<details class="ins-all" id="ins-all" open><summary><h2 id="by-insurer">See every insurer</h2></summary>{cards}</details>'
            # walkthrough 2026-11-15 finding 2 (his "Yes", HQ chat 20:00 CT): seen without the picker or the fold
            f'<p class="ins-unlisted"><strong>Medicaid, or your insurer is not listed?</strong> We did not check Medicaid or every insurer. '
            # walkthrough run 2 item B, his words "Yes" (HQ chat 2026-11-15 21:45 CT): one next step
            f'Call the number on your insurance card and ask: <a href="#ask">Questions to ask your plan</a></p>'
            f'<h2 id="ask">Questions to ask your plan</h2><ul>{asks}</ul>{no}'
            f'<h2 id="next">Next steps</h2><ul class="ins-links"><li><a href="/{p["slug"]}/">{e(p["guide"])}</a></li>'
            f'<li><a href="/{p["slug"]}/every-option/">{e(p["compare"])}</a></li><li><a href="/{p["slug"]}/#finder">{e(p["finder"])}</a></li>'
            f'<li><a href="/insurance/">See every procedure and how we checked</a></li></ul>{refs}{reviewed(copy, p)}')


def proc_label(label):
    """"Fibroids (UFE)" with the words around the abbreviation in their own spans: under 768 px they are visually hidden, so
    the chip reads UFE and a screen reader still hears the full name. The text in the page does not change."""
    m = re.fullmatch(r"(.*\()([A-Z]+)(\))", label)
    if not m:
        return e(label)
    return f'<span class="ins-proc-rest">{e(m.group(1))}</span>{e(m.group(2))}<span class="ins-proc-rest">{e(m.group(3))}</span>'


def hub_row(i, proc, label, href, data, copy):
    """One procedure for one insurer. Under 768 px the whole row is one compact chip linking to the insurer's card; the Policy
    link stays beside it, and the date moves to one line per insurer (see hub_checked)."""
    c = data["cells"][proc][i]
    p = data["policies"][c["policy"]]
    what = "Policy list" if c["chip"] == "no_policy" and not p["dated"] else "Policy"
    short = f'<span class="ins-meta ins-row-note">{e(c["short"])}</span>' if c.get("short") else ""   # no bare "Covered": its condition sits beside it
    keep = c["chip"] == "not_checked"
    return (f'<div class="ins-row"><dt><a href="{href}">{proc_label(label)}</a></dt><dd>{chip(c["chip"], copy)}{short}'
            f'<span class="ins-meta ins-row-link"><a href="{e(p["link"])}" rel="noopener" aria-label="{e(data["names"][i])} {what.lower()} for {e(label)}">{what}</a>'
            f'<span class="ins-row-date{" ins-row-date-keep" if keep else ""}"><span class="ins-sep"> · </span>{dated(c, copy)}</span></span></dd></div>')


PELVIC = ("pve", "ivs")   # the pelvic page's two procedures (content/insurance/pages.toml), named together on the hub's phone date line


def hub_checked(i, procs, data, copy):
    """The phone line for an insurer's dates (at 768 px and up each row shows its own). One date when all agree; if a later
    refresh makes them differ, each procedure keeps its own date here, so no date is merged away. A "Not yet checked" row keeps
    its date beside its Policy link at every width and is left out here: a lone "Checked <date>" line under "Not yet checked"
    would read as a contradiction (reviewer, 2026-11-08)."""
    dates = {k: data["cells"][k][i]["checked"] for k, _ in procs if data["cells"][k][i]["chip"] != "not_checked"}
    if not dates:
        return ""
    words = {copy["date_word"][data["cells"][k][i]["chip"]] for k in dates}
    assert len(words) == 1, f"{i}: the hub date line mixes date words {words}; give it one per word"
    word = words.pop()   # labels.toml date_word ("Checked")
    pel = {dates[k] for k in dates if k in PELVIC}
    rest = {dates[k] for k in dates if k not in PELVIC}
    if len(set(dates.values())) == 1:
        text = f"{word} {long_date(next(iter(dates.values())))}"
    elif len(pel) == 1 and len(rest) == 1:
        # his yes 2026-11-29 (call 5, pelvic insurance list): one line, "Checked <date>; pelvic vein entries <date>"
        text = f"{word} {long_date(next(iter(rest)))}; pelvic vein entries {long_date(next(iter(pel)))}"
    else:
        text = "; ".join(f"{re.sub(r'.*[(]|[)]', '', label)} {word.lower()} {long_date(dates[k])}" for k, label in procs if k in dates)
    return f'<p class="ins-meta ins-hub-checked">{text}</p>'


def hub_body(data, copy):
    hub, pages = copy["hub"], copy["pages"]
    own = registry.hub_only_payers()
    heading = {p["key"]: f'{p["patient_name"][0].upper()}{p["patient_name"][1:]}{registry.paren(p)} by insurer' for p in own}
    rows = []
    rowsets = [(q["key"], q.get("hub_label") or p["hub_label"], p["slug"]) for p in pages for q in procs_of(p)]
    for i in data["insurers"]:
        r = "".join(hub_row(i, k, label, f'/{slug}/insurance/#{k}-{i}', data, copy) for k, label, slug in rowsets)
        # a procedure with payer rows but no coverage page of its own (HAE today; content/procedures.json "parts")
        r += "".join(hub_row(i, p["key"], hub[p["key"] + "_label"], f'#{p["key"]}-{i}', data, copy) for p in own)
        note = f'<p class="ins-meta">{e(data["hub_notes"][i])}</p>' if i in data["hub_notes"] else ""
        procs = [(k, label) for k, label, _ in rowsets] + [(p["key"], hub[p["key"] + "_label"]) for p in own]
        rows.append(f'<section class="card ins-hub-card"><h3>{e(data["names"][i])}</h3>{note}<dl>{r}</dl>{hub_checked(i, procs, data, copy)}</section>')
    kinds = {data["cells"][k][i]["chip"] for k in data["cells"] for i in data["insurers"]}
    links = "".join(f'<li><a href="/{p["slug"]}/insurance/">{e(p["hub_label"])}: coverage by insurer, with conditions</a></li>' for p in pages)
    notice = f'<a href="{e(data["notice_url"])}" rel="noopener">{e(data["notice_label"])}</a>'
    changes = "".join(f'<li>{e(c).replace("{notice}", notice)}</li>' for c in hub["changes"])
    method = "".join(f"<p>{e(m)}</p>" for m in hub["method"])
    asks = "".join(f'<li>{e(a["text"])}</li>' for a in copy["asks"])
    def hub_pick():
        # Fix F (his yes, 2026-11-15 19:01 CT): from the menu, two boxes, condition then insurer, giving the same card on
        # the condition's own coverage page. A condition with no coverage data (pelvic) says so. Hidden with no script.
        cov = registry.coverage()
        conds = ""
        for c, pr, _ in registry.condition_rows():
            if not pr:
                continue
            path = cov.get(pr["key"], {}).get("path", "")
            conds += f'<option value="{e(path) or "none"}" data-key="{pr["key"]}">{e(c["card"]["name"])}</option>'
        ins = "".join(f'<option value="{i}">{e(data["names"][i])}</option>' for i in data["insurers"])
        return ('<form class="ins-pick ins-pick-hub" id="ins-pick-hub" hidden novalidate>'
                '<div class="f"><label for="ins-cond">Condition</label><select id="ins-cond" required>'
                f'<option value="" disabled selected>Select a condition</option>{conds}</select></div>'
                '<div class="f"><label for="ins-who">Your insurer</label><select id="ins-who">'
                f'<option value="" selected>Select your insurer</option>{ins}<option value="none">My insurer isn\u2019t listed</option></select></div>'
                '<button type="submit">See coverage</button><p class="ins-pick-msg" id="ins-pick-msg" role="status"></p></form>')
    # Fix F: the every-insurer grid stays (it is the page's Dataset) but folds, closed; the HAE cards moved to
    # /hemorrhoids/insurance/, and the contents list went with the length it served.
    return (crumbs([("Home", "/"), ("Insurance coverage", None)]) + f'<h1>{e(hub["h1"])}</h1><p class="lede">{e(hub["answer"])}</p>'
            + hub_pick() + header_notice(copy) +
            f'<h2 id="by-procedure">Coverage by procedure</h2><ul class="ins-links">{links}</ul>'
            f'<h2 id="changes">Recent changes</h2><ul>{changes}</ul>'
            f'<details class="ins-all ins-dataset"><summary><h2 id="dataset">Every insurer, every procedure</h2></summary>{legend(kinds, copy)}<div class="ins-hub">{"".join(rows)}</div></details>'
            f'<h2 id="ask">Questions to ask your plan</h2><ul>{asks}</ul>'
            # The dated summary (his "Yes", chat 2026-12-07 22:40 CT, ai-hq ops/approvals/done/2026-12-07-insurance-coverage-summary.md):
            # the approved words as built by ai-hq projects/platform/aeo/insurance-summary-2026-12/build.py --final; never edited here.
            + SUMMARY.read_text(encoding="utf-8") +
            # no next-check date: nothing scheduled keeps it (his "A3 remove it", HQ chat 2026-11-16 14:30 CT)
            f'<h2 id="method">How we checked</h2>{method}{reviewed(copy, copy["hub"])}')


def ld(d):
    return '<script type="application/ld+json">' + json.dumps(d, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def breadcrumb(origin, crumbs_):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": origin + u} for i, (n, u) in enumerate(crumbs_, 1)]}


def org(origin):
    return {"@type": "Organization", "@id": origin + "/#organization", "name": "Every Option", "url": origin + "/"}


def procedure_schema(p, copy, origin):
    path = f'/{p["slug"]}/insurance/'
    page = {"@context": "https://schema.org", "@type": "MedicalWebPage", "name": p["h1"], "headline": p["h1"], "description": p["description"],
            "url": origin + path, "inLanguage": "en-US", "lastReviewed": p.get("reviewed") or copy["reviewed"], "audience": {"@type": "Patient"}, "publisher": org(origin)}
    return ld(page) + "\n" + ld(breadcrumb(origin, [("Home", "/"), (registry.BY_SLUG[p["slug"]]["label"], f'/{p["slug"]}/'), ("Insurance coverage", path)]))


def hub_schema(data, copy, origin):
    hub = copy["hub"]
    ds = {"@context": "https://schema.org", "@type": "Dataset", "name": hub["dataset_name"], "description": hub["dataset_description"],
          "url": origin + "/insurance/", "dateModified": hub.get("reviewed") or copy["reviewed"], "temporalCoverage": f'{data["checked_from"]}/{data["checked_to"]}',
          "isAccessibleForFree": True, "license": origin + "/terms/", "inLanguage": "en-US", "creator": org(origin), "publisher": org(origin),
          "variableMeasured": ["Insurer", "Procedure", "Coverage status", "Coverage conditions", "Policy link", "Date checked"]}
    return ld(ds) + "\n" + ld(breadcrumb(origin, [("Home", "/"), ("Insurance coverage", "/insurance/")]))


def write_all(page, write, origin):
    data, copy = load()
    for p in copy["pages"]:
        path = f'/{p["slug"]}/insurance/'
        write(f'{p["slug"]}/insurance/index.html',
              page(path, p["title"], p["description"], procedure_body(p, data, copy), css=CSS, scripts=JS, head=ROBOTS + procedure_schema(p, copy, origin),
                   cls=f'prose-page insurance-page t-{p["color"]}'))
    write("insurance/index.html", page("/insurance/", copy["hub"]["title"], copy["hub"]["description"], hub_body(data, copy), css=CSS, scripts=JS,
                                       head=ROBOTS + hub_schema(data, copy, origin), cls="prose-page insurance-page"))
