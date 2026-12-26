"""ENVELIO ON PERSONIO (2026-12-26): a German form got the US phone number, took five minutes and never pressed Submit. The rules run always; the form runs
in a real browser when JHW_CHROMIUM is set, else NOT MEASURED. No internet, an invented person, no model."""
import asyncio
import http.server
import os
import sys
import tempfile
import threading
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_per_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_SUBMIT_WAIT_S="3", JHW_AUTOPILOT="1",
                  JHW_JOB_TITLE="Technical Project Manager (all genders)")
os.environ.pop("JHW_JOB_REGION", None)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
CHROME = os.getenv("JHW_CHROMIUM", "") if os.path.exists(os.getenv("JHW_CHROMIUM", "") or "-") else ""
try:
    import playwright.async_api  # noqa: F401
except Exception:
    CHROME = ""
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:500]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


print("[1] a mention of the USA does not make a job American")
from app import usjob as U, rebuild as RB, tracker as TR  # noqa: E402
DE = ("Wir sind ein bodenst\u00e4ndiges Team. Du bist verantwortlich f\u00fcr unsere Projekte und koordinierst die Kunden mit dem Team. Option zum mobilen Arbeiten "
      "(bis zu drei Monate pro Jahr von \u00fcberall in der EU oder den USA).")
T = "Technical Project Manager (all genders)"
for loc in ("Cologne / Remote from Germany", "Remote", "", "Remote, Germany"):
    ck(U.region(loc, DE, T) == "", "%r with that German text" % loc)
for loc, txt, want in (("Remote", "You must be based in the United States.", True), ("Remote", "Benefits: 401(k).", True), ("Remote (US)", DE, True), ("Remote", "Join our team in the USA.", True),
                       ("Remote", "Offices in Germany and the USA.", False), ("Remote", "Our customers are in the EU and the USA.", False), ("Remote from Spain", "in the USA", False),
                       ("Remote", "Salary 90,000 EUR. Travel to the USA.", False), ("Remote - Full time", "Work authorization: authorized to work in the US.", True)):
    ck(U.is_us(loc, txt, "Project Manager") is want, "%r + %r -> %s" % (loc, txt[:44], want))
import autopilot_worker as w  # noqa: E402
ck(w._region({"region": ""}, "US") == "" and w._region({"region": None}, "US") == "US" and w._region({"region": "US"}, "") == "US", "today's answer replaces an old wrong 'US'")
ROWS = [{"job_id": "a", "location": "United States", "stage": "tailored", "title": T, "employer": "Acme", "jd_text": DE, "jd_url": "https://acme.example.org/1", "sent_ts": 0},
        {"job_id": "b", "location": "United States", "stage": "tailored", "title": "PM", "employer": "B", "jd_text": "401(k), Austin", "jd_url": "", "sent_ts": 0},
        {"job_id": "c", "location": "United States", "stage": "applied", "title": T, "employer": "C", "jd_text": DE, "jd_url": "", "sent_ts": 5}]
TR.rows, TR.get, moved = (lambda **k: ROWS), (lambda j: next(r for r in ROWS if r["job_id"] == j)), []
TR.set_location = lambda j, v: moved.append((j, v)) or True
ck(RB.undo_wrong_us("owner@example.org") == 1 and moved == [("a", "Remote")], "a card I marked American by mistake goes back; a real one and a sent one stay", moved)
ck(any("not a US job" in x for x in RB.stale_reasons({"region": "US", "region_contact": "x", "region_check": "ok"}, dict(ROWS[0], location="Remote"))), "...and its US documents are redone")

ck(w.verdict_of("[llm_driver] DONE | note=filled in completely; Submit stays locked until the human check is ticked")[0] == "captcha", "a finished form behind a human check waits for his tick, it did not fail")

print("[2] the form")
PAGE = """<h1>Technical Project Manager (all genders)</h1><form id=F>
%s<div class=field><b>Dokumente</b> Lebenslauf* <input type=file id=cv></div><div id=cf-turnstile style="height:60px">check<input type=hidden id=cf-chl-widget-x_response></div>
<script src="https://challenges.cloudflare.com/turnstile/v0/api.js"></script><button type=submit disabled>Bewerbung senden</button></form>
<script>const F=document.getElementById('F'),b=F.querySelector('button'),t=document.getElementById('cf-chl-widget-x_response');
const M=%s; if(M)setTimeout(()=>{t.value='passed'},M);
setInterval(()=>{b.disabled=!t.value},200);
F.onsubmit=e=>{e.preventDefault();const o={};F.querySelectorAll('[id^=field-]').forEach(x=>o[x.id.slice(6)]=x.tagName=='SELECT'?x.options[x.selectedIndex].text:x.value);
fetch('/sent',{method:'POST',body:JSON.stringify(o)}).then(()=>document.body.innerHTML='<h1>Vielen Dank f&uuml;r deine Bewerbung!</h1><p>Your application has been submitted.</p>')};</script>"""


