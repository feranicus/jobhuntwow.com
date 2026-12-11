"""AUTOPILOT: the qualifier, the durable queue, the routes, the worker's flow and the human-first
answer ladder. No network: models, ATS pages and the engine are stubs; the ASGI app is driven in-process."""
import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "t" * 40,
                   "AUTOPILOT_USERS": "feranicus@gmail.com"})

from app import autopilot as ap  # noqa: E402
from app import qualify as q  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


run = lambda co: asyncio.new_event_loop().run_until_complete(co)  # noqa: E731
JD = ("We are migrating our cloud infrastructure to AWS and Azure. The project manager leads the network "
      "and security workstreams, SD-WAN rollout and the SaaS integration with our technology vendors.")

# --- 1. the qualifier -------------------------------------------------------------------------
r = run(q.qualify("Project Manager (Creative & Social)", "Maker Lab", JD, "cv", ask=None))
ck(r["verdict"] == "rejected" and "creative" in r["why"], "his example: Creative & Social is rejected on the TITLE, no model asked", r["why"])
r = run(q.qualify("Project Manager", "Bakery", "We bake bread and manage stores daily.", "cv", ask=None))
ck(r["verdict"] == "rejected" and "mentions his field" in r["why"], "a posting with no technology in it is rejected without a model", r["why"])


def asker(scores):
    calls = []

    async def ask(role, messages):
        calls.append(role)
        s = scores[len(calls) - 1]
        if isinstance(s, Exception):
            raise s
        return 'Sure. {"score": %d, "why": "fits"}' % s
    return ask, calls


a, c = asker([3])
r = run(q.qualify("Senior IT Project Manager", "Planet", JD, "cv", ask=a))
ck(r["verdict"] == "rejected" and c == ["answer2"], "one clear no (< 5) ends it after ONE call - to the CHEAPEST model (mistral)", (r["verdict"], c))
a, c = asker([8, 9])
r = run(q.qualify("Senior IT Project Manager", "Planet", JD, "cv", ask=a))
ck(r["verdict"] == "qualified" and c == ["answer2", "answer"], "two of three vendors agree -> qualified, the third is not paid for", (r["verdict"], c))
a, c = asker([8, 5, 9])
r = run(q.qualify("Senior IT Project Manager", "Planet", JD, "cv", ask=a))
ck(r["verdict"] == "qualified" and len(c) == 3, "a split is settled by the third vendor", (r["verdict"], c))
a, c = asker([8, RuntimeError("429"), RuntimeError("down")])
r = run(q.qualify("Senior IT Project Manager", "Planet", JD, "cv", ask=a))
ck(r["verdict"] == "hold", "ONE model's yes never applies: outages = HOLD", r["why"])
ck(q.parse_vote("nothing here") == (None, "no JSON in the answer") and q.parse_vote('{"score": 42}')[0] is None,
   "an unparseable or out-of-range score is NOT a score")

# --- 2. the queue -----------------------------------------------------------------------------
jobs = [{"url": "https://jobs.lever.co/planettechnologies/91cc", "role": "Senior IT Project Manager", "company": "planettechnologies", "ats": "lever"},
        {"url": "https://apply.workable.com/maker-lab/j/7ADC", "role": "Project Manager (Creative & Social)", "company": "Maker Lab", "ats": "workable"},
        {"url": "javascript:alert(1)", "role": "x"}]
