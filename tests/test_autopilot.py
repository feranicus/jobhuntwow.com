"""AUTOPILOT: the qualifier, the durable queue, the routes, the worker's flow and the human-first
answer ladder. No network: models, ATS pages and the engine are stubs; the ASGI app is driven in-process."""
import asyncio
import json
import os
import re
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ.update(EXTRA_ADMIN_EMAILS="owner@example.org,admin@example.org", JHW_AUTOPILOT_IDENTITIES="owner@example.org,proxy:165.245.244.174")   # invented accounts
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "t" * 40,
                   "AUTOPILOT_USERS": "owner@example.org",
                   "JHW_INTENTS": "0", "JHW_JEVSTEP": "0"})          # tests never reach jobhw.org's Jev door (section 20 stubs it)

os.environ["JHW_EGRESS_LOOKUP"] = "0"        # the sending-IP lookup never leaves this machine in a test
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
ck(r["verdict"] == "rejected" and r["why"] == "Creative role, not tech" and "creative" in r["rule"],
   "his example: Creative & Social is rejected on the TITLE, no model asked - and the WHY is one plain line", r["why"])
BAKERY = "We bake bread and manage stores daily. " * 50          # a posting the scraper READ (>= 1500 chars)
r = run(q.qualify("Project Manager", "Bakery", BAKERY, "cv", ask=None))
ck(r["verdict"] == "rejected" and r["why"] == "No tech in the posting - not his field" and "mentions his field" in r["rule"],
   "a READ posting with no technology in it is rejected without a model", r["why"])
# DOCTRINE REWRITTEN 2026-12-11 (class 15). It used to be: "fewer than 2 field words = rejected, no
# model". On the twin that rejected dozens of jobs whose scrape was 300 chars of page chrome - the
# gate was judging text it never read. Now a THIN posting goes to the models on its title.
_seen = []


async def _thin_ask(role, messages):
    _seen.append(role)
    return '{"score": 8, "why": "technical PM"}'
r = run(q.qualify("Technical Project Manager", "Acme", "Apply now. Cookies.", "cv", ask=_thin_ask))
ck(r["verdict"] == "qualified" and _seen, "a posting the scraper could NOT read is judged by the models on its title - never rejected by the keyword gate", (r["verdict"], r["why"], _seen))


def asker(scores):
    calls = []

    async def ask(role, messages):
        calls.append(role)
        s = scores[len(calls) - 1]
        if isinstance(s, Exception):
            raise s
        return 'Sure. {"score": %d, "why": "fits"}' % s
    return ask, calls


# DOCTRINE REWRITTEN 2026-12-12 (class 15). It used to be: "one clear no (< 4) ends it after ONE call -
# to the CHEAPEST model (mistral)". The night run measured what that meant: mistral-3-14B alone
# rejected "Software dev PM", "Generic IT project manager" and "Finance/SAP procurement PM" as not
# tech, in ~1 s each, and nothing could overrule it. Now NO model rejects alone, deepseek goes first.
a, c = asker([3, 6, 7])
r = run(q.qualify("Senior IT Project Manager", "Planet", JD, "cv", ask=a))
ck(r["verdict"] == "qualified" and c == ["answer", "answer2", "fast2"],      # 28 Dec 2026: nemotron on the split, kimi costs three times as much and comes last
   "one model's NO is never final: deepseek first, then mistral, nemotron on the split - and 2 yes win", (r["verdict"], c))
a, c = asker([2, 1])
r = run(q.qualify("Project Manager", "Planet", JD, "cv", ask=a))
ck(r["verdict"] == "rejected" and c == ["answer", "answer2"], "two models agreeing on NO reject it (two calls)", (r["verdict"], c))
a, c = asker([5, 5])
ck(run(q.qualify("Chef de projet Infra (H/F)", "Link Consulting", JD, "cv", ask=a))["verdict"] == "qualified"
   and run(q.qualify("Project Manager", "Link Consulting", JD, "cv", ask=asker([5, 5])[0]))["verdict"] == "rejected",
   "a title that names technology ('Chef de projet Infra') clears a lower bar than a generic one")
ck(q.title_veto("Electrical Switchgear Project Manager") and q.title_veto("Marketing Campaign PM")
   and not q.title_veto("Data Center Construction Project Manager") and not q.title_veto("Chef de projet Infra (H/F)"),
   "the night's obvious non-tech titles are vetoed for free - unless the title ALSO names technology")
# THE WHY HE READS (2026-12-11): "first model scored 3 (< 4) - one clear no ends it" told him nothing.
# The model's own few words say what the role IS; the rule that decided goes to `rule` for the log.
async def _construction(role, messages):
    return '{"score": 1, "why": "Construction site PM, not tech"}'
r = run(q.qualify("Senior Project Manager", "Krill Co", JD, "cv", ask=_construction))
ck(r["why"] == "Construction site PM, not tech" and "2 of 2 models" in r["rule"],
   "a rejection reads like his example - 'Construction site PM, not tech' - and the scores stay in the rule", r)
ck("8 words" in q._vote_prompt("t", "c", "j", "p")[0]["content"], "the models are asked for that short line, not a sentence")
ck(q.short_why("rejected", "", [("m", 2, "no JSON in the answer")]) == "Not his field (scored 2/10)",
   "a model that gave no usable words still yields a plain line, never a parser error")
a, c = asker([8, 9])
r = run(q.qualify("Senior IT Project Manager", "Planet", JD, "cv", ask=a))
ck(r["verdict"] == "qualified" and c == ["answer", "answer2"], "two of three vendors agree -> qualified, the third is not paid for", (r["verdict"], c))
a, c = asker([8, 5, 9])
r = run(q.qualify("Senior Project Manager", "Planet", JD, "cv", ask=a))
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
# DOCTRINE CHANGED 2026-12-13 (his order: every feature for ANY user, on standby slots - pool.py).
# Was: "only the enabled account can start the autopilot" (ap.start refused anyone else). Now that holds
# only with the pool switched off; with it on, another account may start, and runs on a standby slot.
os.environ["AUTOPILOT_POOL"] = "0"
ck(not ap.start("someone@else.com", jobs)["ok"], "with the pool OFF, only his account can start the autopilot")
os.environ["AUTOPILOT_POOL"] = "1"
ck(ap.allowed("someone@else.com") and not ap.is_main("someone@else.com") and ap.is_main("owner@example.org"),
   "with the pool ON, any signed-in account may start - but only his is 'main' (his stack, Telegram, home IP, logs)")
s = ap.start("owner@example.org", jobs, query="project manager")
ck(s["ok"] and s["queued"] == 2 and s["no_link"] == 1, "a search becomes a campaign; a non-http link is not queued", s)
s2 = ap.start("owner@example.org", jobs[:1], query="again")
# DOCTRINE REWRITTEN 2026-12-15: this asserted queued == 0 and duplicate == 1 for a job still QUEUED in an earlier
# campaign. That counted a WAITING job as "already done" and left it in the old campaign while the page showed the
# new one at 0% (azolotarev: "453 already done, 0 queued"). The property was never the counter - it is ONE row per
# job: a waiting job MOVES into the new campaign (carried), it is never duplicated and never called done.
_n2 = sqlite3.connect(os.environ["AUTOPILOT_DB"]).execute("SELECT COUNT(*), MAX(campaign) FROM items WHERE url=?",
                                                          (jobs[0]["url"],)).fetchone()
ck(s2["carried"] == 1 and s2["duplicate"] == 0 and _n2[0] == 1 and _n2[1] == s2["campaign"],
   "a job still waiting in an earlier campaign is CARRIED into the new one - one row, never 'already done'", (s2, _n2))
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
ev = ap.status("owner@example.org")["events"]
ck(any("RESUMED" in e["line"] and "from stage qualifying" in e["line"] for e in ev), "the log says it resumed, and from which stage")
ck(ap.report("w2", it["id"], "applied", "applying", "the site confirmed the submission", job_id="job-1")["ok"], "applied is reported")
ck(not ap.report("w2", it["id"], "working")["ok"], "an applied job can never be changed again")
tc = sqlite3.connect(os.environ["JHW_TRACKER_DB"])
row = tc.execute("SELECT stage, jd_url, email FROM applications WHERE job_id='job-1'").fetchone()
tc.close()
ck(row and row[0] == "applied" and row[1].startswith("https://jobs.lever.co"), "it is in his Pipeline as Applied", row)
cid = s["campaign"]
ap.set_campaign_state("owner@example.org", cid, "paused")
ck(ap.claim("w1")["item"] is None, "a PAUSED campaign hands out nothing")
ap.set_campaign_state("owner@example.org", cid, "active")
it3 = ap.claim("w1")["item"]
con = sqlite3.connect(os.environ["AUTOPILOT_DB"])
con.execute("UPDATE items SET lease_until=0, attempts=? WHERE id=?", (ap.MAX_ATTEMPTS, it3["id"]))
con.commit()
con.close()
ap.claim("w1")
st = {r_["id"]: r_["state"] for r_ in ap.status("owner@example.org")["recent"]}
ck(st.get(it3["id"]) == "failed", "after MAX_ATTEMPTS the job FAILS with its reason instead of looping forever")
ck(not ap.token_ok("Bearer " + "t" * 39) and ap.token_ok("Bearer " + "t" * 40), "the worker token is compared exactly")
os.environ["AUTOPILOT_TOKEN"] = ""
ck(not ap.token_ok("Bearer "), "an UNSET token refuses everything")
os.environ["AUTOPILOT_TOKEN"] = "t" * 40

ck(ap.retryable("needs_human", "could not read the posting (0 chars)") and ap.retryable("rejected", "the posting mentions his field 1 time(s) (< 2): cloud")
   and ap.retryable("hold", "no quorum") and ap.retryable("failed", "x"),
   "jobs the OLD rules never really read (unreadable, keyword gate, hold, failed) are retried on a new Start")
# DOCTRINE REWRITTEN 2026-12-12 (class 15). It was: "a job the models rejected never is [retried]" -
# a model verdict was final. His words: "All those jobs that are scored with previous feature need to
# be rescored because its really impossible to understand the reject reason". Now: a rejection by an
# OLDER qualifier version is re-judged; one by the CURRENT version, his Skip, and an application never.
_now = json.dumps({"qv": q.QUALIFIER_V})
ck(ap.retryable("rejected", "first model scored 1 (< 5) - one clear no ends it")
   and ap.retryable("rejected", "Construction site PM, not tech", json.dumps({"votes": [{"score": 1}]}))
   and not ap.retryable("rejected", "Construction site PM, not tech", _now)
   and not ap.retryable("rejected", "No tech in the posting - not his field", _now)
   and not ap.retryable("rejected", "Skipped by you") and not ap.retryable("applied", ""),
   "an OLD rejection is re-judged; a current one, his Skip and an application never are")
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
    path, _, qs = path.partition("?")              # a real request carries the query OUTSIDE the path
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


ck(call("POST", "/api/autopilot/worker/claim", {"worker": "x"})["status"] == 401, "the worker API refuses an anonymous caller")
ck(call("POST", "/api/autopilot/worker/claim", {"worker": "x"}, token="wrong" * 9)["status"] == 401, "...and a wrong token")
r = call("POST", "/api/autopilot/worker/claim", {"worker": "x"}, token="t" * 40)
ck(r["status"] == 200 and "item" in json.loads(r["body"]), "the right token claims (the campaign route does not swallow worker/claim)", r["status"])
ck(call("GET", "/api/autopilot/status")["status"] == 401, "his status page needs a session")
other = json.loads(call("GET", "/api/autopilot/status", cookie=session("other@example.com"))["body"])
# 2026-12-13 (pool): another account is now ALLOWED a search of its own, but sees none of his: no campaigns,
# no home bridge, no route, no workers of his.
ck(other.get("main") is False and not other.get("campaigns") and "home" not in other and "route" not in other
   and not other.get("workers"), "another account sees nothing of his autopilot - not his runs, bridge, route or worker")
mine = json.loads(call("GET", "/api/autopilot/status", cookie=session("owner@example.org"))["body"])
ck(mine.get("allowed") and mine.get("campaigns"), "his account sees its campaigns")
# 2026-12-13 (pool): was 403 for any other account; now another account reaches the same checks he does
ck(call("POST", "/api/autopilot/start", {"run_id": "x"}, cookie=session("other@example.com"))["status"] == 409,
   "another account may start a search of its own (here: refused only because that search is not in memory)")
ck(call("POST", "/api/autopilot/start", {"run_id": "gone"}, cookie=session("owner@example.org"))["status"] == 409,
   "a search the server no longer holds is a clear 409, not an empty campaign")
ck(call("POST", "/api/autopilot/worker/qualify", {"worker": "nobody", "item": "it-x", "jd_text": "x"}, token="t" * 40)["status"] == 409,
   "a worker cannot qualify/tailor an item it does not hold")

# the live browser door (novnc.py): his session only, no tunnel, an honest page when the twin is down
from app import novnc  # noqa: E402
novnc.UPSTREAM = "http://127.0.0.1:9"                 # nothing listens there
ck(call("GET", "/novnc/live")["status"] == 401, "the live browser refuses an anonymous visitor")
ck(call("GET", "/novnc/live", cookie=session("other@example.com"))["status"] == 403, "...and any account that is not on the autopilot")
r = call("GET", "/novnc/live", cookie=session("owner@example.org"))
ck(r["status"] == 307, "his account is sent straight to the connecting noVNC page", r["status"])
r = call("GET", "/novnc/vnc.html", cookie=session("owner@example.org"))
ck(r["status"] == 502 and b"not reachable" in r["body"], "a twin that is down is a page that SAYS so, not a blank tab", r["status"])
ck(call("GET", "/novnc/../etc/passwd", cookie=session("owner@example.org"))["status"] in (400, 404), "no path escapes the noVNC root")

# THE LOG BUTTONS (2026-12-11): the twin uploads, Job Scout downloads - his account only.
import base64 as _b64  # noqa: E402
up = call("POST", "/api/autopilot/worker/logs", {"worker": "tw", "kind": "engine",
          "b64": _b64.b64encode(b"[i] greenhouse -> ok=True stage=submitted").decode()}, token="t" * 40)
ck(up["status"] == 200 and json.loads(up["body"]).get("ok"), "the twin can upload the engine log", up["status"])
ck(call("POST", "/api/autopilot/worker/logs", {"worker": "tw", "kind": "engine", "b64": ""})["status"] == 401,
   "...but only with the worker token")
ck(not json.loads(call("POST", "/api/autopilot/worker/logs", {"worker": "tw", "kind": "../../etc/passwd", "b64": ""}, token="t" * 40)["body"]).get("ok"),
   "an unknown log name is refused (no path can be written)")
dl = call("GET", "/api/autopilot/logs/engine", cookie=session("owner@example.org"))
ck(dl["status"] == 200 and b"stage=submitted" in dl["body"], "his Engine button downloads exactly what the twin uploaded", dl["status"])
# DOCTRINE REWRITTEN 2026-12-15: this asserted 403 for any other account. His order gave every user the log
# buttons for THEIR OWN Electronic; the property was always "nobody else reads HIS stack's logs", which stays:
_oth = call("GET", "/api/autopilot/logs/engine", cookie=session("other@example.com"))
ck(_oth["status"] == 200 and b"stage=submitted" not in _oth["body"],
   "another account gets ITS OWN engine log - never a byte of his stack's", _oth["body"][:80])
ck(call("GET", "/api/autopilot/logs/telegram", cookie=session("other@example.com"))["status"] == 404,
   "...and has no Telegram / Tailscale / Stagehand log at all (those are his stack's only)")
ck(call("GET", "/api/autopilot/logs/engine")["status"] == 401, "...and nor can an anonymous visitor")
ck(call("GET", "/api/autopilot/logs/nope", cookie=session("owner@example.org"))["status"] == 404, "an unknown log is 404")
llm = call("GET", "/api/autopilot/logs/llm", cookie=session("owner@example.org"))
ck(llm["status"] == 200 and b"LLM calls by the autopilot" in llm["body"], "the LLM usage log is built from the meter", llm["body"][:120])
# ARE THE 4 MODELS WORKING? (2026-12-11) - built from the meter, failures included, attributed to him
from app import llm_meter as _lm, llm as _llm  # noqa: E402
import httpx as _httpx  # noqa: E402
_lm.set_current_user("owner@example.org")
_lm.record("llm.complete", "mistral-3-14B", {"prompt_tokens": 100, "completion_tokens": 20}, ms=800)   # no user= passed
_lm.record("llm.complete", "mistral-3-14B", {"prompt_tokens": 100, "completion_tokens": 20}, ms=900)
_real_client = _httpx.AsyncClient


class _Dead(_real_client):
    def __init__(self, *a, **k):
        k["transport"] = _httpx.MockTransport(lambda req: _httpx.Response(404, json={"error": "model retired"}))
        super().__init__(*a, **k)
_httpx.AsyncClient = _Dead
_llm.DO_KEY = _llm.DO_KEY or "test-key"
_raised = []
for _ in range(3):
    try:
        run(_llm.complete("answer", [{"role": "user", "content": "x"}]))
    except Exception as e:
        _raised.append(type(e).__name__)
_httpx.AsyncClient = _real_client
_lm.set_current_user("")
mh = call("GET", "/api/autopilot/logs/models", cookie=session("owner@example.org"))
body = mh["body"].decode()
_dead_model = _llm.model_for("answer")
ck(len(_raised) == 3, "a failing model call still raises to its caller", _raised)
ck(any(l.startswith("DOWN") and _dead_model in l and "http_404 x3" in l for l in body.splitlines()),
   "a model whose every call FAILS is marked DOWN, with the status that failed (a failed call is recorded now)", body[-400:])
ck(any(l.startswith("OK") and "mistral-3-14B" in l for l in body.splitlines()),
   "a model that answers is marked OK - and a call made without user= is still attributed to him", body[-400:])
# THE RESULTS TABLE IS PAGED, 50 A PAGE (2026-12-11: "this list of rejected is eating itself")
_pg = ap.start("owner@example.org", [{"url": "https://pages.example/j/%d" % i, "role": "PM %d" % i, "company": "P"} for i in range(75)], query="paging")
with ap._con() as _c:
    _c.execute("UPDATE items SET state='rejected', why='test', updated=? WHERE campaign=?", (int(time.time()), _pg["campaign"]))
st0 = ap.status("owner@example.org", page=0)
st1 = ap.status("owner@example.org", page=1)
ck(len(st0["recent"]) == 50 and st0["recent_pages"] >= 2 and st0["recent_total"] >= 75, "page 1 holds exactly 50 results, and the total and page count come with it",
   (len(st0["recent"]), st0["recent_total"], st0["recent_pages"]))
ck(st1["recent"] and not ({r_["id"] for r_ in st0["recent"]} & {r_["id"] for r_ in st1["recent"]}), "page 2 continues where page 1 stopped - no row twice")
stx = ap.status("owner@example.org", page=999)
ck(stx["recent_page"] == stx["recent_pages"] - 1 and stx["recent"], "a page past the end shows the LAST page, never an empty table", stx["recent_page"])
sta = ap.status("owner@example.org", state="applied")
ck(all(r_["state"] == "applied" for r_ in sta["recent"]) and sta["recent_state"] == "applied"
   and st0["recent_counts"].get("rejected", 0) >= 75, "the state filter narrows the table, and the per-state counts label the buttons", (sta["recent_total"], st0["recent_counts"]))
sr = call("GET", "/api/autopilot/status?page=1&state=rejected", cookie=session("owner@example.org"))
ck(sr["status"] == 200 and json.loads(sr["body"])["recent_page"] == 1, "the route passes page and state through", sr["status"])
# THE LIVE WINDOW: ?tail= returns the newest bytes inline, cut at a line start
call("POST", "/api/autopilot/worker/logs", {"worker": "tw", "kind": "worker",
     "b64": _b64.b64encode(("".join("line %05d\n" % i for i in range(5000))).encode()).decode()}, token="t" * 40)
lt = call("GET", "/api/autopilot/logs/worker?tail=1000", cookie=session("owner@example.org"))
ck(lt["status"] == 200 and lt["body"].endswith(b"line 04999\n") and lt["body"].startswith(b"line ") and len(lt["body"]) <= 1000,
   "the live window gets the NEWEST part of a log, starting on a whole line", lt["body"][:24])
none_yet = call("GET", "/api/autopilot/logs/stagehand", cookie=session("owner@example.org"))
ck(none_yet["status"] == 200 and b"no stagehand log has arrived" in none_yet["body"], "a log that has not arrived SAYS so - never an empty file", none_yet["body"][:80])

# THE TAILOR GETS THE POSTING'S IDENTITY (2026-12-11: "Employer: (not named) Role: -" from a 511-char scrape)
from app import electronic as _el  # noqa: E402
_seen_g = []


async def _fake_generate(g, _user=None):
    _seen_g.append(g)
    return {"job_id": ""}
_real_gen = _el.generate
_el.generate = _fake_generate
ap.start("owner@example.org", [{"url": "https://job-boards.greenhouse.io/acme/jobs/77", "role": "Technical Project Manager", "company": "Acme Cloud"}], query="t")
held = None
for _ in range(30):
    got = ap.claim("tw").get("item")
    if not got:
        break
    if got["url"].endswith("/acme/jobs/77"):
        held = got
        break
    ap.report("tw", got["id"], "rejected", "qualifying", "test drain")
tr = call("POST", "/api/autopilot/worker/tailor", {"worker": "tw", "item": (held or {}).get("id", ""), "jd_text": "Apply now.", "profile": "cv"}, token="t" * 40)
# A US JOB (his rule, 2026-12-11): the cover letter gets his own US paragraph, and the worker is told "US"
_CAND = open(os.path.join(ROOT, "agent", "userdata", "candidate.md"), encoding="utf-8").read()
ap.start("owner@example.org", [{"url": "https://job-boards.greenhouse.io/acme/jobs/78", "role": "Cloud PM", "company": "Acme Cloud",
                                  "location": "Austin, TX"}], query="us")
held_us = None
for _ in range(30):
    got = ap.claim("tw").get("item")
    if not got:
        break
    if got["url"].endswith("/acme/jobs/78"):
        held_us = got
        break
    ap.report("tw", got["id"], "rejected", "qualifying", "test drain")
tr_us = call("POST", "/api/autopilot/worker/tailor", {"worker": "tw", "item": (held_us or {}).get("id", ""), "jd_text": "Apply now.", "profile": _CAND}, token="t" * 40)
_g_us = _seen_g[-1] if _seen_g else None
_el.generate = _real_gen
jd0 = _seen_g[0].jd if _seen_g else {}
ck(held and tr["status"] == 200 and isinstance(jd0, dict) and jd0.get("company") == "Acme Cloud" and jd0.get("title") == "Technical Project Manager"
   and "acme/jobs/77" in str(jd0.get("url")), "the Tailor is handed the employer, the role and the URL - not bare scraped text", (tr["status"], {k: jd0.get(k) for k in ("title", "company", "url")} if isinstance(jd0, dict) else jd0))
# DOCTRINE REWRITTEN 2026-12-19 (class 15). It was: the route hands his US paragraph to the MODEL as an answer
# ("the cover letter MUST include this, in substance") - so a model paraphrased it. His order now: the paragraph
# is printed by CODE, word for word (electronic.generate + documents, test_north_america.py). The route's job is
# to hand over the job's LOCATION and his profile (which carries the note) - asserted here.
ck(json.loads(tr["body"] or b"{}").get("region") == "" and json.loads(tr_us["body"] or b"{}").get("region") == "US" and _g_us is not None
   and isinstance(_g_us.jd, dict) and _g_us.jd.get("location") == "Austin, TX"
   and "us_cover_letter_note" in str(_g_us.profile) and "CyberGod LLC" not in str(_g_us.answers or ""),
   "a US job (Austin, TX): the Tailor gets the location and his profile (the paragraph is printed by code), the worker is told US",
   (tr_us["body"], getattr(_g_us, "answers", None)))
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
# 28 Dec 2026, his order: $20 for scoring and writing, $20 for the search behind the emails, $40 in all.   2026-12-15: $10 -> $20 so his run and both pool slots ($5 each) fit at once (his order: $5 per extra account)
ck((lm.DAILY_USD, lm.AUTOPILOT_DAILY_USD, lm.PEOPLE_DAILY_USD) == (40.0, 20.0, 20.0), "the three limits he named", lm.DAILY_USD)
ck(lm.caps_for("owner@example.org") == (20.0, lm.AUTOPILOT_CALLS_PER_HOUR) and lm.caps_for("proxy:165.245.244.174")[0] == 20.0,
   "his account AND the twin's proxy calls may use the whole $20 (not a stranger's $0.75)", lm.caps_for("proxy:165.245.244.174"))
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
# DOCTRINE REWRITTEN 2026-12-17: it was ONE `up -d --build`; build and start are now two steps
# (`--progress plain build`, then `up -d`) so a tripped recreate is repairable and a failed image build is not.
ck("systemd-run --unit=jhw-ap-build" in _sess and "--progress plain build" not in _sess and "--progress plain build" in _apd.BUILD_SH
   and "tail -c +101 -f build.log" in _apd.follow_cmd(100),
   "the image build runs DETACHED on the twin and is followed from an offset - a dropped ssh cannot kill it (2026-12-11)")


def _orphan_safe(build_sh, watchdog):
    """The 2026-12-11 state: a reboot mid-recreate left a99ab199ce1b_jhw-ap-worker, compose STARTED it,
    jhw-ap-worker did not exist, and the build still said exit 0."""
    up = build_sh.find("--progress plain build")
    rm = build_sh.find(_apd.ORPHANS)
    return (0 <= rm < up                                             # leftovers removed BEFORE up
            and all(n in build_sh for n in _apd.SERVICES)            # every service checked by its own name
            and "rc=3" in build_sh and "STILL MISSING" in build_sh   # a missing service is a failed build
            and _apd.ORPHANS in watchdog and "__ORPHANS__" not in watchdog)  # and the 60 s watchdog heals it after ANY reboot


ck(_orphan_safe(_apd.BUILD_SH, _apd.WATCHDOG),
   "a reboot in the middle of a recreate cannot leave the stack running renamed old containers: removed before up, "
   "a missing service fails the build, the watchdog repairs it after any reboot (2026-12-11)")
ck(not _orphan_safe(_apd.BUILD_SH.replace("rc=3", "rc=$rc"), _apd.WATCHDOG)
   and not _orphan_safe(_apd.BUILD_SH, _apd.WATCHDOG.replace(_apd.ORPHANS, "true")),
   "NEGATIVE: without the postcondition, or without the watchdog repair, the check above fails")
# A DEPLOY IS NOT A FAULT (2026-12-17): compose renames the old browser to <id>_jhw-ap-browser mid-recreate,
# the 60 s watchdog removed it as a "leftover", the release died "No such container: 4c1b22..." - and the
# retry brought every service up healthy, yet build.rc still said 1 and production was refused.
_bs = _apd.BUILD_SH
_wd = _apd.WATCHDOG