def field(i, label, kind="text", opts=()):
    star = "" if label in ("Vorname", "Nachname", "Pronomen", "Ort") else "*<br>(erforderlich)"
    ctl = "<select id=field-%s><option value=''>Bitte ausw&auml;hlen</option>%s</select>" % (i, "".join("<option value='v%d'>%s</option>" % (k, o) for k, o in enumerate(opts))) if opts else "<input id=field-%s type=%s>" % (i, kind)
    return "<div class=wrap><label for=field-%s>%s%s</label><div class=form-control>%s</div></div>\n" % (i, label, star, ctl)


FIELDS = "<p>Name* (erforderlich)</p>" + "".join([field("first_name", "Vorname"), field("last_name", "Nachname"), field("pron", "Pronomen"), field("email", "E-Mail", "email"), field("phone", "Telefon"), field("location", "Ort"),
          field("available_from", "Verf&uuml;gbar ab"), field("salary", "Gehaltsvorstellung"), field("source", "Wie hast du uns gefunden?", opts=("Glassdoor", "Google", "LinkedIn", "Sonstiges")),
          field("lives", "Wohnst du bereits in Deutschland oder Spanien oder bist umzugsbereit?", opts=("Ja, ich lebe bereits in Deutschland/Spanien", "Ja, ich w&uuml;rde nach Deutschland/Spanien umziehen", "Nein")),
          field("energy", "Hast du Kenntnisse in der Energiebranche, insbesondere im Bereich elektrischer Stromnetze?")])
MD = """## identity
- full_name: Eva Example
- first_name: Eva
- last_name: Example
- pronouns: She/Her
## contact
- email: eva@example.org
- phone: +4915100000000
- city: Berlin
- country: Germany
## us_presence
- us_phone: +13025550100
- us_city: Lewes
- us_salary_expectation_usd: 130000
## screening_defaults
- salary_expectation: 120000
- salary_expectation_eur: 120000
- how_did_you_hear: LinkedIn
"""


async def drive(port, mode):
    import json
    import workday_wd as WD
    WD.CAND_MD = os.path.join(TMP, "candidate.md")
    open(WD.CAND_MD, "w", encoding="utf-8").write(MD)
    import llm_driver as D
    from playwright.async_api import async_playwright as real
    D._DEF_CACHE.clear()
    for f in ("resume.pdf",):
        open(os.path.join(TMP, f), "wb").write(b"%PDF-1.4 x")
    calls = []

    async def model(*a, **k):
        calls.append("model")
        raise RuntimeError("no model in this test")

    async def essay(q, *a, **k):
        calls.append("essay")
        return {"value": "Grundkenntnisse aus einem Projekt.", "via": "documents"}

    async def none(*a, **k):
        return None
    D._llm, D._jev_next, D.FA, D.SNAP, D.INT = model, none, None, None, None
    if D.ES is not None:
        D.ES.write = essay
    box = {}

    async def connect(pw):
        b = await pw.chromium.launch(headless=True, executable_path=CHROME, args=["--headless=shell", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"])
        ctx = await b.new_context()
        await ctx.route("**://challenges.cloudflare.com/**", lambda r: r.abort())
        box["page"] = await ctx.new_page()
        return b, ctx, box["page"]
    D._connect, D.async_playwright = connect, real
    t0 = time.time()
    r = await D.run("facts", url="http://127.0.0.1:%d/%s" % (port, mode), max_steps=12)
    return r, calls, time.time() - t0, [json.loads(x) for x in SENT]

SENT = []
if not CHROME:
    print("  NOT MEASURED: no browser on this machine (set JHW_CHROMIUM)")
else:
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((PAGE % (FIELDS, {"/passes": "9000", "/never": "0"}.get(self.path, "0"))).encode())

        def do_POST(self):
            SENT.append(self.rfile.read(int(self.headers["content-length"])).decode())
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    r, calls, secs, got = asyncio.run(drive(s.server_port, "passes"))
    g = got[0] if got else {}
    want = {"first_name": "Eva", "last_name": "Example", "pron": "She/Her", "email": "eva@example.org", "phone": "+4915100000000", "location": "Berlin", "salary": "120000", "source": "LinkedIn",
            "lives": "Ja, ich lebe bereits in Deutschland/Spanien", "energy": "Grundkenntnisse aus einem Projekt."}
    ck({k: g.get(k) for k in want} == want and len(got) == 1, "sent once, every field right, the German ones on a German job", (got, r["note"]))
    ck(__import__("re").fullmatch(r"\d\d\.\d\d\.20\d\d", g.get("available_from", "")) is not None, "the date the way Personio reads it", g.get("available_from"))
    ck(calls == ["essay"] and r.get("submitted"), "no model step; one written answer; the site confirmed it", (calls, r["note"]))
    ck(secs < 45, "fast", secs)
    print("     %.0f s, 9 of them waiting for the check" % secs)
    SENT.clear()
    r, calls, secs, got = asyncio.run(drive(s.server_port, "never"))
    ck(got == [] and not r.get("submitted") and "human check" in r["note"], "the check did not pass: held for his tick, nothing sent, nothing pressed", (got, r["note"]))

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
