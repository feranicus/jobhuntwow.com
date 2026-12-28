"""ELECTRONIC ACTS, IT DOES NOT CLAIM (2026-12-14, his screenshots). On his phone he wrote "OK just skip the job"
and the chat answered "Done - 87seconds Group marked as skipped": the widget only streamed a model, nothing
was skipped. His PC and his phone showed different conversations. He saw 'set up your profile (0 of 38)'
although his candidate.md is months old. A job screen promised 'Queued' while the worker waited on it for
10 minutes with no way to stop it. And he wants a restart button.
Proven by BEHAVIOUR: the store is read back after every action, a stub model that claims an action is caught."""
import asyncio
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "agent"))
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
_TMP = tempfile.mkdtemp()
HIS = "owner@example.org"
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "m" * 40,
                   "AGENT_PROXY_TOKEN": "p" * 40, "AUTOPILOT_USERS": HIS, "AUTOPILOT_POOL": "1",
                   "AUTOPILOT_SLOTS": "2", "JHW_INTENTS": "0", "JHW_JEVSTEP": "0", "JHW_EGRESS_LOOKUP": "0"})

FAILS = []


def ck(cond, label, detail=""):
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", label, ("   " + str(detail)[:200]) if detail != "" else ""), flush=True)
    if not cond:
        FAILS.append(label)


from app import autopilot as ap, pool, electronic_chat as ec  # noqa: E402
from app.main import app  # noqa: E402
from app import auth, users  # noqa: E402



def call(method, path, body=None, cookie=None, token=None):
    hdrs = [(b"host", b"jobhw.org"), (b"content-type", b"application/json")]
    if cookie:
        hdrs.append((b"cookie", cookie.encode()))
    if token:
        hdrs.append((b"authorization", ("Bearer " + token).encode()))
    raw = json.dumps(body).encode() if body is not None else b""
    path, _, qs = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": qs.encode(), "headers": hdrs,
             "client": ("203.0.113.9", 1), "server": ("jobhw.org", 443)}
    out = {"status": None, "body": b""}
    sent = [False]

    async def receive():
        if sent[0]:
            await asyncio.sleep(3600)
        sent[0] = True
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
        elif m["type"] == "http.response.body":
            out["body"] += m.get("body", b"")
    asyncio.new_event_loop().run_until_complete(app(scope, receive, send))
    return out


def session(email):
    try:
        users.create_user(email, "Correct-Horse-9!")
    except Exception:
        pass
    return "%s=%s" % (auth.SESSION_COOKIE, auth.make_session(email))


def J(r):
    try:
        return json.loads(r["body"] or b"{}")
    except ValueError:
        return {}


A, B = "alice@example.org", "bob@example.org"
M = "m" * 40
T1 = pool.slot_token("slot1")
ap.start(HIS, [{"url": "https://87secondsgroup.hire.trakstar.com/jobs/1", "role": "Technical Project Manager", "company": "87seconds Group"},
               {"url": "https://deloro.breezy.hr/p/1", "role": "CRM Implementation Project Manager", "company": "Del Oro Consulting"},
               {"url": "https://jobs.lever.co/acme/pm", "role": "Project Manager", "company": "Acme"},
               {"url": "https://jobs.lever.co/zeta/pm", "role": "Project Manager", "company": "Zeta"},
               {"url": "https://jobs.lever.co/sent/1", "role": "Cloud Programme Manager", "company": "Sentco"}])
ap.start(A, [{"url": "https://jobs.lever.co/alice/1", "role": "Data Analyst", "company": "Alicecorp"}])


def item(title):
    with ap._lock, ap._con() as c:
        return dict(c.execute("SELECT * FROM items WHERE title=? ORDER BY created LIMIT 1", (title,)).fetchone())


with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='applied' WHERE title='Cloud Programme Manager'")
CH, CH2, CA = session(HIS), session(HIS), session(A)

# THE MODEL, STUBBED: it CLAIMS an action every time - exactly what it did on his phone
from app import qwen  # noqa: E402
_SAID = []


async def _claiming(messages, model="", temperature=0.4, user=""):
    _SAID.append(messages)
    yield "Done - 87seconds Group (Technical Project Manager) marked as skipped. Nothing was submitted."
qwen.chat_stream = _claiming