def _deploy_safe(bs, wd, pa):
    if "systemctl is-active --quiet jhw-ap-build && exit 0" not in wd or 'if [ "$brc" != 0 ]' not in bs:
        return False
    return (wd.index("systemctl is-active --quiet jhw-ap-build && exit 0") < wd.index(_apd.ORPHANS)   # hands off during a build
            and "pgrep -f 'docker[- ]compose'" in wd                                                    # ...and during any compose call
            and bs.index("--progress plain build") < bs.index('if [ "$brc" != 0 ]') < bs.index("up -d 2>&1")
            and "rc=$brc" in bs                                                                          # a failed image build stays fatal
            and 'if [ -z "$missing" ] && [ "$rc2" = 0 ]' in bs and "rc=0; fi" in bs                     # a proven recovery is a success
            and "if deploying():" in pa)                                                                 # the pool agent waits too


_pa = open(os.path.join(ROOT, "agent", "pool_agent.py"), encoding="utf-8").read()
ck(_deploy_safe(_bs, _wd, _pa),
   "a deploy is not a fault: the watchdog and pool agent keep their hands off a running build, a failed image build is "
   "fatal, and a recreate the retry PROVABLY repaired is not reported as a failed release (2026-12-17)")
ck(not _deploy_safe(_bs, _wd.replace("systemctl is-active --quiet jhw-ap-build && exit 0", ":"), _pa)
   and not _deploy_safe(_bs.replace("rc=0; fi", "fi"), _wd, _pa)
   and not _deploy_safe(_bs, _wd, _pa.replace("if deploying():", "if False:")),
   "NEGATIVE: without the build guard, the recovery or the pool-agent guard, the check above fails")
ck("journalctl -t jhw-ap-watchdog" in _apd.EVIDENCE_CMD,
   "a failed build prints what the watchdog did during it (who touched a container)")
ck("last -x shutdown reboot" in _apd.EVIDENCE_CMD and "journalctl -b -1 -n 30" in _apd.EVIDENCE_CMD,
   "a reboot during the build is explained by shutdown-record-or-not and the LAST lines of that boot, not its first")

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
_REAL_FETCH_JD = w.fetch_jd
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
ck(order[0] == ("working", "fetching") and order.index(("working", "qualifying")) < order.index(("call", "tailor")) and ("call", "tailor") in order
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

# --- 4b. the 2026-12-11 evening: an unreadable page is NOT his problem, a board is not the ATS --
ck(w.ats_link_in('<a href="/jobs/2">more</a><a href="https://himalayas.app/x">x</a>'
                 '<a href="https://job-boards.greenhouse.io/acme/jobs/1?gh_src=h">Apply now</a>', "https://himalayas.app/companies/acme/jobs/pm")
   == "https://job-boards.greenhouse.io/acme/jobs/1?gh_src=h", "a job BOARD page yields the employer's ATS link to apply on")
ck(w.ats_link_in('<a href="https://himalayas.app/x">x</a>', "https://himalayas.app/y") == "", "...and nothing when it has none (never a guess)")
# MEASURED 2026-12-11: the first picker sent the engine to a favicon, a CSS file, a cookie page and a logo
for _h, _base, _why in [
        ('<link href="https://staticfe.bamboohr.com/assets/images/favicon.ico">', "https://teckro.bamboohr.com/careers/185", "a favicon"),
        ('<a href="https://www.workable.com/cookies">c</a>', "https://jobs.example.org/x", "a cookie page"),
        ('<a href="https://ats.us1.rippling.com/_next/static/css/5e.css">x</a>', "https://jobs.example.org/x", "a CSS file"),
        ('<a href="https://app.ashbyhq.com/api/images/org-theme-logo/1/2">l</a>', "https://himalayas.app/x", "a logo"),
        ('<a href="https://www.pinpointhq.com">Powered by</a>', "https://jobs.lingoda.com/x", "a vendor's home page"),
        ('<a href="https://jobs.lever.co/acme/1">Apply</a>', "https://ats.rippling.com/summithq/jobs/55", "anything, when the page already IS an ATS")]:
    ck(w.ats_link_in(_h, _base) == "", "the apply target is never " + _why, w.ats_link_in(_h, _base))
ck(w.ats_link_in('<a href="https://job-boards.greenhouse.io/canonical/jobs/7154">Apply for this job</a>',
                 "https://jobicy.com/jobs/161107-public-cloud-project-manager") == "https://job-boards.greenhouse.io/canonical/jobs/7154",
   "Jobicy's 'Apply for this job' -> Canonical's Greenhouse posting (his Canonical example)")
_req = [l.strip() for l in open(os.path.join(ROOT, "agent", "requirements.txt"), encoding="utf-8") if l.strip() and not l.strip().startswith("#")]
ck(_req and all("==" in l and "*" not in l for l in _req),
   "every agent dependency is an EXACT pin - an unpinned browser-use became 1.0 on the twin and killed every application", [l for l in _req if "==" not in l or "*" in l])
ck("browser-use==0." in " ".join(_req), "browser-use stays on 0.x until agent.py is migrated (1.0 removed BrowserSession)", _req)
steps.clear()
_applied_to = []


def _fj(url):
    w._APPLY_TARGET[url] = "https://job-boards.greenhouse.io/acme/jobs/1"
    return "Apply now. Cookies."                  # the page could NOT be read


w.fetch_jd = _fj
fake_call.verdict = "qualified"
w.apply = lambda item: _applied_to.append(item["url"]) or ("needs_human", "filled to the Review page")
w.one({"id": "it-eve", "url": "https://himalayas.app/companies/acme/jobs/tpm", "title": "Technical PM", "company": "Acme"}, "cv")
ck(("call", "qualify") in steps and ("needs_human", "fetching") not in steps,
   "an UNREADABLE posting goes on to the qualifier - it is never handed to him", steps[:4])
ck(_applied_to == ["https://job-boards.greenhouse.io/acme/jobs/1"], "the engine applies on the ATS the board points at, not on the board page", _applied_to)
ck(not any(s_[0] == "tell" for s_ in steps), "a NEEDS-YOU outcome sends NO Telegram message (his order: not a parrot)", [s_ for s_ in steps if s_[0] == "tell"])
_gl = open(os.path.join(w.LOGS, "graph.log"), encoding="utf-8").read()
ck(all(("%-13s ENTER" % n) in _gl and ("%-13s LEFT" % n) in _gl for n in ("fetch", "qualify", "tailor", "apply", "finish"))
   and "it-eve" in _gl and "outcome=needs_human" in _gl,
   "the LangGraph log shows every node entered and left, with the job and what it decided", _gl[-300:])
try:
    w.traced("qualify", lambda s_: (_ for _ in ()).throw(ConnectionError("jobhw.org 502")))({"item": {"id": "it-raise", "title": "T"}})
except ConnectionError:
    pass
_gl = open(os.path.join(w.LOGS, "graph.log"), encoding="utf-8").read()
ck("RAISED it-raise  ConnectionError: jobhw.org 502" in _gl, "...and a node that RAISED (what the retry policy retries) is in it, with the error", _gl[-200:])
# 2026-12-12: + improve / improve_jobs (the self-improvement buttons). The list stays EXPLICIT: a new
# upload kind must be named here on purpose, so a log nobody can download never ships silently.
# 2026-12-13: + tailscale (the home bridge's own log, his request).
# 2026-12-14: + candidate (his request: candidate.md among the Job Scout download buttons - the file the twin USES).
# 2026-12-25: + failures (every form that was not sent, as a recording).
ck(set(w.UPLOAD_KINDS) == {"worker", "graph", "engine", "events", "chromium", "stagehand", "telegram", "all", "answers", "answers_json",
                           "improve", "improve_jobs", "tailscale", "candidate", "failures"}
   and all(k in ap.LOG_KINDS for k in w.UPLOAD_KINDS) and all(k in ap.LOG_KINDS for k in ap.COMPUTED_LOGS),
   "every log the twin uploads has a download button's kind on the server, and vice versa", (w.UPLOAD_KINDS, sorted(ap.LOG_KINDS)))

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
# DOCTRINE REWRITTEN 2026-12-11 (class 15). Was: "a new question goes to HIM first, with a
# 3-minute window - and his answer wins". After one evening he said: "I don't want to be bothered
# ... use the 4 LLMs, not stupidly send it to me". Now the models answer at once; he is never asked.
asked.clear()
import known as _KN0  # noqa: E402
_kn_load, _KN0.load = _KN0.load, lambda path="": ({}, [])       # "when candidate.md does not hold it": his real file holds a salary
r = run(L.resolve("Which of our three offices would you prefer to visit first?", ["Berlin", "Haifa", "Lisbon"], {}, ask_human=asker_h("Haifa")))
ck(r["source"] == "panel_autopilot" and r["answer"] == "Yes" and asked == [],
   "an ordinary new question is answered by the MODELS at once - he is not messaged", (r, asked))
r = run(L.resolve("What is your expected annual salary?", [], {}, ask_human=asker_h("95000")))
ck(r["answer"] == "95000" and r["source"] == "human" and len(asked) == 1,
   "salary is the one thing he IS asked (when candidate.md does not hold it) - a model never invents it", (r, asked))
r = run(L.resolve("What is your expected annual salary?", [], {}, ask_human=asker_h("")))
ck(r["answer"] == "" and "salary" in r.get("why", ""), "SALARY is never answered by a model, even after silence", r)
r = run(L.resolve("Do you identify as a protected veteran?", ["Yes", "No", "Decline"], {}, ask_human=asker_h("")))
ck(r["answer"] == "", "a self-declaration is never answered by a model either", r)
_KN0.load = _kn_load

# --- 6. 2026-12-11 night: he pressed Pause and the agent browsed Jobicy for 17 minutes --------------
# 6a. the website answers "keep going?" on every report
_jobs = [{"url": "https://boards.greenhouse.io/acme/jobs/601", "role": "Cloud PM", "company": "Acme", "ats": "greenhouse"},
         {"url": "https://boards.greenhouse.io/acme/jobs/602", "role": "Network PM", "company": "Acme", "ats": "greenhouse"}]
_c = ap.start("owner@example.org", _jobs, query="pause test")
_held = ap.claim("w9")["item"]
while _held and _held["campaign"] != _c["campaign"]:
    ap.report("w9", _held["id"], "rejected", "qualifying", "not this test")
    _held = ap.claim("w9")["item"]
_r = ap.report("w9", _held["id"], "working", "applying")
ck(_r.get("go") is True, "an active campaign says: keep going", _r)
ap.set_campaign_state("owner@example.org", _c["campaign"], "paused")
_r = ap.report("w9", _held["id"], "working", "applying")
ck(_r.get("go") is False and _r.get("stop") == "paused", "PAUSE on the page reaches the worker at its next report", _r)
ap.set_campaign_state("owner@example.org", _c["campaign"], "active")
ck(not ap.request_skip("other@example.com", _held["id"]), "nobody else can skip his job")
ck(ap.request_skip("owner@example.org", _held["id"]) and ap.report("w9", _held["id"], "working", "applying").get("stop") == "skipped",
   "his SKIP button reaches the worker at its next report")
ck(ap.worker_pause("w9", _held["id"], "Telegram"), "a stop typed in Telegram pauses the campaign")
with ap._con() as _cc:
    _st = _cc.execute("SELECT state FROM items WHERE id=?", (_held["id"],)).fetchone()[0]
    _cs = _cc.execute("SELECT state FROM campaigns WHERE id=?", (_c["campaign"],)).fetchone()[0]
ck(_st == "queued" and _cs == "paused", "...the page shows Resume, and the job goes back in the queue to continue later", (_st, _cs))

# 6b. the engine is STOPPED - the whole process group - not left running
w.BEAT_S, w.NO_PROGRESS_S, w.STALL_S, w.APPLY_TIMEOUT_S = 1, 3, 60, 20   # a regression FAILS, it does not hang


def _engine(body):
    f = os.path.join(_TMP, "eng_%d.py" % abs(hash(body)))
    with open(f, "w") as fh:
        fh.write("import time, sys\n" + body)
    return f


_streamed = []
w.report = lambda item, state="working", stage="", why="", **k: _streamed.append(k.get("line", "")) or _go[0]
_go = [{"ok": True, "go": True}]
_IT = {"id": "it-n", "url": "https://jobicy.com/jobs/1", "title": "PM", "company": "C"}
w.AGENT = _engine("while True:\n    print('[ask_human] still waiting', flush=True); time.sleep(0.3)\n")
t0 = time.time()
st_, why_ = w._apply_real(_IT)
ck(st_ == "stuck" and "Stuck: no progress" in why_ and time.time() - t0 < 30,
   "printing is not progress: an engine that only waits is stopped after NO_PROGRESS_S and the job moves on", (st_, why_))
w.AGENT = _engine("for i in range(12):\n    print('[llm_driver]      -> ok', flush=True); time.sleep(0.4)\nprint('[OK] APPLICATION SUBMITTED', flush=True)\n")
st_, why_ = w._apply_real(_IT)
ck(st_ == "applied", "an engine that keeps filling fields is NOT stopped, however long it takes", (st_, why_))
w.AGENT = _engine("print(\"[llm_driver] step  7/45 ask    i=35 'Human check...'  why='Submit button is disabled pending a CAPTCHA'\", flush=True)\ntime.sleep(30)\n")
_told = []
w.tell = lambda text: _told.append(text)
w.CHECK_WAIT_S = w.CHECK_AWAY_S = 2
_here_real = w.he_is_here
w.he_is_here = lambda now=0: False   # nobody at the phone: no ring, the job is parked and joins the tick list (2026-12-23)
st_, why_ = w._apply_real(_IT)
ck(st_ == "captcha" and not _told, "a human check while he is away: no message for this job, parked after CHECK_AWAY_S", (st_, why_, _told))
w.he_is_here = lambda now=0: True
st_, why_ = w._apply_real(_IT)
ck(st_ == "captcha" and "Waiting for your tick" in why_ and len(_told) == 1 and w.LIVE_URL in _told[0],
   "a human check: ONE Telegram line with the live-browser link, the page is held, then the job is PARKED (not skipped)", (st_, why_, _told))
w.AGENT = _engine("print(\"[llm_driver] step  7/45 ask    i=35 'Human check...'  why='disabled pending a CAPTCHA'\", flush=True)\n"
                  "time.sleep(1.5)\nprint('[llm_driver]      -> ok', flush=True)\nprint('[OK] APPLICATION SUBMITTED', flush=True)\n")
st_, why_ = w._apply_real(_IT)
ck(st_ == "applied", "...and when he ticks it, the same run carries on and applies", (st_, why_))
w.CHECK_WAIT_S, w.CHECK_AWAY_S, w.he_is_here = 300, 25, _here_real
w.AGENT = _engine("print('-> ok', flush=True)\ntime.sleep(30)\n")
import threading as _th  # noqa: E402
_th.Timer(1.0, lambda: open(w.CONTROL, "w").write(json.dumps({"action": "skip", "ts": time.time()}))).start()
t0 = time.time()
st_, why_ = w._apply_real(_IT)
ck(st_ == "skipped" and time.time() - t0 < 10, "'next' in Telegram stops THIS engine within seconds and moves on", (st_, why_, round(time.time() - t0, 1)))
_go[0] = {"ok": True, "go": False, "stop": "paused"}
st_, why_ = w._apply_real(_IT)
ck(st_ == "paused", "Pause on the page stops the running engine (it used to keep going)", (st_, why_))
_go[0] = {"ok": True, "go": True}
w.AGENT = _engine("print(\"[llm_driver] [ladder] 'Secure Password' = 'Hunter2zz!'   (via human, NO model call)\", flush=True)\n"
                  "print(\"[llm_driver] step 11/45 fill   i=31 'Secure Password' = 'Hunter2zz!'  why='x'\", flush=True)\n"
                  "time.sleep(2.5)\nprint('[OK] APPLICATION SUBMITTED', flush=True)\n")
_streamed.clear()
st_, why_ = w._apply_real(_IT)
_eng_log = open(os.path.join(w.LOGS, "engine.log"), encoding="utf-8").read()
ck("Hunter2zz!" not in "\n".join(_streamed) and "Hunter2zz!" not in _eng_log and "'Secure Password' = '***'" in _eng_log,
   "a password never reaches the web log or engine.log - it is *** before it is stored", [x for x in _streamed if "Password" in x][:1])
with open(os.path.join(w.LOGS, "old.log"), "w") as fh:
    fh.write("x 'Secure Password' = 'Hunter2zz!' y\n")
ck(w.scrub_logs() >= 1 and "Hunter2zz!" not in open(os.path.join(w.LOGS, "old.log")).read(),
   "passwords already sitting in old logs are scrubbed when the worker starts")

# 6c. never apply on a job board: the employer's own posting, or skip
_applied_on = []
w.apply = lambda item: _applied_on.append(item["url"]) or ("applied", "ok")
w.employer_posting = lambda item: ("https://job-boards.greenhouse.io/canonical/jobs/7", "our ATS index")
_o = w.n_apply({"item": dict(_IT, url="https://jobicy.com/jobs/161107-public-cloud-project-manager"), "apply_url": "", "apply_tries": 0})
ck(_applied_on == ["https://job-boards.greenhouse.io/canonical/jobs/7"], "his Canonical case: Jobicy -> Canonical's own Greenhouse posting", _applied_on)
w.employer_posting = lambda item: ("", "not in our ATS index")
_applied_on.clear()
_o = w.n_apply({"item": dict(_IT, url="https://jobicy.com/jobs/1"), "apply_url": "", "apply_tries": 0})
ck(_o["outcome"] == "board_only" and not _applied_on and "jobicy.com" in _o["outcome_why"],
   "no employer posting found = the job is skipped; the engine NEVER signs up on the board", _o)
_ddg = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fjob-boards.greenhouse.io%2Fcanonical%2Fjobs%2F7&amp;rut=x">x</a>'
        '<a href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fboards.greenhouse.io%2Ffavicon.ico">f</a>'
        '<a href="https://jobicy.com/jobs/1">board</a>')
ck(w.xray_candidates(_ddg) == ["https://job-boards.greenhouse.io/canonical/jobs/7"], "the X-ray search keeps only real ATS postings", w.xray_candidates(_ddg))
ck(w.confirms("Canonical is hiring a Public Cloud Project Manager in the Americas", "Public Cloud Project Manager", "Canonical Ltd")
   and not w.confirms("Canonical is hiring a Project Manager", "Public Cloud Project Manager", "Canonical"),
   "an X-ray hit counts only when the page names the company AND every word of the title")

# 6d. Telegram: 'Next job' is a COMMAND, not an answer the engine goes browsing with
sys.path.insert(0, os.path.join(ROOT, "agent"))
import jhw_bot as _bot  # noqa: E402
ck([_bot._control_word(x) for x in ("Next job", "next", "Skip!", "Cancel", "stop", "/pause", "Dummy0pass9!")] ==
   ["skip", "skip", "skip", "skip", "pause", "pause", ""], "next / skip / cancel / stop / pause are commands; anything else is still an answer")

# 6e. a password is never a model's choice
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
import atscreds as _ac  # noqa: E402
_ac.STORE = os.path.join(_TMP, "ats_accounts.json")
_ac.DROP = os.path.join(_TMP, ".set_password")
_first = _ac.password_for("workday")
with open(_ac.DROP, "w") as fh:
    fh.write("His-Own-Pw-77")
ck(_ac.password_for("greenhouse") == "His-Own-Pw-77" and _ac.account("https://x.wd3.myworkdayjobs.com/a", "")["password"] == "His-Own-Pw-77"
   and not os.path.exists(_ac.DROP), "/password in Telegram becomes the password of every NEW account (the drop file is consumed)")
ck(_ac.redact("pw His-Own-Pw-77 here") == "pw *** here", "...and atscreds redacts it from any line")
# llm_driver imports playwright at module level; the release gate (his PC, CI) does not install it.
# SIMULATE it rather than skip (class 20): a stub module is enough to read the pure helpers.
try:
    import playwright.async_api  # noqa: F401
except ImportError:
    import types as _types
    _pw = _types.ModuleType("playwright")
    _pwa = _types.ModuleType("playwright.async_api")
    _pwa.async_playwright = lambda: None
    _pw.async_api = _pwa
    sys.modules.setdefault("playwright", _pw)
    sys.modules.setdefault("playwright.async_api", _pwa)
import llm_driver as _ld  # noqa: E402
ck(_ld._is_pw({"type": "password"}) and _ld._is_pw({}, "Secure Password") and not _ld._is_pw({}, "Passport number"),
   "a password box is recognised by type or label (a passport is not a password)")
_src = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck('act["value"] = _pw_for(' in _src and 'elif _is_pw(el, lab):' in _src,
   "the model's password is REPLACED by atscreds' in the model path, and the ladder fills it without asking him")

# --- 7. Rippling, 2026-12-11 night: labels, "No results", self-declarations, US, documents -------
_ldsrc = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck("getAttribute('aria-labelledby')" in _ldsrc[_ldsrc.index("ENUM_JS ="):_ldsrc.index("PICK_JS =")],   # the CALL, not the comment (class 10)
   "a field's label is read from aria-labelledby first (Rippling: aria-label is the widget word 'textbox')")
ck(all(bool(_ld._GENERIC_LBL.match(x)) for x in ("textbox", "Select", "Select...", "", "Search"))
   and not _ld._GENERIC_LBL.match("What are your salary expectations?"),
   "a widget word is never a question - he is never asked 'Q: textbox'")
ck(".filter(o => !/^(no (results?|options?|matches?|data)" in _ldsrc[_ldsrc.index("PICK_JS ="):_ldsrc.index("SWEEP_JS =")],   # the live filter, not a comment
   "'No results found for \"130000\"' is a status line, never an option to pick")
ck(_ld._SELF_DECL.search("Please identify your race") and _ld._SELF_DECL.search("Veteran Status") and not _ld._SELF_DECL.search("Location")
   and "and not _SELF_DECL.search(label" in _ldsrc,
   "a self-declaration never takes the 'first row' fallback (it picked 'Middle Eastern or North African' for him)")
_os_env = dict(os.environ)
os.environ["JHW_PROFILE"] = os.path.join(ROOT, "agent", "userdata", "candidate.md")
os.environ["JHW_JOB_REGION"] = "US"
_usv = {lbl: _ld._us_answer(lbl) for lbl in ("Phone number", "Street address", "ZIP code", "Email address",
                                             "What are your salary expectations?",
                                             "Will you now or in the future require employment visa sponsorship to work in the United States?",
                                             "Which state do you currently reside in?")}
ck(_usv["Phone number"] == "3025157794" and _usv["Street address"] == "16192 Coastal Highway" and _usv["ZIP code"] == "19958"
   and _usv["Email address"] == "" and _usv["What are your salary expectations?"] == "130000"
   and _usv["Will you now or in the future require employment visa sponsorship to work in the United States?"] == "No"
   and _usv["Which state do you currently reside in?"] == "Delaware",
   "a US job: CyberGod LLC address, US phone, $130k, sponsorship No, and the residence box gets his company's state", _usv)
# DOCTRINE REWRITTEN 2026-12-11 (class 15). It was: "a US-residence requirement STOPS the application -
# he lives in Europe". His decision the same night: answer it with his US company's state, and let the
# cover letter say plainly that he works from Europe on a B2B contract through that company.
ck("NOT ELIGIBLE: the form requires US residence" not in _ldsrc and "reside" in _ld._SELF_DECL.pattern,
   "...the residence box is answered from what he wrote - and NEVER from a list's first row (it picked Georgia)")
os.environ["JHW_JOB_REGION"] = ""
ck(_ld._us_answer("Phone number") == "", "a European job never gets the US details")
os.environ.clear(); os.environ.update(_os_env)
sys.path.insert(0, os.path.join(ROOT, "backend"))
from app import usjob as _usj  # noqa: E402
ck(_usj.presence(_CAND) == _ld._us_presence(os.path.join(ROOT, "agent", "userdata", "candidate.md")),
   "the website and the engine read candidate.md us_presence IDENTICALLY (two readers, one answer)")
ck(w.verdict_of("[llm_driver] NOT ELIGIBLE: US residence required - nothing submitted")[0] == "not_eligible",
   "the worker files a not-eligible job as such - it is not retried")
_up = _ldsrc[_ldsrc.index("THE FORM IS OFTEN BEHIND"):][:400]
ck("await _upload_files()" in _up and 'cover|anschreiben' in _ldsrc,
   "the documents are attached on EVERY new page (the Rippling form is behind 'Apply'), each to the box that names it")
ck(_bot._is_question_back("what is the question?") and not _bot._is_question_back("130000")
   and "did NOT put it into the form" in open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read(),
   "'what is the question?' is a question back to us - never typed into the form")

# --- 8. he TALKS to the agent from Telegram (2026-12-11) -----------------------------------------
_cv = tempfile.mkdtemp()
_bot.OUT, _bot.GUIDE_DIR, _bot.ASK_DIR = _cv, os.path.join(_cv, "guidance"), os.path.join(_cv, "asks")
os.makedirs(_bot.ASK_DIR)
_ld.GUIDE_DIR = _bot.GUIDE_DIR
_sent, _prompts = [], []
_bot._send = lambda t: _sent.append(t)
_bot._llm = lambda msgs, max_tokens=0: (_prompts.append(msgs[-1]["content"]) or
                                        "The field asks for your salary expectation in USD; I'll use 130000.")
w.OUT, w.CURRENT = _cv, os.path.join(_cv, "autopilot.current.json")
w.publish_current({"title": "Technical Project Manager", "company": "summithq", "url": "https://ats.rippling.com/x"},
                  ["[llm_driver] step 3/45 ask i=11 'What are your salary expectations?'"])
ck(_bot._current().get("company") == "summithq", "the worker publishes the job on screen and its last steps for the bot")
with open(os.path.join(_bot.ASK_DIR, "q1.json"), "w") as fh:
    json.dump({"q": "One answer is needed: What are your salary expectations?", "ts": int(time.time()), "sent": True, "answered": False}, fh)
ck(_bot._answer_ask("what is the question?") is True and not json.load(open(os.path.join(_bot.ASK_DIR, "q1.json")))["answered"]
   and _sent and _sent[-1].startswith("🤖") and "salary" in _prompts[-1] and "summithq" in _prompts[-1],
   "'what is the question?' gets a real answer from the agent, with the job and its open question - and the question stays open",
   (_sent[-1:], _prompts[-1][:120] if _prompts else ""))
os.remove(os.path.join(_bot.ASK_DIR, "q1.json"))
_bot._to_agent("the salary is 130k USD, pick the closest band and use LinkedIn as the source")
_g = _ld._take_guidance()
ck(_g == ["the salary is 130k USD, pick the closest band and use LinkedIn as the source"] and _ld._take_guidance() == [],
   "an instruction he types reaches the agent filling the form - read once, at its next step", _g)
ck(_ld._looks_like_instruction("use the US salary of 130k and pick the closest option") and not _ld._looks_like_instruction("130000")
   and 'if _looks_like_instruction(value):' in _ldsrc,
   "a sentence he sends in reply to a field question is an INSTRUCTION for the model, never pasted into the box")
_bsrc = open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read()
ck(_bsrc.index("_answer_ask(t)") < _bsrc.index("if not t.startswith(\"/\") and _current() and not _looks_secret(t):")
   < _bsrc.index("time.time() - _LAST_ANSWER[0] < _FOLLOWUP_S"),
   "while an application runs, his free messages go to the AGENT (after an open question, before the generic chat)")
ck('await ask.notify("🤖 Following your instruction' in _ldsrc, "the agent tells him what it did with his instruction")
w.clear_current()
ck(_bot._current() == {}, "when the run ends, Telegram goes back to the normal chat")