ck(not ap.start("someone@else.com", jobs)["ok"], "only the enabled account can start the autopilot")
s = ap.start("feranicus@gmail.com", jobs, query="project manager")
ck(s["ok"] and s["queued"] == 2 and s["no_link"] == 1, "a search becomes a campaign; a non-http link is not queued", s)
s2 = ap.start("feranicus@gmail.com", jobs[:1], query="again")
ck(s2["queued"] == 0 and s2["duplicate"] == 1, "a job already in a campaign is never queued twice", s2)
it = ap.claim("w1")["item"]
ck(it and it["state"] == "working" and it["attempts"] == 1, "claim hands out the oldest job with a lease", it and it["title"])
ck(not ap.report("w2", it["id"], "applied")["ok"], "a worker that does not hold the lease cannot report on it")
ck(ap.report("w1", it["id"], "working", "qualifying")["ok"], "the holder reports a stage")
con = sqlite3.connect(os.environ["AUTOPILOT_DB"])
con.execute("UPDATE items SET lease_until=? WHERE id=?", (int(time.time()) - 1, it["id"]))
con.commit()
con.close()
it2 = ap.claim("w2")["item"]
ck(it2["id"] == it["id"] and it2["attempts"] == 2, "a DEAD worker's job is resumed by the next claim (the lease is the checkpoint)")
ev = ap.status("feranicus@gmail.com")["events"]
ck(any("RESUMED" in e["line"] and "from stage qualifying" in e["line"] for e in ev), "the log says it resumed, and from which stage")
ck(ap.report("w2", it["id"], "applied", "applying", "the site confirmed the submission", job_id="job-1")["ok"], "applied is reported")
ck(not ap.report("w2", it["id"], "working")["ok"], "an applied job can never be changed again")
tc = sqlite3.connect(os.environ["JHW_TRACKER_DB"])
row = tc.execute("SELECT stage, jd_url, email FROM applications WHERE job_id='job-1'").fetchone()
tc.close()
ck(row and row[0] == "applied" and row[1].startswith("https://jobs.lever.co"), "it is in his Pipeline as Applied", row)
cid = s["campaign"]
ap.set_campaign_state("feranicus@gmail.com", cid, "paused")
ck(ap.claim("w1")["item"] is None, "a PAUSED campaign hands out nothing")
ap.set_campaign_state("feranicus@gmail.com", cid, "active")
it3 = ap.claim("w1")["item"]
con = sqlite3.connect(os.environ["AUTOPILOT_DB"])
con.execute("UPDATE items SET lease_until=0, attempts=? WHERE id=?", (ap.MAX_ATTEMPTS, it3["id"]))
con.commit()
con.close()
ap.claim("w1")
st = {r_["id"]: r_["state"] for r_ in ap.status("feranicus@gmail.com")["recent"]}
ck(st.get(it3["id"]) == "failed", "after MAX_ATTEMPTS the job FAILS with its reason instead of looping forever")
ck(not ap.token_ok("Bearer " + "t" * 39) and ap.token_ok("Bearer " + "t" * 40), "the worker token is compared exactly")
os.environ["AUTOPILOT_TOKEN"] = ""
ck(not ap.token_ok("Bearer "), "an UNSET token refuses everything")
os.environ["AUTOPILOT_TOKEN"] = "t" * 40

# --- 3. the routes ----------------------------------------------------------------------------
sys.path.insert(0, os.path.join(ROOT, "tests"))
from app.main import app  # noqa: E402
from app import auth, users  # noqa: E402


def call(method, path, body=None, cookie=None, token=None):
    hdrs = [(b"host", b"jobhw.org"), (b"content-type", b"application/json")]
    if cookie:
        hdrs.append((b"cookie", cookie.encode()))
    if token:
        hdrs.append((b"authorization", ("Bearer " + token).encode()))
    raw = json.dumps(body).encode() if body is not None else b""
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": b"", "headers": hdrs,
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


ck(call("POST", "/api/autopilot/worker/claim", {"worker": "x"})["status"] == 401, "the worker API refuses an anonymous caller")
ck(call("POST", "/api/autopilot/worker/claim", {"worker": "x"}, token="wrong" * 9)["status"] == 401, "...and a wrong token")
r = call("POST", "/api/autopilot/worker/claim", {"worker": "x"}, token="t" * 40)
ck(r["status"] == 200 and "item" in json.loads(r["body"]), "the right token claims (the campaign route does not swallow worker/claim)", r["status"])
ck(call("GET", "/api/autopilot/status")["status"] == 401, "his status page needs a session")
other = json.loads(call("GET", "/api/autopilot/status", cookie=session("other@example.com"))["body"])
ck(other.get("allowed") is False and not other.get("campaigns"), "another account sees no autopilot at all")
mine = json.loads(call("GET", "/api/autopilot/status", cookie=session("feranicus@gmail.com"))["body"])
ck(mine.get("allowed") and mine.get("campaigns"), "his account sees its campaigns")
ck(call("POST", "/api/autopilot/start", {"run_id": "x"}, cookie=session("other@example.com"))["status"] == 403, "start is refused for any other account")
ck(call("POST", "/api/autopilot/start", {"run_id": "gone"}, cookie=session("feranicus@gmail.com"))["status"] == 409,
   "a search the server no longer holds is a clear 409, not an empty campaign")
