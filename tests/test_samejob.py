"""FRENCH JOBS AND DUPLICATES (29 Dec 2026, his words: "I saw lots of french jobs again and some were duplicates"). The titles and links are from his Telegram of 28 and 29 December,
the posting texts are invented. No network, no model: Jev is a function here."""
import asyncio
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "backend"), ROOT]
TMP, ME, OTHER = tempfile.mkdtemp(), "owner@example.org", "other@example.org"
os.environ.update({"JHW_TEST": "1", "DATA_DIR": TMP, "AUTOPILOT_DB": os.path.join(TMP, "a.sqlite"), "JHW_TRACKER_DB": os.path.join(TMP, "t.sqlite"), "PROFILES_DB": os.path.join(TMP, "p.sqlite"), "ALERTS_ENABLED": "0",
                   "AUTOPILOT_USERS": ME, "SESSION_SECRET": "x" * 40, "AUTOPILOT_TOKEN": "m" * 40, "JEV_API_KEY": "", "JHW_METER_DB": os.path.join(TMP, "m.sqlite")})
FAILS = []


def ck(c, m, d=""):
    print("  %s  %s%s" % ("ok  " if c else "FAIL", m, ("   " + str(d)[:260]) if d != "" else ""), flush=True)
    if not c:
        FAILS.append(m)


from app import autopilot as ap, electronic as EL, jev, lowpay as L, qualify as Q, rebuild as RB, samejob as S, tracker as T  # noqa: E402

print("[1] French: what he saw")
W = "https://www.welcometothejungle.com/en/companies/"
for t, loc, x, u, want in (
        ("Pre-Sales Engineer- France", "Remote", "", "https://himalayas.app/companies/upwind-security/jobs/pre-sales-engineer-france?utm_source=api", "Job in France"),
        ("Technical Project Manager", "", "", W + "56dlR5a/jobs/technical-account-manager_paris", "Job in France"), ("Technical Project Manager", "Remote", "", W + "9gb1rX1/jobs/technical-project-manager_paris_SKELL_JjNa4Yw", "Job in France"),
        ("Project Manager (French language required)", "", "", "", "Requires French"), ("Technical CRM Project Manager (French Speaking)", "UK", "", "", "Requires French"), ("Cheffe / Chef de projet technique", "", "", "", "Posting in French"),
        ("Project Manager", "Paris, France", "", "", "Job in France"), ("Project Manager", "Remote", "Acme\nLocation: Lyon, France\nWe build", "", "Job in France"),
        ("Project Manager", "Paris, France", "Our working language is English.", "", "Job in France"), ("Project Manager", "Paris, France; Berlin, Germany", "", "", ""), ("Project Manager", "Remote - EMEA", "", W + "a/jobs/project-manager_paris", ""),
        ("Project Manager", "Paris, Texas", "", "", ""), ("Project Manager France and Germany", "", "", "", ""), ("Project Manager", "Berlin", "", W + "a/jobs/project-manager_berlin", ""),
        ("Pre-sales Technical EDI Solutions Engineer (f/m/d) - with German or Spanish", "", "", "", ""), ("Sales Engineer DACH", "Berlin, Germany", "", "", "")):
    got = L.reject(t, loc, x, u)
    ck(got.startswith(want) if want else got == "", "%s / %s -> %s" % (t, loc or u[-28:] or "-", want or "stays"), got)
for s, want in (("You are fluent in English and French.", "French"), ("French is mandatory.", "French"), ("Excellent French and English.", "French"), ("Franz\u00f6sischkenntnisse sind erforderlich.", "French"), ("Dutch language skills on level C1.", "Dutch"),
                ("French is a plus.", ""), ("Fluent French is a plus.", ""), ("Very good French is nice to have.", ""), ("Fluent German or French.", ""), ("Our French customers must be served well.", ""), ("Polish the required documents with excellent polish.", ""), ("Fluent German and English required.", ""), ("Good command of the Spanish market is not required.", ""),
                ("A French bank with strong growth.", ""), ("Fluent English is essential.", "")):
    ck(L.needs("Project Manager", s) == want, "%s -> %s" % (s, want or "fine"), L.needs("Project Manager", s))
