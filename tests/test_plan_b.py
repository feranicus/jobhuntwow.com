"""24 December 2026: 222 Telegram messages in 23 hours, 3 applications sent. Every cause found in them is RUN here, offline.

  1  "Applied" is the site's word or Gmail's, never an inference
  2  the questions he was asked: none of them reaches his phone any more
  3  other companies' sign-in buttons are not offered; a click that changes nothing twice ends; a pop-up is closed
  4  a dead browser or a dead home connection stops the queue, not a job, and is told once
  5  one job's question never appears under another job's name; open questions come as ONE list
  6  the employer's own site, then a mail - with documents of this job, once, and never called "Applied" on a guess
  7  a release that changed Electronic deploys Electronic
"""
import asyncio
import json
import os
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_planb_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_OUT_DIR=TMP, JHW_ASK_DIR=os.path.join(TMP, "asks"), JHW_HOME_PROXY="http://bridge:1055",
                  AUTOPILOT_USERS="me@acme.test", EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_AUTOPILOT="1", GMAIL_SENDER="me@acme.test")
for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_SLOT", "JHW_ITEM_ID", "GMAIL_SA_B64", "JHW_JOB_REGION", "JHW_JOB_LOCATION"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:300]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


print("[1] what counts as sent")
import ashby as ASH  # noqa: E402
import confirm as CF  # noqa: E402
ck(not ASH._looks_submitted("Next steps: we will be in touch. Congratulations on your interest!", "https://jobs.ashbyhq.com/acme/customer-success-manager", True),
   "'next steps' and a job called Customer SUCCESS Manager are not a submission")
ck(ASH._looks_submitted("Your application was successfully submitted.", "https://jobs.ashbyhq.com/acme/1", False), "the site's own words are")
ck(not CF.page_confirmed("<h1>Career</h1>" + "<p>We are a success story. Danke!</p>" * 60)[0], "a long career page with 'Danke' in it is not a confirmation")
asrc = open(os.path.join(ROOT, "agent", "flows", "ashby.py"), encoding="utf-8").read()
ck("chromium.launch(" not in asrc and 'len(r.get("filled") or []) >= 15' not in asrc, "Ashby: no second browser, no 'the form was long, so it was sent'")

print("[2] the questions of 23 and 24 December")
import ask  # noqa: E402
import known as K  # noqa: E402
import answerbook as AB  # noqa: E402
F = {"requires_visa_sponsorship": "No", "authorized_in_germany_eu": "Yes", "authorized_in_us": "No", "citizenship": "Latvian (EU) and Israeli",
     "work_arrangement": "Remote", "how_did_you_hear": "LinkedIn", "worked_for_company_before": "No"}
YN = ["Yes", "No"]
SPON = ["I do not require now nor will I require in the future", "I require now", "I will require in the future"]
for q, o, want in (("Are you legally authorized to work in Germany without sponsorship?", YN, "Yes"),
                   ("Are you legally authorized to work in the United States without sponsorship?", YN, "No"),
                   ("Do you now or will you in the future require visa sponsorship to work in this role's location?", YN, "No"),
                   ("Do you now or will you in the future require visa sponsorship for this role?", SPON, SPON[0]),
                   ("Nationality", [], "Latvian"), ("Work arrangement preference", ["Remote", "Hybrid", "On-site"], "Remote")):
    got = K.answer(q, o, facts=F, employers=[])
    ck(got[0] == want, "%s -> %s" % (q[:70], want), got)
ck(all(K.answer(q, [], facts=F, employers=[])[1].startswith("start date") for q in ("Pick date...", "Earliest available start date", "What's your earliest possible start date?")),
   "every spelling of the start date, a bare 'Pick date...' too")
K.load = lambda p="": (F, [])


async def no_doc(q, o=()):
    return ""
AB.write = no_doc
rang = []


async def bridge(q, t):
    rang.append(q)
    return ""