ck(call("POST", "/api/autopilot/worker/qualify", {"worker": "nobody", "item": "it-x", "jd_text": "x"}, token="t" * 40)["status"] == 409,
   "a worker cannot qualify/tailor an item it does not hold")

# the live browser door (novnc.py): his session only, no tunnel, an honest page when the twin is down
from app import novnc  # noqa: E402
novnc.UPSTREAM = "http://127.0.0.1:9"                 # nothing listens there
ck(call("GET", "/novnc/live")["status"] == 401, "the live browser refuses an anonymous visitor")
ck(call("GET", "/novnc/live", cookie=session("other@example.com"))["status"] == 403, "...and any account that is not on the autopilot")
r = call("GET", "/novnc/live", cookie=session("feranicus@gmail.com"))
ck(r["status"] == 307, "his account is sent straight to the connecting noVNC page", r["status"])
r = call("GET", "/novnc/vnc.html", cookie=session("feranicus@gmail.com"))
ck(r["status"] == 502 and b"not reachable" in r["body"], "a twin that is down is a page that SAYS so, not a blank tab", r["status"])
ck(call("GET", "/novnc/../etc/passwd", cookie=session("feranicus@gmail.com"))["status"] in (400, 404), "no path escapes the noVNC root")
import yaml  # noqa: E402
comp = yaml.safe_load(open(os.path.join(ROOT, "agent", "docker-compose.autopilot.yml"), encoding="utf-8"))
svc = comp["services"]
ck({"jhw-browser", "jhw-stagehand", "jhw-autopilot", "jhw-bot"} <= set(svc), "the twin runs the FULL stack, Stagehand included", sorted(svc))
ports = [str(p_) for v in svc.values() for p_ in v.get("ports", [])]
ck(ports and all(p_.startswith(("127.0.0.1:", "${AP_PRIVATE_IP")) for p_ in ports), "noVNC: loopback + the private VPC address only, never 0.0.0.0", ports)
ck(all("mem_limit" in v and "healthcheck" in v for v in svc.values()), "every service has a memory cap and a healthcheck")
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
row = jsx.split("ONE ROW", 1)[1].split("</div>", 1)[0] if "ONE ROW" in jsx else ""
ck("{sourcesButton}" in row and "Start Qualifying" in row and 'href="/novnc/live"' in row,
   "'Where do these jobs come from?', 'Start Qualifying & Applying' and 'NoVNC Live Browser' sit in ONE row")
ck('className="bar-fill"' in jsx.split("function AutopilotPanel", 1)[1].split("function SourcesPanel", 1)[0],
   "applying has its own progress bar and log window")

# the budget he set: $10 a day, and the autopilot's identities may use it (llm_meter.caps_for)
from app import llm_meter as lm  # noqa: E402
ck(lm.DAILY_USD == 10.0, "the daily AI budget is $10", lm.DAILY_USD)
ck(lm.caps_for("feranicus@gmail.com") == (10.0, lm.AUTOPILOT_CALLS_PER_HOUR) and lm.caps_for("proxy:165.245.244.174")[0] == 10.0,
   "his account AND the twin's proxy calls may use the whole $10 (not a stranger's $0.75)", lm.caps_for("proxy:165.245.244.174"))