print("\n[1] nothing new is public")
for m, p, b in (("GET", "/api/electronic-chat/history", None), ("POST", "/api/electronic-chat/say", {"text": "pause"}),
                ("POST", "/api/autopilot/restart", {"what": "worker"}), ("GET", "/api/autopilot/restart", None),
                ("POST", "/api/autopilot/worker/skip-by-text", {"text": "skip acme"}),
                ("POST", "/api/autopilot/worker/ticks", {}),
                ("POST", "/api/autopilot/worker/send-repaired", {}),
                ("POST", "/api/autopilot/worker/email", {"item": "x", "to": ["jobs@acme.test"]}),
                ("POST", "/api/autopilot/pool/restarted", {"id": "x", "ok": True})):
    ck(call(m, p, b)["status"] == 401, "anonymous %s %s -> 401" % (m, p))

print("\n[2] (b) THE BUG: a model that claims a skip, with no action - caught, and the job is untouched")
tpm = item("Technical Project Manager")
r = J(call("POST", "/api/electronic-chat/say", {"text": "How did the 87seconds application go?"}, cookie=CH))
rep = (r.get("messages") or [{}, {}])[-1].get("content", "")
ck(_SAID and rep == ec.NO_CLAIM and item("Technical Project Manager")["state"] == tpm["state"],
   "a model reply CLAIMING 'marked as skipped' in a turn where nothing ran is replaced - and the job is untouched",
   (rep[:80], item("Technical Project Manager")["state"]))
ck("YOU CANNOT PERFORM ANY ACTION" in json.dumps(_SAID[-1]), "the model is told it cannot act and must never say it did")

print("\n[3] 'skip <words>' REALLY skips - the store says so before the reply does")
n_model = len(_SAID)
r = J(call("POST", "/api/electronic-chat/say", {"text": "Please skip the 87seconds technical project manager"}, cookie=CH))
after = item("Technical Project Manager")
ck(after["state"] == "rejected" and after["why"].startswith("Skipped by you") and len(_SAID) == n_model
   and (r.get("action") or {}).get("ok") is True and "Done" in r["messages"][-1]["content"],
   "one match -> skipped in the DB, no model asked, the reply says Done only because it happened", (after["state"], after["why"]))
ck(not ap.retryable(after["state"], after["why"], after["score"]), "...and no Start / Re-score ever brings it back")

print("\n[4] 'OK just skip the job' = the job this conversation was about (his phone, word for word)")
call("POST", "/api/electronic-chat/say", {"text": "What happened with Del Oro Consulting?"}, cookie=CH)
r = J(call("POST", "/api/electronic-chat/say", {"text": "OK just skip the job"}, cookie=CH))
ck(item("CRM Implementation Project Manager")["state"] == "rejected" and (r.get("action") or {}).get("ok") is True,
   "no job words -> the job named a moment ago is the one skipped", item("CRM Implementation Project Manager")["state"])

print("\n[5] several matches -> numbered choices, NOTHING skipped until he picks")
r = J(call("POST", "/api/electronic-chat/say", {"text": "skip project manager"}, cookie=CH))
ch = r["messages"][-1].get("choices") or []
ck(len(ch) == 2 and item("Project Manager")["state"] == "queued" and all(c["send"].startswith("skip #it-") for c in ch),
   "two 'Project Manager' jobs -> two buttons, both still queued", ch)
r = J(call("POST", "/api/electronic-chat/say", {"text": ch[0]["send"]}, cookie=CH))
with ap._lock, ap._con() as c:
    sts = sorted(x["state"] for x in c.execute("SELECT state FROM items WHERE title='Project Manager'"))
ck(sts == ["queued", "rejected"], "his pick skips exactly that one", sts)

print("\n[6] an APPLIED job is never 'skipped' - and the reply does not pretend")
r = J(call("POST", "/api/electronic-chat/say", {"text": "skip Sentco"}, cookie=CH))
ck(item("Cloud Programme Manager")["state"] == "applied" and r["messages"][-1]["content"].startswith("Not skipped"),
   "already sent -> refused, said plainly", r["messages"][-1]["content"][:90])