# --- 9. a site that refuses the server's address (CloudFront 403 from Breezy / WTTJ, 2026-12-11) ----
_cf = ("403 ERROR The request could not be satisfied. Request blocked. We can't connect to the server for this app "
       "or website at this time. Generated by cloudfront (CloudFront)")
ck(w.BLOCK_RX.search(_cf) and not w.BLOCK_RX.search("We build cloud access platforms. Access management at scale."),
   "CloudFront's 'Request blocked' page is recognised - an ordinary posting about cloud access is not")
_applied_b = []
w.apply = lambda item: _applied_b.append(item["url"]) or ("applied", "ok")
_ob = w.n_apply({"item": dict(_IT, url="https://helpware-inc.breezy.hr/p/59c8"), "apply_url": "", "apply_tries": 0,
                 "blocked": "helpware-inc.breezy.hr"})
ck(_ob["outcome"] == "blocked" and not _applied_b and "own browser" in _ob["outcome_why"],
   "a blocked site is parked with his documents on the card - the model never 'applies' to an error page", _ob)

# --- 10. his PROJECT LIST decides the field, and old verdicts are re-judged (2026-12-11) ----------
_pf = open(os.path.join(ROOT, "agent", "userdata", "project_portfolio.md"), encoding="utf-8").read()
ck("OpenStack" in _pf and "Vbank" in _pf and "Cargill" in _pf, "his project list is on disk where the worker reads it")
_msgs = q._vote_prompt("IT Project Manager", "Bank", "core banking", _pf + "\n\n" + "CV " * 3000)
ck("Cargill" in _msgs[-1]["content"] and "PROJECT LIST" in _msgs[0]["content"] and "banking/payments IT" in _msgs[0]["content"],
   "the qualifier's models see his project list and are told a delivered-project match scores 6+")
_wsrc = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck("profile = fh.read() + \"\\n\\n\" + profile" in _wsrc, "the worker puts the project list FIRST in the profile it sends")
ck("banking" in q.DOMAIN and "payments" in q.DOMAIN, "banking / payments postings pass the keyword gate")
_old = json.dumps({"votes": [{"model": "a", "score": 3, "why": "Bank IT project manager, not cyber/cloud"}], "rule": "x"})
_cur = json.dumps({"votes": [{"model": "a", "score": 3, "why": "x"}], "qv": q.QUALIFIER_V})
ck(ap.retryable("rejected", "Bank IT project manager, not cyber/cloud", _old)
   and not ap.retryable("rejected", "Bank IT project manager, not cyber/cloud", _cur)
   and not ap.retryable("rejected", "Skipped by you", json.dumps({"qv": 0}))
   and ap.retryable("rejected", "Creative role, not tech", json.dumps({"rule": "title veto"}))
   and all(run(q.qualify(t, "C", j, "cv", ask=None)).get("qv") == q.QUALIFIER_V
           for t, j in (("Marketing Campaign PM", JD), ("Project Manager", "We bake bread. " * 200))),
   "a MODEL rejection by an older qualifier is re-judged on Start; a current one, his Skip and a title veto are not")
ck(run(q.qualify("Technical Project Manager", "Acme", "Apply now. Cookies.", "cv", ask=_thin_ask)).get("qv") == q.QUALIFIER_V,
   "a model verdict carries the qualifier version (what makes it re-judgeable later)")

# --- 11. latency: idle, WAF pages, resume, ads (his 56 s + 22 s per fetch, 2026-12-11) -----------
ck(w.IDLE_S <= 15, "the idle poll is at most 15 s (was 60: his Start waited 56 s for the first claim)", w.IDLE_S)
_w2 = w
_rendered = []
_save_render = w.render_posting
w.render_posting = lambda url, wait_s=20: (_rendered.append(url) or ("", ""))
w.fetch_jd = _REAL_FETCH_JD


class _Resp:
    def __init__(self, b):
        self.b = b

    def read(self, n):
        return self.b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


_w2.fetch_jd("https://helpware-inc.breezy.hr/p/1", opener=lambda req, timeout=0: _Resp(_cf.encode()))
ck(not _rendered and _w2._BLOCKED.pop("https://helpware-inc.breezy.hr/p/1", ""),
   "a WAF block page over HTTP skips the 20 s browser render - and the job is still marked blocked", _rendered)
_w2.fetch_jd("https://x.example/jobs/1", opener=lambda req, timeout=0: _Resp(b"<html>short</html>"))
ck(_rendered == ["https://x.example/jobs/1"], "...while an ordinary thin page still gets the real browser (mutation guard)", _rendered)
w.render_posting, w.fetch_jd = _save_render, _fj


class _St:
    values = {"jd": "posting", "job_id": "job-9", "files": ["resume_a.pdf", "cover_a.pdf"], "score": {"qv": 2}, "why": "fit",
              "outcome": "hold", "region": "US"}
    next = ()


_c = w.reusable(_St())
ck(_c.get("job_id") == "job-9" and _c.get("jd") == "posting" and "outcome" not in _c,
   "a re-claimed job reuses its posting, verdict and tailored documents", _c)
_St.values = {"jd": "posting", "outcome": "rejected"}
ck(w.reusable(_St()) == {}, "...but a run that never got tailored documents starts from the top (re-qualified)")
_placed, _tcalls = [], []
_save_pd, _save_call, _save_rep = w.place_documents, w.call, w.report
w.place_documents = lambda it, files, opener=None: _placed.append(tuple(files)) or True
w.call = lambda *a, **k: _tcalls.append(a[0]) or {}
w.report = lambda *a, **k: {}
_o = w.n_tailor({"item": {"id": "i"}, "jd": "posting", "profile": "cv", "cached": {"job_id": "job-9", "files": ["resume_a.pdf", "cover_a.pdf"], "region": "US"}})
_f = w.n_fetch({"item": {"id": "i", "url": "u"}, "cached": {"jd": "posting " * 60, "apply_url": "a"}})
_q = w.n_qualify({"item": {"id": "i"}, "cached": {"job_id": "job-9", "score": {"qv": 2}, "why": "fit"}})
w.place_documents, w.call, w.report = _save_pd, _save_call, _save_rep
ck(_o.get("job_id") == "job-9" and _placed and _tcalls == ["/api/autopilot/worker/fresh-docs"] and _f["jd"].startswith("posting posting") and _q["score"] == {"qv": 2},
   "on resume: no re-fetch, no re-qualify, no re-tailor - the documents are only re-placed", (_o, _tcalls))
import adblock as _AB  # noqa: E402
ck(_AB.selftest() == 0 and "await _AB.install(ctx)" in _ldsrc and "ab.install_sync(ctx)" in _wsrc,
   "ad/tracker networks are aborted in BOTH browsers' contexts, and never a captcha")

# --- 12. schema-first filling: the form the ATS PUBLISHES, answered in one pass ------------------
import formschema as _FS  # noqa: E402
_gh = json.load(open(os.path.join(ROOT, "agent", "flows", "fixtures", "formschema", "greenhouse_canonical_5569916.json"), encoding="utf-8"))
_fields = _FS.parse_greenhouse(_gh) if hasattr(_FS, "parse_greenhouse") else []
_sent_llm = []


async def _fake_llm(messages):
    _sent_llm.append(messages[-1]["content"])
    return json.dumps({"answers": {f["key"]: (f["options"][0] if f["options"] else "x") for f in _fields}})


async def _fake_read(page, url):
    return _fields
_save_read = _FS.read
_FS.read = _fake_read
_ld.FSC = _FS
_save_llm = _ld._llm
_ld._llm = _fake_llm
_r = {}
run(_ld._schema_prefill(None, _r, "https://job-boards.greenhouse.io/canonical/jobs/5569916", "greenhouse", "Canonical", "facts", {}))
_ld._llm, _FS.read = _save_llm, _save_read
_tab = _r.get("_schema_answers") or {}
ck(len(_fields) >= 10 and _tab and len(_sent_llm) == 1,
   "a Greenhouse form is answered from its PUBLISHED schema with at most ONE model call", (len(_fields), len(_tab), len(_sent_llm)))
_prompt = _sent_llm[0] if _sent_llm else ""
_sd = [f["label"] for f in _fields if _FS.NEVER_MODEL.search(f["label"])]
ck(_sd and not any(('"%s"' % f["key"]) in _prompt for f in _fields if _FS.NEVER_MODEL.search(f["label"])),
   "gender / race / veteran / salary questions are NEVER in the model's prompt", _sd[:4])
ck(all(v[1] != "schema-model" for k, v in _tab.items() if _FS.NEVER_MODEL.search(k)),
   "...and no self-declaration in the table came from the model")
_lf = _ldsrc.split("async def _ladder_fill", 1)[1].split("\nasync def ", 1)[0]
ck('FSC.lookup(r.get("_schema_answers")' in _lf and "await _schema_prefill(" in _ldsrc.split("async def _schema_prefill", 1)[1],
   "the ladder consults the schema table first, and the prefill runs before it")

_agsrc = open(os.path.join(ROOT, "agent", "agent.py"), encoding="utf-8").read()
ck(_FS.publishes_schema("https://job-boards.greenhouse.io/canonical/jobs/5569916") and not _FS.publishes_schema("https://apply.workable.com/x/j/1")
   and "if target and not _schema_first:" in _agsrc and "_schema_first = _fsc.publishes_schema(target)" in _agsrc,
   "a Greenhouse/Ashby/Rippling form goes straight to the schema-first driver - Stagehand is skipped")
# --- 13. every log in the live window is ALSO a file (2026-12-12, his words: "I need files") -----
_jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
_lw = _jsx.split("Live window:", 1)[1].split("<pre ref={logRef}", 1)[0]
# the download's FILE NAME is presentation (2026-12-14 the agent became "Electronic": electronic-live-events);
# the property is that the live events ARE saved as a file
ck('href={`/api/autopilot/logs/${k}`} download' in _lw and 'saveText(liveText(), "' in _lw
   and "URL.createObjectURL(new Blob(" in _jsx,
   "every button in the live window has a download beside it - the logs AND the live events")
_dla = call("GET", "/api/autopilot/logs/all", cookie=session("owner@example.org"))
ck("attachment" in str(_dla.get("headers", {})).lower() or _dla["status"] == 200,
   "the full-log URL the arrow points at answers 200 as a download", _dla["status"])
# --- 14. what a run COST, in the same buttons (2026-12-12) ----------------------------------------
_g = ("2026-12-11 10:00:00  qualify       ENTER  it-1  T - C\n"
      "2026-12-11 10:00:05  qualify       LEFT   it-1  outcome=rejected why=x  (5000ms)\n"
      "2026-12-11 10:00:06  apply         ENTER  it-2  T - C\n"
      "2026-12-11 10:10:06  apply         LEFT   it-2  outcome=hold why=x  (600000ms)\n")
import calendar as _cal  # noqa: E402
_t0 = _cal.timegm(time.strptime("2026-12-11 10:00:00", "%Y-%m-%d %H:%M:%S"))
_rows = [(_t0 + 2, "llm.complete", "deepseek-v4.1-flash-1214", 100, 10, 0.001, 0.001, False, 900, "ok", "u"),
         (_t0 + 60, "proxy.chat_completions", "deepseek-v4.1-flash-1214", 100, 10, 0.004, 0.004, False, 900, "200", "u"),
         (_t0 + 7200, "proxy.chat_completions", "deepseek-v4.1-flash-1214", 1, 1, 9.0, 9.0, False, 1, "200", "u")]
_rep = ap.cost_report({"query": "pm", "state": "stopped"}, {"applied": 1, "rejected": 1}, 1, _rows, _g, _t0, _t0 + 3600, usd_month=73.0)
ck("qualify" in _rep and "$0.0010" in _rep and "apply" in _rep and "$0.0040" in _rep and "$9.0" not in _rep
   and "twin droplet $0.1000" in _rep and "per application $0.1050" in _rep and "10.0 min" in _rep,
   "the run cost: every model call attributed to the step it ran in, outside-window calls excluded, the twin's hours priced", _rep)
ck("cost" in ap.COMPUTED_LOGS and "cost" in ap.LOG_KINDS and '["cost", "Run cost"' in _jsx
   and call("GET", "/api/autopilot/logs/cost", cookie=session("owner@example.org"))["status"] == 200,
   "'Run cost' is a button in the live window AND a download, like every other log")
ck("NOT MEASURED" in ap.cost_report({}, {}, 0, [], "", _t0, _t0 + 60),
   "no graph log = time per phase says NOT MEASURED, never a zero")
# --- 15. RE-SCORE every old rejection (his request, 2026-12-12) ------------------------------------
with ap._con() as _c:
    _c.execute("INSERT INTO campaigns VALUES ('ap-old','owner@example.org',1,'old','{}','stopped')")
    for _i, (_w, _sc) in enumerate([("first model scored 0 (< 5) - one clear no ends it", "{}"),
                                    ("the posting mentions his field 1 time(s) (< 2): it", "{}"),
                                    ("Skipped by you", "{}"),
                                    ("Fits nothing", json.dumps({"qv": q.QUALIFIER_V}))]):
        _c.execute("INSERT INTO items (id, campaign, owner, url, url_key, title, company, state, why, score, created, updated) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,1,1)", ("it-rs%d" % _i, "ap-old", "owner@example.org", "https://x/%d" % _i,
                                                        "x%d" % _i, "PM", "C", "rejected", _w, _sc))
_rs = json.loads(call("POST", "/api/autopilot/rescore", {}, cookie=session("owner@example.org"))["body"])
with ap._con() as _c:
    _st = {r["id"]: r["state"] for r in _c.execute("SELECT id, state FROM items WHERE id LIKE 'it-rs%'")}
ck(int(_rs.get("queued") or 0) >= 2 and _st == {"it-rs0": "queued", "it-rs1": "queued", "it-rs2": "rejected", "it-rs3": "rejected"},
   "Re-score queues every OLD rejection again; his Skip and a current-rules rejection stay put", (_rs, _st))
# 2026-12-13 (pool): was 403 for another account; now it may re-score ITS OWN rejections - and has none of his
_rso = call("POST", "/api/autopilot/rescore", {}, cookie=session("other@example.com"))
ck(_rso["status"] == 200 and int(json.loads(_rso["body"]).get("queued") or 0) == 0
   and "Re-score old rejections" in _jsx, "another account's re-score touches only its own jobs (none of his), and the button is on Job Scout")
ck(all(w.is_board(u) for u in ("https://jobsbylevel.com/jobs/pm-at-open-cosmos", "https://www.arbeitsagentur.de/jobsuche/x",
                                 "https://www.linkedin.com/jobs/view/4472877018"))
   and not w.is_board("https://job-boards.greenhouse.io/acme/jobs/1"),
   "the night's time sinks (jobsbylevel: 7 jobs stuck 4-16 min, arbeitsagentur captcha, LinkedIn logged out) are boards - never applied on")
# --- 16. SCREEN FIRST: every job is scored before ANY is applied to (his order, 2026-12-12) -------
with ap._con() as _c:                       # a clean queue: earlier sections left jobs in it
    _c.execute("UPDATE campaigns SET state='stopped'")
_sf = ap.start("owner@example.org", [{"url": "https://sf.example/a", "role": "IT PM A", "company": "A"},
                                        {"url": "https://sf.example/b", "role": "IT PM B", "company": "B"},
                                        {"url": "https://sf.example/c", "role": "IT PM C", "company": "C"}], query="sf")
_a = ap.claim("ws")["item"]
ck(_a and _a.get("phase") == "screen", "the first claim of a run is SCREENING, not applying", _a and _a.get("phase"))
ap.report("ws", _a["id"], "qualified", "qualifying", "Fits", score={"votes": [{"score": 7}], "qv": q.QUALIFIER_V})
_b = ap.claim("ws")["item"]
ck(_b and _b.get("phase") == "screen" and _b["id"] != _a["id"],
   "while ANY job is still unscored, the next claim scores it - nothing is applied yet", _b and _b.get("phase"))
ap.report("ws", _b["id"], "qualified", "qualifying", "Fits", score={"votes": [{"score": 9}], "qv": q.QUALIFIER_V})
_cc = ap.claim("ws")["item"]
ap.report("ws", _cc["id"], "rejected", "qualifying", "Construction site PM, not tech", score={"votes": [{"score": 1}], "qv": q.QUALIFIER_V})
# REWRITTEN 2026-12-14 (his order): after screening comes TAILOR-ALL, not APPLY. The old assertion read
# "only when every job is scored: APPLY" - true then, but it sent the first application before the second
# qualified job had its Pipeline card and documents. Best-score-first and fresh attempts still hold.
_t1 = ap.claim("ws")["item"]
ck(_t1 and _t1.get("phase") == "tailor" and _t1["id"] == _b["id"] and _t1["attempts"] == 1,
   "only when every job is scored: TAILOR every qualified job, best score first (9 before 7), with fresh attempts",
   _t1 and (_t1.get("phase"), _t1["title"]))
ck(not any(r["id"] == _cc["id"] for r in [_t1]), "the REJECTED job is never tailored (no Pipeline card, no documents)")
ap.report("ws", _t1["id"], "qualified", "tailoring", "Fits", job_id="job-sf-b")
_t2 = ap.claim("ws")["item"]
ck(_t2 and _t2.get("phase") == "tailor" and _t2["id"] == _a["id"],
   "while ANY qualified job still lacks its documents, the next claim TAILORS it - nothing is sent yet", _t2 and _t2.get("phase"))
ap.report("ws", _t2["id"], "qualified", "tailoring", "Fits", job_id="job-sf-a")
_ap1 = ap.claim("ws")["item"]
ck(_ap1 and _ap1.get("phase") == "apply" and _ap1["id"] == _b["id"] and _ap1["attempts"] == 1,
   "only when every qualified job is tailored: APPLY, best score first (9 before 7), with fresh attempts",
   _ap1 and (_ap1.get("phase"), _ap1["title"]))
ck([ap.phase_for(*x) for x in [("queued", "", ""), ("qualified", "qualifying", ""), ("qualified", "tailoring", "j"),
                                ("working", "tailoring", ""), ("working", "applying", "j"), ("working", "fetching", "")]]
   == ["screen", "tailor", "apply", "tailor", "apply", "screen"], "phase_for: screen -> tailor -> apply, a resumed job where it was")
ck(ap.best_score('{"votes": [{"score": 3}, {"score": 8}]}') == 8 and ap.best_score("garbage") == -1, "the apply order reads the best vote")
# the worker side: a SCREEN run parks a qualified job; the APPLY run reuses its posting and score
steps.clear()
fake_call.verdict = "qualified"
w.call = fake_call
w.place_documents = lambda item, files, opener=None: True
w.report = lambda item, state="working", stage="", why="", **k: steps.append((state, stage)) or {}
w.fetch_jd = lambda url: JD * 3
w.apply = lambda item: ("applied", "the site confirmed the submission")
w.one({"id": "it-sf1", "url": "https://x", "title": "PM", "company": "C", "phase": "screen"}, "cv")
ck(("qualified", "qualifying") in steps and ("call", "tailor") not in steps and not any(s_[0] == "applied" for s_ in steps),
   "SCREEN: a qualified job is parked as 'qualified' - not tailored, not applied", steps)
steps.clear()
w.one({"id": "it-sf1", "url": "https://x", "title": "PM", "company": "C", "phase": "tailor"}, "cv")
ck(("call", "qualify") not in steps and ("call", "tailor") in steps and ("qualified", "tailoring") in steps
   and not any(s_[1] == "applying" for s_ in steps),
   "TAILOR: the screen's posting and score are reused, the documents are made, the job is PARKED - nothing is sent", steps)
steps.clear()
w.one({"id": "it-sf1", "url": "https://x", "title": "PM", "company": "C", "phase": "apply"}, "cv")
ck(("call", "qualify") not in steps and ("call", "tailor") not in steps and ("applied", "applying") in steps,
   "APPLY: posting, score AND documents from the earlier phases are reused - straight to apply, never tailored twice", steps)
steps.clear()
w.one({"id": "it-sf1", "url": "https://x", "title": "PM", "company": "C", "phase": "screen"}, "cv")
ck(not any(s_[1] == "applying" for s_ in steps) and ("call", "tailor") not in steps,
   "a re-queued job that already has documents, claimed in SCREEN, is parked - SCREEN never sends", steps)
steps.clear()
_pf16 = os.environ.get("JHW_PROFILE")
os.environ["JHW_PROFILE"] = os.path.join(ROOT, "agent", "userdata", "candidate.md")   # his languages: French None
w.one({"id": "it-fr1", "url": "https://x/fr", "title": "Project Manager (French language required)", "company": "jobgether",
       "phase": "apply"}, "cv")
ck(any(s_[0] == "rejected" for s_ in steps) and ("call", "qualify") not in steps and ("call", "tailor") not in steps,
   "a job that REQUIRES FRENCH is rejected before any model, tailor or apply - even one queued to apply", steps)
if _pf16 is None:
    os.environ.pop("JHW_PROFILE", None)
else:
    os.environ["JHW_PROFILE"] = _pf16
# --- 17. THE HOME BRIDGE (Tailscale through his PC, 2026-12-12) - MEASURED, never assumed ---------
w.HOME_PROXY = ""
ck(w.home_state(force=True)["state"] == "off", "no auth key = 'not configured', said so")
w.HOME_PROXY = "http://jhw-tailscale:1055"
ck(w.home_state(force=True, fetch=lambda proxy: "84.1.2.3" if proxy else "165.245.244.174")["state"] == "on"
   and w._HOME["state"]["ip"] == "84.1.2.3", "the bridge is ON only when the IP it leaves from DIFFERS from the twin's")
ck(w.home_state(force=True, fetch=lambda proxy: "165.245.244.174")["state"] == "not_home",
   "a bridge that answers but leaves from the twin's own address is NOT on (exit node ignored) - said so")
def _dead(proxy):
    if proxy:
        raise OSError("connection refused")
    return "165.245.244.174"
ck(w.home_state(force=True, fetch=_dead)["state"] == "down", "a bridge that does not answer is DOWN, with the reason")
w._HOME["ts"] = time.time() - 40        # 28 Dec 2026: "down" stayed red for 5 minutes after Tailscale was back
ck(w.home_state(fetch=lambda proxy: "84.1.2.3" if proxy else "165.245.244.174")["state"] == "on", "a bridge that was down is looked at again after 30 s")
w._HOME["ts"] = time.time() - 40
ck(w.home_state(fetch=_dead)["state"] == "on", "...a working one every 5 minutes, as before")
ck("if HOME_PROXY and home_due():" in open(w.__file__, encoding="utf-8").read(), "WIRED: the loop asks the same clock")
_env_apply = {}
class _P:
    stdout = iter(())
    returncode = 0
    pid = 1
    def wait(self, timeout=None): return 0
    def poll(self): return 0
w.HOME_PROXY = "http://jhw-tailscale:1055"
_ag = open(os.path.join(ROOT, "agent", "agent.py"), encoding="utf-8").read()
_wsrc2 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
# 2026-12-13: the condition moved into route_home() (his auto/home/server switch); in 'auto' a site read
# through the bridge is STILL applied through it - section 37 measures route_home(True) in auto = True.
ck('JHW_BROWSER_PROXY=HOME_PROXY if route_home(bool(item.get("via_home"))) and not chrome_is_home() else ""' in _wsrc2
   and 'ctx = await browser.new_context(proxy={"server": _bridge}, **' in _ldsrc
   and 'if os.getenv("JHW_BROWSER_PROXY"):' in _ag,
   "a site read through the bridge is APPLIED through it: the engine opens a proxied browser context, no Stagehand")
import yaml as _y  # noqa: E402
_dc = _y.safe_load(open(os.path.join(ROOT, "agent", "docker-compose.autopilot.yml"), encoding="utf-8"))
_ts = _dc["services"]["jhw-tailscale"]
ck("ports" not in _ts and _ts.get("cap_drop") == ["ALL"] and _ts.get("profiles") == ["home"] and "healthcheck" in _ts
   and "mem_limit" in _ts, "the Tailscale node publishes NO port, drops every capability, and runs only with the home profile")
_dsrc = open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read()
ck('"TS_AUTHKEY", "JHW_EXIT_NODE",' in _dsrc and "COMPOSE_PROFILES=home" in _dsrc,
   "the auth key comes from agent/.env (never git) and switches the bridge on for every compose call")
ap.home_bridge("twin", {"state": "on", "ip": "84.1.2.3", "direct": "165.245.244.174", "why": "x", "secret": "no"})
_hs = ap.status("owner@example.org")["home"]
ck(_hs["state"] == "on" and _hs["ip"] == "84.1.2.3" and "secret" not in _hs and "home bridge:" in _jsx,
   "Job Scout shows the bridge: active, and the exit IP it MEASURED", _hs)
_save_op, _save_rp = w._opener, w.render_posting
w._HOME.update(ts=time.time(), state={"state": "on", "ip": "84.1.2.3"})
w._opener = lambda proxy="": type("O", (), {"open": lambda self, req, timeout=0: _Resp(
    b"<html><body>Senior Technical Project Manager. We build cloud platforms. Apply here.</body></html>" * 30)})()
w.render_posting = lambda url, wait_s=20: ("", "")
_REAL_FETCH_JD("https://helpware-inc.breezy.hr/p/2", opener=lambda req, timeout=0: _Resp(_cf.encode()))
ck(w._VIA_HOME.pop("https://helpware-inc.breezy.hr/p/2", False) and not w._BLOCKED.pop("https://helpware-inc.breezy.hr/p/2", ""),
   "a CloudFront-blocked posting is read through the bridge, and the job is NOT parked as blocked")
w._opener, w.render_posting = _save_op, _save_rp
w._HOME.update(ts=0.0, state={})
w.HOME_PROXY = ""
# --- 18. Telegram speaks HUMAN (his words: "not in human language its still dumb", 2026-12-12) ----
_seen_h = []
_cur_h = {"title": "Senior IT Project Manager", "company": "Capital One", "url": "https://x", "lines": ["step 3 fill"]}
_msg = _bot.humanize_ask("One answer is needed (none of my own sources covers it).\n\nQ: Select",
                         llm=lambda m, max_tokens=0: (_seen_h.append(m) or "Capital One asks which office you'd work from:\n1. NYC\n2. Remote"),
                         cur=_cur_h)
ck(_msg.startswith("🤖 Capital One asks") and "skip" in _msg and "Senior IT Project Manager at Capital One" in _seen_h[0][-1]["content"]
   and "never widget words" in _seen_h[0][0]["content"] and "Do NOT answer the question yourself" in _seen_h[0][0]["content"],
   "an engine question reaches him rewritten in plain words, with the job - the model may rephrase, never answer", _msg)
def _boom(m, max_tokens=0):
    raise RuntimeError("models down")
_m2 = _bot.humanize_ask("Q: Secure Password", llm=_boom, cur=_cur_h)
ck("Applying to Senior IT Project Manager at Capital One" in _m2 and "Q: Secure Password" in _m2,
   "models down: he still gets the question, with the job named - never silence", _m2)
ck("_send(humanize_ask(" in open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read(),
   "EVERY relayed engine question goes through the humanizer")
# --- 19. JEV (his question, 2026-12-12): a calibrated scorer as the FIRST vote - never a decider ---
from app import jev as _jv  # noqa: E402
ck(_jv.vote_from({"fit": {"score": 3.6, "confidence": 0.9}, "tech_pm": {"noul": 0.97}})[0] == 9
   and _jv.vote_from({"fit": {"score": 3.6, "confidence": 0.3}})[0] is None
   and _jv.vote_from({})[0] is None,
   "a confident Jev fit becomes a 0-10 vote; an unsure or empty one ABSTAINS")