ck(lm.caps_for("someone@else.com") == (lm.USER_DAILY_USD, lm.USER_CALLS_PER_HOUR), "everyone else keeps the per-user cap")
ck(call("POST", "/api/autopilot/worker/attach", {"worker": "x", "item": "nope", "name": "a.png", "b64": ""}, token="t" * 40)["status"] == 409,
   "the worker can only attach proof to an item it holds")
dep = open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read()
ck("docker restart jhw-ap-browser" in dep and "OnUnitActiveSec=60s" in dep and "fallocate -l 4G /swapfile" in dep,
   "the twin gets swap and a host watchdog that restarts a HUNG browser")
sys.path.insert(0, ROOT)
import autopilot_deploy as _apd  # noqa: E402
_sess = _apd.script("QQ==", "X=1\n")
_sess = _sess[:_sess.index("<<'BUILD'")] + _sess[_sess.index("\nBUILD\n"):]   # what runs IN the ssh session, not build.sh
ck("systemd-run --unit=jhw-ap-build" in _sess and "docker compose" not in _sess and "docker compose" in _apd.BUILD_SH
   and "tail -c +101 -f build.log" in _apd.follow_cmd(100),
   "the image build runs DETACHED on the twin and is followed from an offset - a dropped ssh cannot kill it (2026-12-11)")

# --- 4. the worker's flow (agent/autopilot_worker.py) -----------------------------------------
sys.path.insert(0, os.path.join(ROOT, "agent"))
os.environ["AUTOPILOT_TOKEN"] = "t" * 40
os.environ["AUTOPILOT_GRAPH_DB"] = os.path.join(_TMP, "graph.sqlite")
os.environ["AUTOPILOT_STALL_S"] = "3"
os.environ["JHW_OUT"] = _TMP
import autopilot_worker as w  # noqa: E402
w._apply_real = w.apply
w.browser_alive = lambda opener=None: True
w.tidy_tabs = lambda: None
w.screenshot = lambda: b"\x89PNG fake"
attached = []
w.attach = lambda item, name, blob, label: attached.append(name)
resets = []
w.reset_browser = lambda: resets.append(1)
_real_sleep = time.sleep
w.time.sleep = lambda s_: None if s_ >= 20 else _real_sleep(s_)   # the 20 s post-reset pause, skipped

ck(w.verdict_of("...\n[OK] APPLICATION SUBMITTED - https://x")[0] == "applied", "only the site's confirmation is APPLIED")
ck(w.verdict_of("[i] Filled to Review but the site did not confirm")[0] == "needs_human", "filled-to-Review is NEEDS YOU, not applied")
ck(w.verdict_of("Traceback ...\nKeyError: x")[0] == "failed_attempt", "anything else is a failed ATTEMPT (retried), never applied")
steps = []
w.report = lambda item, state="working", stage="", why="", **k: steps.append((state, stage)) or {}
w.fetch_jd = lambda url: JD * 3
w.tell = lambda text: steps.append(("tell", text[:9]))


def fake_call(path, body=None, **k):
    steps.append(("call", path.rsplit("/", 1)[-1]))
    if path.endswith("/qualify"):
        return {"verdict": fake_call.verdict, "why": "w", "votes": [], "domain": []}
    if path.endswith("/tailor"):
        return {"job_id": "j9", "files": ["resume_x.pdf", "cover_letter_x.pdf"]}
    return {}


w.call = fake_call
w.place_documents = lambda item, files, opener=None: True
w.apply = lambda item: ("applied", "the site confirmed the submission")
fake_call.verdict = "rejected"
w.one({"id": "it-1", "url": "https://x", "title": "PM", "company": "C"}, "cv")
ck(("call", "tailor") not in steps and ("rejected", "qualifying") in steps, "a rejected job is never tailored or applied to", steps)
steps.clear()
fake_call.verdict = "qualified"
w.one({"id": "it-2", "url": "https://x", "title": "PM", "company": "C"}, "cv")
order = [s for s in steps if s[0] in ("working", "applied", "call", "tell")]
ck("final-screen.png" in attached, "an applied job carries the screenshot of its final screen to the Pipeline card", attached)
ck(order[:2] == [("working", "fetching"), ("working", "qualifying")] and ("call", "tailor") in order
   and ("applied", "applying") in order and order[-1] == ("tell", "APPLIED: "),
   "qualified: fetch -> qualify -> tailor -> apply -> applied -> Telegram", order)

