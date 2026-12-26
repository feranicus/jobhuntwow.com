"""KEPT BROWSER SESSIONS AND THE CANARY (25 Dec 2026), and his files are read before he is asked. Offline, no browser: what the
code decides is run here; whether it lifts the confirmed applications is what `python ship.py --canary 30` measures on real jobs.
There is no solver for a human check and nothing that hides the automation, and no test here may start to ask for one."""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_keep_")
os.environ.update(JHW_OUT=TMP, JHW_OUT_DIR=TMP, JHW_ASK_DIR=os.path.join(TMP, "asks"), JHW_HOME_PROXY="http://bridge:1055", JHW_PROFILE=os.path.join(TMP, "ud", "candidate.md"),
                  JHW_EGRESS_LOOKUP="0", DATA_DIR=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"))
for k in ("JHW_SLOT", "JHW_PERSISTENT_PROFILE", "JHW_KEEP_DIR", "TELEGRAM_BOT_TOKEN"):
    os.environ.pop(k, None)
os.makedirs(os.path.join(TMP, "ud"))
os.makedirs(os.path.join(TMP, "asks"))
sys.path[:0] = [ROOT, os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent")]
import autopilot_worker as w  # noqa: E402
import canary as C  # noqa: E402
import docstore as D  # noqa: E402
import learned_sync as L  # noqa: E402
import session_keep as S  # noqa: E402
import snapshot as SN  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,))[:240] if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


def cookie(name, expires=-1, value="v", domain=".acme.example"):
    return {"name": name, "value": value, "domain": domain, "path": "/", "expires": expires}


print("[1] one folder per person and country")
de, why = S.profile(TMP, "main", "DE", "Chrome/143")
il, _ = S.profile(TMP, "main", "il")
s1, _ = S.profile(TMP, "slot1", "DE")
ck(len({de, il, s1}) == 3 and all(os.path.isdir(x) for x in (de, il, s1)), "another person or another country is another folder", (de, il, s1))
os.replace(os.path.join(il, S.META), os.path.join(de, S.META))
ck(S.profile(TMP, "main", "DE") == ("", "this folder belongs to main in IL"), "a folder made in another country is REFUSED")
shutil.rmtree(de)
de, _ = S.profile(TMP, "main", "DE")
ck(S.profile(TMP, "main", "")[0] == "" and S.profile(TMP, "main", "Germany")[0] == "", "no measured country, no folder: never bound to a guess")

print("[2] saving and putting back")
now = time.time()
ck(S.store(de, {"cookies": [cookie("sid"), cookie("old", now - 5), cookie("keep", now + 9e5)], "origins": [{"origin": "https://a", "localStorage": [], "indexedDB": [{"name": "db"}]}]}) == 3, "cookies and storage are saved")
S.store(de, {"cookies": [cookie("sid", value="v2")], "origins": []})
st = S.load(de)
ck({c["name"]: c["value"] for c in st["cookies"]} == {"sid": "v2", "keep": "v"} and st["origins"][0]["indexedDB"], "the newer value wins, the unseen stays, the expired goes", st)
ck(os.name == "nt" or os.stat(os.path.join(de, S.STATE)).st_mode & 0o777 == 0o600, "the file is private")
ck(S.load(de, now + 8 * 86400) == {}, "after a week it is not used")
ck([c["name"] for c in S.lost(st, [])] == ["sid"] and S.lost(st, [cookie("sid", value="live")]) == [], "only what a restart dropped comes back; a cookie the browser holds is never overwritten")
with open(os.path.join(s1, S.STATE), "w", encoding="utf-8") as fh:
    fh.write("{broken")
ck(S.load(s1) == {} and S.context_args(s1) == {} and S.context_args("") == {}, "a broken file is no session, not a crash")


class Live:
    def __init__(self, cookies):
        self.jar, self.added = cookies, []
        self.contexts = [self]

    def cookies(self):
        return self.jar

    def add_cookies(self, c):
        self.added += c

    def storage_state(self, indexed_db=False):
        assert indexed_db
        return {"cookies": self.jar, "origins": []}


b = Live([])
ck(S.restore_live("x", de, connect=lambda c: b) == 1 and b.added[0]["value"] == "v2", "after a restart of Chrome the live window gets its session cookie back")
ck(S.save_live("x", s1, connect=lambda c: Live([cookie("new")])) == 1 and S.save_live("x", "", connect=lambda c: 1 / 0) == 0 and S.save_live("x", de, connect=lambda c: 1 / 0) == 0,
   "the live window is saved after a job; a dead browser costs nothing")