async def _jyes(*a):
    return 9, "His field"
async def _jno(*a):
    return 1, "Unrelated to technology"
a, c = asker([8])
r = run(q.qualify("Senior IT Project Manager", "Planet", JD, "cv", ask=a, jev_vote=_jyes))
ck(r["verdict"] == "qualified" and c == ["answer"] and r["votes"][0]["model"] == "jev",
   "Jev + deepseek agreeing qualify a job with ONE text-model call", (r["verdict"], c))
a, c = asker([8, 7])
r = run(q.qualify("Senior IT Project Manager", "Planet", JD, "cv", ask=a, jev_vote=_jno))
ck(r["verdict"] == "qualified", "Jev's NO is one vote - two models saying yes overrule it (no model rejects alone)", r["verdict"])
_bodies = []
os.environ["JEV_API_KEY"] = "test-not-a-key"
_ans = _jv.system_one({"job_title": "IT PM"}, _jv.fit_questions(), "test.jev",
                      post=lambda u, b, h, t: (_bodies.append((u, b, h)) or {"model": "jev-1.14.0", "answers": {"fit": {"score": 3.2, "confidence": 0.8}},
                                                                             "usage": {"input_tokens": 400, "output_tokens": 20}}))
os.environ.pop("JEV_API_KEY")
from app import llm_meter as _lm  # noqa: E402
with _lm._connect() as _c:
    _row = _c.execute("SELECT model, tin, usd FROM calls WHERE caller='test.jev' ORDER BY ts DESC LIMIT 1").fetchone()
ck(_ans["fit"]["score"] == 3.2 and _bodies[0][1]["questions"]["fit"]["type"] == "score"
   and _bodies[0][2]["Authorization"] == "Bearer test-not-a-key" and _row and _row[0] == "jev-1.14.0" and _row[1] == 400
   and abs(_row[2] - 400 * 0.042 / 1e6) < 1e-6 and _row[2] > 0,
   "a Jev call is the documented POST (state + typed questions), GATED and RECORDED in the wallet at Jev's price", _row)
_save_env = {k: os.environ.get(k) for k in ("JEV_ENABLED", "JEV_API_KEY", "DO_INFERENCE_KEY")}
for k in _save_env:
    os.environ.pop(k, None)
os.environ["DO_INFERENCE_KEY"] = "do-general-key"
ck(not _jv.enabled() and "not configured" in run(_jv.vote("t", "c", "j", "p"))[1],
   "Jev is OFF without HIS Jev key - the general DO key is never reused (it does not work for Jev)")
os.environ.update(JEV_API_KEY="jev-test-key")
ck(_jv.enabled() and _jv.key() == "jev-test-key" and _jv.URL == "https://inference.do-ai.run/v1/systemone"
   and _jv.MODEL.startswith("typesafe-jev"), "on DigitalOcean: HIS Jev key, DO's /v1/systemone, DO's model id")
import urllib.error as _ue  # noqa: E402
import io as _io  # noqa: E402
def _tier(u, b, h, t):
    raise _ue.HTTPError(u, 403, "Forbidden", {}, _io.BytesIO(b"this model is not available for your subscription tier"))
_r1 = run(_jv.vote("IT PM", "c", "j", "p", post=_tier))
_r2 = run(_jv.vote("IT PM", "c", "j", "p", post=lambda *a: (_ for _ in ()).throw(AssertionError("called again"))))
ck(_r1[0] is None and not _jv.enabled() and "subscription tier" in _r2[1],
   "a tier refusal trips the breaker: Jev abstains and is NOT called again for an hour, saying why", (_r1, _r2))
_jv._BREAKER.update(until=0.0, why="")
for k, v in _save_env.items():
    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
_ship = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
_main = _ship.split("def main()", 1)[1]
ck(_main.index("if a.test:") < _main.index("keyprompt.ask_all(") < _main.index("if not do_git(")
   and "if keyprompt.interactive():" in _main and '"keyprompt.py"), "--selftest"]' in _ship,
   "ship.py asks for his Jev / Tailscale keys AFTER the tests (never under --test or CI) and BEFORE the deploy that carries them")
# --- 20. LEVER IN SECONDS + JEV ROUTES QUESTIONS TO HIS ANSWERS (his design, 2026-12-12) ----------
# The Planet Technologies form took 7 minutes and typed "what about filling my salary" into Salary.
_lv = _FS.parse_lever(json.load(open(os.path.join(ROOT, "agent", "flows", "fixtures", "formschema", "lever_planettechnologies.json"), encoding="utf-8")))
ck(len(_lv) == 18 and all(f["selector"].startswith('[name="') for f in _lv)
   and any(f["label"] == "Salary" and f["required"] for f in _lv)
   and any(f["type"] == "radio" and f["options"] == ["Yes", "No"] for f in _lv)
   and _FS.publishes_schema("https://jobs.lever.co/planettechnologies/91cc1a74-2c3a-47b5-9b9e-52c770a770db"),
   "Lever's form is read from its own baseTemplate JSON (captured live): every question, with the stable NAME of its input")


class _FakeLeverPage:
    def __init__(self):
        self.v, self.checked = {}, set()
    def locator(self, sel):
        page = self
        class L:
            @property
            def first(self):
                return self
            async def check(self, timeout=0):
                page.checked.add(sel)
            async def is_checked(self):
                return sel in page.checked
        return L()
    async def select_option(self, sel, label=None, timeout=0):
        self.v[sel] = label
    async def eval_on_selector(self, sel, js):
        return self.v.get(sel)
    async def fill(self, sel, val, timeout=0):
        self.v[sel] = val
    async def input_value(self, sel):
        return self.v.get(sel, "")


_fp = _FakeLeverPage()
_tbl = {_FS.norm("Salary"): ("130000", "us_presence"), _FS.norm("Full name"): ("Evgeny Vainshtein", "profile"),
        _FS.norm("Are you legally authorized to work in the US for any employer without sponsorship?"): ("No", "us_presence"),
        _FS.norm("Gender"): ("Male", "candidate.md")}
_took = run(_FS.fill_direct(_fp, _lv, _tbl, log=lambda t: None))
ck(_took == 4 and _fp.v['[name="cards[c47be6a0-dc49-446b-9d20-d35de2fb5ce5][field0]"]'] == "130000"
   and '[name="cards[774c23c3-ccff-44ec-9437-814a55e596c0][field0]"][value="No"]' in _fp.checked
   and _fp.v['[name="eeo[gender]"]'] == "Male",
   "Playwright writes each answer BY NAME and reads it back - text, radio and select - no model, no DOM guessing", (_took, _fp.v))
_sent_q = []
async def _llm_rest(messages):
    _sent_q.append(messages[-1]["content"])
    return '{"answers": {}}'
_tbl2 = run(_FS.answer_all([f for f in _lv if f["label"].startswith("Applicants selected")], lambda lab, f: ("", ""), _llm_rest,
                           router=lambda flds: {flds[0]["label"]: ("Yes", "intent:mem:0 p=0.93")}))
ck(any(v == ("Yes", "intent:mem:0 p=0.93") for v in _tbl2.values()) and not _sent_q,
   "a question Jev routes to HIS earlier answer is filled from it - the text model is never asked", (_tbl2, _sent_q))
ck(_ld._looks_like_instruction("what about filling my salary") and _ld._looks_like_instruction("should I put 130k?")
   and not _ld._looks_like_instruction("130000") and _ld._GENERIC_LBL.match("Type your response"),
   "his question back is NEVER typed into a box, and a placeholder ('Type your response') is never a question label")
_ag2 = open(os.path.join(ROOT, "agent", "agent.py"), encoding="utf-8").read()
ck('if os.getenv("JHW_STAGEHAND", "0") != "1" and target and not _schema_first:' in _ag2,
   "Stagehand is OFF by default (its agent failed on every run, ~20 s each)")
from app import proxy as _px, jev as _jv2  # noqa: E402
_px.AGENT_PROXY_TOKEN = "proxy-test-token"
_r401 = call("POST", "/v1/systemone", {"state": "x", "questions": {"q0": {"type": "noul", "instructions": "x"}}})
os.environ.pop("JEV_API_KEY", None)
_r503 = call("POST", "/v1/systemone", {"state": "x", "questions": {"q0": {"type": "noul", "instructions": "x"}}}, token="proxy-test-token")
os.environ["JEV_API_KEY"] = "jev-test"
_save_s1 = _jv2.system_one
_jv2.system_one = lambda state, qs, caller="", post=None: {"q0": {"choice": "salary_expectation", "confidence": 0.97}}
_r200 = call("POST", "/v1/systemone", {"state": "x", "questions": {"q0": {"type": "choice", "instructions": "x", "criteria": {"a": "b"}}}}, token="proxy-test-token")
_jv2.system_one = _save_s1
os.environ.pop("JEV_API_KEY", None)
ck(_r401["status"] == 401 and _r503["status"] == 503 and _r200["status"] == 200
   and json.loads(_r200["body"])["answers"]["q0"]["choice"] == "salary_expectation",
   "the engine reaches Jev through jobhw.org/v1/systemone: token required, off without his key, answers passed through",
   (_r401["status"], _r503["status"], _r200["status"]))
os.environ["JHW_HUMANIZE_S"] = "0.5"
_t0 = time.time()
_slow = _bot.humanize_ask("Q: Salary", llm=lambda m, max_tokens=0: (time.sleep(3), "late")[1], cur=_cur_h)
ck(time.time() - _t0 < 2 and "Q: Salary" in _slow, "a slow rewrite never holds his question: past the deadline the plain one goes out", round(time.time() - _t0, 2))
os.environ.pop("JHW_HUMANIZE_S")
_bsrc2 = open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read()
_pa = _bsrc2.split("def _pump_asks", 1)[1]
ck(_pa.index('d["sent"] = True') < _pa.index("_send(humanize_ask("),
   "the bot CLAIMS a question before rewriting it, so the engine never sends a duplicate raw one")
# --- 21. JEV + PLAYWRIGHT, EVERY FORM (his blueprint, 2026-12-12) ---------------------------------
class _EvalPage:
    async def evaluate(self, js, *a):
        return json.load(open(os.path.join(ROOT, "agent", "flows", "fixtures", "formschema", "lever_planettechnologies.json"), encoding="utf-8"))
ck(len(run(_FS.read(_EvalPage(), "https://jobs.lever.co/planettechnologies/91cc1a74-2c3a-47b5-9b9e-52c770a770db/apply"))) == 18,
   "read() dispatches a Lever URL to the baseTemplate reader")
class _DropPage(_FakeLeverPage):
    async def fill(self, sel, val, timeout=0):
        self.v[sel] = "" if "c47be6a0" in sel else val          # the site drops the salary write
_refused = []
_dp = _DropPage()
_took2 = run(_FS.fill_direct(_dp, _lv, {_FS.norm("Salary"): ("130000", "tier1:salary_expectation"),
                                        _FS.norm("Full name"): ("Evgeny Vainshtein", "profile")},
                             log=lambda t: None, on_refused=lambda f: _refused.append(f["label"])))
ck(_took2 == 1 and _refused == ["Salary"],
   "a write that does not READ BACK is not counted - and a tier-1 signature the site refused is demoted", (_took2, _refused))
_route_calls = []
_save_int = _ld.INT
class _IntStub:
    @staticmethod
    def route(fields, defaults, ask, learned, region, pick, log, domain):
        _route_calls.append((sorted(f["label"] for f in fields), domain))
        return {fields[0]["label"]: ("130000", "intent:salary_expectation p=0.95")}
    @staticmethod
    def proxy_ask(base, token):
        return None
_ld.INT = _IntStub
os.environ["JHW_INTENTS"] = "1"
_rr = {}
_els = [{"i": 1, "tag": "input", "type": "text"}, {"i": 2, "tag": "input", "type": "password"}, {"i": 3, "tag": "input", "type": "text"}]
_miss = [{"label": "What is your target total cash comp?", "i": 1}, {"label": "Password", "i": 2}, {"label": "Type your response", "i": 3}]
_n1 = run(_ld._intent_prefill(_rr, _els, _miss, "https://careers.example.com/apply"))
_n2 = run(_ld._intent_prefill(_rr, _els, _miss, "https://careers.example.com/apply"))
os.environ["JHW_INTENTS"] = "0"
_ld.INT = _save_int
ck(_n1 == 1 and _n2 == 0 and _route_calls == [(["What is your target total cash comp?"], "careers.example.com")]
   and _FS.lookup(_rr["_schema_answers"], "What is your target total cash comp?")[0] == "130000",
   "ANY form: its required fields go through tier 1 / Jev ONCE per run (never a password, never a placeholder) "
   "and the ladder reads the answer first", (_n1, _n2, _route_calls))
_ldsrc2 = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
_runsrc = _ldsrc2.split("\nasync def run(", 1)[1]
ck("await _intent_prefill(r, els, miss, _surl)" in _runsrc
   and _runsrc.index("await _intent_prefill(r, els, miss, _surl)") < _runsrc.index("await _ladder_fill(page, r, els, miss"),
   "WIRED: on every page of every form, tier 1 / Jev runs BEFORE the ladder")
# --- 22. PLAYJEV (github.com/filedcom/playjev, npm @filed/playjev 0.1.0, MIT) in the sidecar -------
_pj_posts = []
class _PJResp:
    def __init__(self, d):
        self._d, self.headers = d, {"content-type": "application/json"}
    def json(self):
        return self._d
class _PJClient:
    replies = []
    def __init__(self, timeout=0):
        pass
    async def __aenter__(self):
        return self
    async def __aexit__(self, *a):
        return False
    async def post(self, url, json=None):
        _pj_posts.append((url, dict(json["fields"])))
        return _PJResp(_PJClient.replies.pop(0))
_save_httpx = _ld.httpx.AsyncClient
_ld.httpx.AsyncClient = _PJClient
_PJClient.replies = [{"ok": False, "error": "Jev target confidence for Salary (0.412) is below 0.7"},
                     {"ok": True, "success": True, "actions": 2, "verification": 0.93}]
_rj = {"_jev_fields": {"Salary": "130000", "Notice period": "1 month", "Years of experience": "20+", "Gender": "Male"}}
_npj = run(_ld._playjev_fill(_rj, "https://careers.example.com/apply"))
_ld.httpx.AsyncClient = _save_httpx
ck(_npj == 2 and _pj_posts[0][0].endswith("/jev/fill") and "Gender" not in _pj_posts[0][1]
   and "Salary" in _pj_posts[0][1] and "Salary" not in _pj_posts[1][1] and len(_pj_posts) == 2,
   "PlayJev fills the page's fields in one call; a label it cannot place is dropped and the rest retried ONCE; "
   "a self-declaration value is never sent", _pj_posts)
_svc = open(os.path.join(ROOT, "agent", "stagehand-svc", "server.ts"), encoding="utf-8").read()
_pkg = json.load(open(os.path.join(ROOT, "agent", "stagehand-svc", "package.json"), encoding="utf-8"))
ck(_pkg["dependencies"].get("@filed/playjev") == "0.1.0" and 'import { playjev } from "@filed/playjev";' in _svc
   and '"/jev/fill": async (b) =>' in _svc and "baseUrl: process.env.JEV_BASE_URL ?? BASE" in _svc,
   "the sidecar runs PlayJev (EXACT pin 0.1.0) against jobhw.org/v1 - one gate, one ledger")
_ldsrc3 = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read().split("\nasync def run(", 1)[1]
ck(_ldsrc3.index("await _intent_prefill(r, els, miss, _surl)") < _ldsrc3.index("await _playjev_fill(r, _surl)")
   < _ldsrc3.index("await _ladder_fill(page, r, els, miss"),
   "WIRED: tier 1 / Jev decide the VALUES, PlayJev places them, the ladder takes whatever is left")
os.environ["JEV_API_KEY"] = "jev-test"
_save_s2 = _jv2.system_one
_jv2.system_one = lambda state, qs, caller="", post=None: {"field_0": {"choice": "4", "confidence": 0.9}}
_r200b = call("POST", "/v1/systemone", {"state": "x", "questions": {"field_0": {"type": "choice", "instructions": "x", "criteria": {"4": "a"}}}}, token="proxy-test-token")
_jv2.system_one = _save_s2
os.environ.pop("JEV_API_KEY", None)
ck(_r200b["status"] == 200 and isinstance(json.loads(_r200b["body"]).get("model"), str),
   "the door answers in TypeSafe's shape (model + answers) - PlayJev's client rejects anything else")
# --- 23. JEV PICKS THE NEXT STEP (jev-ultrafast's policy, MIT, ported onto OUR index) ---------------
_save_js_choose, _save_int2 = _ld.JS.choose, _ld.INT
_seen_vf = []
_helper_posts = []
class _HelperClient:
    def __init__(self, timeout=0):
        pass
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False
    def post(self, url, headers=None, json=None):
        _helper_posts.append(json)
        class R:
            def raise_for_status(self):
                pass
            def json(self):
                return {"choices": [{"message": {"content": '{"text": "Frankfurt am Main"}'}}]}
        return R()
def _fake_choose(goal, page, els, history, ask, value_for, log, write_text=None):
    _seen_vf.append(value_for({"label": "Salary", "i": 2}))
    _seen_vf.append(write_text({"label": "What is your expected salary?", "i": 5}))   # never to a model
    _seen_vf.append(write_text({"label": "Password", "type": "password", "i": 6}))   # never to a model
    _seen_vf.append(write_text({"label": "Which city are you based in?", "i": 7}))   # the helper writes it
    return {"action": "click", "i": 1, "why": "jev: CLICK p=0.95/0.93", "_jev": 0.93}
_save_hc = _ld.httpx.Client
_ld.httpx.Client = _HelperClient
_ld.JS.choose = _fake_choose
_ld.INT = _IntStub
os.environ["JHW_JEVSTEP"] = "1"
_rr2 = {"_schema_answers": {_FS.norm("Salary"): ("130000", "intent:salary_expectation")}, "actions": []}
_act = run(_ld._jev_next(_rr2, [{"i": 1, "tag": "button", "label": "Apply"}], {"url": "https://x/apply"}, "https://x", "lever", "x", {}, 0))
os.environ["JHW_JEVSTEP"] = "0"
_ld.JS.choose, _ld.INT = _save_js_choose, _save_int2
_ld.httpx.Client = _save_hc
ck(_act and _act["action"] == "click" and _act["i"] == 1 and _rr2["_jev_steps"] == 1
   and _seen_vf == ["130000", "", "", "Frankfurt am Main"] and len(_helper_posts) == 1
   and "candidate_facts" in _helper_posts[0]["messages"][1]["content"]
   and "Never invent personal information" in _helper_posts[0]["messages"][0]["content"],
   "TYPE_TEXT: HIS stored value first; else jev-ultrafast's text helper writes ONE field from his facts - "
   "never a salary, a self-declaration or a password", (_act, _seen_vf, len(_helper_posts)))
_runsrc4 = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read().split("\nasync def run(", 1)[1]
ck("act = await _jev_next(r, els, snap, url, _ats, _emp, data, step, facts)" in _runsrc4
   and "act = act or _parse(await _llm(msg))" in _runsrc4
   and _runsrc4.index("act = await _jev_next(") < _runsrc4.index("act = act or _parse(await _llm(msg))"),
   "WIRED: Jev picks each step first; the text model runs only when Jev abstains")
# --- 24. "Bulgaria, really?" - a PLACE is his, never a list's first row (2026-12-12) ------------------
_dfl = {"city": "Friedberg", "country": "Germany"}
ck(_ld._place_answer("Location*", _dfl) == "Friedberg, Germany" and _ld._place_answer("Current location", _dfl) == "Friedberg, Germany"
   and _ld._place_answer("Country", _dfl) == "" and _ld._place_answer("What is your salary?", _dfl) == ""
   and _ld._PLACE_RX.search("Location") and _ld._PLACE_RX.search("Where are you based?"),
   "a Location question takes HIS city + country from candidate.md (not essay prose), and a place is never the first row")
_ldsrc5 = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck("and not _PLACE_RX.search(label or \"\")" in _ldsrc5 and "v = _place_answer(label, defaults)" in _ldsrc5,
   "WIRED: the typeahead's first-row fallback refuses places; the ladder answers a location before the essay rung")
_ash = open(os.path.join(ROOT, "agent", "flows", "ashby.py"), encoding="utf-8").read()
_tah = _ash.split("async def _typeahead", 1)[1].split("\nasync def ", 1)[0]
ck("(i == 0 and t)" not in _tah and "word.search(t)" in _tah and "NOT picking from list order" in _tah
   and 're.compile(r"\\b%s\\b" % re.escape(target), re.I)' in _tah,
   "Ashby location: 'Germany' must be a WHOLE word in the option ('German, Sofia City, Bulgaria' is not) - else nothing is clicked")

# --- 25. SAVE -> LEARN -> CONTINUE (his order, 2026-12-12) ---------------------------------------------
_sl_reports, _sl_att, _sl_rerun = [], [], []
_save_rep, _save_att = w.report, w.attach
w.report = lambda item, state="working", stage="", why="", **k: _sl_reports.append(k.get("line", "")) or {}
w.attach = lambda item, name, blob, label: _sl_att.append(name)
_sl_dir = tempfile.mkdtemp()
for _n in ("form.json", "screen.png", "page.html"):
    open(os.path.join(_sl_dir, _n), "wb").write(b"x")
_facts = {"dir": _sl_dir, "missing": [{"label": "Location*", "type": "text", "options": []}], "filled": [], "errors": []}
_job = {"id": "it-sl", "title": "Senior PM", "company": "blp", "url": "https://jobs.ashbyhq.com/blp-digital/x"}
_r1 = w.save_learn_continue(_job, "needs_human", "x", take=lambda *a: _facts,
                            router=lambda fs: {"Location*": ("Friedberg, Germany", "intent")},
                            rerun=lambda j: (_sl_rerun.append(j.get("resume_tab")) or ("applied", "the site confirmed the submission")))
ck(_r1[0] == "applied" and _sl_rerun == [True] and set(_sl_att) == {"unfinished-form.json", "unfinished-screen.png", "unfinished-page.html"},
   "a form left unfinished is SAVED onto the card, and when his answers cover every gap it CONTINUES on the open form at once", (_r1, _sl_rerun, _sl_att))
w.ASK_DIR = tempfile.mkdtemp()
_facts2 = dict(_facts, missing=[{"label": "Location*", "type": "text", "options": []},
                                {"label": "Can you pass a security background check?*", "type": "text", "options": []},
                                {"label": "Do you hold an active PMP certification?*", "type": "radio", "options": ["Yes", "No"]}])
_r2 = w.save_learn_continue(_job, "needs_human", "x", take=lambda *a: _facts2,
                            router=lambda fs: {"Location*": ("Friedberg, Germany", "intent")}, rerun=lambda j: ("applied", ""))
_fu = [f for f in os.listdir(w.ASK_DIR) if f.startswith("followup_")]
_fd = json.load(open(os.path.join(w.ASK_DIR, _fu[0]))) if _fu else {}
ck(_r2[0] == "hold" and "2 answer" in _r2[1] and _fd.get("labels") == ["Can you pass a security background check?*", "Do you hold an active PMP certification?*"]
   and "1. Can you pass" in _fd.get("q", ""),
   "what his answers do NOT cover becomes ONE numbered Telegram question, and the job is parked", (_r2, _fd.get("labels")))
_fd.update(sent=True, answered=True, answer="1: Yes\n2: No")
json.dump(_fd, open(os.path.join(w.ASK_DIR, _fu[0]), "w"))
_mem, _rq, _told = [], [], []
_save_tell = w.tell
w.tell = lambda t: _told.append(t)
_nres = w.process_followups(remember=lambda q, a: _mem.append((q, a)) or True, requeue=lambda item, why: _rq.append(item) or True)
_nres2 = w.process_followups(remember=lambda q, a: _mem.append((q, a)) or True, requeue=lambda item, why: _rq.append(item) or True)
w.tell, w.report, w.attach = _save_tell, _save_rep, _save_att
ck(_nres == 1 and _nres2 == 0 and _mem == [("Can you pass a security background check?*", "Yes"), ("Do you hold an active PMP certification?*", "No")]
   and _rq == ["it-sl"] and "Learned 2 answer" in _told[0],
   "his numbered reply is LEARNED for every future form and the parked job CONTINUES - once", (_mem, _rq, _told))
with ap._con() as _c:
    _c.execute("INSERT INTO items (id, campaign, owner, url, url_key, title, company, state, created, updated) "
               "VALUES ('it-rq','ap-old','owner@example.org','https://rq','rq','PM','C','hold',1,1)")
    _c.execute("INSERT INTO items (id, campaign, owner, url, url_key, title, company, state, created, updated) "
               "VALUES ('it-rq2','ap-old','owner@example.org','https://rq2','rq2','PM','C','applied',1,1)")
ck(ap.requeue("twin", "it-rq", "learned 2") and not ap.requeue("twin", "it-rq2", "x"),
   "a parked job goes back to the apply queue; an APPLIED one never does")
_ag3 = open(os.path.join(ROOT, "agent", "agent.py"), encoding="utf-8").read()
ck('if os.getenv("JHW_RESUME_TAB") == "1":' in _ag3 and 'os.getenv("JHW_RESUME_TAB") == "1" and _here.netloc' in _ldsrc5
   and 'JHW_RESUME_TAB="1" if item.get("resume_tab") else ""' in open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
   and "not f.startswith(\"followup_\")" in open(os.path.join(ROOT, "agent", "ask.py"), encoding="utf-8").read(),
   "a continuation carries on on the OPEN form (no adapter reload), and a follow-up question is never swept away as a ghost")
# --- 26. what it has LEARNED is readable on Job Scout (his question, 2026-12-12) ----------------------
import sqlite3 as _sq  # noqa: E402
_adb = os.path.join(tempfile.mkdtemp(), "memory.sqlite")
_ac = _sq.connect(_adb)
_ac.execute("CREATE TABLE answers(key, scope, question, answer, source, uses, confirmed, first_ts, last_ts)")
_ac.execute("INSERT INTO answers VALUES('a','global','Can you pass a security background check?','Yes','human',2,1,1,1797000000)")
_ac.commit()
_ac.close()
_at = w.answers_text(_adb)
ck("Can you pass a security background check? | Yes | human | yes | 2" in _at and "# 1 answer(s)" in _at
   and "NOT 'no answers'" in w.answers_text(os.path.join(tempfile.mkdtemp(), "nope", "x.sqlite"))
   and "answers" in ap.LOG_KINDS and '["answers", "Learned answers"' in open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read(),
   "the learned answers are a log on Job Scout (window + download); an unreadable store says so, never 'none'", _at[-200:])
# --- 27. HIS FACTS (2026-12-12): Israel block, his phone, no portfolio, candidate.md kept current ------
_cmd = open(os.path.join(ROOT, "agent", "userdata", "candidate.md"), encoding="utf-8").read()
ck(re.search(r'(?m)^- phone: "\+49\d{10,11}"', _cmd) and "feranicus.com/me" not in _cmd
   and '- disability_status: "No, I do not have a disability"' in _cmd and "## learned_answers" in _cmd,
   "candidate.md: one full phone number, no portfolio link, no disability, and a learned_answers section")
