"""recorder.py - RECORD THE FORM OF A FAILED JOB WITH PLAYWRIGHT (2026-12-25 order, built 2026-12-26: "create a recording for web form of that
failed jobs"). Run by the hourly cloud task, not by the engine:

    python agent/flows/recorder.py <job url> --title "Project Manager" --out recordings

It opens the posting in a browser of its own, follows Apply, and fills the first page with an INVENTED person, using the ENGINE'S OWN functions,
reading every field back. A field the engine cannot operate is marked, so the recording is also the bug report. It writes:
    <name>.json         every question: kind, options, required, and did our engine manage it
    <name>.play.py      the same steps as a Playwright script that anyone can run again
    <name>.trace.zip    the whole session (open it on trace.playwright.dev)      <name>.png    the filled page
IT NEVER SENDS ANYTHING: Submit is never pressed, the page cannot submit (blocked twice), no file is uploaded, no account is made. A sign-in or
a human check ends the recording and is written down. The values are invented, so these files are never compiled into knowledge."""
import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
MARK = "JHW-INVENTED-VALUES"
PERSON = """## identity
- full_name: Eva Example
- first_name: Eva
- last_name: Example
## contact
- email: eva.example@example.org
- phone: +49 151 00000000
- phone_national: 15100000000
- country: Germany
- city: Berlin
- postal_code: 10115
- address_line: Example Street 1
- state_region: Berlin
## links
- linkedin: https://www.linkedin.com/in/example
- website: https://example.org
"""
VALUES = [(r"first name|vorname|given name", "Eva"), (r"last name|surname|nachname|family name", "Example"), (r"e-?mail", "eva.example@example.org"),
          (r"linked ?in", "https://www.linkedin.com/in/example"), (r"web ?site|portfolio|git ?hub|url|link", "https://example.org"),
          (r"phone|mobile|telefon", "15100000000"), (r"salary|gehalt|compensation|rate|pay\b", "100000"), (r"zip|postal|plz", "10115"),
          (r"street|address|stra(ss|\u00df)e", "Example Street 1"), (r"country|land\b", "Germany"), (r"city|town|location|ort\b", "Berlin"),
          (r"state|region|province", "Berlin"), (r"start|available|notice|date|eintritt", "2027-02-01"), (r"years|how many|number", "10"), (r"name", "Eva Example")]
APPLY = re.compile(r"^\W*(apply|apply (now|here|for this (job|position|role))|start (your )?application|i.?m interested|jetzt bewerben|bewerben|zur bewerbung|postuler)\W*$", re.I)
SENDS = re.compile(r"submit|send|absenden|senden|finish|complete application|envoyer", re.I)
ACCOUNT = ("myworkday", "successfactors", "sapsf", "taleo", "icims", "oraclecloud", "jobvite")         # an account before the form
NO_SEND_JS = "() => { const no = e => { e.preventDefault(); e.stopImmediatePropagation(); }; window.addEventListener('submit', no, true); HTMLFormElement.prototype.submit = () => {}; HTMLFormElement.prototype.requestSubmit = () => {}; }"
CHECK_JS = "() => [...document.querySelectorAll('iframe')].map(f => f.src || '').find(s => /hcaptcha|recaptcha\\/(api2|enterprise)\\/bframe|challenges\\.cloudflare|arkoselabs/i.test(s)) || ''"


def value_for(label: str, kind: str = "") -> str:
    """PURE. What the invented person writes."""
    if kind == "email":
        return "eva.example@example.org"
    if kind == "number":
        return "10"
    if kind == "url":
        return "https://example.org"
    return next((v for rx, v in VALUES if re.search(rx, str(label or ""), re.I)), "Example answer")