class Ctx:
    n = 0

    async def storage_state(self, indexed_db=False):
        Ctx.n += 1
        return {"cookies": [cookie("private")], "origins": []}


async def window():
    t = S.autosave(Ctx(), s1, every=0.01)
    await asyncio.sleep(0.08)
    t.cancel()
    return S.autosave(Ctx(), "")


ck(asyncio.run(window()) is None and Ctx.n >= 2 and any(c["name"] == "private" for c in S.load(s1)["cookies"]), "the private window saves itself while the job runs; without a folder nothing runs")
src = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck(src.index("await _keep_last()\n        if browser:") > 0 and "**_SK.context_args(_kd))" in src, "wired: it opens with the last session and saves it before it closes")
tidy = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read().split("def tidy_tabs", 1)[1].split("\ndef ", 1)[0]
ck("clear_cookies" not in tidy and "about:blank" in tidy, "tidying the tabs never touches a cookie")

print("[3] a wizard's step (sessionStorage) comes back in its own origin only")


class Page:
    def __init__(self, origin):
        self.origin, self.url, self.gone, self.set = origin, origin + "/apply", 0, []

    def goto(self, u, **k):
        self.gone += 1

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, js, a=None):
        if "sessionStorage.setItem" in js:
            if a["origin"] != self.origin:
                return False
            self.set.append(a["items"])
            return True
        return {}


def back(origin):
    pg = Page(origin)
    d = tempfile.mkdtemp(dir=TMP)
    SN.write_session({"cookies": [], "origins": [], "tab": {"origin": "https://jobs.acme.example", "items": {"step": "3"}}}, "https://jobs.acme.example/apply", d)
    ctx = types.SimpleNamespace(add_cookies=lambda c: None, new_page=lambda: pg)
    r = SN.restore("x", {"url": "https://jobs.acme.example/apply", "dir": d}, connect=lambda c: types.SimpleNamespace(contexts=[ctx]))
    return r["ok"], pg.set, pg.gone


ck(back("https://jobs.acme.example") == (True, [{"step": "3"}], 2), "his half-filled form opens at its step", back("https://jobs.acme.example"))
ck(back("https://login.other.example") == (True, [], 1), "a page that led somewhere else gets nothing")

print("[4] the switch: off by default, one command on, one command off")
ck(C.on(TMP) is False and w.live_files("DE") == {"chrome_profile": "", "chrome_tz": ""} and w.keep_start(False) == ("baseline", ""), "nothing changes until it is switched on")
IT = {"id": "j", "url": "https://jobs.ashbyhq.com/acme/1", "title": "PM", "company": "Acme"}
said = []
print_ = lambda *a: None  # noqa: E731
import contextlib  # noqa: E402
import io  # noqa: E402


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as o:
        r = fn(*a, **k)
    return r, o.getvalue()


ck(quiet(C.main, ["start", "2"], TMP)[0] == 0 and C.on(TMP), "start 2")
ck(quiet(C.main, ["start", "9999"], TMP)[0] == 2, "a canary has a size")
w._COUNTRY[False] = ("DE", time.time())
w._COUNTRY[True] = ("IL", time.time())
ck(w.live_files("DE") == {"chrome_profile": "", "chrome_tz": "Europe/Berlin"}, "the profile of today stays the profile of the country it is first used in")
ck(w.live_files("IL") == {"chrome_profile": "country-il", "chrome_tz": "Asia/Jerusalem"} and w.live_files("US")["chrome_tz"] == "", "in another country Chrome gets a folder of its own, and his clock there")
ck(w.live_files("") == {}, "not measured: nothing is changed")
real = w.urllib.request.urlopen
w.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError("no browser"))
arm, d = w.keep_start(True)
ck(arm == "canary" and d.endswith("candidate_main_IL") and w.keep_start(False)[1].endswith("candidate_main_DE"), "a job through his PC and one from the server do not share a folder", d)
w._COUNTRY.clear()
ck(w.keep_start(False) == ("baseline", ""), "no country: the job runs as before and counts as before")
w.urllib.request.urlopen = real
ck(w.country(False, fetch=lambda h: "ip=1\nloc=DE\ntls=x\n") == "DE" and w._COUNTRY[False][0] == "DE", "the country is read from what a site sees")
ck(w.country(True, fetch=lambda h: "<html>") == "" and w.country(True, fetch=lambda h: 1 / 0) == "", "...and is empty when it cannot be read")
closed = []
w._COUNTRY[False] = ("DE", time.time())
ck(w.apply_chrome_route(close=lambda: closed.append(1)) == "restarted" and w.apply_chrome_route(close=lambda: closed.append(1)) == "unchanged" and closed == [1], "Chrome restarts once for a change, not for every job")
C.record(dict(IT, id="a"), "applied", "", "step 3/40\nstep 9/40", 100, "canary", TMP)
C.record(dict(IT, id="b"), "infra", "tunnel", "", 5, "canary", TMP)
ck(C.on(TMP) and C.finish(TMP) == "", "our own fault does not use up a canary job")
C.record(dict(IT, id="b"), "captcha", "", "", 50, "canary", TMP)
ck(not C.on(TMP), "after 2 jobs the next one runs the old way, by itself")
rep = C.finish(TMP)
ck("2 of 2 jobs" in rep and C.finish(TMP) == "", "the report comes once", rep)
ck(w.apply_chrome_route(close=lambda: closed.append(1)) == "restarted" and open(os.path.join(TMP, "route", "chrome_tz")).read() == "", "...and Chrome goes back to its old start")
quiet(C.main, ["start", "30"], TMP)
quiet(C.main, ["off"], TMP)
ck(not C.on(TMP), "off means off")
for v, want in (("1", True), ("0", False)):
    os.environ["JHW_PERSISTENT_PROFILE"] = v
    quiet(C.main, ["start", "30"], TMP)
    ck(C.on(TMP) is want, "JHW_PERSISTENT_PROFILE=%s beats the canary" % v)