print("\n[7] (a) ONE conversation on every device; another account sees none of it")
h1 = J(call("GET", "/api/electronic-chat/history", cookie=CH))["messages"]
h2 = J(call("GET", "/api/electronic-chat/history", cookie=CH2))["messages"]
ha = J(call("GET", "/api/electronic-chat/history", cookie=CA))["messages"]
ck(h1 and [m["id"] for m in h1] == [m["id"] for m in h2] and ha == [], "his PC session and his phone session read the SAME messages; Alice reads none",
   (len(h1), len(h2), len(ha)))
later = J(call("GET", "/api/electronic-chat/history?after=%d" % h1[-2]["id"], cookie=CH))["messages"]
ck([m["id"] for m in later] == [h1[-1]["id"]], "?after=<id> returns only what is new (what the open widget polls)")
r = J(call("POST", "/api/electronic-chat/say", {"text": "skip zeta"}, cookie=CA))
with ap._lock, ap._con() as c:
    zeta = c.execute("SELECT state FROM items WHERE company='Zeta'").fetchone()["state"]
ck(zeta == "queued" and not (r.get("action") or {}).get("ok") and "Zeta" not in json.dumps(r.get("messages")),
   "Alice cannot skip HIS Zeta job - his jobs are not hers to match, and his job is never even named to her", zeta)

print("\n[8] pause / resume really change the search")
r = J(call("POST", "/api/electronic-chat/say", {"text": "pause"}, cookie=CH))
with ap._lock, ap._con() as c:
    cs = c.execute("SELECT state FROM campaigns WHERE owner=? ORDER BY created DESC LIMIT 1", (HIS,)).fetchone()["state"]
ck(cs == "paused" and (r.get("action") or {}).get("ok") is True, "'pause' -> the campaign row is paused", cs)
call("POST", "/api/electronic-chat/say", {"text": "resume"}, cookie=CH)
with ap._lock, ap._con() as c:
    cs = c.execute("SELECT state FROM campaigns WHERE owner=? ORDER BY created DESC LIMIT 1", (HIS,)).fetchone()["state"]
ck(cs == "active", "'resume' -> active again", cs)
ck(ec.act(HIS, "why did you skip Acme?") is None, "a QUESTION about a skip is not a skip")

print("\n[9] Telegram's door: the SAME find_items, scoped by the worker token")
r = J(call("POST", "/api/autopilot/worker/skip-by-text", {"text": "skip Zeta"}, token=M))
ck(r.get("skipped") and item("Project Manager") and r["matched"][0]["company"] == "Zeta",
   "his worker token skips his Zeta job by words", r)
pool.acquire(A)
r = J(call("POST", "/api/autopilot/worker/skip-by-text", {"text": "skip Sentco cloud programme"}, token=T1))
ck(r.get("matched") == [] and r.get("skipped") is None, "a slot token matches only its leaseholder's jobs - never his", r)

print("\n[10] (c) the profile Q&A is for OTHER users")
ph = J(call("GET", "/api/profile", cookie=CH)); pa = J(call("GET", "/api/profile", cookie=CA))
ck(ph.get("complete") is True and ph.get("next") is None and "candidate.md" in str(ph.get("note")) and pa.get("complete") is False,
   "his account: complete (his candidate.md IS the profile), no banner, no '!'; Alice still gets the Q&A", (ph.get("complete"), pa.get("complete")))

