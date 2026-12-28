"""THE ROLES HE NAMED (28 Dec 2026): presales, director, innovation, senior business development, telecom projects qualify by code, old rejections of that kind are scored again, the documents lead with his facts for them, and the Tailscale bridge has its own restart.
Real functions on a throwaway store, invented companies, no network."""
import asyncio
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP, ME = tempfile.mkdtemp(prefix="jhw_wanted_"), "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"), AUTOPILOT_USERS=ME, JHW_AUTOPILOT="1",
                  SESSION_SECRET="t" * 40, ALERTS_ENABLED="0", ALERT_DELIVERY="0", JHW_EGRESS_LOOKUP="0", JHW_JEVSTEP="0")
sys.path[:0] = [os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
from app import autopilot as AP, electronic as E, pool as P, qualify as Q, resume_consensus as RC, wanted as W  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (str(d)[:500],)) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


IT = "We sell cloud software. Our SaaS platform has an open API and uses machine learning on Kubernetes for customers in Europe. You own the results of the team and report to the board. " * 6
PUMPS = "We build pumps and valves for water plants. You visit customers, write offers and explain our machines on site. You know hydraulics and mechanical design. " * 6
print("[1] which jobs")
for title, text, want in (("Zentraler Projektmanager FTTH WoWi NE3 (m/w/d)", "", "telecom"), ("ISP Project Manager", "", "telecom"), ("Principal, Strategic Partnerships", IT, "bizdev"), ("Presales Manager DACH", "", "presales"), ("Senior Sales Engineer", IT, "presales"),
                          ("Senior Sales Engineer", PUMPS, ""), ("Head of IT", "", "director"), ("VP Engineering", IT, "director"), ("Director of Operations", PUMPS, ""), ("Head of Innovation", IT, "innovation"), ("AI Innovation Manager", "", "ai"),
                          ("Director of Business Development, Cyber Security", "", "bizdev"), ("Business Development Representative", IT, ""), ("Regional Sales Director Cyber Security", IT, ""), ("Director of Nursing", IT, ""), ("Head of HR", IT, ""),
                          ("Marketing Director, Cloud", IT, ""), ("Executive Assistant to the VP, Cloud", IT, ""), ("IT Project Manager, CTO's Operating Partner", IT, ""), ("Head Chef", IT, ""), ("Education & Innovation Lead", IT, ""), ("Bauleiter Glasfaser", "", ""),
                          ("Solutions Engineer", IT, ""), ("Solutions Engineer", IT + " You run demos and proofs of concept for the sales team.", "presales"), ("IT Project Manager", IT, "")):
    ck(W.kind(title, text) == want, "%s -> %s" % (title, want or "the models judge"), W.kind(title, text))
asked = []


async def low(role, messages):
    asked.append(role)
    return json.dumps({"score": 2, "why": "Presales management, not tech delivery"})


def q(title, text=IT, loc="Berlin, Germany", mine=True, lessons=None):
    asked.clear()
    return asyncio.run(Q.qualify(title, "Acme", text, "profile", ask=low, location=loc, owner_rules=mine, lessons=lessons))


r = q("Presales Manager DACH")
ck(r["verdict"] == "qualified" and not asked and r["qv"] == Q.QUALIFIER_V >= 4, "qualified by his word, although every model would say no", r)
ck(AP.fit_of(json.dumps(r))["verdict"] == "qualified" and AP.best_score(json.dumps(r)) == 9 and AP.may_mail({"id": "x", "state": "qualified", "score": json.dumps(r), "title": "Presales Manager DACH", "location": "Berlin, Germany", "owner": ME}) == "", "it is sent in the right order, letters too")
for title, text, loc, why in (("Presales Manager", IT, "Warsaw, Poland", "Low pay"), ("Presales Manager", IT + " Salary: 80,000 - 95,000 EUR per year.", "Berlin, Germany", "Low pay"), ("Sales Engineer", IT + " Salary: £70,000 per year.", "London", "Low pay"),
                              ("Junior Presales Engineer", IT, "Berlin", "Junior"), ("Head of IT (Hybrid)", IT, "Munich", "Hybrid"), ("Director of Cloud", IT + " An active Secret clearance is required.", "Austin, TX", "Security clearance")):
    r = q(title, text, loc)
    ck(r["verdict"] == "rejected" and r["why"].startswith(why), "his other rules still say no: %s, %s" % (title, why), r)
ck(q("Sales Engineer", IT + " Salary: 125,000 - 140,000 EUR per year.")["verdict"] == "qualified" and q("Presales Consultant")["verdict"] == "qualified" and q("Cloud Consultant")["why"].startswith("Low pay: consultant"), "a salary above 120k and a presales consultant pass; another consultant does not")
ck(q("Head of SAP", lessons={"avoid": [("sap", "I do not know SAP", "x")], "block": ""})["verdict"] == "rejected", "what he said he can not do stays a no")
ck(q("Presales Manager DACH", mine=False)["verdict"] == "rejected" and asked, "another account is judged by the models as before")
ck(q("Fibre construction project manager", mine=False)["rule"].startswith("title is outside") is False, "a fibre project is technology, not a building site")