def script(url: str, steps: list) -> str:
    """PURE. The recording as a Playwright script. Its last line is a pause, never a submit."""
    q = lambda s: json.dumps(str(s), ensure_ascii=False)  # noqa: E731
    L = ['"""%s. Recorded by agent/flows/recorder.py. It stops before Submit; do not add one."""' % MARK, "from playwright.sync_api import sync_playwright", "",
         "with sync_playwright() as p:", "    page = p.chromium.launch(headless=False).new_page()", "    page.goto(%s)" % q(url)]
    for s in steps:
        at = "page.locator(%s)" % q(s["css"]) if s.get("css") else "page.get_by_label(%s).first" % q(s["q"])
        if s["act"] == "open":
            L += ["    page.goto(%s)" % q(s["value"])]
        elif s["act"] == "click":
            L += ["    page.get_by_text(%s, exact=True).first.click()" % q(s["q"])]
        elif s["act"] == "list":
            L += ["    %s.click()" % at, "    page.get_by_role(\"option\", name=%s).first.click()" % q(s["value"])]
        elif s["act"] == "select":
            L += ["    %s.select_option(label=%s)" % (at, q(s["value"]))]
        elif s["act"] == "check":
            L += ["    page.get_by_label(%s).first.check()" % q(s["value"])]
        else:
            L += ["    %s.fill(%s)" % (at, q(s["value"]))]
        L[-1] += "" if s.get("ok") else "        # OUR ENGINE FAILED HERE: %s" % " ".join(str(s.get("why") or "the field did not keep it").split())[:120]
    return "\n".join(L + ["    page.pause()", ""])


def find_browser() -> str:
    """'' = Playwright's own. Downloads it when it is missing; where that download is closed, the build npm carries."""
    own = os.getenv("JHW_CHROMIUM", "")
    if own:
        return own
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        path = p.chromium.executable_path
    if os.path.exists(path):
        return ""
    for more in (["--with-deps"], []):               # the system packages need root; without it the browser alone may do
        if subprocess.run([sys.executable, "-m", "playwright", "install"] + more + ["chromium"], timeout=600).returncode == 0 and os.path.exists(path):
            return ""
    d = os.path.join(tempfile.gettempdir(), "jhw-chromium")
    exe = os.path.join(d, "chromium")
    if not os.path.exists(exe):
        os.makedirs(d, exist_ok=True)
        subprocess.run(["npm", "pack", "--silent", "@sparticuz/chromium@158.0.1"], cwd=d, check=True, timeout=300)
        subprocess.run("tar xzf sparticuz-chromium-*.tgz", shell=True, cwd=d, check=True)
        subprocess.run([shutil.which("node") or "node", "-e", "const z=require('zlib'),f=require('fs');for(const n of ['chromium','al2023.tar','fonts.tar','swiftshader.tar'])"
                        "f.writeFileSync(n,z.brotliDecompressSync(f.readFileSync('package/bin/'+n+'.br')))"], cwd=d, check=True, timeout=300)
        for t in ("al2023", "fonts", "swiftshader"):
            subprocess.run(["tar", "xf", t + ".tar"], cwd=d, check=True)
        os.chmod(exe, 0o755)
    os.environ["LD_LIBRARY_PATH"] = os.path.join(d, "lib") + ":" + os.environ.get("LD_LIBRARY_PATH", "")
    return exe


def _engine():
    """The engine's own modules, reading the invented person instead of candidate.md."""
    sys.path[:0] = [p for p in (HERE, os.path.dirname(HERE)) if p not in sys.path]
    import workday_wd as WD
    md = os.path.join(tempfile.mkdtemp(prefix="jhw_rec_"), "candidate.md")
    with open(md, "w", encoding="utf-8") as fh:
        fh.write(PERSON)
    WD.CAND_MD = md
    import known as KN
    import llm_driver as LD
    import tabs as TB
    LD._DEF_CACHE.clear()
    return LD, KN, TB


async def _to_form(ctx, page, title, r, LD, TB, log):
    """Press Apply until fields appear. -> the page with the form."""
    for _ in range(4):
        await page.wait_for_timeout(1500)
        snap = await page.evaluate(LD.ENUM_JS) or {}
        els = snap.get("els") or []
        if sum(1 for e in els if e["tag"] in ("input", "textarea", "select") and e.get("type") not in ("search", "hidden", "submit", "button")) >= 3:
            return page
        b = next((e for e in els if e["tag"] in ("a", "button") and APPLY.search((e.get("text") or e.get("label") or "").strip())), None)
        if not b:
            await LD._clear_overlay(page)
            return page
        before, name, was = list(ctx.pages), (b.get("text") or b.get("label") or "").strip(), page
        try:
            await page.click("[data-jhw-idx='%d']" % b["i"], timeout=8000)
        except Exception:
            await LD._clear_overlay(page)
            continue
        page, note = await TB.follow(ctx, page, before, name, title, False, log=log)
        r["steps"].append({"act": "click", "q": name, "value": "", "ok": True} if page is was else {"act": "open", "q": name, "value": page.url, "ok": True})
        if note:
            log(note)
    return page


