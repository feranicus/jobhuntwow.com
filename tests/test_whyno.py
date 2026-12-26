"""WHY HE SAID NO (2026-12-26): "in the job name its clearly written INDIA ... go over all my rejected jobs and learn why". The daily study runs here for
real on a throwaway database: invented jobs, pages and model injected, nothing leaves this machine."""
import asyncio
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_why_")
ME = "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), AUTOPILOT_USERS=ME, AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"),
                  EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_EGRESS_LOOKUP="0", ALERT_DELIVERY="0")
sys.path[:0] = [os.path.join(ROOT, "backend"), ROOT]
from app import autopilot as ap, lessons as L, qualify as Q, usjob as US, whyno as W  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:600]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


ap.is_main = lambda o: o == ME
print("[1] his own words")
for r, want in (("No Job", ["gone"]), ("the job is no longer present", ["gone"]), ("job no logner exist", ["gone"]), ("No job any longer", ["gone"]), ("Low Pay", ["pay"]), ("Low salary", ["pay"]), ("Too Technical", ["technical"]),
                ("Low pay and too technical", ["pay", "technical"]), ("I'm not a product manager", ["role"]), ("Onsite Job", ["place"]), ("LATAM low pay", ["pay"])):
    ck(W.kinds(r) == want, "%r is about %s" % (r, want), W.kinds(r))
    ck(L.is_fit_reason(r) == (want != ["gone"]), "%r %s the models" % (r, "teaches" if want != ["gone"] else "never teaches"))
ck(W.GONE.pattern == L._GONE.replace("(?i)", ""), "both files know the same words for an offline posting")
print("[2] rules are counted, not guessed")


def J(t, r, loc=""):
    return {"title": t, "location": loc, "reason": r}


rej = [J("PM A", "Low pay", "Istanbul, Turkey"), J("PM B", "low salary", "Ankara, Turkey"), J("PM (India)", "Low pay"), J("PM D", "Low pay", "Berlin, Germany"), J("PM E", "Low pay", "Munich, Germany"),
       J("Product Manager A", "I'm not a product manager"), J("Senior Product Manager B", "Too technical"), J("Product Manager C", "not my role"), J("Scrum Master", "not my role"), J("Scrum Master 2", "not my role"),
       J("Project Manager X", "Too technical"), J("Project Manager Y", "Too technical"), J("Project Manager Z", "Too technical"), J("Product Manager D", "No Job"), J("PM G", "No Job", "Athens, Greece"), J("PM H", "No Job", "Athens, Greece")]
got = {(r["kind"], r["value"]): r["n"] for r in W.make_rules(rej, [])}
ck(got == {("country", "turkey"): 2, ("role", "product manager"): 3}, "Turkey twice, product manager three times; not Germany, not project manager, not a closed posting, not two scrum masters", got)
ck(("role", "product manager") not in {(r["kind"], r["value"]) for r in W.make_rules(rej, [J("Product Manager Cloud", "")])}, "never against a job he applied to himself")
ck(W.country("PM", "Warsaw, Poland; Mumbai") == "" and W.country("PM India", "") == "india", "a job that names two places names none")
print("[3] a posting is closed only when that is known")
ck(W.closed({"status": "ok", "text": "This job is no longer accepting applications."}) == "yes" and W.closed({"status": "needs_paste", "note": "The page returned HTTP 404."}) == "404", "the page says it, or the address is gone")
ck(not W.closed({"status": "error", "note": "Fetch failed (ConnectTimeout)"}) and not W.closed({"status": "needs_paste", "note": "HTTP 403"}) and not W.closed({}) and
   not W.closed({"status": "ok", "text": "Great job. " * 200 + "Positions that have been filled are removed."}), "a refusal, a timeout or a long posting is not 'closed'")
ck(W.quoted("You write Terraform every day", "Tasks: you write Terraform, every day.") and not W.quoted("You must know COBOL well", "Tasks: Terraform"), "a model's evidence counts only word for word")
print("[4] one study, end to end")


def put(i, title, state, why="", loc="", url=""):
    with ap._lock, ap._con() as c:
        c.execute("INSERT OR IGNORE INTO campaigns(id, owner, state, params) VALUES ('c1', ?, 'active', '{}')", (ME,))
        c.execute("INSERT OR REPLACE INTO items(id, campaign, owner, url, title, company, location, state, why, score, job_id, updated, created) VALUES (?, 'c1', ?, ?, ?, 'Acme', ?, ?, ?, '{}', '', 1, 1)",
                  (i, ME, url or "https://jobs.acme.test/" + i, title, loc, state, why))


def st(i):
    with ap._con() as c:
        r = c.execute("SELECT state, why FROM items WHERE id=?", (i,)).fetchone()
    return r["state"], r["why"]


NO = ap.REJECTED_BY_YOU
for k, x in enumerate(rej):
    put("r%d" % k, x["title"], "rejected", "%s: %s" % (NO, x["reason"]), x["location"])
put("m1", "Marketing PM", "rejected", "Marketing role, not tech")
put("w-india", "Principal Security Engineer, Detection & Response (India)", "qualified")
put("w-turkey", "Program Manager", "qualified", loc="Izmir, Turkey")
put("w-pm", "Senior Product Manager", "qualified")
put("w-good", "Program Manager Cloud", "qualified", loc="Berlin, Germany")
put("w-closed", "Presales Manager", "qualified")
put("w-fr", "Project Manager", "qualified")
put("w-cdi", "Project Manager - CDI Paris - Acme Cloud", "qualified")
put("w-404", "Innovation Manager", "qualified")
put("w-dark", "Project Manager SAP rollout", "qualified")
opened, prompts = [], []
TEXT = "Acme needs you. " * 40 + "You write production code in Go every day."