ck(L.own({"speaks": ["English", "French"]}, "Project Manager", "Paris, France", "French is mandatory.") == "" and L.own({"speaks": ["English"]}, "Project Manager", "Paris, France", "").startswith("Job in France"), "a member who speaks French keeps them")
ck(L.own({"speaks": ["English"]}, "Project Manager", "Paris, France", "Our working language is English.") == "", "never France is his rule: a member keeps a job there that is done in English")
ck([ap.short2(x) for x in ("Posting in French", "Requires French", "Job in France: Paris", "Duplicate of X - Y (#1)", "Low pay: India")] == ["French needed", "French needed", "Job in France", "Duplicate", "Low pay"], "the badge says it")

print("[2] Jev for what the words leave open")
seen = []


def jev_says(p):
    def f(state, q, caller):
        seen.append((state, q, caller))
        return {} if p is None else {"need": p}
    return f


async def vote(role, msgs):
    return '{"score": 9, "why": "fits"}'
JD = "Cloud software project with our teams. Languages in the team: English, French. " * 6
ask = lambda p, jd=JD, **k: asyncio.run(Q.qualify("IT Project Manager", "Acme", jd, "cv", ask=vote, location="Berlin", owner_rules=True, jev_yes=jev_says(p), **k))  # noqa: E731
ck(ask(0.9)["why"] == "Requires French" and "French" in seen[-1][1]["need"], "Jev is sure: refused", seen[-1][1])
ck(ask(0.6)["verdict"] == "qualified" and ask(None)["verdict"] == "qualified", "not sure, or no answer: the job goes on")
n = len(seen)
ck(ask(0.9, "Cloud software project with our teams. " * 9)["verdict"] == "qualified" and len(seen) == n, "a posting that names no such language costs no question")
asyncio.run(Q.qualify("Presales Manager", "Acme", JD, "cv", ask=vote, location="Berlin", owner_rules=True, jev_yes=jev_says(0.9)))
ck(len(seen) == n + 1, "also for a role that qualifies by its title")
ck(jev.yes({}, {"a": "x"}) == {} and jev.yes({}, {"a": "x"}, post=lambda *k: {"answers": {"a": {"noul": 0.7}}}) == {"a": 0.7} and jev.yes({}, {"a": "x"}, post=lambda *k: {"answers": {"a": {"noul": "?"}}}) == {}, "no key, an answer, nonsense")

print("[3] the same job")


def words(seed, n=300):
    import random
    r = random.Random(seed)
    return [("wort%s" % "abcdefghij"[r.randrange(10)] + "abcdefghij"[r.randrange(10)] + "abcdefghij"[r.randrange(10)]) for _ in range(n)]