ask._bridge, ask.channel, ask.UNATTENDED = bridge, (lambda: "bridge"), True
SEEN = ["Do you now or will you in the future require visa sponsorship for this role?",
        "One answer is needed to finish this application (none of my own sources covers it).\n\nQ: Pick date...\n\nReply with the answer in your own words.",
        "The application page only shows an 'Apply With Indeed' button, and clicking it repeatedly hasn't advanced the form. Should I proceed via Indeed?",
        "The page still only shows an 'Apply With Indeed' button and clicking it does not open the application form. Could you please sign in to Indeed in the browser session?",
        "A dialog is open on the page and it is blocking clicks on the email field and the 'Weiter' button. What does the dialog say, and which button in it should I press?",
        "The application is stuck on a Google sign-in page. Could you complete the Google sign-in manually, or tell me which sign-in method to use?",
        "What is your nationality?",
        "One answer is needed to finish this application (none of my own sources covers it).\n\nQ: Verify new password\n\nReply with the answer in your own words.",
        "Which of our products have you configured for a customer?"]
for q in SEEN:
    asyncio.run(ask.ask_human(q, timeout=1))
ck(rang == [], "nine questions of those two days: his phone rings for none of them", rang)
ck(ask.waited().get("door") == "later", "what nobody wrote down waits for the list")
asyncio.run(ask.ask_human("We sent a verification code to your email. Please enter the 6-digit code", timeout=1))
ck(len(rang) == 1, "a code only he receives still rings")

print("[3] the page")
import llm_driver as LD  # noqa: E402
els = [{"i": 0, "text": "Apply With Indeed", "label": ""}, {"i": 1, "text": "", "label": "First name"}, {"i": 2, "text": "Submit", "label": ""},
       {"i": 3, "text": "Continue with Google", "label": ""}, {"i": 4, "text": "", "label": "LinkedIn"}, {"i": 5, "text": "Bewerben mit XING", "label": ""}]
ck([e["i"] for e in LD.own_controls(els)] == [1, 2, 4], "Indeed, Google and XING buttons are gone; the LinkedIn FIELD stays", LD.own_controls(els))


class Pg:
    """A page with one dead button."""
    url = "https://jobs.acme.test/1"

    def __init__(self, n=9, url="", cover=0):
        self.clicks, self.n, self.cover, self.closed = 0, n, cover, 0
        self.url = url or self.url
        self.frames, self.keyboard = [], types.SimpleNamespace(press=self.key)

    async def key(self, k):
        self.closed += 1
        self.cover = 0

    async def evaluate(self, js, arg=None):
        if js == LD.ENUM_JS:
            return {"url": self.url, "els": [{"i": i, "tag": "button", "type": "button", "role": "", "label": "", "text": ("Apply With Indeed" if i == 0 and self.n == 10 else "Info %d" % i), "val": "", "placeholder": "", "css": ""}
                                             for i in range(self.n)], "missing": [], "errors": [], "review": False}
        if js == LD.OVERLAY_JS:
            if self.cover == 2:
                return {"closed": "", "form": True}
            hit, self.cover = self.cover, 0
            return {"closed": "Reject all" if hit else "", "form": False}
        return None

    async def click(self, sel, **k):
        if self.cover:
            raise RuntimeError("subtree intercepts pointer events")
        self.clicks += 1

    async def goto(self, *a, **k):
        return None

    async def wait_for_timeout(self, ms):
        return None

    async def wait_for_load_state(self, *a, **k):
        return None

    async def content(self):
        return ""

    async def bring_to_front(self):
        return None

    def set_default_timeout(self, ms):
        return None

    def locator(self, sel):
        class L:
            first = property(lambda s: s)

            async def count(self):
                return 1 if "data-jhw-idx" in sel else 0

            async def is_visible(self):
                return False
        return L()


class PW:
    async def start(self):
        return self

    async def stop(self):
        return None

    async def close(self):
        return None


SAW = []


def drive(pg, steps=45):
    said, moves = [], []

    async def conn(pw):
        return pw, None, pg

    async def model(msgs):
        moves.append(1)
        SAW.append(json.dumps(msgs))
        return '{"action":"click","i":0,"why":"go on"}'

    async def none(*a, **k):
        return None

    async def phone(*a, **k):
        rang.append("phone")
        return ""
    LD.async_playwright, LD._connect, LD._llm, LD._jev_next, LD._schema_prefill = PW, conn, model, none, none
    LD.FA = LD.SNAP = None
    ask.ask_human = phone
    LD.print = lambda *a, **k: said.append(" ".join(str(x) for x in a))
    try:
        r = asyncio.run(LD.run("FACTS", url=pg.url, asker=None, max_steps=steps, data={}))
    finally:
        del LD.print
    return r, "\n".join(said), len(moves)