from app import usjob as _uj  # noqa: E402
ck([_uj.region(l) for l in ("Tel Aviv, Israel", "Herzliya", "Austin, TX", "Berlin, Germany")] == ["IL", "IL", "US", ""]
   and _uj.presence(_cmd, "il_presence").get("il_address_line") == "Sivan 8",
   "an Israel job is recognised, and his Israeli block is read from candidate.md")
os.environ["JHW_JOB_REGION"] = "IL"
_save_prof = os.environ.get("JHW_PROFILE")
os.environ["JHW_PROFILE"] = os.path.join(ROOT, "agent", "userdata", "candidate.md")
_il = {l: _ld._us_answer(l) for l in ("Phone number", "Street address", "City", "ZIP / Postal code", "Country",
                                       "What are your salary expectations?", "Do you require visa sponsorship?")}
_ilp = _ld._place_answer("Location", {"city": "Friedberg", "country": "Germany", "il_city": "Ashdod", "il_country": "Israel"})
import ashby as _ash2  # noqa: E402
_ilsal = _ash2._salary_text({"salary_expectation": "130000", "il_salary_expectation": "30000", "il_salary_annual_ils": "360000"})
_sal3 = {}
for _rg in ("", "IL", "US"):
    os.environ["JHW_JOB_REGION"] = _rg
    _sal3[_rg or "EU"] = [_ld._salary_answer(l) for l in ("What are your salary expectations?",
                                                          "What are your annual salary expectations (including currency)?")]
os.environ["JHW_JOB_REGION"] = "IL"
os.environ["JHW_JOB_REGION"] = ""
if _save_prof is None:
    os.environ.pop("JHW_PROFILE", None)
else:
    os.environ["JHW_PROFILE"] = _save_prof
ck(_il == {"Phone number": "+972522982913", "Street address": "Sivan 8", "City": "Ashdod", "ZIP / Postal code": "77000",
           "Country": "Israel", "What are your salary expectations?": "30000", "Do you require visa sponsorship?": "No"}
   and _ilp == "Ashdod, Israel" and _ilsal == "360000",
   "an ISRAEL job gets Sivan 8, Ashdod 77000, +972522982913, 30000 NIS a month (Ashby's yearly box: 360000) and no sponsorship (Israeli citizen)",
   (_il, _ilp, _ilsal))
# DOCTRINE REWRITTEN 2026-12-14 (his words: "currently unemployed ... 120k euro base + bonus ... in USA 130k").
# Was (2026-12-12): EU 130000 EUR/yr. Israel and US unchanged.
ck(_sal3 == {"EU": ["120000", "120000 EUR per year"], "IL": ["30000", "360000 ILS per year"], "US": ["130000", "130000 USD per year"]},
   "his salary by region (2026-12-14): EU 120000 EUR base/yr, Israel 30000 NIS/month (360000/yr), US 130000 USD - currency only when asked", _sal3)
ck("Latvian (EU) and Israeli" in _cmd and '- authorized_in_switzerland: "Yes"' in _cmd and '- salary_expectation: "120000"' in _cmd
   and '- currently_employed: "Yes"' in _cmd and "150.000" not in _cmd,
   "candidate.md: Latvian + Israeli citizenship, work permit EU + Switzerland + Israel, EU salary 120000, employed at S4Biz (2026-12-23: he has not left), no stale 150.000")
import llm_driver as _LDb  # noqa: E402
_db = dict(_LDb._defaults()); os.environ.pop("JHW_JOB_REGION", None)
ck(_LDb._salary_answer("Expected total compensation incl. bonus", _db) == "120000 EUR base salary per year, plus bonus"
   and _LDb._salary_answer("What are your salary expectations?", _db) == "120000",
   "BASE + BONUS only where the form has room for a bonus (total comp / bonus / OTE); a plain salary box gets digits",
   (_LDb._salary_answer("Expected total compensation incl. bonus", _db), _LDb._salary_answer("What are your salary expectations?", _db)))
_intd = {"salary_expectation": "150000", "il_salary_expectation": "130000", "city": "Friedberg", "il_city": "Ashdod"}
ck(INT_value := __import__("intents").value_for("salary_expectation", _intd, [], "IL") == "130000",
   "Jev's routing uses the Israeli figures on an Israel job")
_mdp = os.path.join(tempfile.mkdtemp(), "c.md")
open(_mdp, "w").write("## contact\n- phone: x\n\n## learned_answers\n- Can you pass a background check? :: Yes\n")
ck(__import__("intents").md_learned(_mdp) == [("Can you pass a background check?", "Yes")],
   "candidate.md learned_answers are read by the Jev router (his file, live on every form)")
_sp2 = os.environ.get("JHW_PROFILE")
os.environ["JHW_PROFILE"] = _mdp
_la = __import__("intents").learned_answers(_adb)
if _sp2 is None:
    os.environ.pop("JHW_PROFILE", None)
else:
    os.environ["JHW_PROFILE"] = _sp2
ck(("Can you pass a background check?", "Yes") in _la and ("Can you pass a security background check?", "Yes") in _la,
   "the router's learned bank = candidate.md learned_answers + memory.sqlite, both", _la)
_aj = json.loads(w.answers_json(_adb))
ck(_aj["ok"] and _aj["answers"][0]["question"] == "Can you pass a security background check?" and "answers_json" in w.UPLOAD_KINDS
   and "answers_json" in ap.LOG_KINDS,
   "the twin uploads what it learned as JSON for the candidate.md sync")
_shp = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read().split("def main()", 1)[1]
ck(_shp.index("if a.test:") < _shp.index("learned_sync.sync(say=say)") < _shp.index("if not do_git("),
   "python ship.py merges the learned answers into candidate.md BEFORE the commit (never under --test)")

# 28. HIS FILES AND HIS LATE ANSWERS (2026-12-12, DIGIT4U / Personio). The form asked for an
# 'Arbeitszeugnis'; he sent 'AWS Amazon Recommendation letter.pdf' + "Here is one Reference letter".
# The bot read only TEXT (the PDF was dropped), and the text landed in a question the engine had
# stopped watching 6 s earlier - "Passed to the apply engine" was false and he was asked again.
import docstore as _DS  # noqa: E402
import ask as _ASK  # noqa: E402
_bot._LATE = os.path.join(_bot.ASK_DIR, "_late.json")
_hum0, _bot.humanize_ask = _bot.humanize_ask, (lambda q, *a, **k: q)
_Q1 = ("The 'Arbeitszeugnis' (employment reference) upload is required and I have no reference-letter file. "
       "I'll attach resume.pdf in that slot unless you say otherwise")


def _askfile(name, q, **kw):
    d = {"q": q, "ts": int(time.time()), "sent": True, "answered": False}
    d.update(kw)
    json.dump(d, open(os.path.join(_bot.ASK_DIR, name), "w"))
    return os.path.join(_bot.ASK_DIR, name)


_p1 = _askfile("f1.json", _Q1)
del _sent[:]
_how = _bot.on_file("AWS Amazon Recommendation letter.pdf", b"%PDF-1.4 letter", "Here is one Reference letter")
_d1 = json.load(open(_p1))
_fp1 = _DS.file_answer(_d1.get("answer", ""))
ck(_how == "answered" and _d1["answered"] and _fp1 and open(_fp1, "rb").read() == b"%PDF-1.4 letter",
   "a FILE he sends while a question is open IS the answer - saved, and handed to the form as FILE:<path>", (_how, _d1))
ck(_DS.pick("Arbeitszeugnis* (erforderlich) Datei hinzufügen", _bot.OUT) == _fp1,
   "the NEXT form's 'Arbeitszeugnis' box finds that letter without asking him")
ck(any("uploads it" in x for x in _sent) and not any("Passed to the apply engine" in x for x in _sent),
   "he is told what happens to the file, in words", _sent)
os.remove(_p1)
ck(_ASK.text_only(_d1["answer"]) == "Here is one Reference letter" and _ASK.text_only("FILE:/x/y.pdf") == ""
   and _ASK.text_only("Yes") == "Yes",
   "a FILE answer never reaches a TEXT box as a path - a text field gets his caption or nothing")
_asrc = open(os.path.join(ROOT, "agent", "ask.py"), encoding="utf-8").read()
ck("async def ask_human(question: str, timeout: int | None = None, files_ok: bool = False)" in _asrc
   and "return r if files_ok else text_only(r)" in _asrc,
   "every ask_human caller gets text unless it says it can attach a file")
_ldsrc = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
_askbr = _ldsrc.split('            if a == "ask":', 1)[1].split('            i = act.get("i")', 1)[0]
ck("ask.ask_human(q, files_ok=True)" in _askbr and 'attach_file(page, act.get("i"), _fp)' in _askbr,
   "the driver's ask step attaches his file to the box it asked about (wired, not just written)")
ck("DOCS.pick(_box)" in _ldsrc.split("async def _upload_files", 1)[1].split("return done", 1)[0],
   "every page's upload pass fills a reference/certificate box from his stored documents")
_p2 = _askfile("f2.json", "[ask] " + _Q1, expired=True)
del _sent[:]
ck(_bot._answer_ask("Here is one Reference letter") is True and not any("Passed to the apply engine" in x for x in _sent)
   and any("stopped waiting" in x for x in _sent),
   "a reply to a question the engine stopped watching is NOT reported as passed - it says so", _sent)
ck(not os.path.exists(_p2) and _bot._late_load() and _bot._late_load()[-1]["a"] == "Here is one Reference letter",
   "...and the reply is KEPT for the re-ask")
_p3 = _askfile("f3.json", "The 'Arbeitszeugnis' (employment reference) upload is required and I have no reference-letter file.",
               sent=False)
del _sent[:]
_bot._pump_asks()
_d3 = json.load(open(_p3))
ck(_d3.get("answered") and _d3.get("answer") == "Here is one Reference letter" and any("Same question again" in x for x in _sent),
   "the RE-ASK 36 s later is answered from his late reply - he is not asked twice", (_d3, _sent))
os.remove(_p3)
ck(_bot.same_question("How many customer projects have you led end to end, and how large were they (team size / budget / duration)?",
                      "How many customer projects have you led end to end, and how large were they (budget/team size)?") is True
   and _bot.same_question("Please upload your Arbeitszeugnis", "What is your notice period?") is False,
   "a late answer only answers the SAME question (a wrong value in a real form is worse than asking again)")
_p4 = _askfile("f4.json", "Upload your certificates", expired=True)
ck(_bot.on_file("AWS Certified Solutions Architect.pdf", b"%PDF cert", "") == "late"
   and _DS.pick("Zertifikate hochladen", _bot.OUT).endswith("AWS Certified Solutions Architect.pdf"),
   "a file sent just after the question expired is kept for the re-ask AND for every future certificate box")
os.remove(_p4)
ck(_bot.on_file("evil.exe", b"MZ", "") == "refused", "a file type we do not keep is refused, out loud")
_bdf = open(os.path.join(ROOT, "agent", "bot", "Dockerfile"), encoding="utf-8").read()
ck("COPY flows/docstore.py /app/flows/docstore.py" in _bdf, "the bot image carries the document store (one home with the engine)")
_mainsrc = open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read().split("def main()", 1)[1]
ck(_mainsrc.index('m.get("document") or m.get("photo")') < _mainsrc.index('txt = m.get("text")'),
   "the bot reads files BEFORE the text-only filter (the filter is what dropped his PDF)")
_bot.humanize_ask = _hum0
_amk = _asrc.split("async def _bridge", 1)[1]
ck(_amk.index('d["expired"] = True') < _amk.index("no answer within timeout"),
   "the engine marks a question it stops waiting for as expired, so the bot can tell")


# 29. THE SELF-IMPROVEMENT BUTTONS (2026-12-12, his order: "what was improved, how many times, by what
# LLM or tool, and per job 1 or 10 cycles"). One ledger, written at every step of the loop.
import improve as _IMP  # noqa: E402
_wsrc = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
_slc = _wsrc.split("def save_learn_continue", 1)[1].split("def write_followup", 1)[0]
ck(all(('_improve(job, "%s"' % st) in _slc for st in ("save", "learn", "ask", "continue"))
   and _slc.index('_improve(job, "save"') < _slc.index("SN.plan(") < _slc.index('_improve(job, "learn"'),
   "every step of SAVE -> LEARN -> CONTINUE/ASK writes the ledger, in that order")
_aps = _wsrc.split("def apply(item: dict) -> tuple:", 1)[1].split("\ndef ", 1)[0]
ck('_improve(item, "run"' in _aps and "tools=_tally(out)" in _aps and 'item.get("resume_tab")' in _aps,
   "every engine run records WHICH TOOL filled what (and whether it was a continue)")
_pfs = _wsrc.split("def process_followups", 1)[1].split("\ndef ", 1)[0]
ck('"answered", stored=stored' in _pfs and '"requeued"' in _pfs, "his reply is recorded as LEARNED, and the re-queue as a cycle step")
ck("improve" in w.UPLOAD_KINDS and "improve_jobs" in w.UPLOAD_KINDS and "improve" in ap.LOG_KINDS and "improve_jobs" in ap.LOG_KINDS
   and set(w.UPLOAD_KINDS) == set(k for k in ap.LOG_KINDS if k not in ap.COMPUTED_LOGS),
   "the twin uploads both improvement logs and the server serves exactly what the twin uploads")
_scx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck(_scx.index('["telegram", "Telegram"') < _scx.index('["improve", "Self-improvement"') < _scx.index('["improve_jobs", "Improvement per job"'),
   "Job Scout shows 'Self-improvement' and 'Improvement per job' right after the Telegram button")
_upl = _wsrc.split("def _uploader", 1)[1].split("\ndef ", 1)[0]
ck("IMP.ledger_text(" in _upl and "IMP.jobs_text(" in _upl, "the uploader renders the ledger every minute (not only on request)")
_engline = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck("[jev-step] {act['action']} i=" in _engline and "(via {" in _engline or "via " in _engline,
   "the tally's markers are lines the engine really prints (measured on his 2026-12-12 engine.log)")


# 30. "SUBMITTED BUT SHOWN AS NOT SUBMITTED" (2026-12-12, his report: Personio and Workable went through,
# every card said 'filled to the Review page'). Measured: Personio's 'Bewerbung senden' was not a submit
# word ("no Submit button on this page"); Workable's captcha came up after Submit and nothing looked again.
# And BambooHR was SUBMITTED AFTER ONE FIELD: its '*' sits in the label, outside the input's wrapper.
import confirm as _CF  # noqa: E402
_ld30 = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck(_CF.SUBMIT_RX.search("Bewerbung senden") and not _CF.SUBMIT_RX.search("Apply for This Job"),
   "Personio's 'Bewerbung senden' is a submit button; a job page's 'Apply for This Job' is not")
_dn = _ld30.split('if not did:', 1)[1].split('            if a == "ask":', 1)[0]
ck(_dn.index('r["_done_i"] = act.get("i")') < _dn.index("await _submit(page, r)") and "SUBMIT_JS, [CF.SUBMIT_WORDS" in _ld30,
   "Submit presses the button the MODEL named when it said done, not only a fixed word list")
_sb = _ld30.split("async def _submit(page, r: dict) -> bool:", 1)[1].split("\n# ", 1)[0]
ck("BLOCKED: the site shows a captcha" in _sb and "while time.time() - t0 < SUBMIT_WAIT_S" in _sb
   and w.CAPTCHA.search("[llm_driver] BLOCKED: the site shows a captcha / human check after Submit - waiting up to 5 min"),
   "a captcha AFTER Submit is held and the page READ AGAIN until the site confirms - and the worker sends TICK NEEDED")
ck(_sb.count("CF.confirmed(") >= 2 and "_site_refused" in _sb,
   "after Submit the SITE's own words decide (confirm.py), and a refusal is recorded with the fields it named")
ck(_ld30.count('if not done_ok and r.get("_site_refused") and r.get("_refusals", 0) < 2:') == 2,
   "a submit the site REFUSED ('Please fill in this field') sends the engine back to fill - in both submit paths")
_fin = _ld30.split("THE LAST LOOK (2026-12-12, Personio)", 1)[1][:400]
ck('confirm_now(page, r, "on the page as the run ended")' in _fin,
   "every run ends with one look at the page: a thank-you HE produced is recorded as SUBMITTED")
ck("/[*\\u2731]\\s*$|\\(required\\)|\\(erforderlich\\)|pflichtfeld/i.test(lab(el))" in _ld30,
   "a field whose LABEL ends in '*' is required (BambooHR: Email*, Phone*, Address* were left empty and submitted)")
# the postmortem, on real-shaped saved pages
_pmo = tempfile.mkdtemp()
_w_out0, w.OUT = w.OUT, _pmo
for _it, _html in (("it-personio", "<html><h1>Vielen Dank für deine Bewerbung!</h1><p>Wir melden uns.</p></html>"),
                   ("it-form", "<form><input type='text' name='email'><button>Bewerbung senden</button></form>"
                               "<p>Vielen Dank für Ihr Interesse</p>")):
    _d = os.path.join(_pmo, "snapshots", _it, "20261212-145037")
    os.makedirs(_d)
    open(os.path.join(_d, "page.html"), "w", encoding="utf-8").write(_html)
    json.dump({"url": "https://x.jobs.personio.com/job/1/apply"}, open(os.path.join(_d, "form.json"), "w"))
_moved = []
ck(w.postmortem(confirm=lambda item, why: _moved.append(item) or True) == 1 and _moved == ["it-personio"],
   "POSTMORTEM: a saved thank-you page moves that card to APPLIED; a saved form page does not", _moved)
ck(w.postmortem(confirm=lambda item, why: _moved.append(item) or True) == 0,
   "...and a saved page is read once, not re-reported every minute")
_sl = w.save_learn_continue({"id": "it-pers2", "url": "https://x.jobs.personio.com/job/2", "title": "PM", "company": "Gus"},
                            "needs_human", "filled to the Review page",
                            take=lambda *a, **k: {"dir": os.path.join(_pmo, "snapshots", "it-personio", "20261212-145037"),
                                                  "missing": []},
                            router=lambda f: {})
ck(_sl[0] == "applied" and "Vielen Dank" in _sl[1],
   "the snapshot taken when a run ends is READ FIRST: the thank-you on it makes the job APPLIED", _sl)
w.OUT = _w_out0
# the server side: only from needs_human / hold / failed, and it writes the Pipeline row
_s30 = ap.start("owner@example.org", [{"url": "https://gus.jobs.personio.com/job/2412590", "role": "IT-Projektleiter",
                                          "company": "Gus", "ats": "personio"}], query="pm30")
_i30 = None
for _ in range(80):
    _c30 = ap.claim("w30").get("item")
    if not _c30:
        break
    if _c30["url"].endswith("2412590"):
        _i30 = _c30
        break
    ap.report("w30", _c30["id"], "rejected", "qualifying", "x")
ck(_i30 is not None and ap.report("w30", _i30["id"], "needs_human", "applying", "filled to the Review page")["ok"],
   "fixture: a Personio card that says needs_human")
ck(ap.confirm_applied("w30", _i30["id"], "the site confirmed it - seen afterwards on the saved page") is True
   and not ap.confirm_applied("w30", _i30["id"], "again"),
   "the postmortem moves needs_human -> APPLIED once; an applied card is final")
import sqlite3 as _sq30  # noqa: E402
_trk = _sq30.connect(os.environ["JHW_TRACKER_DB"]).execute(
    "SELECT stage FROM applications WHERE sent_url LIKE '%2412590%' OR jd_url LIKE '%2412590%'").fetchall()
ck(_trk and _trk[-1][0] == "applied", "...and his Pipeline gets the row, like a live 'applied'", _trk)
_mn30 = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck('@app.post("/api/autopilot/worker/confirm")\ndef autopilot_worker_confirm(req: WorkerReq, _w: str = Depends(require_worker)):' in _mn30,
   "the confirm route needs the worker token")
_lp = _wsrc2 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read().split("def loop() -> None:", 1)[1]
ck("postmortem()" in _lp, "the postmortem runs in the worker loop, every pass")


# 31. THE ORDER HE SET (2026-12-12): 1 search, 2 qualify EVERY job, 3 apply EVERY qualified job, 4 ONLY THEN
# go back over what did not end applied - a fix plan per round (his answers -> 3-vendor panel -> him), the
# driver runs it, a confirmed plan becomes the site's playbook. peoplevisor: Jev knew all 10, nobody used them.
import fixplan as _FP  # noqa: E402
with ap._con() as _c31:
    _c31.execute("UPDATE campaigns SET state='stopped'")          # isolate this run from earlier sections
_s31 = ap.start("owner@example.org", [{"url": "https://peoplevisor.bamboohr.com/careers/31", "role": "Sr. PM", "company": "peoplevisor"},
                                         {"url": "https://acme.jobs.personio.com/job/9", "role": "IT PM", "company": "Acme"}], query="p31")
_ph = []
for _ in range(2):
    _x = ap.claim("w31")["item"]
    _ph.append(_x["phase"])
    ap.report("w31", _x["id"], "qualified", "qualifying", "Fits", score={"votes": [{"score": 8}]})
for _ in range(2):                          # 2b (2026-12-14): every qualified job is TAILORED before any is sent
    _x = ap.claim("w31")["item"]
    _ph.append(_x["phase"])
    ap.report("w31", _x["id"], "qualified", "tailoring", "Fits", job_id="job-31-" + _x["id"])
_a1 = ap.claim("w31")["item"]
_ph.append(_a1["phase"])
ap.report("w31", _a1["id"], "needs_human", "applying", "filled to the Review page; the site did not confirm a submission")
_a2 = ap.claim("w31")["item"]
_ph.append(_a2["phase"])
ck(_ph == ["screen", "screen", "tailor", "tailor", "apply", "apply"],
   "1-2-3: every job is SCREENED, then every qualified one TAILORED, before any is applied - then each is applied", _ph)
ck(ap.claim("w31b")["item"] is None,
   "4 waits: while ANY job of the run is still being applied, no improvement round is handed out")
ap.report("w31", _a2["id"], "applied", "applying", "the site confirmed the submission")
_r = []
for _ in range(4):
    _x = ap.claim("w31")["item"]
    if not _x:
        _r.append(None)
        break
    _r.append((_x["id"] == _a1["id"], _x["phase"], _x["improve"]))
    ap.report("w31", _x["id"], "needs_human", "applying", "filled to the Review page")
ck(_r == [(True, "improve", 1), (True, "improve", 2), (True, "improve", 3), None],
   "4: once 1-3 are done, the unfinished job gets improvement rounds 1, 2, 3 - then the loop stops (bounded)", _r)
ck(not ap._moved_by_him({"id": "x", "job_id": ""}) and ap._moved_by_him({"id": "x", "job_id": "job-he-moved"}) in (True, False),
   "a job with no Pipeline card can be improved")
import app.tracker as _tr31  # noqa: E402
_tr31.record_sent("job-he-moved-31", email="owner@example.org", url="https://x.example/31", employer="X", title="PM",
                  status="applied", note="he applied by hand")
ck(ap._moved_by_him({"id": "x", "job_id": "job-he-moved-31"}) is True,
   "a job he moved on his Pipeline himself is NEVER re-submitted by phase 3")
_tr_get0 = _tr31.get
_tr31.get = lambda jid: (_ for _ in ()).throw(OSError("db locked"))
ck(ap._moved_by_him({"id": "x", "job_id": "anything"}) is True, "...and an unreadable tracker counts as moved (fails CLOSED - never a blind re-submit)")
_tr31.get = _tr_get0
# the worker: a round is PLANNED from the saved page and handed to the engine
_o31 = tempfile.mkdtemp()
_d31 = os.path.join(_o31, "snapshots", "it-pv31", "20261212-173315")
os.makedirs(_d31)
json.dump({"url": "https://peoplevisor.bamboohr.com/careers/31",
           "missing": [{"label": l, "type": "text"} for l in ("Email *", "City *", "Desired Pay *")]}, open(os.path.join(_d31, "form.json"), "w"))
_w_out31, w.OUT = w.OUT, _o31
_rep31, _fu31 = [], []
_save31 = (w.report, w.write_followup)
w.report = lambda item, state="working", stage="", why="", **k: _rep31.append((state, why, k.get("line", ""))) or {}
w.write_followup = lambda job, labels, q: _fu31.append(labels) or ""
_it31 = {"id": "it-pv31", "url": "https://peoplevisor.bamboohr.com/careers/31", "title": "Sr. PM", "company": "peoplevisor", "improve": 1}
_kn_l31, _KN0.load = _KN0.load, lambda path="": ({}, [])          # a profile that holds no salary
_go = w.prepare_improve(dict(_it31), "facts", router=lambda fs: {"Email *": ("admin@example.org", "x"), "City *": ("Lewes", "x")},
                        ask=lambda m, p: "{}")
_KN0.load = _kn_l31
ck(_go is False and _fu31 == [["Desired Pay *"]] and _rep31[-1][0] == "hold",
   "round 1: the salary is open and only HE can answer it -> ONE Telegram question, the job waits (no blind run)", (_go, _fu31, _rep31))
json.dump({"url": "https://peoplevisor.bamboohr.com/careers/31",
           "missing": [{"label": l, "type": "text"} for l in ("Email *", "City *", "LinkedIn Profile URL")]}, open(os.path.join(_d31, "form.json"), "w"))
_it = dict(_it31)
_kn_l31, _KN0.load = _KN0.load, lambda path="": ({}, [])          # a profile that does not hold the LinkedIn URL
_go = w.prepare_improve(_it, "facts", router=lambda fs: {"Email *": ("admin@example.org", "x"), "City *": ("Lewes", "x")},
                        ask=lambda m, p: "{}")
_KN0.load = _kn_l31
_pl31 = _FP.load(_it.get("fill_plan", ""))
ck(_go is True and len(_pl31.get("fields", [])) == 2 and _pl31["unresolved"] == ["LinkedIn Profile URL"],
   "round 1: the values Jev KNEW are the plan, saved for the engine - the rest waits for the panel round", _pl31)
_lg31 = open(_FP.os.path.join(_o31, "improve.jsonl"), encoding="utf-8").read()
ck('"step": "round"' in _lg31, "the round is in the Self-improvement ledger")
w.report, w.write_followup = _save31
w.OUT = _w_out31
_aps31 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck('JHW_FILL_PLAN=str(item.get("fill_plan") or "")' in _aps31.split("def apply(item: dict) -> tuple:", 1)[1].split("\ndef ", 1)[0]
   and 'if item.get("phase") == "improve" and not prepare_improve(item, profile):' in _aps31.split("def loop() -> None:", 1)[1],
   "WIRED: the worker plans every phase-3 round and hands the plan to the engine")
_ld31 = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck("FP.seed(_pl, _pb)" in _ld31 and 'r.setdefault("_schema_answers", {}).update(_seed)' in _ld31,
   "WIRED: the driver seeds the plan AND the site's playbook into the table its ladder reads first - on every run")
ck('if state == "applied" and job.get("fill_plan"):\n        learn_from_plan(job)' in _aps31,
   "a plan that ended in a SITE-CONFIRMED submission becomes the site's playbook")
_sl31 = _aps31.split("def save_learn_continue", 1)[1].split("def snapshot_confirmed", 1)[0]
ck("early and not any(FP.SENSITIVE.search(x)" in _sl31,
   "inside a phase-3 round he is not asked before the panel has had its round (except what only he can answer)")