async def _field(page, e, LD) -> dict:
    """One field, filled by the engine's own function and read back."""
    css, label, tag = "[data-jhw-idx='%d']" % e["i"], e.get("label") or "", e["tag"]
    s = {"q": label, "css": e.get("css") or "", "kind": e.get("type") or e.get("role") or tag, "options": e.get("opts") or [], "ok": False, "why": "", "value": ""}
    try:
        if tag == "select":
            real = [o for o in s["options"] if o and not re.match(r"\W*$|select|choose|please|--|bitte", o, re.I)]
            s.update(act="select", value=real[0] if real else "")
            got = await page.evaluate(LD.SELECT_JS, {"label": label, "want": s["value"]}) or {}
            s["ok"], s["why"] = bool(got.get("ok") and got.get("verified")) and got.get("picked") == s["value"], got.get("why") or ("chose %r" % got.get("picked"))
        elif e.get("arr") or e.get("role") == "combobox":
            await page.click(css, timeout=5000, force=True)
            await page.wait_for_timeout(700)
            seen = await page.evaluate(LD.PICK_JS, {"want": "", "anchor": css, "first": False, "prefer": []}) or {}
            await page.keyboard.press("Tab")
            s["options"] = seen.get("options") or []
            want = value_for(label)
            want = want if want != "Example answer" else (s["options"] or [""])[0]
            got = await LD._typeahead(page, css, want, label) or {}
            s.update(act="list", value=str(got.get("picked") or want), ok=bool(got.get("picked")), why=str(got.get("why") or "no row could be chosen"))
        else:
            s.update(act="fill", value=value_for(label, e.get("type") or ""))
            if e.get("type") == "date":
                s["value"] = "2027-02-01"
            await page.fill(css, s["value"], timeout=8000)
            await page.keyboard.press("Tab")
            await page.wait_for_timeout(150)
            s["ok"] = bool(str(await page.evaluate(LD.READ_JS, css) or "").strip())
    except Exception as x:
        s["why"] = "%s: %s" % (type(x).__name__, " ".join(str(x).split())[:160])
    return s