print("\n[11] (d) a hand-off tells the truth and can be stopped")
ap.start(HIS, [{"url": "https://jobs.lever.co/hand/1", "role": "Hand Off PM", "company": "Handco"}])
ho = item("Hand Off PM")
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='qualified' WHERE id=?", (ho["id"],))
ck(ap.request_handoff(HIS, ho["id"])["ok"], "fixture: handed off")
d = ap.item_detail(HIS, ho["id"])
ck(d["handoff_state"] == "queued", "before the worker takes it: 'queued' (not a promise about what happens next)", d["handoff_state"])
again = ap.request_handoff(HIS, ho["id"])
ck(not again["ok"] and "Stop waiting" in again["why"], "a SECOND press is refused with the reason (it used to reset the item under the waiting worker)", again)
# park everything else so the claim hands out the hand-off
cl = J(call("POST", "/api/autopilot/worker/claim", {"worker": "twin"}, token=M)).get("item") or {}
ck(cl.get("id") == ho["id"], "fixture: the worker takes the hand-off first", cl.get("id"))
ap.report("twin", ho["id"], "working", "applying", line="waiting for you in the live browser (44 min left)")
ck(ap.item_detail(HIS, ho["id"])["handoff_state"] == "waiting", "while the worker waits: 'waiting' - with its own line")
cid = item("Hand Off PM")["campaign"]
ap.set_campaign_state(HIS, cid, "stopped")
rp = ap.report("twin", ho["id"], "working", "applying", line="waiting for you in the live browser (43 min left)")
ck(rp.get("stop") == "stopped", "he pressed STOP: the waiting worker is told 'stopped' and lets go (it waited 35 more minutes)", rp)
lost = ap.report("someone-else", ho["id"], "working", "applying")
ck(lost.get("go") is False and lost.get("stop") == "not_holder", "a worker that no longer holds the item is told to STOP, not just refused", lost)
ap.set_campaign_state(HIS, cid, "active")
ap.start(HIS, [{"url": "https://jobs.lever.co/hand/2", "role": "Second Hand PM", "company": "Twoco"}])
two = item("Second Hand PM")
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='qualified' WHERE id=?", (two["id"],))
ck(ap.request_handoff(HIS, two["id"])["ok"], "handing off ANOTHER job is allowed")
rp = ap.report("twin", ho["id"], "working", "applying", line="waiting for you in the live browser (42 min left)")
ck(rp.get("stop") == "handoff:superseded" and ap.item_detail(HIS, ho["id"])["handoff_state"] == "ended",
   "...and the worker waiting on the FIRST one is told 'handoff:superseded' - one live browser, one job", rp)
ck(ap.end_handoff(HIS, two["id"], "gave_up") and ap.item_detail(HIS, two["id"])["handoff_state"] == "ended",
   "'Stop waiting' -> ended")

print("\n[12] (e) the restart button: his only, ONE pending request, the host agent's contract")
r1 = call("POST", "/api/autopilot/restart", {"what": "worker"}, cookie=CH)
r2 = J(call("POST", "/api/autopilot/restart", {"what": "all"}, cookie=CH))
ck(r1["status"] == 200 and r2.get("already") and r2["id"] == J(r1)["id"], "a second press returns the pending one - never a queue of restarts", r2)
ck(call("POST", "/api/autopilot/restart", {"what": "worker"}, cookie=CA)["status"] == 403, "Alice cannot restart his twin (server-side)")
ck(call("POST", "/api/autopilot/restart", {"what": "rm -rf /"}, cookie=CH)["status"] == 400, "an unknown target is refused")
dz = J(call("GET", "/api/autopilot/pool/desired", token=M))
ck(dz.get("restart") == {"id": r2["id"], "what": "worker"} and "slots" in dz, "the host agent sees {id, what} in /pool/desired", dz.get("restart"))
ck(call("GET", "/api/autopilot/pool/desired", token=T1)["status"] == 403, "a slot token never sees it")
ck(J(call("GET", "/api/autopilot/restart", cookie=CH))["restart"]["state"] == "pending", "the page shows: pending")
ck(J(call("POST", "/api/autopilot/pool/restarted", {"id": r2["id"], "ok": False, "out": "line1\nError: no such service"}, token=M))["ok"],
   "the agent reports back")
v = J(call("GET", "/api/autopilot/restart", cookie=CH))["restart"]
ck(v["state"] == "failed" and "no such service" in v["out"] and J(call("GET", "/api/autopilot/pool/desired", token=M)).get("restart") is None,
   "the page shows FAILED with the host's lines, and nothing is pending any more", v)

print("\n[13] the page wiring")
def _nocomments(src):   # a check must never match its own explanatory comment
    return re.sub(r"\{/\*[\s\S]*?\*/\}|/\*[\s\S]*?\*/|^\s*//.*$", "", src, flags=re.M)


W = _nocomments(open(os.path.join(ROOT, "frontend", "src", "components", "ElectronicChat.jsx"), encoding="utf-8").read())
S = _nocomments(open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read())
ck("chatStream(" not in W and '"/api/electronic-chat/say"' in W and "/api/electronic-chat/history?after=" in W
   and "send(txt(c && c.send))" in W, "the widget sends every sentence to /say, loads /history, and a choice button sends its pick")