_apd = open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read().split("def _stage(say", 1)[1].split("\ndef ", 1)[0]
ck("if not ok and not got:" in _apd and _apd.index("g.boot_id(host)", _apd.index("if not ok and not got:")) > 0
   and _apd.count('gate_checks(say, label="post_reboot_")') == 2,
   "the post-reboot gate retries ONCE only when the session died before ANY check reported - and says whether the twin rebooted again")

# 32. THE RELEASE CHECK THAT FAILED AFTER A GOOD DEPLOY (2026-12-12 20:2x): the restarted worker did not reach
# jobhw.org for 240 s. Startup housekeeping must not hold the first claim, and the postmortem must not mark a
# thank-you page "seen" when the server refused it (production was still the old release during the gate).
_pmo2 = tempfile.mkdtemp()
_d2 = os.path.join(_pmo2, "snapshots", "it-gate", "20261212-201800")
os.makedirs(_d2)
open(os.path.join(_d2, "page.html"), "w", encoding="utf-8").write("<h1>Vielen Dank für deine Bewerbung!</h1>")
_w_out2, w.OUT = w.OUT, _pmo2
_refused = []
ck(w.postmortem(confirm=lambda item, why: _refused.append(item) and False) == 0 and _refused == ["it-gate"],
   "fixture: the server refuses the confirmation (no /worker/confirm route yet)")
_again = []
ck(w.postmortem(confirm=lambda item, why: _again.append(item) or True) == 1 and _again == ["it-gate"],
   "a thank-you page the server REFUSED is tried again on the next pass - it is not lost as 'seen'")
ck(w.postmortem(confirm=lambda item, why: True) == 0, "...and once accepted it is not reported twice")
_slow0, w.snapshot_confirmed = w.snapshot_confirmed, (lambda d: (time.sleep(0.6), (False, ""))[1])
for _k in range(5):
    os.makedirs(os.path.join(_pmo2, "snapshots", "it-slow%d" % _k, "20261212-2000"))
_pm_s0, w.POSTMORTEM_S = w.POSTMORTEM_S, 1
_t = time.time()
w.postmortem(confirm=lambda i, y: True)
ck(time.time() - _t < 2.5, "one postmortem pass is TIME-BOXED - it never holds the claim loop", round(time.time() - _t, 1))
w.snapshot_confirmed, w.POSTMORTEM_S, w.OUT = _slow0, _pm_s0, _w_out2
_lp2 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read().split("def loop() -> None:", 1)[1]
ck("threading.Thread(target=_scrub, daemon=True).start()" in _lp2 and "scrub_logs()" not in _lp2.split("def _scrub", 1)[0]
   and _lp2.index("threading.Thread(target=_scrub") < _lp2.index('call("/api/autopilot/worker/claim"'),
   "the log scrub runs BESIDE the loop - reading every log in full can never delay the first claim again")
ck("first claim reached jobhw.org" in _lp2, "the worker logs how many seconds its first claim took (measured, not assumed)")
_apd2 = open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read().split("def worker_reached_production", 1)[1]
# 2026-12-13: the evidence moved into WORKER_EVIDENCE (one home, bash -n checked); the doctrine is
# unchanged - after the FAIL line it prints the worker's state and its last lines.
ck(_apd2.index("FAIL  no heartbeat") < _apd2.index("WORKER_EVIDENCE") and "docker logs --tail 40 jhw-ap-worker" in sys.modules["autopilot_deploy"].WORKER_EVIDENCE,
   "when the release check fails it prints the twin's worker state and its last lines - it names what it saw")

# ====================================================== 33. RESUME AND NOTHING RAN (2026-12-12)
# He pressed Resume; for 14 minutes the worker log said nothing and no job was claimed. Stuck and idle
# looked identical from both ends. Now the server says WHY it hands out nothing, the worker logs it on
# change, a loop that stops ticking dumps every thread's stack and restarts, and ship.py photographs
# the twin BEFORE its own reboot erases the evidence.
_r = ap.claim("w-idle")
ck(_r["item"] is None and "active campaigns" in (_r.get("idle") or "") and "qualified" in _r["idle"],
   "an empty claim carries WHY, in counts (active/paused campaigns, queued, qualified, leased)", _r.get("idle"))
_wsrc = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck("nothing to claim: %s" in _wsrc and "if idle != last_idle" in _wsrc,
   "the worker logs the server's idle reason when it CHANGES (a measured idle, not silence)")
_said, _exits = [], []
_old_log, w.log = w.log, (lambda *a: _said.append(" ".join(str(x) for x in a)))
try:
    w._TICK.update(t=1000.0, in_job=False)
    w._loop_watchdog(stall_s=600, now=lambda: 1000.0 + 700, exit_=_exits.append, sleep=lambda s: None)
    ck(_exits == [3] and any("has not ticked for 700s" in x for x in _said) and any("--- thread" in x for x in _said),
       "a claim loop silent for 700 s dumps EVERY thread's stack to the log and exits for docker to restart it", _said[:1])
    _said.clear(); _exits.clear()
    w._TICK.update(t=1000.0, in_job=True)
    _n = {"i": 0}
    def _sl(sec):
        _n["i"] += 1
        if _n["i"] > 3:
            w._TICK["in_job"] = False
            w._TICK["t"] = 1000.0 + 10_000
    w._loop_watchdog(stall_s=600, now=lambda: 1000.0 + 10_000 + (700 if _n["i"] > 4 else 0), exit_=_exits.append, sleep=_sl)
    ck(_exits == [3] and _n["i"] > 4, "...but never during a job: an application has its own no-progress watchdog", _n["i"])
finally:
    w.log = _old_log
    w._TICK.update(t=time.time(), in_job=False)
import ast as _ast33  # noqa: E402
_loopfn = [n for n in _ast33.parse(_wsrc).body if isinstance(n, _ast33.FunctionDef) and n.name == "loop"][0]
_wh = [n for n in _ast33.walk(_loopfn) if isinstance(n, _ast33.While)
       and isinstance(n.test, _ast33.Constant) and n.test.value is True][0]
_first = _ast33.unparse(_wh.body[0]) if _wh.body else ""
_starts = any(isinstance(n, _ast33.Call) and "_loop_watchdog" in _ast33.unparse(n) for n in _ast33.walk(_loopfn))
ck(_first.replace("'", '"') == '_TICK["t"] = time.time()' and _starts,
   "WIRED: the FIRST statement of every loop pass is the tick, and loop() starts the watchdog", _first)
sys.path.insert(0, ROOT)
import autopilot_deploy as _apd_s  # noqa: E402
_tmp_out = []
_txt = _apd_s.snapshot(_tmp_out.append, runner=lambda sh: "== containers\njhw-ap-worker Up\nSNAPSHOT_END\n")
ck("jhw-ap-worker Up" in _txt and any("twin snapshot BEFORE" in x for x in _tmp_out),
   "ship.py's twin snapshot is saved and printed", _tmp_out[:1])
for _f in os.listdir(os.path.join(ROOT, "out")):
    if _f.startswith("twin-before-") and "jhw-ap-worker Up" in open(os.path.join(ROOT, "out", _f), encoding="utf-8").read():
        os.remove(os.path.join(ROOT, "out", _f))
ck(all(k in _apd_s.SNAPSHOT_SH for k in ("wchan", "ss -tnp", "docker logs --tail 40 jhw-ap-worker", "SNAPSHOT_END")),
   "the snapshot reads what the worker WAITS on (kernel wait channel per thread, its TCP connections) and its last lines")
_crash = _apd_s.snapshot(_tmp_out.append, runner=lambda sh: 1 / 0)
ck(_crash == "", "a snapshot that fails never stops the ship")
_ship = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
ck(_ship.index("_apd0.snapshot(say)") < _ship.index("gate_res, digest = do_stage("),
   "WIRED: ship.py takes the snapshot BEFORE its own staging gate reboots the twin")
ck(".gitignore" and "/out/" in open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read(),
   "the snapshots (twin logs) are gitignored - the repo is public")

# ====================================================== 34. FIT AND RESULT, TWO WORDS EACH (2026-12-13)
# His screenshot: the qualification ("Fits: Banking payments...") was EATEN by the later state
# ("needs_human - filled to the Review page...") because both lived in one `why`, and the long why left
# no room. FIT comes from the stored SCORE (the votes survive every step), RESULT from the state; each is
# at most two words, and a click opens the job's full screen. /api/health: liveness for all, detail for
# the signed-in, the model table for an administrator.
for _t, _w in [("Electrical role, not tech", "Electrical role"), ("Fits: Banking payments process-automation PM, his field", "Banking payments"),
               ("Unrelated to technology (tech PM p=0.51)", "Unrelated"), ("No tech in the posting - not his field", "No tech")]:
    ck(ap.short2(_t) == _w and len(ap.short2(_t).split()) <= 2, "two words at most: %r -> %r" % (_t, _w), ap.short2(_t))
for _st, _w, _lab in [("needs_human", "filled to the Review page; the site did not confirm a submission", "Not confirmed"),
                      ("hold", "Stuck: no progress for 4 min on jobs.ashbyhq.com - moved on", "Stuck"),
                      ("hold", "Skipped: only listed on himalayas.app - the employer's own posting was not found", "Board only"),
                      ("failed", "FAILED after 3 attempts: TimeoutError", "Gave up"),
                      ("applied", "the site confirmed the submission", "Confirmed"), ("rejected", "Electrical role, not tech", "Not applied")]:
    ck(ap.result_of(_st, _w)["short"] == _lab, "result %s -> %r" % (_st, _lab), ap.result_of(_st, _w)["short"])
_owner = "owner@example.org"
_now = int(time.time())
with ap._con() as _c:
    _c.execute("INSERT INTO campaigns(id, owner, created, query, params, state) VALUES('cp-fit', ?, ?, 'x', '{}', 'paused')", (_owner, _now))
    _c.execute("INSERT INTO items(id, campaign, owner, url, url_key, title, company, state, stage, why, score, created, updated) "
               "VALUES('it-fit', 'cp-fit', ?, 'https://x.example/j', 'k-fit', 'Principal PM', 'Capital One', 'needs_human', 'applying', "
               "'filled to the Review page; the site did not confirm a submission', ?, ?, ?)",
               (_owner, json.dumps({"votes": [{"model": "deepseek", "score": 8, "why": "Banking payments PM, his field"},
                                              {"model": "mistral", "score": 7, "why": "Payments delivery fit"}],
                                    "rule": "quorum: 2 of 2 models scored >= 6"}), _now, _now + 999))
    _c.execute("INSERT INTO events(item, campaign, ts, line) VALUES('it-fit', 'cp-fit', ?, 'NEEDS_HUMAN/applying: Principal PM')", (_now,))
_rows = ap.status(_owner, page=0, state="needs_human")["recent"]
_row = [r for r in _rows if r["id"] == "it-fit"]
ck(_row and _row[0]["fit"]["verdict"] == "qualified" and _row[0]["fit"]["short"] == "Banking payments",
   "a job that later needed you STILL shows why it qualified - FIT is read from the votes, not the overwritten why",
   _row and _row[0]["fit"])
ck(_row and _row[0]["result"]["short"] == "Not confirmed" and "score" not in _row[0],
   "...RESULT says what the apply did, and the raw score never reaches the page", _row and _row[0]["result"])
_d = json.loads(call("GET", "/api/autopilot/item/it-fit", cookie=session(_owner))["body"])
ck(_d.get("known") and len(_d.get("votes") or []) == 2 and _d["events"] and "did not confirm" in _d["result"]["why"],
   "the screen behind the label: full reasons, every model's vote, the job's own log", list(_d)[:8])
ck(json.loads(call("GET", "/api/autopilot/item/it-fit", cookie=session("other@example.com"))["body"]) == {"known": False},
   "another account learns nothing about the job, not even that it exists")
ck(call("GET", "/api/autopilot/item/it-fit")["status"] == 401, "...and an anonymous caller is refused")
_h = json.loads(call("GET", "/api/health")["body"])
ck(_h == {"ok": True}, "/api/health tells a stranger ONLY that it is alive - no build, no model table", _h)
_h2 = json.loads(call("GET", "/api/health", cookie=session("other@example.com"))["body"])
ck(_h2.get("ok") and _h2.get("build") and "models" not in _h2, "a signed-in cabinet gets the build stamp (the sidebar), not the models", sorted(_h2))
_h3 = json.loads(call("GET", "/api/health", cookie=session("admin@example.org"))["body"])
ck(_h3.get("models"), "an administrator still sees the model routing table", sorted(_h3))
_jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("<th title=\"did the job qualify" in _jsx and ">Fit</th>" in _jsx and "Result</th>" in _jsx and "<th>Why</th>" not in _jsx,
   "Job Scout's table is Job | Fit | Result - the long Why column is gone")
ck("onClick={() => openJob(r.id)}" in _jsx and "/api/autopilot/item/" in _jsx and "Back to results" in _jsx,
   "every two-word label opens the job's own screen, and Back returns to the results")
_wsrc34 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck('"verdict": q.get("verdict", ""), "why": q.get("why", "")' in _wsrc34,
   "the worker stores the qualify verdict and reason IN the score, so nothing later can overwrite them")

# ====================================================== 35. WHAT 2026-12-13 MORNING TAUGHT (his logs)
# (a) junk was LEARNED: "textbox :: what is the question?", "Select :: 130000", and his birth date as
#     "Verfuegbar ab" because two questions were open at once; (b) ONE model timeout ended the Primus
#     application ("llm error: " - a ReadTimeout prints as nothing); (c) the home bridge said "down" with
#     no way to tell which of three faults; (d) ship's verify called the new 11-byte /api/health EMPTY.
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
import learned as _LN  # noqa: E402
for _q, _a, _bad in [("textbox", "what is the question?", True), ("Select", "130000", True),
                     ("Type your response", "what about filling my salary", True),
                     ("Verfügbar ab* (erforderlich)", "01/02/1970", True), ("ID no. / Passport no. *", "X123", True),
                     ("Sprechen Sie sehr gutes Deutsch?* (erforderlich)", "ja", False),
                     # DOCTRINE REWRITTEN 2026-12-14: a salary used to be KEPT as a learned answer - and the learned
                     # "EUR 150.000" outranked his candidate.md 130000. A figure that changes has ONE home now.
                     ("What are your salary expectations per annum?", "EUR 150.000", True)]:
    ck(bool(_LN.is_junk(_q, _a)) == _bad, "%s: %r -> %s" % ("never learned" if _bad else "kept", _q, _LN.is_junk(_q, _a) or "keep"))
import learned_sync as _LS  # noqa: E402
_md = "# x\n## learned_answers\n- Old :: yes\n"
_n, _added = _LS.merge(_md, [{"question": "Verfügbar ab* (erforderlich)", "answer": "01/02/1970"}],
                       about=lambda q: bool(_LN.is_junk(q, "")))
ck(not _added, "the candidate.md sync never writes a start date (or any junk) back into his file", _added)
_cand = open(os.path.join(ROOT, "agent", "userdata", "candidate.md"), encoding="utf-8").read()
ck("01/02/1970" not in _cand.split("## learned_answers")[1] and "- textbox ::" not in _cand and "- Select ::" not in _cand,
   "the junk already in candidate.md was removed (his birth date is no longer his start date)")
_msrc = open(os.path.join(ROOT, "agent", "flows", "memory.py"), encoding="utf-8").read()
_isrc = open(os.path.join(ROOT, "agent", "flows", "intents.py"), encoding="utf-8").read()
_ssrc = open(os.path.join(ROOT, "learned_sync.py"), encoding="utf-8").read()
ck("LN.is_junk(q, a)" in _msrc and "_LN.is_junk(str(q), str(a))" in _isrc and "_LN2.is_junk" in _ssrc,
   "WIRED: the store refuses junk, the reader skips it, the sync filters it - one rule, three doors")
# (b) one timeout never ends an application
import asyncio as _aio  # noqa: E402
import llm_driver as _LD  # noqa: E402
_tried = []


class _FakeResp:
    def __init__(self, ok):
        self.ok = ok

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": '{"action":"done"}'}}]}


class _FakeClient:
    def __init__(self, timeout=None):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None):
        _tried.append(json["model"])
        if len(_tried) == 1:
            import httpx as _hx
            raise _hx.ReadTimeout("")
        return _FakeResp(True)


_real_ac = _LD.httpx.AsyncClient
_LD.httpx.AsyncClient = _FakeClient
try:
    _got = _aio.new_event_loop().run_until_complete(_LD._llm([{"role": "user", "content": "x"}]))
finally:
    _LD.httpx.AsyncClient = _real_ac
ck(_got == '{"action":"done"}' and _tried == [_LD.DRIVER_LADDER[0], _LD.DRIVER_LADDER[1]] and len(_LD.DRIVER_LADDER) >= 3,
   "a model that TIMES OUT hands the step to the next vendor - the application goes on (Primus died on one timeout)", _tried)
import httpx as _hx2  # noqa: E402
ck(_LD._errname(_hx2.ReadTimeout("")) == "ReadTimeout", "...and an error that prints as nothing is still NAMED", _LD._errname(_hx2.ReadTimeout("")))
# (c) the bridge names WHICH step failed
_p1 = w.bridge_probe("http://jhw-tailscale:1055", connect=lambda h, p: (_ for _ in ()).throw(OSError("Name or service not known")))
ck(_p1["verdict"] == "down" and "step 1" in _p1["diagnosis"] and "jhw-ap-tailscale" in _p1["diagnosis"],
   "bridge step 1: the worker cannot reach the Tailscale container - named, with the repair", _p1["diagnosis"][:90])
_p2 = w.bridge_probe("http://x:1055", connect=lambda h, p: None,
                     fetch=lambda px: (_ for _ in ()).throw(TimeoutError("timed out")) if px else "165.245.244.174")
ck(_p2["verdict"] == "down" and "step 2" in _p2["diagnosis"] and "exit node" in _p2["diagnosis"],
   "bridge step 2: the proxy answers but nothing comes back - points at perseus1 / the exit-node approval", _p2["diagnosis"][:90])
_p3 = w.bridge_probe("http://x:1055", connect=lambda h, p: None, fetch=lambda px: "165.245.244.174")
ck(_p3["verdict"] == "not_home" and "JHW_EXIT_NODE" in _p3["diagnosis"], "bridge step 3: no exit node in use - says which setting", _p3["diagnosis"][:90])
_p4 = w.bridge_probe("http://x:1055", connect=lambda h, p: None, fetch=lambda px: "84.1.2.3" if px else "165.245.244.174")
ck(_p4["verdict"] == "on", "bridge on: traffic leaves from his PC", _p4)
w._bridge_log(_p2)
_tl = open(os.path.join(w.LOGS, "tailscale.log"), encoding="utf-8").read()
ck("step 2 failed" in _tl and "tailscale" in w.UPLOAD_KINDS and "tailscale" in ap.LOG_KINDS
   and '["tailscale", "Tailscale"' in open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read(),
   "every check is a line in the Tailscale log, uploaded, served, and a button on Job Scout")
import autopilot_deploy as _apd35  # noqa: E402
ck("ap_tailscale_up" in _apd35.GATE_NAMES and "chk ap_tailscale_up" in _apd35.GATE_SH
   and "BRIDGE_SH" in open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read().split("def gate_checks")[1],
   "the gate FAILS a configured Tailscale node that is not logged in, and PRINTS the exit node / peers / worker probe as evidence")
# (d) one question at a time in Telegram
import jhw_bot as _JB  # noqa: E402
_ab = tempfile.mkdtemp()
_real_dir = _JB.ASK_DIR
_JB.ASK_DIR = _ab
try:
    json.dump({"q": "Geburtsdatum?", "ts": int(time.time()), "sent": True}, open(os.path.join(_ab, "a1.json"), "w"))
    json.dump({"q": "Verfügbar ab?", "ts": int(time.time()), "sent": False}, open(os.path.join(_ab, "a2.json"), "w"))
    ck(_JB._open_unanswered(exclude=os.path.join(_ab, "a2.json")),
       "while one question is open and unanswered, the next one WAITS (his birth date went to the wrong question)")
    d1 = json.load(open(os.path.join(_ab, "a1.json")))
    d1.update(answered=True, answer="01.02.1970")
    json.dump(d1, open(os.path.join(_ab, "a1.json"), "w"))
    ck(not _JB._open_unanswered(exclude=os.path.join(_ab, "a2.json")), "...and goes out as soon as the first is answered")
finally:
    _JB.ASK_DIR = _real_dir
_bsrc = open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read()
ck("if _open_unanswered(exclude=path):" in _bsrc.split("def _pump_asks")[1][:2200]
   and "[chat] bot -> you" in _bsrc and "[chat] you -> bot" in _bsrc,
   "WIRED: the relay holds the second question, and the Telegram log carries both sides of the chat (redacted)")
# (e) ship's verify reads /api/health as JSON
_shp = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
ck('json.loads(body.decode("utf-8", "replace")).get("ok") is True' in _shp and "import json" in _shp,
   "ship's verify judges /api/health by {ok:true}, not by size - 11 bytes is the CORRECT answer for a stranger now")

# ====================================================== 36. HE FINISHED IT IN noVNC (Primus, 2026-12-13)
# The engine gave up on one model timeout; he ticked the captcha and pressed send himself; the SITE said
# "Vielen Dank" - and the card never moved, because nobody looked at the LIVE page.
w._RECENT.clear(); w._LIVE["done"].clear()
w.remember_job({"id": "it-primus", "url": "https://primus-solutions.jobs.personio.com/job/1899423"})
_thanks = ("<html><body><h1>(Senior) Project Manager Oracle</h1><p>Vielen Dank.</p>"
           "<p>Wir haben deine Bewerbung erhalten und werden uns in Kürze melden!</p></body></html>")
_moved = []
_n36 = w.live_confirm(pages=[("https://primus-solutions.jobs.personio.com/job/1899423/apply", _thanks),
                             ("https://edition.cnn.com/", _thanks),
                             ("https://other.jobs.personio.com/job/1/apply", "<form><input name=a></form>")],
                      confirm=lambda item, why: _moved.append((item, why)) or True)
ck(_n36 == 1 and _moved and _moved[0][0] == "it-primus" and "live page" in _moved[0][1],
   "the open page's thank-you on HIS job's URL moves that card to APPLIED - a page of no job of ours (CNN) is ignored", _moved)
ck(w.live_confirm(pages=[("https://primus-solutions.jobs.personio.com/job/1899423/apply", _thanks)],
                  confirm=lambda item, why: _moved.append(item) or True) == 0, "...once: the same card is not reported twice")
ck(w._item_for("https://primus-solutions.jobs.personio.com/job/18994230") == "",
   "a DIFFERENT posting whose id merely starts the same is not this job (prefix on a path boundary)")
with ap._con() as _c36:
    _c36.execute("INSERT INTO items(id, campaign, owner, url, url_key, title, company, state, stage, why, created, updated) "
                 "VALUES('it-q36', 'cp-fit', 'owner@example.org', 'https://p.example/j', 'k-q36', 'PM', 'Primus', 'queued', "
                 "'applying', 'attempt failed: llm error', ?, ?)", (int(time.time()), int(time.time())))
ck(ap.confirm_applied("w", "it-q36", "live page"), "the server accepts it from 'queued' - a failed ATTEMPT is queued again, the Primus case")
ck(not ap.confirm_applied("w", "it-q36", "again"), "...and an applied card stays final")
_w36 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck("n_live = live_confirm()" in _w36.split("def loop()")[1] and "remember_job(item" in _w36.split("def one(")[1][:600],
   "WIRED: every job is remembered by URL, and the loop reads the live tabs every pass (throttled to ~20 s)")

# ====================================================== 37. HIS 2026-12-13 AFTERNOON ORDERS
# the route switch, a baseline resume + cover letter PER SEARCH, junior jobs never, the human check in the
# middle of his phone screen, a chat log that keeps the words but not the secrets.
ck(_JB._mask_secrets("Use password Xy9-test-Pass! - In Personio") == "Use password *** - In Personio"
   and "111222333" not in _JB._mask_secrets("please use 111222333") and _JB._mask_secrets("Skip") == "Skip",
   "the chat log keeps his words and hides passwords and long numbers (the all-stars redactor made it useless)")
from app import qualify as _Q37  # noqa: E402
ck(_Q37.title_veto("Junior Project Manager (ERP Automation)").startswith("level:")
   and _Q37.short_why("rejected", "", [], veto=_Q37.title_veto("Junior Project Manager")) == "Junior role - he is senior/principal"
   and _Q37.title_veto("Werkstudent IT-Projektmanagement").startswith("level:")
   and _Q37.title_veto("Senior Project Manager") == "" and _Q37.title_veto("Principal Programme Manager") == "",
   "junior / intern / Werkstudent titles are rejected for free, with his reason - senior and principal never")
ck(ap.route_mode("owner@example.org") == "auto" and ap.set_route("owner@example.org", "home")
   and ap.route_mode("owner@example.org") == "home" and not ap.set_route("owner@example.org", "vpn"),
   "the route is auto by default, settable to home / server, and nothing else")
_r37 = json.loads(call("POST", "/api/autopilot/route", {"mode": "server"}, cookie=session("owner@example.org"))["body"])
_st37 = json.loads(call("GET", "/api/autopilot/status", cookie=session("owner@example.org"))["body"])
ck(_r37.get("ok") and _st37.get("route") == "server", "Job Scout's switch reaches the server and the status page shows it", (_r37, _st37.get("route")))
ck(call("POST", "/api/autopilot/route", {"mode": "home"}, cookie=session("other@example.com"))["status"] == 403
   and call("POST", "/api/autopilot/route", {"mode": "home"})["status"] == 401, "only his account can switch it")
_old37 = (w.HOME_PROXY, dict(w._ROUTE))
try:
    w.HOME_PROXY = "http://jhw-tailscale:1055"
    _rt = {}
    for _m in ("auto", "home", "server"):
        w._ROUTE["mode"] = _m
        _rt[_m] = (w.route_home(False), w.route_home(True))
    w.HOME_PROXY = ""
    w._ROUTE["mode"] = "home"
    _rt["no-bridge"] = (w.route_home(False), w.route_home(True))
finally:
    w.HOME_PROXY, w._ROUTE = _old37[0], dict(_old37[1])
ck(_rt == {"auto": (False, True), "home": (True, True), "server": (False, False), "no-bridge": (False, False)},
   "auto = home IP only for a blocking site; home = always; server = never; no bridge = never", _rt)
_w37 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck('JHW_BROWSER_PROXY=HOME_PROXY if route_home(bool(item.get("via_home")))' in _w37 and "if route_home(bool(BLOCK_RX.search" in _w37
   # 2026-12-13: the route is now read from EVERY claim (idle ones too, section 40), not only a job's
   and '_rt = (item or got).get("route")' in _w37.split("def loop()")[1],
   "WIRED: every claimed job carries the route, and both the posting fetch and the engine's browser obey it")