rang.clear()
pg = Pg()
r, log, n = drive(pg)
ck(pg.clicks == 2 and "GAVE UP" in log and r["steps"] <= 8 and not rang, "a button that does nothing: clicked twice, then the run ends - not 45 steps, no message", (pg.clicks, r["steps"], r["note"]))
r, log, n = drive(Pg(url="https://secure.indeed.com/auth?x=1"))
ck(n == 0 and "external_auth_required" in r["note"], "the site sent us to Indeed's sign-in: over at once, nothing typed there", r["note"])
SAW.clear()
drive(Pg(n=10), 2)
ck(SAW and not any("Apply With Indeed" in x.split("ELEMENTS:")[1] for x in SAW), "WIRED: the model never sees the Indeed button")
pg = Pg(cover=1)
r, log, n = drive(pg)
ck(pg.clicks >= 1 and pg.closed == 0 and "closed 'Reject all'" in log, "a banner over the button is declined and the click goes through", (pg.clicks, log[-200:]))
pg = Pg(cover=2)
drive(pg, 3)
ck(pg.closed == 0 and pg.clicks == 0, "a dialog that holds a form is never thrown away with Escape", (pg.closed, pg.clicks))

print("[4] before every job")
import autopilot_worker as w  # noqa: E402
w.OUT, w.TOLD_FILE, w.HERE_FILE = TMP, os.path.join(TMP, ".told.json"), os.path.join(TMP, ".here")
sent, reps = [], []
real_tell = w.tell
w.tell = sent.append
w.report = lambda i, st="working", stage="", why="", **k: reps.append((st, why, k.get("line", ""))) or {"ok": True, "go": True}
resets = []
ck(w.preflight(now=1000, browser=lambda: True, home=lambda: 1 / 0) == "", "the browser answers and no home route is set: go")
ck("browser" in w.preflight(now=1000, browser=lambda: False, reset=lambda: resets.append(1)) and len(resets) == 1, "no browser: restarted once, then wait")
w._ROUTE["mode"] = "home"
w._PF.update(why="", told=False, n=0)
for t in range(0, 7200, 120):
    w.preflight(now=10000 + t, browser=lambda: True, home=lambda: {"state": "down"})
ck(len(sent) == 1 and "PC" in sent[0], "his PC is off for two hours: ONE message, and no job is opened against it", sent)
ck(w.preflight_wait() == 300, "it looks again every 5 minutes, not every 2")
ck(w.preflight(now=20000, browser=lambda: True, home=lambda: {"state": "on"}) == "" and len(sent) == 2 and "Back" in sent[1], "it goes on by itself and says so")
w._ROUTE["mode"] = "auto"
eng = os.path.join(TMP, "eng.py")
w.AGENT, w.publish_current, w.clear_current, w.control, w.call = eng, (lambda *a: None), (lambda: None), (lambda: ""), (lambda *a, **k: {})
IT = {"id": "it-1", "url": "https://jobs.acme.test/1", "title": "PM", "company": "Acme Robotics"}


def engine(text):
    with open(eng, "w", encoding="utf-8") as fh:
        fh.write("import os\nprint('ENV', os.environ.get('JHW_ENGINE_RUN'), os.environ.get('JHW_JOB_NAME'), os.environ.get('JHW_ATTEMPT_ID','')[:5])\nprint(%r)\n" % text)


for line in ("goto failed: Page.goto: net::ERR_TUNNEL_CONNECTION_FAILED at https://x", "not on Workday (chrome-error://chromewebdata/)",
             "BrowserType.connect_over_cdp: Timeout 30000ms exceeded", "BROWSER_DOWN: the live browser did not answer"):
    engine(line)
    ck(w.apply(dict(IT))[0] == "infra", "our fault, not the job's: %s" % line[:50])
engine("the form asks for a tunnel engineer")
ck(w.apply(dict(IT))[0] == "failed_attempt", "an ordinary failure stays one")
ck("ENV 1 PM at Acme Robotics it-1-" in open(os.path.join(TMP, "autopilot-it-1.log"), encoding="utf-8").read(), "the engine knows whose questions it asks")
sent.clear()
for n in range(3):
    reps.clear()
    w.n_finish({"item": dict(IT), "outcome": "infra", "outcome_why": "our side", "job_id": "j"})
    ck(reps[-1][0] == ("qualified" if n < 2 else "hold") and not sent, "%d. time: %s, no message" % (n + 1, reps[-1][0]), reps)