ck("Queued: the live browser refills it next" not in S and "Stop waiting" in S and "d.handoff_state" in S,
   "the job screen shows the server's hand-off state and a Stop waiting button")
# 28 Dec 2026: a full member restarts the own browser too; the home bridge stays the owner's (server side: tests/test_members.py)
ck('{(s.main || (s.full && txt((s.pool || {}).mode) === "slot")) && <RestartTwin own={!!s.main} />}' in S and "{own && <button" in S and '"/api/autopilot/restart"' in S, "the restart buttons render for him, and for a member who holds a browser")

print("\n[14] REJECT RECLASSIFIES, WITH HIS REASON (2026-12-14: 'I choose reject and its skipping jobs')")
ap.start(HIS, [{"url": "https://zbeta.example/1", "role": "Physical Security Project Manager, Design", "company": "ZBETA Consulting"},
               {"url": "https://raft.example/1", "role": "Project Manager", "company": "RaftLabs"},
               {"url": "https://panda.example/1", "role": "Technical Project Manager", "company": "Panda Drum"},
               {"url": "https://delmar.example/1", "role": "CRM Project Manager", "company": "Del Mar Consulting"},
               {"url": "https://oro.example/1", "role": "Implementation Project Manager", "company": "Oro Systems"},
               {"url": "https://nagarro.example/1", "role": "Senior SAP Project Manager", "company": "Nagarro"},
               {"url": "https://tomco.example/1", "role": "Consultant Confirm\u00e9 - Chef de projet Num\u00e9rique F/H", "company": "Tomco"},
               {"url": "https://sii.example/1", "role": "Chef de projet (F/H)", "company": "Groupe SII"},
               {"url": "https://sii.example/2", "role": "Chef de projet (F/H)", "company": "Groupe SII"}])
_DEL = "reject CRM Implementation Project Manager - Del Oro Consulting please"
_hits = ap.find_items(HIS, _DEL)
ck(_hits and ap.same_job(_hits) and all(h["company"] == "Del Oro Consulting" for h in _hits),
   "his EXACT 'title - company' sentence is decisive among 6 PM decoys (it said '6 of your jobs match')", [h["company"] for h in _hits])
ec.pending_clear(HIS)
r = J(call("POST", "/api/electronic-chat/say", {"text": _DEL}, cookie=CH))
rep = r["messages"][-1]
_d0 = item("CRM Implementation Project Manager")
ck("Why reject it?" in rep["content"] and json.loads(_d0["score"] or "{}").get("by") != "him"
   and [c["send"] for c in rep.get("choices") or []] == ["French jobs", "no reason"],
   "a reject with no reason ASKS why (chips: French jobs / no reason) and changes nothing yet", rep["content"][:120])
r = J(call("POST", "/api/electronic-chat/say", {"text": "French jobs"}, cookie=CH2))     # his PHONE answers: same server state
rep = r["messages"][-1]
d = item("CRM Implementation Project Manager"); sc = json.loads(d["score"] or "{}")
ck(d["state"] == "rejected" and d["why"] == "Rejected by you: French jobs" and sc.get("by") == "him"
   and sc.get("verdict") == "rejected" and "models_verdict" in sc,
   "his next message is the REASON: state rejected, verdict his, the models' verdict kept for history", (d["state"], d["why"]))
from app import profiles as _P  # noqa: E402
ck(any(x["kind"] == "reject_language:french" for x in _P.rules(HIS)) and "Saved as a rule: never apply to jobs that require French" in rep["content"],
   "'French jobs' becomes a STANDING RULE (the table the twin pulls into rules.json) and he is told so")
_offer = [c["send"] for c in rep.get("choices") or []]
_tomco = item("Consultant Confirm\u00e9 - Chef de projet Num\u00e9rique F/H")
ck("Tomco" in rep["content"] and "Groupe SII" in rep["content"] and "Del Mar" not in rep["content"]
   and _offer == ["yes, reject them all", "no, leave them"] and _tomco["state"] != "rejected",
   "the OTHER French jobs are OFFERED (SII listed once), nothing rejected before his yes", rep["content"][-200:])
