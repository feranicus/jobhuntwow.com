"""'MODELS UNAVAILABLE' WAS THE BUDGET GATE (2026-12-15, his test account user2@example.org: 41 of 92 jobs held
'Models unavailable', 'Models down'). Measured from its own LLM log: 161 calls, every one ok, none after 10:42:43.
Electronic qualifying ~3 calls per job hit the per-user CHAT cap (120 calls/hour) after nine minutes; every later
call was refused BEFORE it reached a model, and the page blamed the models.
Proven by behaviour: the lane, the caps, the verdict's words, the hold that retries itself, and the worker that no
longer races a recycled Chrome or burns its queue on a deploy's 502."""
import asyncio
import json
import os
import sys
import tempfile
import time
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "agent"))
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
_TMP = tempfile.mkdtemp()
os.environ.update(EXTRA_ADMIN_EMAILS="owner@example.org,admin@example.org", JHW_AUTOPILOT_IDENTITIES="owner@example.org,proxy:165.245.244.174")   # invented accounts
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_METER_DB": os.path.join(_TMP, "meter.sqlite"), "JHW_TRACKER_DB": os.path.join(_TMP, "t.sqlite"),
                   "ALERTS_ENABLED": "0", "AUTOPILOT_USERS": "owner@example.org", "AUTOPILOT_POOL": "1",
                   "JHW_EGRESS_LOOKUP": "0", "JHW_INTENTS": "0"})
FAILS = []


def ck(cond, label, detail=""):
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", label, ("   " + str(detail)[:200]) if detail != "" else ""), flush=True)
    if not cond:
        FAILS.append(label)


from app import llm_meter as M, qualify as Q, autopilot as ap  # noqa: E402

U = "user2@example.org"
print("\n[1] the lane decides the allowance; nothing a user sends can set it")
M.set_current_user(U)
ck(M.current_lane() == "" and M.caps_for(U) == (M.USER_DAILY_USD, M.USER_CALLS_PER_HOUR),
   "a signed-in request (the chat) keeps the stranger-facing caps", M.caps_for(U))
M.set_current_user(U, lane="electronic")
ck(M.caps_for(U) == (M.ELECTRONIC_DAILY_USD, M.ELECTRONIC_CALLS_PER_HOUR) and M.ELECTRONIC_CALLS_PER_HOUR >= 300,
   "Electronic's work for him (worker/slot token) gets its own allowance", M.caps_for(U))
M.set_current_user(U, lane="anything-else")
ck(M.current_lane() == "", "an unknown lane is no lane")
ck(M.caps_for("owner@example.org", lane="") == (20.0, M.AUTOPILOT_CALLS_PER_HOUR), "his account has the $20 he set on 28 Dec")
ck((M.ELECTRONIC_DAILY_USD, M.ELECTRONIC_CALLS_PER_HOUR) == (5.0, 450) and M.ELECTRONIC_CALLS_PER_HOUR >= 374,
   "his order: $5/day per pool user; 450/hour covers his measured peak hour (374 calls)", (M.ELECTRONIC_DAILY_USD, M.ELECTRONIC_CALLS_PER_HOUR))
ck(M.DAILY_USD >= M.AUTOPILOT_DAILY_USD + 2 * M.ELECTRONIC_DAILY_USD
   and M.CALLS_PER_HOUR >= M.AUTOPILOT_CALLS_PER_HOUR + 2 * M.ELECTRONIC_CALLS_PER_HOUR,
   "the service-wide ceiling fits his run AND both pool slots at full allowance at once", (M.DAILY_USD, M.CALLS_PER_HOUR))

print("\n[2] HIS NUMBERS: 125 ok calls this hour - the chat cap refuses, Electronic's lane does not")
for i in range(125):
    M.record("llm.complete", "deepseek-v4.1-flash-1214", {"prompt_tokens": 4000, "completion_tokens": 40}, ms=900, user=U)
M.set_current_user(U)
ok_chat, why_chat = M.allow(U, model="deepseek-v4.1-flash-1214")
M.set_current_user(U, lane="electronic")
ok_el, why_el = M.allow(U, model="deepseek-v4.1-flash-1214")
ck(not ok_chat and "JHW_USER_CALLS_PER_HOUR" in why_chat, "the chat lane is refused at 120/hour (what happened to his 92 jobs)", why_chat)
ck(ok_el, "the electronic lane carries on", why_el)

print("\n[3] the verdict names the wall it hit")


def run(ask):
    return asyncio.new_event_loop().run_until_complete(
        Q.qualify("Senior IT Project Manager", "Acme", "cloud migration network security " * 40, "his profile",
                  ask=ask, jev_vote=None))


async def refused(role, msgs):
    raise M.BudgetExceeded("this account has made 120 model calls in the last hour")


async def down(role, msgs):
    raise RuntimeError("upstream 503")
r1, r2 = run(refused), run(down)
ck(r1["verdict"] == "hold" and r1["why"] == Q.ALLOWANCE_HOLD, "budget refusals -> 'AI allowance reached', never 'Models unavailable'", r1["why"])
ck(r2["verdict"] == "hold" and r2["why"].startswith("Models unavailable"), "real model failures still say so", r2["why"])