# the 24/7 properties: retry after a stuck apply, resume after a crash, the stall watchdog
steps.clear()
tries = iter([("failed_attempt", "STALLED: no output"), ("applied", "the site confirmed the submission")])
w.apply = lambda item: next(tries)
w.one({"id": "it-3", "url": "https://x", "title": "PM", "company": "C"}, "cv")
ck(resets == [1] and ("applied", "applying") in steps, "a stalled apply RESETS the browser and tries again in the same job", (resets, steps[-3:]))
steps.clear()
calls_t = []
orig_call = fake_call


def crashing_apply(item):
    raise KeyboardInterrupt("droplet rebooted mid-apply")


def counting_call(path, body=None, **k):
    calls_t.append(path.rsplit("/", 1)[-1])
    return orig_call(path, body, **k)


w.call = counting_call
w.apply = crashing_apply
try:
    w.one({"id": "it-4", "url": "https://x", "title": "PM", "company": "C"}, "cv")
except KeyboardInterrupt:
    pass
w.apply = lambda item: ("applied", "ok")
before = list(calls_t)
w.one({"id": "it-4", "url": "https://x", "title": "PM", "company": "C"}, "cv")
ck(before.count("tailor") == 1 and calls_t.count("tailor") == 1 and ("applied", "applying") in steps,
   "after a CRASH the job resumes at the apply node: no second qualify, no second tailor", calls_t)
w.call = fake_call
# the watchdog itself, against a real silent subprocess
eng = os.path.join(_TMP, "silent_engine.py")
with open(eng, "w") as fh:
    fh.write("import time, sys\nprint('[i] started', flush=True)\ntime.sleep(60)\n")
w.AGENT, w.STALL_S = eng, 3
t0 = time.time()
st_, why_ = w.__dict__["_apply_real"](({"id": "it-5", "url": "https://x", "title": "PM", "company": "C"}))
ck(st_ == "failed_attempt" and "STALLED" in why_ and time.time() - t0 < 30,
   "a SILENT engine is killed by the watchdog within seconds, not left to hang", (st_, why_[:60], round(time.time() - t0, 1)))

# --- 5. the human-first answer ladder (agent/flows/answer_ladder.py) --------------------------
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
import answer_ladder as L  # noqa: E402
L.AUTOPILOT = True
asked = []


def asker_h(reply):
    async def ask_human(prompt, timeout=None):
        asked.append(timeout)
        return reply
    return ask_human


async def panel(q_, o, f, log=None):
    return "Yes"
L.panel_answer = panel
L.load_profile_facts = lambda data=None: {}
L.learned_answer = lambda q_, o: None
L.save_learned = lambda *a, **k: None
r = run(L.resolve("Which of our three offices would you prefer to visit first?", ["Berlin", "Haifa", "Lisbon"], {}, ask_human=asker_h("Haifa")))
ck(r["source"] == "human" and r["answer"] == "Haifa" and asked[-1] == L.HUMAN_FIRST_S == 180,
   "a new question goes to HIM first, with a 3-minute window - and his answer wins", (r, asked[-1:]))
r = run(L.resolve("Which of our three offices would you prefer to visit first?", ["Berlin", "Haifa", "Lisbon"], {}, ask_human=asker_h("")))
ck(r["source"] == "panel_after_silence" and r["answer"] == "Yes", "silence -> the models answer and the run continues", r)
r = run(L.resolve("What is your expected annual salary?", [], {}, ask_human=asker_h("")))
ck(r["answer"] == "" and "salary" in r.get("why", ""), "SALARY is never answered by a model, even after silence", r)
r = run(L.resolve("Do you identify as a protected veteran?", ["Yes", "No", "Decline"], {}, ask_human=asker_h("")))
ck(r["answer"] == "", "a self-declaration is never answered by a model either", r)
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