r = J(call("POST", "/api/electronic-chat/say", {"text": "yes, reject them all"}, cookie=CH))
_tomco = item("Consultant Confirm\u00e9 - Chef de projet Num\u00e9rique F/H")
with ap._lock, ap._con() as c:
    _sii = [dict(x) for x in c.execute("SELECT state, why FROM items WHERE company='Groupe SII'")]
# 2026-12-17: the two SII rows are ONE posting - the dedupe (autopilot.dedupe) rejects the copy as a duplicate before
# anyone asks. The property is unchanged: neither is ever sent, and the one he decided carries HIS reason.
ck(_tomco["why"] == "Rejected by you: French jobs" and all(x["state"] == "rejected" for x in _sii)
   and sorted(x["why"].split(" ")[0] for x in _sii) == ["Duplicate", "Rejected"]
   and "more job(s) rejected" in r["messages"][-1]["content"],
   "his YES rejects them, with the same reason; the second SII row is the same posting - rejected as its duplicate", (_tomco["why"], _sii))
lab = ap.with_labels(dict(item("CRM Implementation Project Manager")))
ck(lab["fit"]["short"] == "Rejected: French jobs" and lab["fit"].get("by") == "him"
   and lab["result"]["short"] == "Rejected by you" and lab["result"].get("tone") == "bad",
   "Job Scout labels: Fit 'Rejected: French jobs', Result 'Rejected by you' (it said 'CRM rollout' / 'Not applied')", (lab["fit"], lab["result"]))
ap.rescore(HIS)
ap.start(HIS, [{"url": "https://tomco.example/1", "role": "Consultant Confirm\u00e9 - Chef de projet Num\u00e9rique F/H", "company": "Tomco"}])
ck(not ap.retryable("rejected", d["why"], d["score"]) and item("CRM Implementation Project Manager")["state"] == "rejected"
   and item("Consultant Confirm\u00e9 - Chef de projet Num\u00e9rique F/H")["state"] == "rejected",
   "Re-score and a new Start with the same job never resurrect his rejection",
   (item("CRM Implementation Project Manager")["state"], item("Consultant Confirm\u00e9 - Chef de projet Num\u00e9rique F/H")["state"]))
r = J(call("POST", "/api/electronic-chat/say", {"text": "reject Nagarro Senior SAP Project Manager because too junior"}, cookie=CH))
n = item("Senior SAP Project Manager")
ck(n["why"] == "Rejected by you: too junior" and "Saved as a rule" not in r["messages"][-1]["content"],
   "a reason given INLINE is used at once; a reason that is no rule stays on the job only", n["why"])
J(call("POST", "/api/electronic-chat/say", {"text": "reject Physical Security Project Manager, Design - ZBETA Consulting"}, cookie=CH))
J(call("POST", "/api/electronic-chat/say", {"text": "no reason"}, cookie=CH))
ck(item("Physical Security Project Manager, Design")["why"] == "Rejected by you", "'no reason' records 'Rejected by you'")
J(call("POST", "/api/electronic-chat/say", {"text": "skip RaftLabs"}, cookie=CH))
ck(item("Project Manager")["why"].startswith("Skipped by you") if item("Project Manager")["company"] == "RaftLabs" else
   ap.find_items(HIS, "RaftLabs")[0]["state"] == "rejected", "SKIP is unchanged: 'Skipped by you', no reason asked")
with ap._lock, ap._con() as c:
    _rl = dict(c.execute("SELECT why FROM items WHERE company='RaftLabs'").fetchone())
ck(_rl["why"].startswith("Skipped by you"), "...the RaftLabs row reads 'Skipped by you'", _rl)
r = J(call("POST", "/api/electronic-chat/say", {"text": "reject Cloud Programme Manager - Sentco because wrong field"}, cookie=CH))
ck(item("Cloud Programme Manager")["state"] == "applied" and "already sent to the employer" in r["messages"][-1]["content"],
   "an APPLIED job is refused, with the reason", r["messages"][-1]["content"][:120])
J(call("POST", "/api/electronic-chat/say", {"text": "reject Technical Project Manager - Panda Drum"}, cookie=CH))
_pend = ec.pending_get(HIS)
J(call("POST", "/api/electronic-chat/say", {"text": "pause"}, cookie=CH))
with ap._lock, ap._con() as c:
    _pd0 = dict(c.execute("SELECT why FROM items WHERE company='Panda Drum'").fetchone())