del os.environ["JHW_PERSISTENT_PROFILE"]

print("[5] the numbers")
ck(abs(C.chance(3, 4, 1, 4) - 0.4857) < 0.001 and C.chance(0, 0, 1, 5) == 1.0 and abs(C.chance(18, 30, 6, 30) - 0.0031) < 0.0005, "Fisher's exact test", C.chance(18, 30, 6, 30))


def js(n, ok, check=0, infra=0):
    return [{"ts": i, "ats": "ashby" if i % 2 else "lever", "tries": 1, "applied": i < ok, "check": i < check, "infra": infra, "steps": 10, "secs": None, "ticks": []} for i in range(n)]


for base, can, word in (((30, 6), (30, 18), "BETTER"), ((30, 18), (30, 6), "WORSE"), ((30, 6), (30, 9), "NOT PROVEN"), ((30, 0), (10, 10), "NOT ENOUGH")):
    ck(C.compare(js(*base), js(*can))["verdict"].startswith(word), "%s of %s against %s of %s: %s" % (can[1], can[0], base[1], base[0], word))
two = C.jobs([{"ts": 1, "item": "x", "url": "u", "ats": "ashby", "state": "captcha", "check": True, "steps": 5, "secs": 60, "tick_s": 40}, {"ts": 2, "item": "x", "url": "u", "ats": "ashby", "state": "applied", "steps": 7, "secs": 30}])
ck(len(two) == 1 and two[0]["applied"] and two[0]["check"] and two[0]["steps"] == 12 and two[0]["secs"] == 90 and two[0]["ticks"] == [40], "two tries of one job are one job", two)
LOG = """
===== 2026-12-24 18:00:00  PM - Acme
===== https://jobs.lever.co/acme/1
step 1/40 fill
step 14/40 click
[OK] Application SUBMITTED
===== exit 0

===== 2026-12-24 18:20:00  PM - Beta
===== https://apply.workable.com/beta/j/2
x
===== exit -9  STOPPED: Waiting for your tick: apply.workable.com shows a human check - press Start to resume it

===== 2026-12-24 18:30:00  PM - Gamma
===== https://boards.greenhouse.io/gamma/3
net::ERR_TUNNEL_CONNECTION_FAILED
===== exit 1
"""
old = C.from_engine_log(LOG)
ck([(r["ats"], r["state"], r["steps"], r["secs"]) for r in old] == [("lever", "applied", 14, None), ("workable", "captcha", 0, None), ("greenhouse", "infra", 0, None)], "the jobs before today are read from the old log; their time is unknown, not zero", old)
o2 = tempfile.mkdtemp(dir=TMP)
os.makedirs(os.path.join(o2, "logs"))
with open(os.path.join(o2, "logs", "engine.log"), "w", encoding="utf-8") as fh:
    fh.write(LOG)
rep = C.report(o2)
ck("1 of 2 (50%)" in rep and "not measured" in rep and "NOT ENOUGH" in rep, "the report counts them", rep)

print("[6] a run leaves its line")


class P:
    returncode, pid = 0, 1

    def __init__(self, cmd, **k):
        P.env = k["env"]
        self.stdout = iter(["step 4/40 fill\n", "[WARN] BLOCKED: captcha cannot be solved here\n", "[OK] email set\n", "Application SUBMITTED\n"])
        self.t = time.time()

    def poll(self):
        return 0 if time.time() - self.t > 0.3 else None

    def wait(self, timeout=0):
        return 0