def text(seed, change=0):
    w = words(seed)
    for i in range(change):
        w[-1 - i * (len(w) // max(1, change))] = "neu" + "abcdefghijklmnop"[i]
    return " ".join(w)


def P(t, co, x="", u=""):
    return dict(title=t, company=co, url=u, sk=S.sketch(x), text=x)


a0 = text(1)
ck(S.alike(S.sketch(a0), S.sketch(a0)) == 1 and S.alike(S.sketch(a0), S.sketch(text(2))) < 0.05 and S.alike([], S.sketch(a0)) is None and S.sketch("too short") == [], "the fingerprint tells equal from different, and unread from both")
mid = S.alike(S.sketch(a0), S.sketch(text(1, 12)))
ck(S.NEAR <= mid < S.SAME, "fixture: a posting with twelve changed places is 'close'", mid)
for x, y, want in (((P("PM", "Acme", "", "https://a.test/1?x=1")), P("Other", "Bcme", "", "https://a.test/1?y=2"), "same"), (P("Technical PM (m/w/d)", "Acme GmbH"), P("Technical PM", "Acme"), "same"),
                   (P("Senior Solutions Engineer | Germany | Remote", "Grafana Labs", a0), P("Senior Solutions Engineer | UK | Remote", "Grafana Labs", text(1, 2)), "same"),
                   (P("Technical Project Manager - Engineering", "Weekday AI", a0), P("Technical Project Manager - Engineering", "Prointegrate", a0), "same"),
                   (P("Project Manager (ERP Automation)", "BLP Digital AG", a0), P("Strategic Project Manager (ERP automation)", "BLP Digital", text(1, 12)), "ask"),
                   (P("Security Engineer", "OpenAI", a0), P("Security Engineer, Host Assurance", "OpenAI", text(2)), ""), (P("Project Manager", "Acme", a0), P("Project Manager", "Zeta", text(2)), ""),
                   (P("Project Manager", "Acme"), P("Project Manager", "Zeta"), ""), (P("Director Analyst, AI", "Gartner"), P("Director Analyst, Audit", "Gartner"), "")):
    got = S.compare(x, y)
    ck(got == want and S.compare(y, x) == want, "%s, %s = %s, %s -> %s" % (x["title"], x["company"], y["title"], y["company"], want or "two jobs"), got)

print("[4] before a job is scored")
ap.start(ME, [{"url": "https://j.test/%d" % i, "role": t, "company": c} for i, (t, c) in enumerate((("Project Manager (ERP Automation)", "BLP Digital AG"), ("Strategic Project Manager (ERP automation)", "BLP Digital"), ("ERP Project Manager", "Weekday AI"), ("ERP Project Manager", "Prointegrate"), ("Cloud Lead", "Acme")))])
with ap._lock, ap._con() as c:
    I = {r["url"][-1]: dict(r) for r in c.execute("SELECT * FROM items")}
asked = []


def says(p):
    return lambda x, y, post=None: asked.append((x["title"], y["title"])) or p


ck(S.check(I["0"], a0, says(0.99)) == "" and S.check(I["4"], text(9), says(0.99)) == "" and not asked, "the first one is new, and nobody is asked")
ck(S.check(I["1"], text(1, 12), says(0.5)) == "" and len(asked) == 1, "close, and Jev is not sure: a job of its own")
ck(S.check(I["1"], text(1, 12), says(0.99)) == "" and len(asked) == 1, "one pair is asked once")
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM samejob_asked")
got = S.check(I["1"], text(1, 12), says(0.9))
ck(got.startswith(ap.DUPLICATE_OF) and "BLP Digital AG" in got and not ap.retryable("rejected", got), "Jev is sure: a duplicate, for good", got)
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM samejob_asked")
ck(S.check(I["1"], text(1, 12), says(None)) == "" and S.check(I["1"], text(1, 12), says(0.9)) != "", "no answer is no duplicate, and is asked again")
ck(S.check(I["2"], text(5), says(0)) == "" and S.check(I["3"], text(5), says(0)).startswith("Duplicate of ERP Project Manager - Weekday AI"), "one posting under two recruiters")
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='rejected', why=? WHERE id=?", (ap.REJECTED_BY_YOU + ": low pay", I["2"]["id"]))
ck("you rejected" in S.check(I["3"], text(5), says(0)), "what he rejected does not come back under another name")
from app import main as MAIN  # noqa: E402
MAIN._ap_item_held = lambda req, w: I["3"]


async def never(*a, **k):
    raise AssertionError("a paid model was asked")
keep, Q.qualify = Q.qualify, never
got = asyncio.run(MAIN.autopilot_qualify(MAIN.WorkerReq(worker="twin", item=I["3"]["id"], jd_text=text(5)), "main"))
Q.qualify = keep
ck(got["verdict"] == "rejected" and got["why"].startswith("Duplicate of"), "through the real route: refused, no model asked", got["why"])
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET why='No tech' WHERE id=?", (I["2"]["id"],))
ck(S.check(I["3"], text(5), says(0)) == "", "what a model rejected is judged again")
ck(S.check(dict(I["3"], owner=OTHER), text(1), says(1)) == "", "somebody else's jobs are never compared")
main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read().split("async def autopilot_qualify")[1][:2600]
ck(main.index("_sj.check") < main.index("await _q.qualify("), "WIRED: before the models")

print("[5] what waits on the Pipeline")
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM items")
    c.execute("DELETE FROM samejob_asked")


def card(jid, title, co, x="", state="qualified", url="", loc="Berlin", stage="", sent=0, why="", age=0, camp="cp1"):
    T.record_tailored({"job_id": jid, "email": ME, "company": co, "jd": {"title": title, "url": url or "https://k.test/" + jid, "location": loc}}, jd_text=x, files=[])
    with T._conn() as c:
        c.execute("UPDATE applications SET created_ts=?, sent_ts=?, stage=?, title=?, employer=?, email=?, location=?, jd_url=? WHERE job_id=?", (int(time.time()) - age, sent, stage or "tailored", title, co, ME, loc, url or "https://k.test/" + jid, jid))
    if state:
        with ap._lock, ap._con() as c:
            c.execute("INSERT INTO items(id, owner, campaign, url, url_key, title, company, location, state, why, job_id, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,1,1)", ("i-" + jid, ME, camp, url or "https://k.test/" + jid, jid, title, co, loc, state, why, jid))


with ap._lock, ap._con() as c:
    c.execute("INSERT INTO campaigns VALUES ('cp1', ?, 1, 'q', '{}', 'active')", (ME,))
IT = "We run a cloud software platform and need a project manager for our customers. "
card("fr1", "Cheffe / Chef de projet technique", "Capgemini", state="hold")
card("fr2", "Project Manager (French language required)", "jobgether", state="rejected", why="Requires French")
card("s1", "Senior Deployment Leader", "stord", IT + text(20), state="hold", age=50)
card("s2", "Senior Deployment Leader", "Stord Inc", IT + text(20), state="qualified", age=90)
card("s3", "Senior Deployment Leader", "stord", IT + text(20), state="", age=10)
card("g1", "Senior Solutions Engineer | UK | Remote", "Grafana Labs", IT + text(30), loc="United Kingdom")
card("g2", "Senior Solutions Engineer | Germany | Remote", "Grafana Labs", IT + text(30), loc="Germany", age=99)
card("m1", "Programme Manager", "Zeta", IT + text(40), state="hold", why="Emailed to jobs@zeta.test")
card("m2", "Programme Manager", "Zeta", IT + text(40))
card("a1", "Delivery Manager", "Acme", IT + text(50), state="applied", stage="applied", sent=5)
card("a2", "Delivery Manager", "Acme AG", IT + text(50))
card("n1", "Innovation Manager", "Omega", IT + text(60))
card("n2", "Head of Innovation", "Omega", IT + text(61))
from app import mailapply as MA  # noqa: E402
with ap._lock, ap._con() as c:
    MA._table(c)
    c.execute("INSERT INTO mail_apply VALUES ('i-m1', 1, 'jobs@zeta.test', 'zeta.test', 1, 'x', 'sent')")
got = S.tidy(ME, says(0))
st = {j: T.get(j)["stage"] for j in ("fr1", "fr2", "s1", "s2", "s3", "g1", "g2", "m1", "m2", "a1", "a2", "n1", "n2")}
ck([j for j, s in sorted(st.items()) if s != "rejected"] == ["a1", "g2", "m1", "n1", "n2", "s2"], "one card per job stays: the one furthest along, sent or mailed, or the one in Germany", (st, got))
ck(got == {"closed": 1, "rules": 1, "same": 5, "asked": 0}, "counted", got)
with ap._lock, ap._con() as c:
    w = {r["id"]: (r["state"], r["why"]) for r in c.execute("SELECT id, state, why FROM items")}
ck(w["i-m1"][0] == "hold" and w["i-a1"][0] == "applied" and w["i-m2"][1].startswith("Duplicate of Programme Manager - Zeta") and w["i-s1"][0] == "rejected", "the job goes with its card, what was sent is not touched", w["i-m2"])
ck(not any(S.tidy(ME, says(0)).values()), "a second round finds nothing")

print("[6] papers are written again only for a job that goes out")
for j in ("g2", "n1", "n2", "s2"):
    os.makedirs(EL.job_dir(ME, j), exist_ok=True)
    json.dump({"job_id": j, "files": []}, open(os.path.join(EL.job_dir(ME, j), "job.json"), "w"))
    os.utime(os.path.join(EL.job_dir(ME, j), "job.json"), (time.time() - 3 * 86400,) * 2)
os.utime(os.path.join(EL.job_dir(ME, "n1"), "job.json"))
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='hold' WHERE id='i-n2'")
    c.execute("UPDATE items SET state='rejected' WHERE id='i-s2'")
al, au = {p["job_id"] for p in RB.plan(ME)}, {p["job_id"] for p in RB.plan(ME, auto=True)}
ck({"g2", "n1", "n2"} <= al and "s2" not in al, "his button: every old card, never one of a rejected job", al)
ck(au == {"g2"}, "by itself: not on hold, not the one written today", au)
with ap._lock, ap._con() as c:
    c.execute("UPDATE campaigns SET state='paused'")
ck(RB.plan(ME, auto=True) == [], "nothing for a paused search")
src = open(os.path.join(ROOT, "backend", "app", "rebuild.py"), encoding="utf-8").read().split("async def scheduler")[1]
ck(src.index("_sj.tidy") < src.index("plan(o, auto=True)") < src.index("run(o, auto=True)"), "WIRED: first tidy, then write")
print("\n%s" % ("OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), "; ".join(FAILS))))
sys.exit(1 if FAILS else 0)
