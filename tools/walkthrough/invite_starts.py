#!/usr/bin/env python3
"""Signed-in walkthrough tasks (ai-hq job platform-directory-0036). A model patient cannot read the emailed sign-in code,
so a task with "setup": {"invite_npi": <made-up fixture NPI>} starts from a fresh local invitation link instead: this
script asks the local dev server (node tools/dev-server.mjs <port> --accounts) for one owner invitation per such task
(/__invite, the stand-in for tools/invite.mjs) and writes a copy of the panel whose task "start" is that link. A task with
"setup": {"partial": {"npi", "email", "procs", "photo", "office"}} starts signed in at partial access instead (dev server
started with --walkthrough-code; ai-hq job platform-launch-0018). "existing": {"npi", "email"} beside "invite_npi"
first makes another made-up doctor's account with that email (the same /__partial; ai-hq job platform-launch-0019). The committed panel is unchanged; run.py reads the copy through --panel. Local stand-in accounts only; standard library.

  python3 -I tools/walkthrough/invite_starts.py --origin http://localhost:8799 --out <run folder>/panel-run.json
"""
import argparse, json, os, re, sys, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default=os.path.join(HERE, "panel.json"))
    ap.add_argument("--origin", default="http://localhost:8799")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if not re.fullmatch(r"http://(localhost|127\.0\.0\.1):\d+", a.origin):
        sys.exit("origin must be a local http server")
    d = json.load(open(a.panel, encoding="utf-8"))
    n = 0
    for p in d["personas"]:
        for t in p.get("tasks", []):
            part = (t.get("setup") or {}).get("partial")
            if part:     # ai-hq job platform-launch-0018: start signed in at partial access (dev server --walkthrough-code)
                q = urllib.parse.urlencode({k: (",".join(v) if isinstance(v, list) else ("1" if v is True else v)) for k, v in part.items()})
                r = json.loads(urllib.request.urlopen(f"{a.origin}/__partial?{q}", timeout=10).read())
                if not re.fullmatch(r"/__signed-in\?t=[0-9a-f]{64}", r.get("url", "")):
                    sys.exit(f"task {t['id']}: no partial account for {part.get('npi')}: {r.get('error') or r}")
                t["start"] = r["url"]
                n += 1
                continue
            npi = (t.get("setup") or {}).get("invite_npi")
            if not npi:
                continue
            ex = (t.get("setup") or {}).get("existing")
            if ex:     # ai-hq job platform-launch-0019: another made-up doctor's account already uses this email
                q = urllib.parse.urlencode({"npi": ex["npi"], "email": ex["email"]})
                r = json.loads(urllib.request.urlopen(f"{a.origin}/__partial?{q}", timeout=10).read())
                if not re.fullmatch(r"/__signed-in\?t=[0-9a-f]{64}", r.get("url", "")):
                    sys.exit(f"task {t['id']}: no existing account for {ex.get('npi')}: {r.get('error') or r}")
            q = urllib.parse.urlencode({"kind": "owner", "npi": npi})
            r = json.loads(urllib.request.urlopen(f"{a.origin}/__invite?{q}", timeout=10).read())
            m = re.search(r"#invite=([0-9a-f]{64})$", r.get("url", ""))
            if not m:
                sys.exit(f"task {t['id']}: no invitation for {npi}: {r.get('error') or r}")
            t["start"] = "/account/#invite=" + m.group(1)
            n += 1
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    print(f"{n} signed-in task starts written to {a.out}")


if __name__ == "__main__":
    main()