# FOR THE WORKER ONLY: set on the subprocess module itself it also caught Playwright's own start, once the gate had a Playwright (26 Dec, the ship of 09:57)
keepers = (w.subprocess, w.report, w.call_quiet, w.control, w.time.sleep)
only_here = types.ModuleType("subprocess")
only_here.__dict__.update(w.subprocess.__dict__, Popen=P)
w.subprocess, w.report, w.call_quiet, w.control = only_here, lambda *a, **k: {}, lambda *a, **k: {}, lambda: ""
real_sleep = time.sleep
w.time.sleep = lambda s: real_sleep(0.1)
try:
    n = len(C.rows(TMP))
    res = w.apply(dict(IT, id="run-1"))
    live = P.env.get("JHW_KEEP_DIR")
    w._ROUTE["mode"] = "home"
    w._COUNTRY[True] = ("IL", time.time())
    w.apply(dict(IT, id="run-2"))
    private = P.env.get("JHW_KEEP_DIR")
    quiet(C.main, ["off"], TMP)
    w.apply(dict(IT, id="run-3"))
finally:
    w.subprocess, w.report, w.call_quiet, w.control, w.time.sleep = keepers
    w._ROUTE["mode"] = "auto"
r = C.rows(TMP)[-3]
ck(res[0] == "applied" and len(C.rows(TMP)) == n + 3 and (r["item"], r["state"], r["steps"], r["check"], r["arm"]) == ("run-1", "applied", 4, True, "canary") and r["tick_s"] is not None,
   "outcome, steps, the human check and how long his tick took", r)
ck(live == "" and private.endswith("candidate_main_IL"), "the private window of a job through his PC gets its folder; the live window is saved by the worker", (live, private))
ck(P.env.get("JHW_KEEP_DIR") == "" and C.rows(TMP)[-1]["arm"] == "baseline", "with the switch off the engine keeps nothing and the run counts as before")

print("[7] run-chrome.sh")
if os.name != "nt" and shutil.which("bash"):
    sh = open(os.path.join(ROOT, "agent", "run-chrome.sh"), encoding="utf-8").read()
    part = sh[sh.index('PROFILE_DIR="$HOME'):sh.index("# one Chrome per profile")]

    def chrome(prof, tz):
        d = tempfile.mkdtemp(dir=TMP)
        for n, v in (("chrome_profile", prof), ("chrome_tz", tz)):
            if v is not None:
                with open(os.path.join(d, n), "w") as fh:
                    fh.write(v)
        x = subprocess.run(["bash", "-c", "set -euo pipefail\nHOME=%s\n%s\necho \"$PROFILE_DIR|${TZ:-}\"" % (d, part.replace("/agent/out/route", d))], capture_output=True, text=True, env={"PATH": os.environ["PATH"]})
        return x.stdout.strip().splitlines()[-1].replace(d, "~") if x.returncode == 0 else x.stderr
    ck(chrome(None, None) == "~/chrome-data|" and chrome("", "") == "~/chrome-data|", "no file or an empty one: exactly as before", chrome(None, None))
    ck(chrome("country-il", "Asia/Jerusalem") == "~/chrome-data/country-il|Asia/Jerusalem", "the folder and the clock the worker named")
    ck(chrome("../../etc; rm -rf x", "$(id)") == "~/chrome-data/etcrm-rfx|id", "nothing in the file is ever run or leaves the folder", chrome("../../etc; rm -rf x", "$(id)"))

print("[8] his files first, then one list")
page = "<html><head><style>x{}</style></head><body><h2>Projects</h2><p>" + "Led 400 migrations. " * 200 + "</p><script>x()</script></body></html>"


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


srcd, md, out = os.path.join(TMP, "src"), os.path.join(TMP, "ud", "candidate_documents.md"), os.path.join(TMP, "ud", "documents")
os.makedirs(srcd)
for n in ("Acme Referrence Letter.docx", "Scan letter of reference.pdf", "Project Portfolio.docx", "diploma.jpg"):
    with open(os.path.join(srcd, n), "wb") as fh:
        fh.write(b"x")