async def look(u):
    opened.append(u)
    k = u.rsplit("/", 1)[1]
    if k == "w-closed":
        return {"status": "ok", "text": "This position has been filled."}
    if k == "w-404":
        return {"status": "needs_paste", "note": "The page returned HTTP 404."}
    if k == "w-fr":
        return {"status": "ok", "text": "Nous cherchons une personne pour piloter les projets de nos clients avec une \u00e9quipe \u00e0 Paris et tu seras responsable de la roadmap et du budget sur tous les projets. " * 4}
    if k == "w-dark":
        raise TimeoutError
    return {"status": "ok", "text": TEXT, "location": ""}


async def ask(m):
    prompts.append(m)
    return json.dumps({"quote": "You write production code in Go every day." if len(prompts) % 2 else "You must relocate to Mars today."})


now = time.time()
r = asyncio.run(W.study(ME, look=look, ask=ask, now=now))
ck({(x["kind"], x["value"]) for x in r["new"]} == {("country", "turkey"), ("role", "product manager")}, "the rules are stored as new", r["new"])
ck(len([u for u in opened if "/r" in u]) == len(rej) and not any("/m1" in u for u in opened), "the link of every job HE rejected is opened, not those of the models", opened)
for i, want in (("w-india", "rejected"), ("w-turkey", "rejected"), ("w-pm", "rejected"), ("w-closed", "rejected"), ("w-fr", "rejected"), ("w-cdi", "rejected"), ("w-good", "qualified"), ("w-404", "qualified"), ("w-dark", "qualified")):
    ck(st(i)[0] == want, "%s: %s" % (i, want), st(i))
ck("Turkey (you rejected 2 jobs there)" in st("w-turkey")[1] and "India in the job title" in st("w-india")[1] and "no longer online" in st("w-closed")[1], "each with its reason", [st(x) for x in ("w-turkey", "w-india", "w-closed")])
ev = W.evidence_for(ME)
ck(ev and set(ev.values()) == {"You write production code in Go every day."}, "the posting's own sentence is kept, the invented one is not", ev)
n = len(opened)
r2 = asyncio.run(W.study(ME, look=look, ask=ask, now=now + 3600))
ck(not [u for u in opened[n:] if "/r" in u] and st("w-404")[0] == "qualified" and not r2["new"], "an hour later: nothing is read twice, one 404 is not enough")
asyncio.run(W.study(ME, look=look, ask=ask, now=now + 86400))
ck(st("w-404")[0] == "rejected", "the next day, still 404: closed", st("w-404"))
t = ap.read_log("whyno").decode()
ck("NEW RULE: country turkey" in t and "3 job no longer online" in t and "Presales Manager - Acme: Job closed" in t and "Project Manager - Acme: Posting in French" in t, "the log says all of it", t[-1500:])
print("[5] the next job")
asked = []


async def vote(role, m):
    asked.append(m)
    return '{"score": 9, "why": "his field"}'


def q(title, loc="", lessons=None, main=True):
    return asyncio.run(Q.qualify(title, "Acme", "cloud software delivery " * 90, "profile", ask=vote, location=loc, owner_rules=main, lessons=lessons if lessons is not None else L.for_owner(ME)))


ck(q("Program Manager", "Ankara, Turkey")["verdict"] == "rejected" and q("Product Manager, Cloud")["verdict"] == "rejected" and not asked, "is refused by the learned rule before any model is paid")
ck(q("Program Manager Cloud", "Berlin, Germany")["verdict"] == "qualified", "a job he wants is still qualified")
ck(q("Principal Security Engineer (India)", main=False, lessons={})["verdict"] == "qualified", "another account keeps its own mind")
ck(W.switch(ME, "role", "product manager") and q("Product Manager, Cloud")["verdict"] == "qualified", "he can switch a rule off")
asyncio.run(W.study(ME, look=look, ask=ask, now=now + 2 * 86400))
ck([x["off"] for x in W.rules_for(ME, off=True) if x["value"] == "product manager"] == [True], "and the next study does not bring it back")
L.record(ME, "Project Manager D", "Acme", "Low Pay")
with L._con() as c:
    c.execute("INSERT INTO lessons VALUES (?,?,?,?,?,?,?,?)", (ME, "old", "Cloud Programme Manager", "Acme", "No Job", "[]", "x", now))
ck("Cloud Programme Manager" not in L.for_owner(ME)["block"] and "Project Manager D" in L.for_owner(ME)["block"], "'No Job' stored in the past no longer teaches the models that good jobs are bad")
print("[6] what he looks for now")
prof = open(os.path.join(ROOT, "agent", "userdata", "candidate.md"), encoding="utf-8").read()
from app import main as M  # noqa: E402
b = M._focus(prof, {"block": "X"})["block"]
from app import lowpay as LP  # noqa: E402
spoken = sorted(k.capitalize() for k, v in US.presence(prof.replace("- English", "- english").replace("- German", "- german").replace("- Russian", "- russian").replace("- Hebrew", "- hebrew").replace("- French", "- french"), "languages").items() if v.lower() != "none")
ck(spoken == sorted(LP.SPEAKS), "the languages are those of his file", spoken)
ck("sales engineering" in b and "SRE" in b and "OVERRIDES" in b and b.endswith("X") and M._focus("no such section", {"avoid": []}) == {"avoid": []}, "his words are in front of every scoring model", b[:300])
src = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
sc = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("_whyno.scheduler()" in src and "/api/autopilot/lessons/study" in sc and '["whyno", "What it learned"' in sc and "/api/autopilot/lessons/rule" in sc, "the daily start, the button, the log and the switch are wired")

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