async def record(url: str, title: str = "", out: str = "recordings", log=print) -> dict:
    LD, KN, TB = _engine()
    from playwright.async_api import async_playwright
    exe = await asyncio.to_thread(find_browser)
    host = urllib.parse.urlparse(url).netloc.lower()
    name = re.sub(r"[^a-z0-9]+", "-", (host + "-" + (title or "form")).lower()).strip("-")[:80]
    os.makedirs(out, exist_ok=True)
    base = os.path.join(out, name)
    r = {"mark": MARK, "url": url, "form": "", "stopped": "", "steps": [], "fields": [], "errors": [], "missing": []}
    async with async_playwright() as p:
        b = await p.chromium.launch(headless=True, **({"executable_path": exe, "args": ["--headless=shell", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"]} if exe else {}))
        ctx = await b.new_context(viewport={"width": 1280, "height": 900})
        ctx.set_default_timeout(10000)
        await ctx.add_init_script("(" + NO_SEND_JS + ")()")

        async def guard(route):                      # the second lock: a page that posts itself away is stopped on the wire
            q = route.request
            await (route.abort() if q.is_navigation_request() and q.method != "GET" else route.continue_())
        await ctx.route("**/*", guard)
        await ctx.tracing.start(screenshots=True, snapshots=True)
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            page = await _to_form(ctx, page, title, r, LD, TB, log)
            r["form"] = page.url
            snap = await page.evaluate(LD.ENUM_JS) or {}
            els = [e for e in snap.get("els") or [] if e["tag"] in ("input", "textarea", "select") or e.get("role") == "combobox"]
            if any(e.get("type") == "password" for e in els) or any(a in urllib.parse.urlparse(page.url).netloc for a in ACCOUNT):
                r["stopped"] = "this site wants an account first: only the sign-in page is recorded, nothing was typed"
                r["fields"] = [{"q": e.get("label"), "kind": e.get("type") or e["tag"], "options": e.get("opts") or [], "ok": None} for e in els]
            elif not els:
                r["stopped"] = "no form was found; buttons seen: %s" % [e.get("text") or e.get("label") for e in snap.get("els") or []][:12]
            else:
                asked = set()
                for _ in range(3):                   # an answer can open another question
                    todo = [e for e in els if e.get("type") not in ("radio", "checkbox", "search", "submit", "button", "file", "password") and (e.get("css"), e.get("label")) not in asked
                            and not (e.get("val") or "").strip()]
                    if not todo:
                        break
                    for e in todo:
                        asked.add((e.get("css"), e.get("label")))
                        s = await _field(page, e, LD)
                        r["steps"].append(s)
                        log("  [%s] %s = %s %s" % ("x" if s["ok"] else " ", s["q"][:60], s["value"][:40], "" if s["ok"] else "<- " + s["why"]))
                    snap = await page.evaluate(LD.ENUM_JS) or {}
                    els = [e for e in snap.get("els") or [] if e["tag"] in ("input", "textarea", "select") or e.get("role") == "combobox"]
                await _groups(page, snap, r, LD)

                async def first(question, options):
                    return options[0]

                def ticked(t):                       # the engine says what it ticked and whether it stayed
                    log("  " + t)
                    m = re.match(r"\[known\] (['\"])(.*?)\1 -> (.*?)   \(", t)
                    if m:
                        r["steps"].append({"act": "check", "q": m.group(2), "value": m.group(3), "kind": "checkbox", "ok": "DID NOT STICK" not in t, "why": "the tick did not stay"})
                await KN.fill_checkgroups(page, log=ticked, decide=first)
                snap = await page.evaluate(LD.ENUM_JS) or {}
                r["missing"] = [m.get("label") for m in snap.get("missing") or []]
                r["fields"] = [{"q": s["q"], "kind": s.get("kind"), "options": s.get("options") or [], "ok": s["ok"], "why": "" if s["ok"] else s.get("why", "")} for s in r["steps"] if s["act"] not in ("click", "open")]
            r["errors"] = [x.get("msg") if isinstance(x, dict) else str(x) for x in snap.get("errors") or []]
            r["buttons"] = [t for t in ((e.get("text") or e.get("label") or "") for e in snap.get("els") or [] if e["tag"] == "button" or e.get("type") == "submit") if SENDS.search(t)]
            r["uploads"] = await page.locator("input[type=file]").count()
            r["human_check"] = await page.evaluate(CHECK_JS)
        except Exception as x:
            r["stopped"] = "%s: %s" % (type(x).__name__, " ".join(str(x).split())[:240])
        try:
            await page.screenshot(path=base + ".png", full_page=True)
            await ctx.tracing.stop(path=base + ".trace.zip")
        except Exception as x:
            log("no picture or trace: %s" % type(x).__name__)
        await b.close()
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump(r, fh, ensure_ascii=False, indent=1)
    with open(base + ".play.py", "w", encoding="utf-8") as fh:
        fh.write(script(url, r["steps"]))
    r["files"] = [base + x for x in (".json", ".play.py", ".trace.zip", ".png") if os.path.exists(base + x)]
    return r


async def _groups(page, snap, r, LD) -> None:
    """Radio groups: the first answer, ticked by the engine's function."""
    done = set()
    for e in snap.get("els") or []:
        q = e.get("question") or ""
        if e.get("type") != "radio" or q in done or e.get("chosen"):
            continue
        done.add(q)
        opts = [x.get("label") for x in snap["els"] if x.get("type") == "radio" and x.get("question") == q]
        got = await page.evaluate(LD.CHECK_JS, {"sel": "[data-jhw-idx='%d']" % e["i"]}) or {}
        await page.wait_for_timeout(200)
        r["steps"].append({"act": "check", "q": q, "value": e.get("label") or "", "kind": "radio", "options": opts, "ok": bool(got.get("checked")), "why": got.get("why") or "the tick did not stay"})


def main(argv=None) -> int:
    a = argparse.ArgumentParser()
    a.add_argument("url")
    a.add_argument("--title", default="")
    a.add_argument("--out", default="recordings")
    a = a.parse_args(argv)
    r = asyncio.run(record(a.url, a.title, a.out))
    bad = [f for f in r["fields"] if f.get("ok") is False]
    print("\nform: %s\nquestions: %d, our engine failed on: %d%s" % (r["form"] or "-", len(r["fields"]), len(bad), "".join("\n  - %s: %s" % (f["q"], f["why"]) for f in bad)))
    print("still empty and required: %s\nended: %s\nfiles: %s" % (r["missing"] or "none", r["stopped"] or "before Submit, as always", ", ".join(r["files"])))
    return 0 if r["fields"] else 1


if __name__ == "__main__":
    sys.exit(main())