texts = {"Acme Referrence Letter.docx": "Mr X, born on January 5, 1970, was our architect for 5 years.\nIBAN DE00 1234 5678 9012 3456 78\n" + "He led teams. " * 12, "Scan letter of reference.pdf": "", "Project Portfolio.docx": "Portfolio " * 30}
real_text, L.baseline_text = L.baseline_text, lambda p: texts[os.path.basename(p)]
lines = []
ch = L.sync_documents(lines.append, srcd, md, out, opener=lambda *a, **k: Resp(page.encode()))
t = open(md, encoding="utf-8").read()
ck("Led 400 migrations" in t and "x()" not in t and "He led teams" in t and "5 years" in t, "the page and the letters are text the answer book reads", ch)
ck("1970" not in t and "1234" not in t, "his birth date and a bank number are not in it")
ck(any("picture without text" in x for x in lines) and sorted(os.listdir(out)) == ["Acme Referrence Letter.docx", "Scan letter of reference.pdf"], "a scan is said; letters can be attached, the portfolio and pictures are not", os.listdir(out))
texts["Acme Referrence Letter.docx"] = ""
ck(L.sync_documents(lines.append, srcd, md, out, opener=lambda *a, **k: 1 / 0) == [] and "He led teams" in open(md, encoding="utf-8").read(), "a source that is down today keeps yesterday's text, and nothing new means no new file")
ck(L.sync_documents(lines.append, os.path.join(TMP, "nowhere"), md, out, opener=lambda *a, **k: 1 / 0) == [], "another PC without the folder changes nothing")
L.baseline_text = real_text
ck(os.path.basename(D.pick("Please attach a reference letter", TMP)) == "Scan letter of reference.pdf" and D.pick("Resume/CV", TMP) == "" and D.pick("Diploma", TMP) == "", "a form that wants a reference gets one; a resume box and a diploma box do not")
os.environ["JHW_PROFILE"] = os.path.join(TMP, "slot-ud", "candidate.md")
ck(D.pick("Reference letter", TMP) == "", "another user's worker never sees his letters")
os.environ["JHW_PROFILE"] = os.path.join(TMP, "ud", "candidate.md")
tracked = subprocess.run(["git", "check-ignore", "agent/userdata/candidate_documents.md", "agent/userdata/documents/a.pdf"], cwd=ROOT, capture_output=True, text=True).stdout.split() if os.path.isdir(os.path.join(ROOT, ".git")) else [1, 2]
ck(len(tracked) == 2, "neither the text nor the letters can reach the public repository", tracked)

requeued = []
w.call_quiet = lambda path, body: requeued.append(body["item"]) or {"ok": True}
w.SLOT = ""


def park(i, labels, ts):
    w.write_followup({"id": i, "title": "PM", "company": "Acme"}, labels, "q")
    p = os.path.join(w.ASK_DIR, "followup_%s.json" % i)
    d_ = json.load(open(p, encoding="utf-8"))
    d_["ts"] = ts
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(d_, fh)


t0 = os.path.getmtime(md)
park("k1", ["Did you work with K3s?"], t0 - 60)
park("k2", ["Did you work with K3s?", "Shoe size?"], t0 - 60)
asked = []
n = w.ask_batch(t0 + 10, book=lambda m, l: asked.append(l) or {"Did you work with K3s?": "Yes"})
ck(asked == [["Did you work with K3s?", "Shoe size?"]] and requeued == ["k1"], "his files changed: they are asked again first, and the form they complete goes on without him", (asked, requeued))
f = [x for x in os.listdir(w.ASK_DIR) if x.startswith("followup_list")]
q = json.load(open(os.path.join(w.ASK_DIR, f[0]), encoding="utf-8"))["q"] if f else ""
ck(n == 2 and "Shoe size?" in q and "resume, LinkedIn, candidate.md, project portfolio and documents" in q and "%s" not in q, "a question nobody ever asked him DOES reach him, and says where was looked", q)
park("k3", ["Favourite colour?"], t0 + 20)
ck(w.ask_batch(t0 + 600, book=lambda m, l: 1 / 0) == 0 and w.ask_batch(t0 + 10 + w.ASK_S + 1, book=lambda m, l: 1 / 0) == 1, "one message in half an hour at most, not one per form")

print("[9] ship.py --canary")
import autopilot_deploy as apd  # noqa: E402
import ship  # noqa: E402
ran = []
run = lambda sh: (ran.append(sh), ("done", "", 0))[1]  # noqa: E731
ck([apd.canary(x, print_, run) for x in ("30", "off", "report", "30; reboot")] == [0, 0, 0, 2] and [x.split("canary.py ")[1] for x in ran] == ["start 30", "off", "report"], "three words, nothing else reaches the server", ran)
argv, sys.argv = sys.argv, ["ship.py", "--canary", "30"]
real_c, apd.canary = apd.canary, lambda what, say: 7 if what == "30" else 1
try:
    ck(ship.main() == 7, "...and it neither tests, commits nor deploys")
finally:
    sys.argv, apd.canary = argv, real_c

print("-" * 70)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