ck(_pend and _pend.get("kind") == "reason" and ec.pending_get(HIS) is None and not str(_pd0["why"] or "").startswith("Rejected"),
   "a new command ('pause') cancels the pending reason question - it is never taken as the reason", (_pend, _pd0))
with ap._lock, ap._con() as c:
    c.execute("UPDATE campaigns SET state='active' WHERE owner=?", (HIS,))
_S = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck(_S.count("fitColor(f)") == 2 and _S.count("resColor(res,") == 2 and 'txt(f.by) === "him"' in _S,
   "Job Scout (list + job screen) paints HIS rejection red with its reason - not the grey 'Not applied'")
ap.start(HIS, [{"url": "https://adecco.example/1", "role": "Chef de projet Salesforce H/F", "company": "The Adecco Group"},
               {"url": "https://octopus.example/1", "role": "Stage Project manager Flexibilit\u00e9 - Data & Analytics H/F", "company": "Octopus Energy France"}])
ec.pending_clear(HIS)
r = J(call("POST", "/api/electronic-chat/say", {"text": "reject Chef de projet Salesforce H/F - The Adecco Group because French jobs"}, cookie=CH))
_off = "Octopus" in r["messages"][-1]["content"]
r = J(call("POST", "/api/electronic-chat/say", {"text": "no, leave them"}, cookie=CH))
ck(_off and item("Chef de projet Salesforce H/F")["why"] == "Rejected by you: French jobs"
   and item("Stage Project manager Flexibilit\u00e9 - Data & Analytics H/F")["state"] != "rejected"
   and "stay as they are" in r["messages"][-1]["content"],
   "his NO to the offer leaves the other French jobs alone - only his yes rejects them", r["messages"][-1]["content"][:100])

print("\n[15] Telegram: the SAME implementation through the worker token")
ck(call("POST", "/api/autopilot/worker/reject-by-text", {"text": "x"})["status"] == 401, "anonymous reject-by-text -> 401")
r = J(call("POST", "/api/autopilot/worker/reject-by-text", {"text": "Technical Project Manager - Panda Drum"}, token=M))
ck(r.get("needs_reason") and not r.get("rejected"), "no reason -> needs_reason, nothing changed", r)
r = J(call("POST", "/api/autopilot/worker/reject-by-text", {"ids": [x["id"] for x in r["matched"]], "reason": "wrong field"}, token=M))
with ap._lock, ap._con() as c:
    _pd = dict(c.execute("SELECT why FROM items WHERE company='Panda Drum'").fetchone())
ck(r.get("rejected") and _pd["why"] == "Rejected by you: wrong field", "the bot's pending reason, sent with the ids, reclassifies it", (r, _pd))
r = J(call("POST", "/api/autopilot/worker/reject-by-text", {"ids": [item("Data Analyst")["id"]], "reason": "x"}, token=M))
ck(not r.get("rejected") and item("Data Analyst")["state"] != "rejected", "his token cannot reject another user's job by id", r)

print("\n[16] 'I APPLIED IT MYSELF' (2026-12-14: 'the I had applied button gone so if I manually applied I can't progress')")
ap.start(HIS, [{"url": "https://raftlabs.example/2", "role": "Senior Delivery Lead", "company": "RaftLabs Two"},
               {"url": "https://quokka.example/1", "role": "Head of Presales", "company": "Quokka Labs"},
               {"url": "https://wombat.example/1", "role": "Solutions Architect", "company": "Wombat Ventures"},
               {"url": "https://koala.example/1", "role": "Programme Director", "company": "Koala Corp"}])
_rid = item("Senior Delivery Lead")["id"]
with ap._lock, ap._con() as c:             # his screenshot: working, a hand-off whose wait he stopped
    c.execute("UPDATE items SET state='working', worker='twin-1', handoff=1, lease_until=? WHERE id=?",
              (int(__import__("time").time()) + 600, _rid))
ck(call("POST", "/api/autopilot/item/%s/applied" % _rid, {})["status"] == 401, "anonymous 'I applied it myself' -> 401")
ck(not J(call("POST", "/api/autopilot/item/%s/applied" % _rid, {}, cookie=CA)).get("ok") and item("Senior Delivery Lead")["state"] == "working",
   "another user's cookie cannot mark HIS job applied")
