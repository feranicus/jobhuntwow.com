"""NO JOB BEHIND THE LINK (2026-12-27, Delinea: "There is clearly no job there!!! why the heck we are wasting so many resources"). The real worker nodes and the real server functions; the web is a table of answers, the
form and the models are counters. Invented people."""
import io
import json
import os
import sys
import tempfile
import time
import types
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_gone_")
ME = "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_OUT_DIR=TMP, JHW_ASK_DIR=os.path.join(TMP, "asks"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), AUTOPILOT_USERS=ME, JHW_GONE_LOOK="1",
                  AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"), GMAIL_SENDER=ME, GMAIL_SA_B64="x", JHW_EGRESS_LOOKUP="0", ALERT_DELIVERY="0", JHW_AUTOPILOT="1")
for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_SLOT", "BRAVE_SEARCH_KEY"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
from app import autopilot as ap, mailapply as MA, mailrun as MR, people_search as PS, tracker as TR  # noqa: E402
import autopilot_worker as w  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:700]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


DEAD = "Job not found The job you requested was not found. Please check the link and try again, or contact the employer. Powered by Ashby Privacy"
LIVE = "Program Manager at Acme. " + "You plan and deliver projects with customers. " * 60
WEB, ASKED = {}, []


def web(req, timeout=0, **k):
    u = req if isinstance(req, str) else req.full_url
    code, text = WEB.get(u, (0, ""))
    if not code:
        raise urllib.error.URLError("not in the table")
    if code >= 400:
        raise urllib.error.HTTPError(u, code, "x", {}, io.BytesIO(text.encode()))
    r = io.BytesIO(text.encode())
    r.status, r.url, r.headers = code, u, {}
    r.__enter__ = lambda *a: r
    return r


w.urllib.request.urlopen = web
w.render_posting = lambda url, *a, **k: (w._SEEN.update({url: {"status": WEB.get(url, (0, ""))[0], "final": url}}), (WEB.get(url, (0, ""))[1], ""))[1]
w.panel_ask = lambda m, q: ASKED.append(q) or json.dumps({"kind": "gone", "quote": "Este puesto ya no existe, no longer here"})
w.route_home = lambda *a, **k: ""
said, forms = [], []
w.tell = lambda t, *a, **k: said.append(t)
w.apply = lambda job, *a, **k: forms.append(job["url"]) or ("applied", "x")
w.remember_job = lambda *a, **k: forms.append("remembered")
ap.is_main = lambda o: str(o).lower() == ME
GOOD = json.dumps({"rule": "quorum: 2 of 2 models scored >= 5", "votes": [{"model": "a", "score": 8, "why": "his field"}]})
MA.documents = lambda owner, jid: ([("resume_a.pdf", b"%PDF-1" * 400), ("cover_letter_a.pdf", b"%PDF-2" * 300)], {"language": "en", "jd": {"company": "Acme"}}) if jid.startswith("j") else (_ for _ in ()).throw(FileNotFoundError())
ASH = "https://jobs.ashbyhq.com/acme/%s/application"
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO campaigns(id, owner, state, params) VALUES ('c1', ?, 'active', '{}')", (ME,))


def job(i, score="", jid="", url="", title="Program Manager"):
    with ap._lock, ap._con() as c:
        c.execute("INSERT INTO items(id, campaign, owner, url, title, company, location, state, stage, why, score, job_id, worker, handoff, lease_until, updated, created, attempts) VALUES (?, 'c1', ?, ?, ?, ?, 'Berlin, Germany', 'working', '', '', ?, ?, ?, 0, ?, ?, 1, 1)",
                  (i, ME, url or ASH % i, title, "Acme " + i, score, jid, w.NAME[:60], time.time() + 900, int(time.time())))
    return dict(ap.item_owner(i))


def call(path, body=None, **k):
    i, v = body.get("item"), path.rsplit("/", 1)[1]
    if v == "gone":
        return {"did": MR.gone(body["worker"], i, body["why"], body["job_id"])}
    if v == "report":
        return ap.report(body["worker"], i, body["state"], body["stage"], body["why"], line=body.get("line", ""))
    return {}


w.call = call


def waiting(i):
    with ap._con() as c:
        MR._table(c)
        r = c.execute("SELECT state FROM mail_run WHERE item=?", (i,)).fetchone()
    return r[0] if r else ""


print("[1] Delinea: the site says 404")
WEB[ASH % "dead"] = (404, DEAD)
it = job("dead", GOOD, "j1")
got = w.n_fetch({"item": it})
ck(got.get("outcome") == "gone" and "not found" in got["outcome_why"], "the reader keeps the 404 and what the page says", got)
ck(w._route("qualify")(dict(got, item=it)) == "finish" and not ASKED, "straight to the end: no model, no documents, no form", ASKED)
w.n_finish(dict(got, item=it, job_id="j1"))
r = ap.item_owner("dead")
ck(r["state"] == "hold" and r["why"].startswith("No longer online") and waiting("dead") == "waiting", "it fits and its papers are there: the letters to the company are next", r)
ck(ap.item_owner("dead")["worker"] == "" and not r["handoff"], "the worker is free for the next job")
it = job("new")
WEB[ASH % "new"] = (404, DEAD)
w.n_finish(dict(w.n_fetch({"item": it}), item=it))
ck(ap.item_owner("new")["state"] == "rejected" and waiting("new") == "" and not ASKED, "never scored: off the list, nothing spent", ap.item_owner("new"))