print("[5] whose question")
os.makedirs(w.ASK_DIR, exist_ok=True)
import jhw_bot as B  # noqa: E402
B.ASK_DIR, B.OUT = w.ASK_DIR, TMP
out = []
B._send = lambda t, *a, **k: out.append(t)
B._llm = lambda *a, **k: ""
B._late_take = B._vol_take = lambda q: None


def put(name, **k):
    with open(os.path.join(w.ASK_DIR, name), "w", encoding="utf-8") as fh:
        json.dump(dict({"ts": int(time.time()), "sent": False, "answered": False}, **k), fh)


put("1.json", q="Enter the code", item="it-old", job="PM at Old Corp")
B._current = lambda: {"item": "it-new", "title": "PM", "company": "New Corp", "lines": []}
B._pump_asks()
ck(out == [] and not os.path.exists(os.path.join(w.ASK_DIR, "1.json")), "a question of a job that is over is dropped, not shown over the next job", out)
put("2.json", q="Enter the code", item="it-new", job="PM at New Corp")
B._pump_asks()
ck(len(out) == 1 and "New Corp" in out[0], "and a live one carries the job that asked it", out)
put("3.json", q="x", item="it-1")
ck(w.close_asks("it-1") == 1 and os.path.exists(os.path.join(w.ASK_DIR, "2.json")), "an engine that ends takes its own open questions with it, nobody else's")
for f in os.listdir(w.ASK_DIR):
    os.remove(os.path.join(w.ASK_DIR, f))
for n, labs in enumerate((["Shoe size?", "Do you know COBOL?"], ["do you know cobol"], ["Shoe size?"])):
    w.write_followup(dict(IT, id="it-%d" % n, title="PM %d" % n), labs, "q")
out.clear()
B._pump_asks()
ck(out == [], "three parked forms: nothing is sent one by one")
now = time.time()
ck(w.ask_batch(now) == 2, "one list, every question once")
ck(w.ask_batch(now + 60) == 0, "and not again a minute later")
B._pump_asks()
ck(len(out) == 1 and "2 questions for 3 applications" in out[0] and out[0].count("COBOL") == 1, "ONE message, word for word (no model rewrites it)", out)
w.write_followup(dict(IT, id="it-9"), ["Do you know COBOL?"], "q")
ck(w.ask_batch(now + w.DIGEST_S + 5) == 0, "a fourth job with a question that is already open joins the list silently")
lst = next(os.path.join(w.ASK_DIR, f) for f in os.listdir(w.ASK_DIR) if "list" in f)
d = json.load(open(lst))
d.update(answered=True, answer="1: 43, 2: no" if d["labels"][0].startswith("Shoe") else "1: no, 2: 43")
d["answer"] = d["answer"].replace(", 2", "\n2")
json.dump(d, open(lst, "w"))
again, learned = [], {}
w.process_followups(remember=lambda q, a: learned.update({q: a}) or True, requeue=lambda i, why: again.append(i) or True)
ck(sorted(again) == ["it-0", "it-1", "it-2", "it-9"] and len(learned) == 2, "one reply: both answers kept, all four jobs go on", (again, learned))
w.tell = real_tell
ck(not w.said_before("APPLIED: PM - Acme", now) and w.said_before("APPLIED: PM - Acme", now + 5) and not w.said_before("APPLIED: PM - Acme", now + 90000), "the same words are sent once a day")
got = []
os.environ["TELEGRAM_BOT_TOKEN"] = ""
ask.TG_TOKEN, ask.TG_CHAT = "t", "c"


class Cl:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, params=None):
        got.append(params["text"])
        return types.SimpleNamespace(status_code=200, text="")
ask.httpx = types.SimpleNamespace(AsyncClient=lambda **k: Cl())
asyncio.run(ask.notify("ashby: stage=review. submit blocked by validation."))
ck(got == [], "an engine does not report its stages to his phone")
ask.UNATTENDED = False
asyncio.run(ask.notify("APPLIED: PM"))
ck(len(got) == 1, "the worker does tell him what was sent")

print("[6] when the form does not take it")
w.tell = sent.append
runs = []
job = dict(IT)


def go(res):
    return lambda j: runs.append(j["url"]) or res