r = J(call("POST", "/api/autopilot/item/%s/applied" % _rid, {}, cookie=CH))
d = item("Senior Delivery Lead")
ck(r.get("ok") and d["state"] == "applied" and d["worker"] == "" and int(d["handoff"] or 0) == 0
   and d["why"].startswith("Applied by you"),
   "the button on a WORKING job with a stopped hand-off: applied, worker and hand-off released", (r, d["state"], d["why"]))
rep = ap.report("twin-1", _rid, "working", "applying")
ck(rep.get("stop") == "not_holder" or "already" in str(rep.get("why")),
   "the worker that held it is told to let go at its next report", rep)
from app import tracker as _tr  # noqa: E402
_trows = [x for x in _tr.rows(email=HIS) if "raftlabs.example/2" in str(x.get("jd_url"))]
ck(_trows and _trows[0].get("stage") == "applied" and int(_trows[0].get("sent_ts") or 0) > 0 and "applied by him" in _trows[0].get("note", ""),
   "it is in his PIPELINE as applied (tracker row, sent, noted as his)", _trows[:1])
lab = ap.with_labels(dict(item("Senior Delivery Lead")))
ck(lab["result"]["short"] == "Applied by you", "Job Scout's Result reads 'Applied by you'", lab["result"])
ck(not J(call("POST", "/api/autopilot/item/%s/applied" % _rid, {}, cookie=CH)).get("ok"), "a second click changes nothing (already applied)")
r = J(call("POST", "/api/electronic-chat/say", {"text": "I applied to Quokka Labs"}, cookie=CH))
ck(item("Head of Presales")["state"] == "applied" and "marked APPLIED" in r["messages"][-1]["content"],
   "Electronic chat: 'I applied to Quokka Labs' marks it, and says so only after it changed", r["messages"][-1]["content"][:100])
J(call("POST", "/api/electronic-chat/say", {"text": "skip Wombat Ventures"}, cookie=CH))
r = J(call("POST", "/api/electronic-chat/say", {"text": "I applied it myself"}, cookie=CH2))
ck(item("Solutions Architect")["state"] == "applied", "'I applied it myself' (from his phone) means the job the conversation was about",
   r["messages"][-1]["content"][:100])
ck(call("POST", "/api/autopilot/worker/applied-by-text", {"text": "Koala Corp"})["status"] == 401, "anonymous applied-by-text -> 401")
r = J(call("POST", "/api/autopilot/worker/applied-by-text", {"text": "Programme Director - Koala Corp"}, token=M))
ck(r.get("applied") and item("Programme Director")["state"] == "applied", "Telegram: the same function through the worker token", r)
import jhw_bot as _jb  # noqa: E402
_sent = []
_jb._send, _jb._current, _jb._control = _sent.append, (lambda: None), (lambda *a: None)
_jb._asks = lambda: []
_posted = []
ck(_jb._applied("I applied to Nimbus Ltd", post=lambda b: _posted.append(b) or {"matched": [{"title": "PM", "company": "Nimbus"}], "applied": "it-1"})
   and _posted == [{"text": "Nimbus Ltd"}] and "Marked APPLIED" in _sent[-1], "the bot sends his words and confirms only on 'applied'", (_posted, _sent[-1:]))
_jb._asks = lambda: [("/q", {"sent": 1, "q": "Have you applied to us before?"})]
ck(not _jb._applied("I have applied before", post=lambda b: 1 / 0), "an OPEN form question owns 'I have applied before' - it is an answer, not a claim")
ck(_jb._applied("I applied to Nimbus Ltd myself", post=lambda b: {"matched": [], "applied": None, "why": "no job of yours matches"})
   and "Nothing was changed" in _sent[-1], "...'myself' is unmistakable even then; no match says nothing changed")

print("[the jobs of a search stay in sight]")
_sc = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck(0 < _sc.index('id="found-jobs"') < _sc.index("<AutopilotPanel runId="), "the found jobs stand under the search, not below the whole Electronic panel (27 Dec: 'I can't see those new JOBS')")
ck("!st.running && (found" in _sc and "Show the ${found" in _sc, "the button that shows them is there when the search has FINISHED, not only while it runs")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