ap.set_route("owner@example.org", "auto")
# the baseline per search
_cid37 = ap.latest_campaign("owner@example.org").get("id", "")
ck(_cid37 != "", "there is a search to attach a baseline to", _cid37)
_cv = "Evgeny Vainshtein - Principal Technical Programme Manager. " * 10
ck(ap.set_baseline("owner@example.org", _cid37, "resume", "my_pm_resume.pdf", _cv)[0]
   and not ap.set_baseline("other@example.com", _cid37, "resume", "x.pdf", _cv)[0]
   and not ap.set_baseline("owner@example.org", _cid37, "resume", "scan.pdf", "  ")[0]
   and not ap.set_baseline("owner@example.org", _cid37, "photo", "x.pdf", _cv)[0],
   "his resume is stored on HIS search; another account, an empty scan and an unknown kind are refused")
_prof, _extra, _ev = ap.baseline_tailor_inputs(_cid37, "FACTS: phone +49...")
ck(_prof.startswith("BASELINE RESUME FOR THIS SEARCH") and "Principal Technical Programme Manager" in _prof and "FACTS: phone" in _prof
   and not _extra, "the Tailor's profile LEADS with his baseline resume; his facts follow", _prof[:60])
ap.set_baseline("owner@example.org", _cid37, "cover", "cover_letter_pm.docx", "Dear hiring team, " * 20)
_prof, _extra, _ev = ap.baseline_tailor_inputs(_cid37, "f")
ck(_extra and _ev and "voice" in list(_extra)[0], "...and his baseline cover letter is handed over as the voice to keep", list(_extra)[:1])
_st37b = json.loads(call("GET", "/api/autopilot/status", cookie=session("owner@example.org"))["body"])
_bl37 = [c for c in _st37b.get("campaigns", []) if c["id"] == _cid37]
ck(_bl37 and set(_bl37[0].get("baseline", {})) == {"resume", "cover"} and "text" not in json.dumps(_bl37[0]["baseline"]),
   "Job Scout shows which files this search uses (names, never the text)", _bl37 and _bl37[0].get("baseline"))
_m37 = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
# REWRITTEN 2026-12-19 (class 9 - assert the property, not the spelling): the call now routes the campaign
# through baseline_campaign(), so a REPAIR run's job still uses ITS OWN search's baseline (test_repair.py).
import re as _re37  # noqa: E402
_t37 = _m37.split("def autopilot_tailor")[1].split("\n@app.")[0]
ck(_re37.search(r"baseline_tailor_inputs\(\s*_ap0\.baseline_campaign\(\s*it\.get\(\"campaign\"", _t37) is not None
   and "profile=prof" in _t37,
   "WIRED: the autopilot's Tailor call writes every document of the search from its baseline")
_bo = tempfile.mkdtemp()
_said37 = []
_oldOUT = w.OUT
w.OUT = _bo
try:
    ck(w.ask_baseline_once({"campaign": "cp-x"}, say=_said37.append) and not w.ask_baseline_once({"campaign": "cp-x"}, say=_said37.append)
       and len(_said37) == 1 and "baseline resume and cover letter" in _said37[0],
       "a NEW search asks on Telegram ONCE which baseline resume and cover letter to use")
finally:
    w.OUT = _oldOUT
_oldBO, _oldSend = _JB.OUT, _JB._send
_JB.OUT, _JB._send = _bo, (lambda t: _said37.append(t))
try:
    _posted = []
    _k1 = _JB.baseline_upload("Evgeny_PM_Resume.pdf", b"%PDF", "", post=lambda b: _posted.append(b) or {"ok": True, "query": "pm"})
    _k2 = _JB.baseline_upload("Anschreiben_PM.docx", b"PK", "", post=lambda b: _posted.append(b) or {"ok": True, "query": "pm"})
    _k3 = _JB.baseline_upload("photo.jpg", b"x", "", post=lambda b: _posted.append(b) or {"ok": True})
finally:
    _JB.OUT, _JB._send = _oldBO, _oldSend
ck(_k1 == "baseline-resume" and _k2 == "baseline-cover" and _k3 == "" and [p["kind"] for p in _posted] == ["resume", "cover"],
   "a file he sends after that question becomes the search's baseline - 'Anschreiben' is the cover letter, a photo is not", (_k1, _k2, _k3))
ck('bl = baseline_upload(name, data, caption)' in open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read(),
   "WIRED: an open form question still wins - only a file with no question open goes to the baseline")
_jsx37 = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("uploadBaseline(camp.id, k" in _jsx37 and '"/api/autopilot/route"' in _jsx37 and 'value="home"' in _jsx37 and 'value="server"' in _jsx37,
   "Job Scout: two upload boxes on the search, and the 'sites see' switch beside the bridge")
_ld37 = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
_cap_branch = _ld37.split("BLOCKED: the site shows a captcha / human check after Submit")[1].split("t0 = time.time()")[0]
ck("await _present_captcha(page)" in _cap_branch and _ld37.count("await _present_captcha(page)") >= 2 and "scrollIntoView({block: 'center'" in _ld37 and "click()" not in _ld37.split("PRESENT_CAPTCHA_JS")[1].split('"""')[0],
   "a human check after Submit is SCROLLED to the middle of his screen (re-done every 30 s) - and never clicked by us")
_cand37 = open(os.path.join(ROOT, "agent", "userdata", "candidate.md"), encoding="utf-8").read()
ck('relatives_working_at_employer: "No"' in _cand37 and "motivation_to_apply" in _cand37,
   "his standing answers are in candidate.md: no relatives anywhere, motivation = this job's cover letter")

# ====================================================== 38. WHICH IP SENT IT, AND HIS WRITTEN SELF-DECLARATIONS
w._EGRESS.clear()
ck(w.sent_from(True, fetch=lambda px: "203.0.113.28") == "sent from IP 203.0.113.28 (your home IP via Tailscale)"
   and w.sent_from(False, fetch=lambda px: "165.245.244.174") == "sent from IP 165.245.244.174 (the server's IP, Germany)",
   "every application names the address the site saw - his home IP via Tailscale, or the server's")
w._EGRESS.clear()
ck("could not be measured" in w.sent_from(False, fetch=lambda px: "<html>blocked</html>"),
   "an answer that is not an IP is never written as one - 'could not be measured' instead")
_w38 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read().split("def n_finish")[1]
ck('why = "%s | %s" % (why, sent_from(route_home(bool(s.get("via_home")))))' in _w38[:600]
   and 'why.split(" | ")[-1].capitalize()' in _w38,
   "WIRED: the IP goes into the card's reason (live events, Pipeline row) and into the APPLIED Telegram message")
import choose as _CH38  # noqa: E402
ck(_CH38.rule("Are you Hispanic or Latino?", ["Yes", "No", "Decline to self identify"], {"hispanic_latino": "No"}) == "No"
   and _CH38.rule("What is your race?", ["White", "Asian"], {"race": "White"}) == "White",
   "his written race / Hispanic answers are used (the parser's `hispanic_latino` key never matched the question before)")

# ====================================================== 39. THE RELEASE CHECK LEFT THE WORKER EXITED (2026-12-13)
# ship.py `docker restart`ed jhw-ap-worker to cut a back-off short; the release ended with the worker
# EXITED and "Temporary failure in name resolution" - no autopilot until the next ship. Now: the back-off
# is capped, the check STARTS a stopped worker and never restarts a running one, the watchdog restarts
# what lives in the browser's network namespace with it, and an init reaps the zombies.
import time as _time39  # noqa: E402
_apd = sys.modules["autopilot_deploy"]   # the name `_apd` was reused for a source string above
_calls39, _gate39 = [], type(sys)("gate")
_gate39.ssh_script = lambda script, host=None, timeout=None: (_calls39.append(script) or ("worker state=running\n", "", 0))
_saved39 = (sys.modules.get("gate"), _apd.subprocess.run, _time39.sleep)
sys.modules["gate"] = _gate39
_apd.subprocess.run = lambda *a, **k: type("R", (), {"stdout": b"AP_SEEN 3 w-twin idle", "returncode": 0})()
_time39.sleep = lambda s: None
_say39 = []
try:
    _ok39 = _apd.worker_reached_production(_say39.append)
finally:
    (_g0, _apd.subprocess.run, _time39.sleep) = _saved39
    if _g0 is not None:
        sys.modules["gate"] = _g0
    else:
        sys.modules.pop("gate", None)
ck(_ok39 and _calls39 and all("docker restart" not in c for c in _calls39)
   and "up -d --no-deps jhw-autopilot" in _calls39[0],
   "the release check STARTS a stopped worker (compose up --no-deps) and never `docker restart`s it", _calls39[:1])
_apsrc39 = open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read().split("def worker_reached_production")[1]
ck("docker restart" not in _apsrc39 and "dns in %s" in _apd.WORKER_EVIDENCE and "exit={{.State.ExitCode}}" in _apd.WORKER_EVIDENCE,
   "on failure it names why the worker stopped (exit code, error) and where DNS fails: worker, browser or host")
_wd39 = _apd.WATCHDOG
ck(_wd39.index("docker restart jhw-ap-browser") < _wd39.index("docker restart jhw-ap-stagehand jhw-ap-worker"),
   "the watchdog restarts the worker and stagehand AFTER the browser - they live in its network namespace")
_lp39 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read().split("def loop() -> None:", 1)[1]
ck(w.BACKOFF_MAX_S <= 60 and "backoff = min(backoff * 2, BACKOFF_MAX_S)" in _lp39 and "900)" not in _lp39.split("jobhw.org unreachable")[1][:400],
   "an outage back-off is capped at 60 s - the worker cannot sleep through the 240 s release check", w.BACKOFF_MAX_S)
import yaml as _y39  # noqa: E402
_cmp39 = _y39.safe_load(open(os.path.join(ROOT, "agent", "docker-compose.autopilot.yml"), encoding="utf-8"))
ck(_cmp39["services"]["jhw-autopilot"].get("init") is True,
   "the worker runs under an init that reaps its children (40 <defunct> chrome/node measured on the twin)")
_bs39 = _apd.BUILD_SH
# A MODULE THE WORKER IMPORTS MUST REACH THE CONTAINER (2026-12-14: agent/web_ask.py was written,
# tested and wired - and would never have shipped: SHIP and the per-file mounts are explicit lists).
import ast as _ast39  # noqa: E402
_wsrc39 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
_mods39 = set()
for _n39 in _ast39.walk(_ast39.parse(_wsrc39)):
    if isinstance(_n39, _ast39.Import):
        _mods39 |= {a.name.split(".")[0] for a in _n39.names}
    elif isinstance(_n39, _ast39.ImportFrom) and _n39.module and not _n39.level:
        _mods39.add(_n39.module.split(".")[0])
_local39 = sorted(m for m in _mods39 if os.path.isfile(os.path.join(ROOT, "agent", m + ".py"))
                  or os.path.isfile(os.path.join(ROOT, "agent", "flows", m + ".py")))
_vis39 = {}
for _svc39 in ("jhw-autopilot", "jhw-slot1-worker", "jhw-slot2-worker"):
    _vols39 = [v.split(":")[0].lstrip("./") for v in _cmp39["services"][_svc39].get("volumes", [])]
    _miss39 = []
    for m in _local39:
        top = m + ".py" if os.path.isfile(os.path.join(ROOT, "agent", m + ".py")) else "flows"
        if top not in _apd.SHIP or top not in _vols39:
            _miss39.append(m)
    _vis39[_svc39] = _miss39
ck(_local39 and "web_ask" in _local39 and not any(_vis39.values()),
   "every repo module the worker imports is SHIPPED to the twin and MOUNTED into every worker (his and both slots)", _vis39)
_ap39 = _wsrc39.split("def apply(", 1)[1].split("\ndef ", 1)[0]
_loop39 = _ap39.split("while p.poll() is None:", 1)[1] if "while p.poll() is None:" in _ap39 else ""
ck("web_ask.pump(call, item" in _loop39.split("\n    rc = ", 1)[0] or "web_ask.pump(call, item" in _loop39[:3000],
   "WIRED: while an engine runs, its open questions are relayed to the in-site Electronic chat every pass (users without Telegram)")
_cmpw39 = {k: [e for e in _cmp39["services"][k].get("environment", []) if e.startswith("JHW_ASK_CHANNEL=")]
           for k in ("jhw-autopilot", "jhw-slot1-worker", "jhw-slot2-worker")}
ck(all(v and v[0].split("=", 1)[1].split()[0] == "bridge" for v in _cmpw39.values()),
   "every worker writes its questions to the ask bridge - a slot on 'none' never shows its user a question", _cmpw39)
ck("up -d --no-deps --force-recreate jhw-autopilot" in _bs39
   and _bs39.index("--build") < _bs39.index("--force-recreate jhw-autopilot") < _bs39.index("sleep 20"),
   "every deploy RECREATES the worker after the build - its code is bind-mounted, so otherwise it keeps the old code and the old crash loop's restart count")

# ====================================================== 40. 'HOME IP FOR EVERY SITE' DID NOTHING TO HIS noVNC TABS (2026-12-13)
# He set the switch to home, opened whatismyip in noVNC and saw 165.245.244.174: only the engine's own
# job windows were proxied, and an idle worker never even heard of the switch. Now the server sends the
# route with an idle claim, and the worker restarts the live Chrome with the proxy (between jobs).
_out40 = tempfile.mkdtemp()
_saved40 = (w.CHROME_PROXY_FILE, w.HOME_PROXY, dict(w._ROUTE))
w.CHROME_PROXY_FILE = os.path.join(_out40, "route", "chrome_proxy")
w.HOME_PROXY = "http://jhw-tailscale:1055"
_closed40 = []
try:
    w._ROUTE["mode"] = "home"
    r1 = w.apply_chrome_route(close=lambda: _closed40.append(1))
    f1 = open(w.CHROME_PROXY_FILE).read()
    r2 = w.apply_chrome_route(close=lambda: _closed40.append(1))
    w._ROUTE["mode"] = "auto"
    r3 = w.apply_chrome_route(close=lambda: _closed40.append(1))
    f3 = open(w.CHROME_PROXY_FILE).read()
    w.HOME_PROXY = ""
    w._ROUTE["mode"] = "home"
    r4 = w.apply_chrome_route(close=lambda: _closed40.append(1))
finally:
    w.CHROME_PROXY_FILE, w.HOME_PROXY = _saved40[0], _saved40[1]
    w._ROUTE.clear(); w._ROUTE.update(_saved40[2])
ck((r1, f1, r2, r3, f3, r4, len(_closed40)) == ("restarted", "http://jhw-tailscale:1055", "unchanged", "restarted", "", "unchanged", 2),
   "home: the live Chrome is restarted ONCE with the Tailscale proxy; auto turns it off again; no bridge = never proxied",
   (r1, r2, r3, r4, len(_closed40)))
_rc40 = open(os.path.join(ROOT, "agent", "run-chrome.sh"), encoding="utf-8").read()
ck('--proxy-server="$PX"' in _rc40 and "<-loopback>" in _rc40 and '"${PROXY_ARGS[@]}"' in _rc40
   and _rc40.index("PROXY_ARGS=()") < _rc40.index("exec /usr/bin/google-chrome-stable"),
   "run-chrome.sh launches Chrome with that proxy for every page (CDP and loopback excluded)")
_cmp40 = _y39.safe_load(open(os.path.join(ROOT, "agent", "docker-compose.autopilot.yml"), encoding="utf-8"))
ck("./out/route:/agent/out/route:ro" in _cmp40["services"]["jhw-browser"]["volumes"]
   and "out/route" in open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read(),
   "the browser container reads the switch file the worker writes (read-only), and the deploy creates its folder")
_lp40 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read().split("def loop() -> None:", 1)[1]
ck('_rt = (item or got).get("route")' in _lp40 and _lp40.index("apply_chrome_route()") < _lp40.index("if not item:")
   and _lp40.index("apply_chrome_route()") < _lp40.index('_TICK["in_job"] = True'),
   "WIRED: the switch is read from EVERY claim, idle ones too, and applied BEFORE a job starts - never inside one")
_r40 = ap.claim("w-idle-route")
ck(_r40.get("item") is None and _r40.get("route") in ("auto", "home", "server"),
   "an idle claim carries his route, so the switch works with nothing queued", _r40)

# ====================================================== 41. GREEN ONLY WITH THE EMPLOYER'S EMAIL; FINISH IT YOURSELF (2026-12-13)
# His words: "some are classified as result confirmed which is bullshit. Every time a job is indeed sent it needs
# to send an email to admin@example.org or user2@example.org ... I don't see those emails then nothing is sent".
# And: "click every link of each job and it needs to open inside the docker chrome with the state of what was
# filled ... then explicitly wait for me till I confirm that I applied".
from app import tracker as _tr41, gmail_read as _gm41  # noqa: E402
_m0 = ap.result_of("applied", "the site confirmed the submission", "", {"n": 0, "checked": True, "why": ""})
_m1 = ap.result_of("applied", "the site confirmed the submission", "", {"n": 1, "checked": True, "subject": "Thank you for applying"})
_m2 = ap.result_of("applied", "the site confirmed the submission", "", {"n": 0, "checked": False, "why": "reading is off"})
ck(_m0["short"] == "Site only" and _m0["tone"] == "warn" and _m1["short"] == "Confirmed" and _m1["tone"] == "ok"
   and "NOT being read" in _m2["why"] and _m2["short"] == "Site only",
   "a thank-you page alone is 'Site only' (amber); green 'Confirmed' needs the employer's email; a mailbox not read says so",
   (_m0["short"], _m1["short"], _m2["short"]))
_tr41.record_mail({"id": "mail-41", "from": "jobs@acme.example", "subject": "Thank you for applying to Acme", "ts": time.time()},
                  {"job_id": "job-41", "score": 9, "evidence": ["employer named"]}, "acknowledgement")
ck(ap.mail_proof("job-41")["n"] == 1 and ap.mail_proof("job-none")["n"] == 0,
   "the proof is a mail FILED against that application (mailwatch/mailmatch), not any mail")
_wl = [ap.with_labels({"id": "x", "state": "applied", "why": "the site confirmed the submission", "job_id": j, "score": None})["result"]["short"]
       for j in ("job-41", "job-none")]
ck(_wl == ["Confirmed", "Site only"], "WIRED: every results row on Job Scout is labelled through the mail proof", _wl)
_subj = []
import types as _ty  # noqa: E402
_g = {n: _ty.ModuleType(n) for n in ("google", "google.auth", "google.auth.transport", "google.auth.transport.requests", "google.oauth2", "google.oauth2.service_account")}
_g["google.auth.transport.requests"].Request = lambda: None
_g["google.oauth2.service_account"].Credentials = type("C", (), {"from_service_account_info": staticmethod(
    lambda info, scopes=None, subject=None: _subj.append(subject) or type("T", (), {"refresh": lambda self, r: None, "token": "t"})())})
_saved_g = {n: sys.modules.get(n) for n in _g}
sys.modules.update(_g)
_sa0 = _gm41.SA_B64
_gm41.SA_B64 = __import__("base64").b64encode(b"{}").decode()
try:
    _gm41._token("user2@example.org")
finally:
    _gm41.SA_B64 = _sa0
    for n, m in _saved_g.items():
        if m is None:
            sys.modules.pop(n, None)
        else:
            sys.modules[n] = m
ck(_subj == ["user2@example.org"], "the read token impersonates THE mailbox being read, not always the sender", _subj)
_cmpw = yaml.safe_load(open(os.path.join(ROOT, "docker-compose.web.yml"), encoding="utf-8"))
_envw = _cmpw["services"]["jhw-web"]["environment"]
_boxes = next((x.split("=", 1)[1].split(",") for x in _envw if x.startswith("JHW_MAIL_BOXES=")), [])
ck(len(set(_boxes)) == 2 and set(_gm41.BOXES) <= set(_boxes),
   "both mailboxes the forms use are read: his resume address and the ATS-account address", _gm41.BOXES)
ck("JHW_MAIL_READ=1" in _envw, "mail reading is ON in production (read-only scope)")
_fetched = []
_own = _gm41.BOXES
_gm41.BOXES = ["admin@example.org", "user2@example.org"]
_msgs, _note = _gm41.fetch_all(days=1, fetch=lambda url, headers=None, params=None, timeout=20: _fetched.append(url) or (200, {"messages": []}))
_gm41.BOXES = _own
ck(all(any(b in u for u in _fetched) for b in ("admin@example.org", "user2@example.org")),
   "fetch_all reads EACH mailbox with its own impersonation (one failing never loses another's mail)", _fetched)
_s41 = ap.start("owner@example.org", [{"url": "https://jobs.lever.co/acme41/1", "role": "PM", "company": "Acme41"}])
_i41 = ap.claim("w41")["item"]
with ap._con() as _c:
    _c.execute("UPDATE items SET state='needs_human', worker='', lease_until=0 WHERE id=?", (_i41["id"],))
ck(call("POST", "/api/autopilot/item/%s/handoff" % _i41["id"], {}, cookie=session("other@example.com"))["status"] == 200
   and not json.loads(call("POST", "/api/autopilot/item/%s/handoff" % _i41["id"], {}, cookie=session("other@example.com"))["body"]).get("ok"),
   "another account cannot hand off HIS job (owner-checked)")
ck(json.loads(call("POST", "/api/autopilot/item/%s/handoff" % _i41["id"], {}, cookie=session("owner@example.org"))["body"]).get("ok"),
   "'Finish it myself in the live browser' queues his job")
ap.set_campaign_state("owner@example.org", _s41["campaign"], "paused")
_h = ap.claim("w41", owners=["owner@example.org"])["item"]
ck(_h and _h["id"] == _i41["id"] and _h["phase"] == "handoff", "it is handed out FIRST, even with its search paused", _h and _h.get("phase"))
_r1 = ap.report("w41", _i41["id"], "working", "applying")
ck(_r1.get("go") and not _r1.get("stop"), "a running hand-off is not stopped by the paused search")
ck(json.loads(call("POST", "/api/autopilot/item/%s/handoff/submitted" % _i41["id"], {}, cookie=session("owner@example.org"))["body"]).get("ok")
   and ap.report("w41", _i41["id"], "working", "applying").get("stop") == "handoff:submitted",
   "his 'I submitted it' reaches the waiting worker at its next report")
# THE WORKER SIDE: documents back, engine never submits, the page is held, his button ends it
_runs, _tells, _reps = [], [], []
_saved41 = (w.report, w.tell, w.place_documents, w.graph, w.call_quiet)
w.report = lambda item, state="working", stage="", why="", **k: _reps.append((state, why, k.get("line", ""))) or (
    {"ok": True, "go": True, "stop": "handoff:submitted"} if len(_reps) >= 3 else {"ok": True, "go": True, "stop": ""})
w.tell = lambda t: _tells.append(t)
w.place_documents = lambda item, files: _runs.append(("docs", tuple(files))) or True
w.graph = lambda: type("G", (), {"get_state": lambda self, cfg: type("S", (), {"values": {"files": ["resume_a.pdf", "cover_a.pdf"], "apply_url": "https://jobs.lever.co/acme41/1/apply"}})()})()
try:
    _res = w.handoff({"id": "it-41", "url": "https://jobs.lever.co/acme41/1", "title": "PM", "company": "Acme41"},
                     wait_s=120, sleep=lambda s: None, pages=lambda: [],
                     run=lambda job: _runs.append(("engine", job.get("autosubmit"), job["url"])) or ("needs_human", "filled to the Review page"))
finally:
    w.report, w.tell, w.place_documents, w.graph, w.call_quiet = _saved41
ck(("docs", ("resume_a.pdf", "cover_a.pdf")) in _runs and ("engine", "0", "https://jobs.lever.co/acme41/1/apply") in _runs,
   "the hand-off puts the tailored documents back and runs the engine with Submit DISABLED on the apply page", _runs)
ck(_res == ("applied", "you submitted it yourself in the live browser") and any("READY FOR YOU" in t and "novnc/live" in t for t in _tells),
   "he gets ONE Telegram line with the live-browser link, and his 'I submitted it' ends it as applied", (_res, _tells[:1]))
_reps2 = []
w.report = lambda item, state="working", stage="", why="", **k: _reps2.append(state) or {"ok": True, "go": True, "stop": ""}
w.tell, w.place_documents, w.graph = (lambda t: None), (lambda i, f: True), (lambda: type("G", (), {"get_state": lambda self, cfg: None})())
try:
    _res2 = w.handoff({"id": "it-42", "url": "https://jobs.lever.co/acme41/2", "title": "PM", "company": "Acme41"},
                      wait_s=1, sleep=lambda s: time.sleep(0.6), pages=lambda: [("https://jobs.lever.co/acme41/2/thanks", "<p>Thank you for applying!</p>")],
                      run=lambda job: ("needs_human", "filled"))
finally:
    w.report, w.tell, w.place_documents, w.graph, w.call_quiet = _saved41
ck(_res2[0] == "applied" and "live page" in _res2[1], "the site's own thank-you on THAT tab ends the wait by itself", _res2)
_w41 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck('if item.get("autosubmit") == "0":\n        env["JHW_AUTOSUBMIT"] = "0"' in _w41 and 'if handoff(item)[0] != "needs_human"' in _w41,
   "WIRED: the loop runs a hand-off instead of the graph, and the engine gets JHW_AUTOSUBMIT=0")
_jsx41 = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("Finish it myself in the live browser" in _jsx41 and "I submitted it" in _jsx41 and 'res.tone) === "warn"' in _jsx41,
   "Job Scout: the button on every job's screen, his two buttons while it waits, and amber for 'Site only'")

from app import electronic as _el42  # noqa: E402
_b42 = _el42._basics("# Jane Gate\nPresales Solutions Architect, Frankfurt.\n\n## Experience\n### Acme Networks - Senior Presales Engineer (2019-2026)\n")
ck(_b42.get("name") == "Jane Gate" and "location" not in _b42,
   "a markdown profile's '# Name' is the name without the '#', and a '### Employer (2019-2026)' heading is never the location", _b42)

# ====================================================== 42. AN IDLE CLAIM WITH A NEW ROUTE CRASH-LOOPED THE WORKER (2026-12-13)
# Section 40 read the route from idle claims too, but the log line still indexed item["route"] - None on an
# idle claim -> TypeError, docker restarted the worker 27 times, the autopilot gate went NO-GO. Section 40
# checked the source; this RUNS loop() through exactly that claim.
class _Stop42(BaseException):
    pass


_pf42 = os.path.join(tempfile.mkdtemp(), "candidate.md")
open(_pf42, "w").write("# x")
_calls42, _logs42 = [], []
_saved42 = {k: getattr(w, k) for k in ("call", "report_home", "process_followups", "live_confirm", "postmortem",
                                         "apply_chrome_route", "PROFILE", "TOKEN", "log", "_uploader", "_loop_watchdog", "scrub_logs")}
_sleep42, _mode42 = time.sleep, w._ROUTE["mode"]


def _call42(path, body=None, **k):
    _calls42.append(path)
    if path.endswith("/worker/learned"):        # learn_sync (section 45) runs first in every pass: an empty profile
        return {"ok": True, "answers": [], "rules": []}
    if path.endswith("/claim") and len([c for c in _calls42 if c.endswith("/claim")]) == 1:
        return {"item": None, "idle": "nothing queued", "route": "home" if _mode42 != "home" else "server"}
    raise _Stop42()


def _sleep_stop(sec):
    raise _Stop42()