r = w.own_site(IT, job, "captcha", "c", find=lambda i: ("https://careers.acme.test/pm", "index"), run=go(("applied", "ok")))
ck(r[1] == "applied" and runs == ["https://careers.acme.test/pm"], "the same job on the employer's own site is tried", r)
ck(w.own_site(IT, job, "captcha", "c", find=lambda i: ("https://jobs.acme.test/other", "x"), run=go(("applied", "")))[1] == "captcha" and len(runs) == 1, "never the same site again")
MAILS = []


def post(path, body):
    MAILS.append((path, body))
    return {"ok": True, "to": body["to"], "id": "m1"}


r = w.by_email(IT, "captcha", "captcha", "jd", find=lambda *a: {"to": ["jobs@acme.test", "info@acme.test"], "guessed": True}, post=post)
ck(r[0] == "emailed" and "not confirmed" in r[1], "guessed addresses: 'Emailed', never 'Applied'", r)
r = w.by_email(IT, "stuck", "s", "jd", find=lambda *a: {"to": ["hr@acme.test"], "guessed": False}, post=post)
ck(r[0] == "applied" and "m1" in r[1], "the posting's own address and Gmail's id: sent", r)
r = w.by_email(IT, "stuck", "s", "jd", find=lambda *a: {"to": ["hr@acme.test"], "guessed": False}, post=lambda *a: {"ok": False, "why": "no"})
ck(r == ("stuck", "s"), "a refusal changes nothing", r)
with open(os.path.join(TMP, "autopilot-it-1.log"), "a") as fh:
    fh.write("\n[llm_driver] clicking 'Submit' ...\n[llm_driver] submit clicked but NO confirmation found.\n")
k = len(MAILS)
ck(w.by_email(IT, "stuck", "s", "jd", find=lambda *a: {"to": ["hr@acme.test"], "guessed": False}, post=post)[0] == "stuck" and len(MAILS) == k,
   "Submit was pressed and the site said nothing: it may have arrived, so no second application by mail")
reps.clear()
sent.clear()
w.n_finish({"item": dict(IT), "outcome": "emailed", "outcome_why": "Emailed to jobs@acme.test", "job_id": "j"})
ck(reps[-1][0] == "hold" and sent and sent[-1].startswith("EMAILED"), "the card is not 'Applied'", (reps, sent))

print("[6b] his button \"Finish it automatically\": in two days not one mail left, because only the automatic road sent any")
import employer_mail as EM  # noqa: E402
keep = (w.graph, w._language_veto, w.is_board, w.fresh_documents, w.call, EM.fetch, EM.find)
w.graph = lambda: types.SimpleNamespace(get_state=lambda c: types.SimpleNamespace(values={"jd": "text"}))
w._language_veto, w.is_board, w.fresh_documents = (lambda *a: ""), (lambda u: False), (lambda *a, **k: {"ok": True, "files": []})
w.call, EM.fetch, EM.find = post, (lambda u: ""), (lambda *a, **k: {"to": ["jobs@acme.test", "info@acme.test"], "guessed": True})
for n, (state, mails, says) in enumerate((("stuck", 1, "hold"), ("failed_attempt", 1, "hold"), ("needs_human", 1, "hold"), ("applied", 0, "applied"), ("captcha", 1, "hold"), ("skipped", 0, "rejected"))):
    k = len(MAILS)
    reps.clear()
    r = w.handoff(dict(IT, id="it-s%d" % n, session=True, auto=True), run=lambda j: (state, "why"))
    sent_ = [m for m in MAILS[k:] if m[0].endswith("/worker/email")]
    ck(len(sent_) == mails and reps[-1][0] == says and (not mails or "Emailed to jobs@acme.test" in str(reps[-1])), "%s: %s" % (state, "one mail, the card says so" if mails else "no mail"), (len(sent_), reps[-1:]))
with open(os.path.join(TMP, "autopilot-it-s9.log"), "w") as fh:
    fh.write("[llm_driver] clicking 'Submit' ...\n")
k = len(MAILS)
reps.clear()
w.handoff(dict(IT, id="it-s9", session=True, auto=True), run=lambda j: ("needs_human", "not confirmed"))
ck(len(MAILS) == k and "ALT EMAIL not sent: Submit was pressed" in str(reps), "Submit was pressed: no second application, and the live window says why", reps)
ck(not w.last_try({"attempts": 1}, "failed_attempt", 2) and w.last_try({"attempts": 3}, "failed_attempt", 2) and w.last_try({}, "stuck", 1), "a failed attempt is mailed only when no other attempt follows")
w.graph, w._language_veto, w.is_board, w.fresh_documents, w.call, EM.fetch, EM.find = keep