ck(ap.result_of("hold", Q.ALLOWANCE_HOLD)["short"] == "Allowance - retries", "Job Scout's Result says 'Allowance - retries', not 'Models down'",
   ap.result_of("hold", Q.ALLOWANCE_HOLD))

print("\n[4] a hold about OUR capacity retries itself; one about the job does not")
ap.start(U, [{"url": "https://x.example/%d" % i, "role": "IT PM %d" % i, "company": "C"} for i in range(4)])
with ap._lock, ap._con() as c:
    ids = [r["id"] for r in c.execute("SELECT id FROM items WHERE owner=? ORDER BY created, id", (U,))]
    old = int(time.time()) - ap.RETRY_HOLD_S - 5
    for iid, why, ts in ((ids[0], Q.ALLOWANCE_HOLD, old), (ids[1], "Models unavailable - will retry", old),
                         (ids[2], "Waiting for 2 answer(s) from you on Telegram", old), (ids[3], Q.ALLOWANCE_HOLD, int(time.time()))):
        c.execute("UPDATE items SET state='hold', why=?, updated=? WHERE id=?", (why, ts, iid))
ap.claim("slot1:twin", owners=[U])
with ap._lock, ap._con() as c:
    st = {r["id"]: r["state"] for r in c.execute("SELECT id, state FROM items WHERE owner=?", (U,))}
ck(st[ids[0]] in ("queued", "working") and st[ids[1]] in ("queued", "working"),
   "allowance and model-outage holds older than RETRY_HOLD_S go back in the queue by themselves", st)
ck(st[ids[2]] == "hold" and st[ids[3]] == "hold", "a hold waiting for HIS answer, and a fresh one, stay put", (st[ids[2]], st[ids[3]]))
ap.claim("slot1:twin", owners=["someone-else@example.org"])

print("\n[5] WIRED: every door Electronic works through sets the lane; the chat's door never does")
import re  # noqa: E402


def code(path):
    s = open(os.path.join(ROOT, path), encoding="utf-8").read()
    return "\n".join(ln.split("#", 1)[0] for ln in s.splitlines())
mn, px, au = code("backend/app/main.py"), code("backend/app/proxy.py"), code("backend/app/auth.py")
q_ep = mn.split('@app.post("/api/autopilot/worker/qualify")', 1)[1].split("@app.", 1)[0]
t_ep = mn.split('@app.post("/api/autopilot/worker/tailor")', 1)[1].split("@app.", 1)[0]
ck('lane="electronic"' in q_ep and "Depends(require_worker)" in q_ep, "qualify: worker token -> electronic lane")
ck('lane="electronic"' in t_ep and "Depends(require_worker)" in t_ep, "tailor: worker token -> electronic lane")
ck(px.count('lane="" if str(who).startswith("proxy:") else "electronic"') == 2, "the proxy and Jev's door: a SLOT token -> electronic lane, his agent's stays his")
ck("lane=" not in au.split("def require_user", 1)[1][:1500], "require_user (every signed-in request) never sets a lane")

print("\n[6] the worker: a recycled Chrome is waited for; a deploy's 502 is waited out")
import autopilot_worker as W  # noqa: E402
calls = []


class _R:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b"{}"


def flaky(n_fail):
    def op(url, timeout=5):
        calls.append(url)
        if len(calls) <= n_fail:
            raise OSError("ECONNREFUSED")
        return _R()
    return op
t = [0.0]
ck(W.wait_cdp(30, opener=flaky(3), sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0]) and len(calls) == 4,
   "wait_cdp polls until Chrome answers (3 refusals, then up)", len(calls))
calls.clear(); t[0] = 0.0
ck(not W.wait_cdp(5, opener=flaky(99), sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0]),
   "...and gives up after its timeout, saying so")
src = code("agent/autopilot_worker.py")
rb = src.split("def reset_browser", 1)[1].split("\ndef ", 1)[0]
ck("wait_cdp" in rb and rb.index("Browser.close") < rb.index("wait_cdp"), "reset_browser waits for the new Chrome AFTER closing the old one")
e502 = urllib.error.HTTPError("https://jobhw.org/x", 502, "Bad Gateway", {}, None)
e404 = urllib.error.HTTPError("https://jobhw.org/x", 404, "nf", {}, None)
ck(W.site_down(e502) and not W.site_down(e404) and not W.site_down(RuntimeError("x")), "only jobhw.org's own 5xx means 'the site is down'")
calls.clear(); t[0] = 0.0
ck(W.wait_site(240, opener=flaky(2), sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0]) and calls[-1].endswith("/api/health"),
   "wait_site waits for /api/health before the next claim", calls[-1:])
lp = src.split("def loop()", 1)[1]
ck("if site_down(e):" in lp and lp.index("if site_down(e):") > lp.index("[ERR] job failed"), "WIRED: a failed job on a 5xx waits for the site")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