try:
    w.call, w.report_home, w.process_followups = _call42, (lambda: None), (lambda: 0)
    w.live_confirm, w.postmortem, w.apply_chrome_route = (lambda: 0), (lambda: 0), (lambda: "unchanged")
    w.PROFILE, w.TOKEN, w.log = _pf42, "t" * 40, (lambda *a: _logs42.append(" ".join(str(x) for x in a)))
    w._uploader, w._loop_watchdog, w.scrub_logs = (lambda: None), (lambda *a, **k: None), (lambda: 0)
    time.sleep = _sleep_stop
    _err42 = ""
    try:
        w.loop()
    except _Stop42:
        pass
    except Exception as e:
        _err42 = "%s: %s" % (type(e).__name__, e)
finally:
    time.sleep = _sleep42
    for k, v in _saved42.items():
        setattr(w, k, v)
    _new42 = w._ROUTE["mode"]
    w._ROUTE["mode"] = _mode42
ck(not _err42 and _new42 != _mode42 and any("route:" in l for l in _logs42),
   "an IDLE claim carrying a new route switches the mode and logs it - the worker does not crash", _err42 or _logs42[-2:])

# ====================================================== 43. THE SAME QUESTION, NEVER TWICE (2026-12-14, his Telegram)
# MEASURED in ChatExport_2026-12-14: 'Verfügbar ab' / 'availability to start' asked ~11 times in 3 days (he answered 5
# times, once "I said before start date is always one month ahead"); 'Never apply to French jobs' said 4 times while
# 'Project Manager (French language required)' came back with TICK NEEDED 11 times; 'Deutschkenntnisse' asked at 3
# Personio tenants. Each line below RUNS the path that missed.
import standing as _ST43  # noqa: E402
import memory as _MEM43  # noqa: E402
_pf43 = os.environ.get("JHW_PROFILE")
os.environ["JHW_PROFILE"] = os.path.join(ROOT, "agent", "userdata", "candidate.md")
try:
    _ld43 = {lbl: _ld._text_answer(lbl, "personio", "envelio", {}, {}) for lbl in
             ("Verfügbar ab* (erforderlich)", "What is your availability to start a new position?",
              "Do you speak French?", "Deutschkenntnisse* (erforderlich)")}
finally:
    if _pf43 is None:
        os.environ.pop("JHW_PROFILE", None)
    else:
        os.environ["JHW_PROFILE"] = _pf43
_iso43 = _ST43.start_date().isoformat()
ck(_ld43["Verfügbar ab* (erforderlich)"] == (_iso43, "fact") and _ld43["What is your availability to start a new position?"] == (_iso43, "fact"),
   "'Verfügbar ab' and 'availability to start' are answered with today+30 by the ladder - he is not asked", _ld43)
ck(_ld43["Do you speak French?"] == ("No", "profile") and _ld43["Deutschkenntnisse* (erforderlich)"] == ("B2", "profile"),
   "language questions come from candidate.md ## languages (French: None -> No; German: B2, his correction of 2026-12-23)", _ld43)
ck(_ST43.format_date(_iso43, "Verfügbar ab* (erforderlich)") == "%s.%s.%s" % (_iso43[8:], _iso43[5:7], _iso43[:4]),
   "...written dd.mm.yyyy on a German form (Personio left '11-01-2027' EMPTY and he was asked again)")
_lf43 = _ldsrc.split("async def _ladder_fill", 1)[1].split("\nasync def ", 1)[0]
_ldnow = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
_lf43 = _ldnow.split("async def _ladder_fill", 1)[1].split("\nasync def ", 1)[0]
ck("ST.format_date(str(value), lab" in _lf43 and "ST.is_start_date(lab)):" in _lf43 and "ST.pick_option(ST.language_answer(lab), opts)" in _lf43,
   "WIRED: the ladder formats the start date for the field, commits it like a date, and picks his language level from the list")
_tm43 = tempfile.mkdtemp()
_db0, _cn0 = _MEM43.DB, _MEM43._CONN[0]
_MEM43.DB, _MEM43._CONN[0] = os.path.join(_tm43, "m.sqlite"), None
try:
    _MEM43.remember("Deutschkenntnisse* (erforderlich)", "Fluent B2", scope="dgtls.jobs.personio.com", source="human")
    # what an OLDER build stored before the junk rule existed (remember() refuses it now, so it goes in raw)
    _MEM43.conn().execute("INSERT INTO answers (key,scope,question,answer,source,uses,confirmed,first_ts,last_ts) "
                          "VALUES (?,?,?,?,?,1,0,0,0)", (_MEM43._norm("Verfügbar ab* (erforderlich)"), "x.personio.com",
                                                        "Verfügbar ab* (erforderlich)", "Verfügbar ab* (erforderlich) always give one month", "human"))
    _MEM43.remember("Why do you want to work at Acme?", "Because Acme " * 20, scope="acme", source="human")
    _x43 = (_MEM43.recall("Deutschkenntnisse* (erforderlich)", "moltomedia.jobs.personio.com"),
            _MEM43.recall("Verfügbar ab* (erforderlich)", "x.personio.com"),
            _MEM43.recall("Why do you want to work at Acme?", "other"))
finally:
    _MEM43.DB, _MEM43._CONN[0] = _db0, _cn0
ck(_x43[0] == "Fluent B2", "a SHORT fact he typed at one Personio tenant is reused at the next (it was locked to the host)", _x43)
ck(_x43[1] == "", "junk an older build stored ('Verfügbar ab' = his instruction) is NEVER served again", _x43)
ck(_x43[2] == "", "an answer ABOUT an employer still never travels to another employer", _x43)
_rp43 = os.path.join(_tm43, "rules.json")
_ST43.RULES_FILE = _rp43
_sent43, _ctl43 = [], []
_sv43 = (_bot._send, _bot._current, _bot._control)
_bot._send, _bot._current = (lambda t: _sent43.append(t)), (lambda: {"title": "Project Manager (French language required)"})
_bot._control = lambda a: _ctl43.append(a)
try:
    _h43 = _bot._standing_rule("Don't ever apply for jobs that require French. I do not speak French")
    _n43 = _bot._standing_rule("what is the salary on this one")
finally:
    _bot._send, _bot._current, _bot._control = _sv43
ck(_h43 and not _n43 and json.load(open(_rp43)).get("avoid_languages") == ["french"] and _ctl43 == ["skip"]
   and any("standing rule" in t and "French" in t for t in _sent43),
   "his 'never apply to French jobs' is STORED as a rule, the French job on screen is skipped, and he is told so", (_sent43, _ctl43))
_bsrc43 = open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read().split("def main() -> None:", 1)[1]
ck("_standing_rule(t)" in _bsrc43 and _bsrc43.index("_standing_rule(t)") < _bsrc43.index("_answer_ask(t)") < _bsrc43.index("_to_agent(t)")
   and "COPY flows/standing.py" in open(os.path.join(ROOT, "agent", "bot", "Dockerfile")).read(),
   "WIRED: a rule is caught BEFORE it can become an answer or form guidance (the agent once clicked APPLY on it), and the bot image carries standing.py")
ck(_ST43.language_veto("IT Project Manager", "", _ST43.not_spoken({}, json.load(open(_rp43)))) == ""
   and _ST43.language_veto("Chef de projet (Français requis)", "", _ST43.not_spoken({}, json.load(open(_rp43)))) == "Requires French",
   "the stored rule feeds the qualify veto")

# --- 44. 'Finish it myself' REOPENS THE SAVED STATE (session, URL, values) - and says so when it cannot ----------------
_runs44, _tells44 = [], []
_saved44 = (w.report, w.tell, w.place_documents, w.graph)
w.report = lambda item, state="working", stage="", why="", **k: (
    {"ok": True, "go": True, "stop": "handoff:submitted"} if k.get("line", "").startswith("waiting") else {"ok": True, "go": True, "stop": ""})
w.tell = lambda t: _tells44.append(t)
w.place_documents = lambda item, files: True
w.graph = lambda: type("G", (), {"get_state": lambda self, cfg: None})()
try:
    _ok44 = w.handoff({"id": "it-44", "url": "https://acme.jobs.personio.com/job/9", "title": "PM", "company": "Acme"},
                      wait_s=60, sleep=lambda s: None, pages=lambda: [],
                      run=lambda job: _runs44.append("engine") or ("needs_human", "x"),
                      resume=lambda item: {"ok": True, "url": "https://acme.jobs.personio.com/job/9/apply", "refilled": 7, "missed": ["Datum"]})
    _no44 = w.handoff({"id": "it-45", "url": "https://acme.jobs.personio.com/job/10", "title": "PM", "company": "Acme"},
                      wait_s=60, sleep=lambda s: None, pages=lambda: [],
                      run=lambda job: _runs44.append("engine") or ("needs_human", "x"),
                      resume=lambda item: {"ok": False, "why": "no saved page for this job yet"})
finally:
    w.report, w.tell, w.place_documents, w.graph = _saved44
ck(_ok44[0] == "applied" and _runs44 == ["engine"] and "reopened where it stopped (7 value(s) put back" in _tells44[0].lower(),
   "a SAVED state is reopened (no engine, no model) and he is told how much was put back", (_runs44, _tells44[:1]))
ck("could not be reopened (no saved page for this job yet)" in _tells44[1], "no saved state -> the engine refills it, and he is told why", _tells44[1:])


class _P44:
    def __init__(self):
        self.url, self.ev = "", []

    def goto(self, u, **k):
        self.url = u

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, js, arg=None):
        self.ev.append((js[:9], arg))
        return {"ok": (arg or {}).get("label") != "Datum"} if isinstance(arg, dict) else None


class _C44:
    def __init__(self):
        self.cookies, self.p = [], _P44()

    def add_cookies(self, c):
        self.cookies += c

    def new_page(self):
        return self.p


_c44 = _C44()
_b44 = type("B", (), {"contexts": [_c44]})()
_d44 = tempfile.mkdtemp()
json.dump({"cookies": [{"name": "sid", "domain": ".personio.com"}], "origins": []}, open(os.path.join(_d44, "session.json"), "w"))
import snapshot as _SN44  # noqa: E402
_r44 = _SN44.restore("cdp", {"dir": _d44, "url": "https://acme.jobs.personio.com/job/9/apply",
                              "filled": [{"label": "E-Mail*", "type": "email", "value": "admin@example.org"},
                                         {"label": "Passwort", "type": "password", "value": "***"},
                                         {"label": "Land", "type": "select", "value": "Deutschland"},
                                         {"label": "Datum", "type": "text", "value": "13.01.2027"}]},
                     "FILLJS---", "SELECTJS-", connect=lambda cdp: _b44)
ck(_r44["ok"] and _c44.cookies == [{"name": "sid", "domain": ".personio.com"}] and _c44.p.url.endswith("/job/9/apply")
   and _r44["refilled"] == 2 and _r44["missed"] == ["Datum"]
   and [e[0] for e in _c44.p.ev if e[1] is not None] == ["FILLJS---", "SELECTJS-", "FILLJS---"]
   and not any((e[1] or {}).get("value") == "***" for e in _c44.p.ev),
   "restore() puts the site session back, opens the saved URL, refills text AND list values, never replays a password", _r44)
_st44 = []
_sv44b = w.report
w.report = lambda *a, **k: {}
try:
    w.save_state({"id": "it-46", "url": "https://x.example/f"}, "captcha", "human check",
                 take=lambda *a: _st44.append(a[3]) or {"url": "https://x.example/f", "filled": [], "session": "saved 1 cookie(s)"})
finally:
    w.report = _sv44b
_ap44 = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read().split("def n_apply(s):", 1)[1].split("\ndef ", 1)[0]
ck(_st44 == ["captcha: human check"] and "elif state in SAVE_ONLY_STATES:\n        save_state(job, state, why)" in _ap44
   and set(w.SAVE_ONLY_STATES) == {"captcha", "skipped", "paused"},
   "a captcha, his 'next' and a pause SAVE the page (with its session) for 'Finish it myself'", _st44)
_wtxt = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read() + open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read()
import re  # noqa: E402
ck(not re.search(r"(tell|_send)\([^)]*\b[Aa]utopilot\b", _wtxt.replace("/api/autopilot", "")),
   "nothing sent to him calls the agent 'Autopilot' (a Microsoft product) - it is Electronic")

# ====================================================== 45. START DATE = NOTICE PERIOD, candidate.md ON JOB SCOUT (2026-12-14)
# His words: "start date should be asked for other users ... some people have notice of 2 weeks, some one month, some 3
# months ... candidate.md needs to be in Job Scout's Download Logs buttons".
import standing as _ST45  # noqa: E402
_d45 = tempfile.mkdtemp(); _p45 = os.path.join(_d45, "candidate.md")
open(_p45, "w", encoding="utf-8").write('## logistics\n- notice_period: "3 months"   # her words\n')
ck(_ST45.profile_notice(_p45) == "3 months" and _ST45.notice_days(_ST45.profile_notice(_p45)) == 90,
   "a pool user's notice period is read from HER candidate.md (comment and quotes stripped) -> 90 days")
_ag45 = open(os.path.join(ROOT, "agent", "agent.py"), encoding="utf-8").read()
_es45 = open(os.path.join(ROOT, "agent", "flows", "escalate.py"), encoding="utf-8").read()
ck("_ST.start_date()" in _ag45 and "_ST.start_date()" in _es45,
   "ONE HOME: the engine prompt and the escalation both take the start date from standing.start_date (notice-based)")
_sc45 = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
_mn45 = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
# 2026-12-15: every other user's candidate.md now comes through THEIR log buttons (/api/autopilot/logs/candidate ->
# autopilot.read_user_log -> profiles.render_candidate_md), the same render /api/profile/candidate.md serves.
ck('["candidate", "candidate.md"' in _sc45 and "candidate" in ap.USER_LOG_KINDS and '"candidate"' in _sc45.split("const USER_LOG_KINDS", 1)[1][:200]
   and "candidate" in ap.LOG_KINDS and "candidate" in w.UPLOAD_KINDS and w._LOG_PATH["candidate"]() == w.PROFILE
   and 'filename="candidate-%s.md"' in _mn45,
   "Job Scout: his candidate.md (the file the twin uses) is a download button; every other user downloads THEIR profile")

# ====================================================== 46. THE ENDLESS LIVE-BROWSER WAIT, INDEED APPLY, FRENCH (2026-12-14)
# MEASURED on the twin (Latest logs): 17:34:59 READY FOR YOU for "Technical Project Manager - 87seconds Group";
# its trakstar 'Apply' went to ?apply_with_indeed=true -> secure.indeed.com/auth, the engine typed his e-mail
# into Indeed's sign-in; then handoff() counted "waiting for you in the live browser (44 min left)" every 20 s,
# kept counting after 17:43:37 "campaign stopped by him", and the Del Oro job he handed off sat "Queued" behind
# it. 16:54 the FRENCH Tomco job ("Consultant Confirmé - Chef de projet Numérique F/H") was handed off and
# refilled: the language veto ran only in qualify, and its page was a 662-char WAF stub.
os.environ["JHW_PROFILE"] = os.path.join(ROOT, "agent", "userdata", "candidate.md")   # HIS file: French = None
ck(w.HANDOFF_WAIT_S <= 15 * 60, "the live-browser wait is 15 min at most (was 45)", w.HANDOFF_WAIT_S)
_saved46 = (w.report, w.tell, w.place_documents, w.graph, w.control, w.publish_current, w.clear_current)


def _ho46(stops, title="PM", run_res=("needs_human", "filled")):
    reps, tells, runs = [], [], []
    it = iter(stops)
    w.report = lambda item, state="working", stage="", why="", **k: reps.append((state, why, k.get("line", ""))) or next(it, {"ok": True, "go": True, "stop": ""})
    w.tell = lambda x: tells.append(x)
    w.place_documents = lambda i, f: True
    w.graph = lambda: type("G", (), {"get_state": lambda self, cfg: None})()
    w.control = lambda: ""
    w.publish_current, w.clear_current = (lambda i, l: None), (lambda: None)
    try:
        res = w.handoff({"id": "it-46", "url": "https://deloro.breezy.hr/p/1", "title": title, "company": "Co"},
                        wait_s=60, sleep=lambda s: None, pages=lambda: [], resume=lambda i: {"ok": False, "why": "none"},
                        run=lambda job: runs.append(job["url"]) or run_res)
    finally:
        (w.report, w.tell, w.place_documents, w.graph, w.control, w.publish_current, w.clear_current) = _saved46
    return res, reps, tells, runs


_last = lambda reps: [r for r in reps if r[0] != "working"]  # noqa: E731
for _stop, _txt in [("handoff:superseded", "you handed off another job"), ("stopped", "you stopped the search"),
                    ("handoff:gave_up", "Stop waiting"), ("skipped", "you skipped it")]:
    _r46, _reps46, _, _ = _ho46([{"ok": True}, {"ok": True}, {"ok": True, "go": False, "stop": _stop}])
    ck(_r46[0] == "needs_human" and _txt in _r46[1] and sum(1 for r in _reps46 if "waiting for you" in r[2]) == 1,
       "the wait ENDS at the next read when the server says %r - and says why (%s)" % (_stop, _txt), (_r46, len(_reps46)))
_r46, _reps46, _, _ = _ho46([{"ok": True}, {"ok": True}, {"ok": False, "why": "this worker does not hold the item"}])
ck(_r46[0] == "needs_human" and "no longer this worker" in _r46[1], "a job the server took away ends the wait", _r46)
w.control = lambda: "skip"
try:
    _saved_c = w.control
    _ctl46 = []
    def _ho_ctl():
        reps = []
        w.report = lambda item, state="working", stage="", why="", **k: reps.append(state) or {"ok": True, "go": True, "stop": ""}
        w.tell, w.place_documents = (lambda x: None), (lambda i, f: True)
        w.graph = lambda: type("G", (), {"get_state": lambda self, cfg: None})()
        w.publish_current, w.clear_current = (lambda i, l: None), (lambda: None)
        return w.handoff({"id": "it-46b", "url": "https://x.example/1", "title": "PM", "company": "Co"}, wait_s=60,
                         sleep=lambda s: None, pages=lambda: [], resume=lambda i: {"ok": False, "why": "none"},
                         run=lambda job: ("needs_human", "filled"))
    _rc46 = _ho_ctl()
finally:
    (w.report, w.tell, w.place_documents, w.graph, w.control, w.publish_current, w.clear_current) = _saved46
ck(_rc46[0] == "needs_human" and "Telegram" in _rc46[1], "'next'/'stop' typed on Telegram ends the wait too", _rc46)
_r46, _reps46, _t46, _run46 = _ho46([], title="Consultant Confirmé - Chef de projet Numérique F/H")
ck(_r46[0] == "rejected" and not _run46 and not any("waiting for you" in r[2] for r in _reps46),
   "his Tomco job: a FRENCH title handed off is rejected by his rule - never refilled, never waited on", (_r46, _run46))
_r46, _reps46, _t46, _run46 = _ho46([], run_res=("board_only", "Skipped: x sends applicants to secure.indeed.com to sign in"))
ck(_r46[0] == "board_only" and not any("waiting for you" in r[2] for r in _reps46) and ("hold", ) == _last(_reps46)[-1][:1],
   "an employer page that sends him to Indeed's sign-in is parked as board-only - the live browser is not held", (_r46, _last(_reps46)))
_ln46 = '{"evt": "driver_step", "step": 7, "action": "click", "i": 6, "label": "x", "url": "https://secure.indeed.com/auth?continue=https%3A%2F%2Fsmartapply.indeed.com"}'
ck(w.board_redirect(_ln46, "https://87secondsgroup.hire.trakstar.com/jobs/fk0z4hl/") == "secure.indeed.com"
   and w.board_redirect("[llm_driver] ATS = 'indeed', employer = 'beta' - knowledge: 0", "https://87secondsgroup.hire.trakstar.com/jobs/x") == "indeed.com"
   and w.board_redirect('[llm_driver] navigated to https://87secondsgroup.hire.trakstar.com/jobs/fk0z4hl/', "https://87secondsgroup.hire.trakstar.com/jobs/fk0z4hl/") == ""
   and w.board_redirect("[llm_driver] -> ok https://secure.indeed.com/x", "https://a.b/c") == "",
   "the engine landing on a BOARD's sign-in (his 87seconds line) is recognised; the employer's own page and a non-navigation line are not")
_eng46 = os.path.join(_TMP, "indeed_engine.py")
with open(_eng46, "w") as fh:
    fh.write("import time\nprint('[llm_driver] navigated to https://87secondsgroup.hire.trakstar.com/jobs/fk0z4hl/', flush=True)\n"
             "print(%r, flush=True)\ntime.sleep(60)\n" % _ln46)
_sv46 = (w.AGENT, w.STALL_S, w.report, w.call, w.control)
w.AGENT, w.STALL_S = _eng46, 120
w.report, w.control = (lambda *a, **k: {"ok": True, "go": True, "stop": ""}), (lambda: "")
w.call = lambda *a, **k: {}
_t46 = time.time()
try:
    _ra46 = w.__dict__["_apply_real"]({"id": "it-46c", "url": "https://87secondsgroup.hire.trakstar.com/jobs/fk0z4hl/", "title": "TPM", "company": "87seconds Group"})
finally:
    w.AGENT, w.STALL_S, w.report, w.call, w.control = _sv46
ck(_ra46[0] == "board_only" and "never signs in to a job board" in _ra46[1] and time.time() - _t46 < 30,
   "RUN: the engine is stopped within seconds of reaching Indeed's sign-in and the job is board-only", (_ra46, round(time.time() - _t46, 1)))

# ====================================================== 47. REJECT A JOB FROM TELEGRAM (2026-12-14)
# MEASURED: 17:34:06 "this job should be rejected its in French" -> "Passed to the apply engine" (his reject
# became form guidance); 16:57:05 "This is French job what we doing with French jobs?" -> the chat model said
# "I fill it in French". Both must SKIP the job; a NAMED job goes to jobhw.org's skip-by-text.
import standing as _ST47  # noqa: E402
_sv47 = (_JB._send, _JB._control, _JB._current, _ST47.RULES_FILE)
_rf47 = os.path.join(_TMP, "rules47.json")


def _rej47(text, cur=None, api=None):
    sent, ctl, posted = [], [], []
    _JB._send, _JB._control = (lambda x: sent.append(x)), (lambda a: ctl.append(a))
    _JB._current = lambda: (cur or {})
    _ST47.RULES_FILE = _rf47
    try:
        h = _JB._reject(text, post=lambda b: posted.append(b) or (api or {}))
    finally:
        _JB._send, _JB._control, _JB._current, _ST47.RULES_FILE = _sv47
    return h, sent, ctl, posted


_cur47 = {"title": "Technical Project Manager", "company": "87seconds Group", "ts": time.time()}
# DOCTRINE REWRITTEN 2026-12-14 (his words: "I choose reject and its skipping jobs - I need to reclassify them as
# rejected ... ask me the reason and I can write: French jobs"). Was: a reject SKIPPED via skip-by-text. Now a
# reject goes to jobhw.org's reject-by-text (the SAME implementation the web chat uses) and reclassifies the job
# with HIS reason; the bot only says what the server reports it did.
_REJ47 = {"matched": [{"id": "it-87", "title": "Technical Project Manager", "company": "87seconds Group", "state": "hold"}],
          "rejected": ["it-87"], "needs_reason": False, "reason": "French jobs", "rule_saved": ["french"], "vetoable": []}
_h, _s, _c, _p = _rej47("this job should be rejected its in French", cur=_cur47, api=_REJ47)
ck(_h and _c == ["skip"] and _p == [{"text": "Technical Project Manager - 87seconds Group", "reason": "French jobs"}]
   and "french" in _ST47.load_rules(_rf47).get("avoid_languages", []) and any("Rejected: Technical Project Manager" in x for x in _s),
   "'this job should be rejected its in French' REJECTS the job on screen (named exactly, reason 'French jobs'), stops it, stores the rule", (_s, _c, _p))
_h, _s, _c, _p = _rej47("This is French job what we doing with French jobs?", cur=_cur47, api=_REJ47)
ck(_h and _c == ["skip"] and _p and _p[0].get("reason") == "French jobs",
   "'This is French job what we doing with French jobs?' rejects it with the reason - the chat model never answers 'I fill it in French'", _s)
_h, _s, _c, _p = _rej47("Please communicate back that 87 seconds technical project manager should be rejected",
                        api={"matched": _REJ47["matched"], "rejected": [], "needs_reason": True, "why": "why reject it?"})
ck(_h and _p == [{"text": "87 seconds technical project manager"}] and any("Why?" in x for x in _s)
   and not any("Rejected:" in x for x in _s) and _JB._PENDING.get("kind") == "reason" and _JB._PENDING.get("ids") == ["it-87"],
   "a NAMED job with no reason: jobhw.org gets just the naming words, and he is ASKED why - nothing claimed", (_p, _s))
_sent47, _posted47 = [], []
_JB._send = lambda x: _sent47.append(x)
try:
    _hit47 = _JB._pending_reject("French jobs", post=lambda b: _posted47.append(b) or dict(_REJ47, vetoable=[
        {"id": "it-sii", "title": "Chef de projet (F/H)", "company": "Groupe SII"}]))
    _bulk47 = dict(_JB._PENDING)
    _hit47b = _JB._pending_reject("yes", post=lambda b: _posted47.append(b) or {"rejected": ["it-sii"], "matched": [{"id": "it-sii"}]})
finally:
    _JB._send = _sv47[0]
ck(_hit47 and _posted47[0] == {"ids": ["it-87"], "reason": "French jobs"} and any("Saved as a rule" in x for x in _sent47)
   and _bulk47.get("kind") == "bulk" and _bulk47.get("ids") == ["it-sii"],
   "his NEXT message is the reason; a language reason is reported as a saved rule and the other French jobs are OFFERED", (_posted47, _sent47))
ck(_hit47b and _posted47[1] == {"ids": ["it-sii"], "reason": "French jobs"} and any("1 more job(s) rejected" in x for x in _sent47)
   and not _JB._PENDING, "only his 'yes' rejects the offered jobs - with the same reason", (_posted47, _sent47))
_h, _s, _c, _p = _rej47("skip the Del Oro job", api={"matched": [{"id": "a", "title": "CRM PM", "company": "Del Oro"},
                                                               {"id": "b", "title": "PM", "company": "Del Oro"}], "rejected": [], "why": "2 matches"})
ck(_h and any("Which one?" in x and "1. CRM PM - Del Oro" in x for x in _s) and not any("Rejected:" in x for x in _s),
   "two matches: he is asked which, and NOTHING is claimed rejected", _s)
_h, _s, _c, _p = _rej47("reject acme corp", api={"matched": [], "rejected": [], "why": ""})
ck(_h and any("Nothing was rejected" in x for x in _s) and not any("Rejected:" in x for x in _s), "no match: said so, never claimed", _s)
for _keep in ["Decline to self-identify", "Not interested in relocation", "skip this question please", "next",
              "never apply to French jobs I do not speak French", "My notice period is 2 weeks"]:
    ck(not _rej47(_keep, cur=_cur47)[0], "not a reject (goes to its own handler): %r" % _keep)
_bsrc47 = open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read()
_mn47 = _bsrc47.split("def main()", 1)[1]
_pos47 = [_mn47.find(x) for x in ("and _pending_reject(t)", "_control_word(t)", "and _reject(t)", "_standing_rule(t)", "_answer_ask(t)", "_to_agent(t)")]
ck(-1 not in _pos47 and _pos47 == sorted(_pos47),
   "WIRED: his answer to 'why reject it?' comes first, then the bare commands, then a reject - all BEFORE an open question or the form agent can swallow it")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