from app import autopilot as ap, mailapply as MA  # noqa: E402


def row(i, owner="me@acme.test", state="working"):
    with ap._lock, ap._con() as c:
        c.execute("INSERT OR REPLACE INTO campaigns(id, owner, state, params) VALUES ('c1', 'me@acme.test', 'active', '{}')")
        c.execute("INSERT OR REPLACE INTO items(id, campaign, owner, url, title, company, state, stage, why, job_id, worker, updated, created) "
                  "VALUES (?, 'c1', ?, ?, 'PM ' || ?, 'Acme', ?, 'applying', 'Sent by email', 'j', 'twin', 1, 1)", (i, owner, "https://jobs.acme.test/" + i, i, state))
        c.execute("UPDATE items SET score=? WHERE id=?", ('{"verdict": "qualified", "why": "his field"}', i))
    return ap.item_owner(i)


raws = []
mail = lambda raw: raws.append(raw) or "gm-%d" % len(raws)  # noqa: E731
docs = lambda o, j: ([("resume_acme.pdf", b"%PDF-1"), ("cover_letter_acme.pdf", b"%PDF-2")], {"lang": "de"})  # noqa: E731
a = MA.send(row("a"), ["jobs@acme.test", "info@acme.test"], True, name="Eva Example", mail=mail, docs=docs)
ck(a["ok"] and a["id"] == "gm-1" and b"resume_acme.pdf" in raws[0] and b"cover_letter_acme.pdf" in raws[0] and b"To: jobs@acme.test, info@acme.test" in raws[0],
   "one mail, both documents of this job", a)
ck(not MA.send(row("a"), ["jobs@acme.test"], True, name="E", mail=mail, docs=docs)["ok"] and len(raws) == 1, "never twice for one job")
import email  # noqa: E402
import email.policy  # noqa: E402
ck(email.message_from_bytes(raws[0], policy=email.policy.default)["Subject"] == "Bewerbung als PM a bei Acme: https://jobs.acme.test/a", "the subject he asked for: position, company, link", email.message_from_bytes(raws[0], policy=email.policy.default)["Subject"])
docs2 = lambda o, j: (docs(o, j)[0], {"lang": "en", "jd": {"company": "Acme Lea"}})  # noqa: E731
MA.send(dict(row("long"), url="https://wlt.wd3.myworkdayjobs.com/wl_careers/job/Remote-Work-From-Home-GBR/Implementation-Manager_R261001200-1"), ["jobs@acmelea.test"], True, name="E", mail=mail, docs=docs2)
ck(email.message_from_bytes(raws[-1], policy=email.policy.default)["Subject"] == "Application to position of PM long at Acme Lea: https://wlt.wd3.myworkdayjobs.com/wl_careers/job/Remote-Work-From-Home-GBR/Implementation-Manager_R261001200-1",
   "a long link stays whole, and the company is the one the letter greets", email.message_from_bytes(raws[-1], policy=email.policy.default)["Subject"])
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM mail_apply WHERE item='long'")
    c.execute("DELETE FROM items WHERE id='long'")
ck(not ap.retryable("hold", "Emailed to jobs@acme.test (guessed)") and ap.retryable("hold", "Waiting for your tick: x"), "an emailed job never goes through the form afterwards")
ck(not MA.send(row("b", "other@acme.test"), ["jobs@acme.test"], True, name="E", mail=mail, docs=docs)["ok"], "never for another account")
ck(not MA.send(row("c"), ["ceo@acme.test"], True, name="E", mail=mail, docs=docs)["ok"], "a guess is jobs@ or info@, not a person")
MA.COMPANY_MAX = 2
ck(MA.send(row("d"), ["jobs@acme.test"], True, name="E", mail=mail, docs=docs)["ok"] and "this week" in MA.send(row("e"), ["jobs@acme.test"], True, name="E", mail=mail, docs=docs)["why"],
   "a limit per company works when he sets one")
MA.COMPANY_MAX = 0


def nodocs(o, j):
    raise FileNotFoundError("x")


ck("documents" in MA.send(row("f"), ["jobs@b.test"], True, name="E", mail=mail, docs=nodocs)["why"], "no documents, no mail")


def lost(raw):
    raise TimeoutError("read timed out")