it = job("bad", json.dumps({"verdict": "hold", "votes": [{"model": "a", "score": 2, "why": "sales"}]}), "j9")
WEB[ASH % "bad"] = (404, "Oops")
keep, w.render_posting = w.render_posting, lambda url, *a, **k: ("", "")
got = w.n_fetch({"item": it})
w.render_posting = keep
ck(got.get("outcome") == "gone" and "404" in got["outcome_why"], "the code alone is enough when the browser reads nothing", got)
w.n_finish(dict(got, item=it, job_id="j9"))
ck(ap.item_owner("bad")["state"] == "rejected" and waiting("bad") == "", "papers there, but it does not fit: no letter", ap.item_owner("bad"))

print("[2] closed after the documents were written")
it = job("late", GOOD, "j2")
WEB[ASH % "late"] = (200, LIVE)
long_ = {"jd": LIVE, "job_id": "j2", "apply_url": ASH % "late"}
ck(not w.n_fetch({"item": it, "cached": long_}).get("outcome"), "still there: it goes on")
WEB[ASH % "late"] = (404, DEAD)
got = w.n_fetch({"item": it, "cached": long_})
ck(got["outcome"] == "gone" and got["jd"] == LIVE and got["job_id"] == "j2", "the remembered posting does not hide that the job is gone; its text stays for the letters", got)
got = w.n_apply({"item": it, "apply_url": ASH % "late", "files": [], "jd": LIVE, "job_id": "j2"})
ck(got.get("outcome") == "gone" and not forms, "asked once more right before the form", (got, forms))
w.fresh_documents = lambda *a, **k: forms.append("documents") or {"ok": True, "files": []}
it = job("his", GOOD, "j3")
WEB[ASH % "his"] = (404, DEAD)
ck(w.handoff(dict(it, session=True, auto=True))[0] == "gone" and not forms, "his own button: no document, no form", forms)
ck(said and said[-1].startswith("NO LONGER ONLINE: Program Manager - Acme his") and "gets your letters" in said[-1], "and he is told", said)

print("[3] not gone")
it = job("wall")
WEB[ASH % "wall"] = (403, "Just a moment... Verify you are human")
got = w.n_fetch({"item": it})
ck(got.get("outcome") != "gone", "a page that refuses us is not a missing job", got)
it = job("down")
ck(w.n_fetch({"item": it}).get("outcome") != "gone" and w.no_job(ASH % "down", "x") == "", "no answer at all is not a missing job")
it = job("short", title="Koordinator")
WEB[ASH % "short"] = (200, "Koordinator (m/w/d) in Berlin. Bitte bewerben Sie sich per Mail. " * 3)
got = w.n_fetch({"item": it})
ck(got.get("outcome") != "gone", "a model's quote that does not stand on the page counts for nothing", (got, len(ASKED)))
ck(len(ASKED) >= 1, "only a short page nobody knows is shown to a model")

print("[4] Himalayas refuses our reader, its own search does not")
H = "https://himalayas.app/companies/acme/jobs/program-manager-1234567890"
real = w.urllib.request.urlopen


def him(jobs):
    def f(req, timeout=0, **k):
        u = req if isinstance(req, str) else req.full_url
        if "/jobs/api/search" in u:
            r = io.BytesIO(json.dumps({"totalCount": len(jobs), "jobs": jobs}).encode())
            return r
        raise urllib.error.HTTPError(u, 403, "x", {}, io.BytesIO(b"no"))
    return f


w.employer_posting = lambda *a, **k: ("", "not found")
w.urllib.request.urlopen = him([{"guid": H, "title": "Program Manager", "companyName": "Acme", "description": "<p>%s</p>" % LIVE}])
got = w.n_fetch({"item": job("him", url=H)})
ck("deliver projects" in got["jd"] and not got.get("outcome"), "the whole posting comes from there", (len(got["jd"]), got.get("outcome")))
w.urllib.request.urlopen = him([])
got = w.n_fetch({"item": job("him2", url=H)})
ck(got.get("outcome") == "gone" and "Himalayas does not list" in got["outcome_why"], "not listed: gone", got)
w.urllib.request.urlopen = real

print("[5] the letters")
app = {"task": "run the rollout", "proof": "I ran such rollouts"}
for lang, a, b in (("en", "no longer online", "similar one"), ("de", "nicht mehr online", "hnliche Position")):
    t = MA.compose("Program Manager", "Acme", "https://x.test/1", "Me Myself", lang, "", dict(app, gone=True))[1]
    ck(a in t and b in t and a not in MA.compose("Program Manager", "Acme", "https://x.test/1", "Me Myself", lang, "", app)[1], "%s: says that he knows it, and only then" % lang, t)
PS.off = lambda *a, **k: ""
MR.GAP_S = 0
box = []
MA._gmail_send = lambda raw: box.append(raw) or "gm-%d" % len(box)
with ap._con() as c:
    n = c.execute("SELECT COUNT(*) FROM mail_run WHERE run='gone'").fetchone()[0]
    ck(n == 2 and MR.view(c, ME) == {}, "they do not disturb the numbers beside his button", n)
seen = {}
w.by_email = lambda it, *k, **kk: seen.update(it) or ("nothing", "nobody found")
w.call_quiet = lambda path, body: MR.finish(body["worker"], body["item"], body["state"], body["why"]) and {}
got = ap.claim("twin", owners=[ME], mail=True)["item"]
w.NAME = "twin"
w.letters(got)
ck(seen.get("gone") is True, "the letter is told that the posting is gone")
ck(ap.item_owner(got["id"])["state"] == "rejected", "no job and nobody to write to: it is over", ap.item_owner(got["id"]))
ck(ap.retryable("rejected", "No longer online: x") is False and ap.retryable("hold", "No longer online: x") is False and ap.retryable("hold", "stuck") is True, "a job that is gone is never tried again")
print("test_gone: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