print("[2] the old rejections")
OLD = lambda why, **k: json.dumps(dict({"verdict": "rejected", "why": why, "qv": 3, "votes": [{"model": "a", "score": 2, "why": why}]}, **k))  # noqa: E731
with AP._lock, AP._con() as c:
    c.execute("INSERT INTO campaigns VALUES ('c1', ?, 1, 'pm', '{}', 'active')", (ME,))
    for i, title, loc, why, extra in (("ftth", "Zentraler Projektmanager FTTH", "Germany", "Telecom hardware rollout PM, not IT", {}), ("pre", "Principal, Strategic Partnerships", "Remote", "Presales management, not tech delivery", {}),
                                      ("pc", "Presales Consultant", "Berlin", "Low pay: consultant role", {}), ("why", "Growth Lead", "Remote", "Business development role, not tech", {}), ("pl", "Presales Manager", "Warsaw, Poland", "Low pay: Eastern Europe (poland)", {}),
                                      ("sal", "Head of IT", "Berlin", "Low pay: salary up to EUR 80,000, below 120k", {}), ("him", "Head of IT", "Berlin", "Rejected by you: no", {"by": "him"}), ("gone", "Head of Cloud", "Berlin", "No longer online", {}),
                                      ("trial", "Clinical Trials PM", "Berlin", "Clinical trials PM, not tech", {}), ("new", "Head of IT", "Berlin", "not his level", {"qv": Q.QUALIFIER_V}), ("card", "Head of Cloud", "Berlin", "Leadership role, not PM", {})):
        c.execute("INSERT INTO items(id, campaign, owner, url, title, company, location, state, why, score, job_id, created, updated) VALUES (?, 'c0', ?, ?, ?, 'Acme', ?, 'rejected', ?, ?, ?, 1, 1)", (i, ME, "https://jobs.%s.test" % i, title, loc, why, OLD(why, **extra), "j-moved" if i == "card" else ""))
    c.execute("INSERT INTO items(id, campaign, owner, url, title, company, location, state, why, score, job_id, created, updated) VALUES ('oth', 'c0', 'other@example.org', 'https://o.test', 'Head of IT', 'Acme', 'Berlin', 'rejected', 'x', ?, '', 1, 1)", (OLD("Director"),))
AP._card_moved, keep = (lambda j: j == "j-moved"), AP._card_moved
AP._REQUALIFIED[0] = 0.0
AP.claim("twin", owners=[ME], mail=True)
with AP._con() as c:
    got = {r["id"]: (r["state"], r["campaign"]) for r in c.execute("SELECT id, state, campaign FROM items")}
again = {k for k, v in got.items() if v[0] in ("queued", "working")}
ck(again == {"ftth", "pre", "pc", "why"} and all(got[k][1] == "c1" for k in again), "presales, telecom, business development are scored again in the running search; low pay, his own no, gone, moved cards and other accounts stay", got)
with AP._lock, AP._con() as c:
    c.execute("UPDATE items SET state='rejected', score=?, why='Director, still no' WHERE id='pre'", (OLD("Director, still no", qv=Q.QUALIFIER_V),))
    ck(AP.requalify_wanted(c, [ME], int(time.time())) == 0, "once per job, never in a circle")
    c.execute("UPDATE items SET state='rejected', score=?, why='Telecom PM' WHERE id='ftth'", (OLD("Telecom PM"),))
    c.execute("UPDATE campaigns SET state='stopped'")
    ck(AP.requalify_wanted(c, [ME], int(time.time())) == 1 and c.execute("SELECT cp.state FROM items i JOIN campaigns cp ON cp.id=i.campaign WHERE i.id='ftth'").fetchone()[0] == "active", "no search is running: they get a run of their own")
AP._card_moved = keep

print("[3] the documents")
PROFILE = "## identity\n- full_name: Eva Example\n\n## contact\n- email: eva@example.org\n- city: Friedberg\n\n## role_focus\n- role_presales: \"Led presales teams at Bluebird.\"\n- role_quota: \"Was responsible for quota at Greyfox.\"\n- role_telecom: \"Worked at Redowl, a carrier.\"\n\n" + "experience " * 60
seen = []


async def fake(ptxt, jd, **kw):
    seen.append(ptxt)
    raise RuntimeError("seen")


keep, RC.tailor = E.RC.tailor, fake
for title, a, b in (("Presales Manager", "Led presales teams at Bluebird.", True), ("FTTH Projektmanager", "Worked at Redowl", True), ("IT Project Manager", "what counts for THIS role", False)):
    try:
        asyncio.run(E.generate(E.GenerateReq(jd={"title": title, "company": "Acme", "location": "Berlin, Germany", "text": IT}, profile=PROFILE), _user=ME))
    except Exception:
        pass
    head = seen[-1][:900]
    ck(("what counts for THIS role" in head and a in head) == b, "%s: %s" % (title, "his facts for it lead" if b else "nothing is added"), head[:200])
RC.tailor = keep
ck(W.focus("Presales Manager", IT, "no such section") == ("presales", ""), "nothing is invented when he wrote no facts")

print("[4] Restart Tailscale")
import pool_agent as PA  # noqa: E402
cmds = PA.restart_cmds("tailscale")
ck(len(cmds) == 1 and cmds[0][-1] == "jhw-tailscale" and "--no-deps" in cmds[0] and "--force-recreate" in cmds[0], "only the bridge, nothing else is touched", cmds)
ck(P.restart_ok("tailscale") and not P.restart_ok("slot1:tailscale") and not P.restart_ok("rm"), "his stack only")
x = P.request_restart("tailscale", ME)
ck(x["ok"] and P.request_restart("all", ME).get("already") and P.pending_restart()["what"] == "tailscale" and P.restart_view()["what"] == "tailscale", "one request at a time, and the page sees it", x)
ck(P.restarted(x["id"], True, "ok") and P.restart_view()["state"] == "ok", "done is reported")
import autopilot_deploy as AD  # noqa: E402
ck("up -d --no-deps jhw-tailscale" in AD.WATCHDOG and AD.WATCHDOG.index("systemctl is-active --quiet jhw-ap-build && exit 0") < AD.WATCHDOG.index("jhw-tailscale"), "a stopped bridge starts by itself, never during a deploy")
sc = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck('go("tailscale")' in sc and ">Restart Tailscale</button>" in sc, "the button is on the page")
print("test_wanted: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