ck(not MA.send(row("g"), ["jobs@g.test"], True, name="E", mail=lost, docs=docs)["ok"] and "already" in MA.send(row("g"), ["jobs@g.test"], True, name="E", mail=mail, docs=docs)["why"],
   "a timeout may have been sent: it is not repeated")
row("h", state="applied")
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO mail_apply VALUES ('h', ?, 'hr@gone.test', 'gone.test', 0, 'x', 'sent')", (time.time(),))
back = {"from": "Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "subject": "Delivery Status Notification (Failure)", "body": "hr@gone.test could not be found"}
ck(MA.bounce(back) == "h" and ap.item_owner("h")["state"] == "hold", "a mail that comes back takes the word 'Applied' back", ap.item_owner("h")["why"])
ck(MA.bounce({"from": "HR <hr@gone.test>", "subject": "failure", "body": "hr@gone.test"}) == "", "an ordinary mail never does")
print("[6c] the page and the logs")
with ap._lock, ap._con() as c:
    ap._event(c, "a", "c1", "ALT EMAIL not sent: no address found, x")
ap.is_main = lambda o: o == "me@acme.test"
s = ap.status("me@acme.test", state="alt_email")
got = {r["id"]: r["alt_email"] for r in s["recent"]}
ck(set(got) == {"a", "d", "h"} and s["recent_counts"]["alt_email"] == 3 and s["recent_state"] == "alt_email", "'alt email sent' lists what Gmail took and what came back, not what is only maybe sent", (got, s["recent_counts"]))
ck(got["a"]["to"] == "jobs@acme.test, info@acme.test" and got["a"]["guessed"] and got["h"]["state"] == "bounced", "with the addresses and the state", got)
ck(any("ALT EMAIL SENT to jobs@acme.test, info@acme.test (guessed address): PM a - Acme" in e["line"] for e in s["events"]), "the live window has the line", [e["line"] for e in s["events"]][:6])
t = ap.read_log("alt_email").decode()
ck("sent 3, came back 1" in t and "SENT" in t and "CAME BACK" in t and "NOT KNOWN IF SENT" in t and "no address found, x" in t and "https://jobs.acme.test/a" in t, "the download has every mail and every 'no' with its reason", t)
ck("alt_email" not in ap.USER_LOG_KINDS and "alt_email" not in str(ap.status("other@acme.test").get("recent_counts", {}).get("alt_email") or ""), "his mails are nobody else's")
ck(ap.result_of("hold", "Emailed to jobs@acme.test (guessed)")["short"] == "Alt email sent" and ap.result_of("hold", "The email came back: x")["short"] == "Email came back", "two words on the row")
sc = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck('["alt_email", "Alt email sent"' in sc and '["alt_email", "alt email sent"]' in sc and "r.alt_email" in sc, "the button, the download and the tag are on the page")
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM items")
row("p1", state="qualified")
row("p2", state="qualified")
with ap._lock, ap._con() as c:
    c.execute("UPDATE campaigns SET params=?", (json.dumps({"retailor_only": True}),))
idle = ap.claim("twin").get("idle", "")
ck("WAITING FOR YOUR SEND: 2 repaired" in idle, "tailored jobs that wait for his word are named as that", idle or ap.item_owner("p1"))
ck(ap.send_all_repaired("other@acme.test") == 0 and ap.send_all_repaired("me@acme.test") == 2 and ap.claim("twin")["item"]["id"] in ("p1", "p2"), "'send' releases them")
ck(B.SEND_RX.match("send") and B.SEND_RX.match("Send them!") and not B.SEND_RX.match("send me the resume"), "the word on Telegram")

print("[7] the release")
import ship  # noqa: E402
os.environ.pop("SHIP_GATES_OFFLINE", None)
ship.AGENT_LIVE = os.path.join(TMP, "agent-live.json")
arg = types.SimpleNamespace(autopilot=False, no_stage=False)
ck(ship.agent_needs_deploy(arg), "never deployed from here, or unknown: Electronic ships")
ship.agent_is_live()
ck(not ship.agent_needs_deploy(arg), "nothing changed: it does not")
json.dump({"fp": "old"}, open(ship.AGENT_LIVE, "w"))
ck(ship.agent_needs_deploy(arg), "one changed byte: it does, without a flag")

print("\n%s" % ("FAILED: %s" % FAILS if FAILS else "ALL OK"))
sys.exit(1 if FAILS else 0)
