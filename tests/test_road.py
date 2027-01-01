"""THE ONE ROAD (24 Dec 2026): python ship.py -> pull request -> gate -> merge -> GitHub deploys -> it goes back by itself.

Measured before: every ship ran TWO deployments of one commit, the PC's and GitHub's; on 24 Dec a build on production stood
still and took the release down; nothing went back by itself; nothing backed up the data. Offline: GitHub, ssh and git are
stand-ins. What this proves is what the code decides. That a run on GitHub worked is seen on GitHub."""
import contextlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "deploy", "pipeline")]
import autopilot_deploy as apd  # noqa: E402
import ci_key  # noqa: E402
import deploy_direct as dd  # noqa: E402
import estate  # noqa: E402
import promote  # noqa: E402
import ship  # noqa: E402
import shipflow as flow  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,))[:200] if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


@contextlib.contextmanager
def put(*changes):
    """put((object, name, value), ...) for the length of the block."""
    was = [(o, n, getattr(o, n)) for o, n, _ in changes]
    try:
        for o, n, v in changes:
            setattr(o, n, v)
        yield
    finally:
        for o, n, v in reversed(was):
            setattr(o, n, v)


def said(fn, *a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = fn(*a, **k)
    return r, buf.getvalue()


class R:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


print("[production] keep, deploy, check, go back")


class Server:
    def __init__(self, fail="", main="a" * 40, kept="KEPT_OK BACKUP_OK 9", back=True):
        self.fail, self.main, self.kept, self.back, self.did = fail, main, kept, back, []

    def run(self, cmd, **kw):
        if cmd[0] == "git":
            return R("a" * 40 if "rev-parse" in cmd else "%s\trefs/heads/main" % self.main if self.main else "")
        self.did.append(cmd[1])
        return R(returncode=1 if self.fail == "deploy" else 0)

    def ssh(self, script, timeout=0):
        self.did.append("keep" if script == promote.REMEMBER else "back")
        return self.kept if script == promote.REMEMBER else ("BACK_OK" if self.back else "")

    def verify(self):
        self.did.append("verify")
        if self.fail == "crash":
            raise SystemExit("x")
        return self.fail != "verify"

    def go(self, **kw):
        return said(promote.go, "abc", self.verify, self.ssh, run=self.run, **kw)


s = Server()
ck(s.go()[0] == 0 and s.did == ["keep", "deploy_direct.py", "verify"], "a good version goes live, the old one and the data are kept FIRST", s.did)
for f in ("deploy", "verify", "crash"):
    s, t = Server(fail=f), Server(fail=f, back=False)
    ck(s.go()[0] == 1 and s.did[-1] == "back" and t.go()[0] == 3, "%s fails: production goes back; a way back that failed is its own answer" % f, s.did)
s = Server(main="b" * 40)
rc, out = s.go()
ck(rc == 2 and not s.did and "Only the newest" in out, "yesterday's yes cannot replace today's version", (rc, s.did))
ck(Server(main="").go()[0] == 2, "not knowing which commit is the newest is not a yes")
ck(Server(main="b" * 40).go(going_back=True)[0] == 0, "going back on purpose is allowed")
for kept in ("", "KEPT_OK BACKUP_NOTHING_FOUND", "BACKUP_OK 9"):
    s = Server(kept=kept)
    ck(s.go()[0] == 2 and s.did == ["keep"], "no copy of the version or of the data (%r): nothing starts" % kept, s.did)
for kept, want, looks in ((promote.NO_SERVER, "server does not answer", 3), ("FAILED BACKUP_NO_ROOM: 900 MB needed, 12 MB free", "900 MB needed", 1), ("FAILED NOTHING_RUNS", "NOTHING_RUNS", 1)):
    s = Server(kept=kept)
    rc, out = s.go(sleep=lambda x: None)
    ck(rc == 2 and want in out and s.did == ["keep"] * looks, "the reason is named: %s" % want, (out, s.did))
for text in (promote.REMEMBER, promote.BACK):
    ck("docker build" not in text and "--build" not in text.replace("--no-build", ""), "the scripts for the server never compile")
    if os.name != "nt" and shutil.which("bash"):
        ck(subprocess.run(["bash", "-n"], input=text.encode(), capture_output=True).returncode == 0, "...and are valid shell")
ck("--no-build --pull never" in promote.BACK and re.search("rollback", promote.KEEP), "going back uses the kept image, under a name the storage cleaning leaves alone")

print("[backup] opened and counted, on a real database that is being written")
if os.name != "nt":                       # it runs on the server; SQLite keeps its files locked on Windows
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as to:
        db = sqlite3.connect(os.path.join(src, "users.sqlite"))
        db.execute("pragma journal_mode=wal")
        db.execute("create table u(a)")
        db.executemany("insert into u values(?)", [(i,) for i in range(50)])
        db.commit()                                                # still open: the rows are in the -wal file
        ix = sqlite3.connect(os.path.join(src, "ats_index.sqlite"))
        ix.execute("create table j(a)")
        ix.commit()
        os.makedirs(os.path.join(src, "baseline"))
        with open(os.path.join(src, "baseline", "x.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        for n in range(9):
            os.makedirs(os.path.join(to, "2026010%d-000000" % (n + 1)))
        os.makedirs(os.path.join(to, "not-ours"))
        env = dict(os.environ, JHW_BACKUP_SRC=src, JHW_BACKUP_TO=to)
        # the amount of free space is given: this must not depend on the disk of whoever runs the test
        r = subprocess.run([sys.executable, "-"], input=promote.BACKUP.replace("shutil.disk_usage(root).free", "10**12"), text=True, capture_output=True, env=env)
        ck(r.returncode == 0 and "users.sqlite: ok, 1 tables, 50 rows" in r.stdout and "BACKUP_OK 1" in r.stdout, "every row is in the copy", r.stdout + r.stderr[-300:])
        dirs = sorted(os.listdir(to))
        new = [d for d in dirs if not d.startswith("202601") and d != "not-ours"]
        names = sorted(os.listdir(os.path.join(to, new[0]))) if new else []
        ck(names == ["json.tgz", "users.sqlite"], "the small files are in it, the daily job index is not", names)
        ck(len([d for d in dirs if d != "not-ours"]) == 7 and "not-ours" in dirs, "seven are kept, nothing that is not a backup is removed", dirs)
        db.close()
        ix.close()
        r = subprocess.run([sys.executable, "-"], input=promote.BACKUP.replace("shutil.disk_usage(root).free", "1000"), text=True, capture_output=True, env=env)
        ck(r.returncode != 0 and "BACKUP_NO_ROOM" in r.stderr, "a full disk is not filled further")

print("[ship.py --promote]")
seen = {}
with put((promote, "go", lambda tag, v, ssh, back: seen.update(v=v) or 0), (ship, "do_verify", lambda: seen.setdefault("n", []).append(1) or len(seen["n"]) == 3),
         (ship.time, "sleep", lambda x: None)):
    ck(said(ship.do_promote, "a" * 12)[0] == 0 and said(seen["v"])[0] is True and len(seen["n"]) == 3, "one lost request does not take a good version off production: three looks")
    seen["n"] = [1, 1, 1]
    ck(said(seen["v"])[0] is False, "three times no is no")
    for bad in ("main", "a" * 11, "$(id)", "A" * 12):
        ck(said(ship.do_promote, bad)[0] == 2, "%r is not an image tag" % bad)
got = {}
with put((promote, "go", lambda tag, verify, ssh, back: got.update(ssh=ssh) or 0)):
    said(ship.do_promote, "a" * 12)
for rc_, text, want in ((255, b"ssh: connect to host x port 22: Connection timed out", promote.NO_SERVER), (1, b"BACKUP_OK 9 KEPT_OK BACKUP_BAD", "FAILED"), (0, b"KEPT_OK BACKUP_OK 9", "KEPT_OK")):
    with put((ship.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=rc_, stdout=text, stderr=b""))):
        ans = said(got["ssh"], "x", 5)[0]
    ck(ans.startswith(want) and (rc_ == 0 or "KEPT_OK" not in ans), "ssh ended with %d: %s, and a failed script never reads as kept" % (rc_, want), ans)

print("[Ever Jobs] pulled, last, and never able to stop the site")
old = os.environ.get("EVER_JOBS_TAG")
try:
    os.environ["EVER_JOBS_TAG"] = "9ef12fdb3272-0a1b2c3d"
    sc = dd.remote_script(True, "abc")
    ck("--build" not in sc.replace("--no-build", "") and "ever-jobs-src" not in sc, "with a tag nothing at all is compiled on the server")
    ck(sc.index("public traffic REACHES") < sc.index("/ever-jobs:9ef12fdb3272-0a1b2c3d"), "the site is up and checked before the side program starts")
    ck("EVER_JOBS_DEPLOY_FAILED" in sc.split("docker pull -q", 1)[1] and "timeout -k 20 600 docker pull" in sc, "a pull that fails or hangs is named and bounded")
    ck(sc.index(dd.STOP_IF_FULL) < sc.index("docker pull"), "a full disk is not filled by a pull either")
    os.environ["EVER_JOBS_TAG"] = "x; rm -rf /"
    ck("rm -rf /" not in dd.remote_script(True, "abc").replace("rm -rf ever", ""), "only a real key reaches the server")
    os.environ["EVER_JOBS_TAG"] = ""
    ck("the running one stays" in dd.remote_script(True, "abc"), "no key (going back, or a CRITICAL finding in it): what runs, keeps running")
finally:
    os.environ.pop("EVER_JOBS_TAG", None)
    if old is not None:
        os.environ["EVER_JOBS_TAG"] = old

print("[settings] a new line in .env reaches the server before the release")
FULL = "DO_INFERENCE_KEY=n=w'$x\nGMAIL_SENDER=g\nGMAIL_SA_B64=b==\nSESSION_SECRET=zz\nA=1\n"
if os.name != "nt" and shutil.which("bash"):
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, ".env")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("# note\nA=1\nONLY_HERE=x\nDO_INFERENCE_KEY=old\n")

        def local(cmd, **k):
            return subprocess.run(["bash", "-c", cmd[-1].replace(dd.APP, t)], **k)
        ok, out = said(dd.sync_env, "h", dd.TWIN_ENV, FULL, local)
        with open(p, encoding="utf-8") as fh:
            got = fh.read()
        ck(ok and "DO_INFERENCE_KEY=n=w'$x\n" in got and "ONLY_HERE=x" in got and "ALERT_DELIVERY=0" in got, "changed and new lines arrive, the server's own lines stay", got)
        ck("SESSION_SECRET" not in got and "n=w" not in out and "DO_INFERENCE_KEY" in out, "the login key is not sent; names are printed, values never", out)
        ck("changed: nothing" in said(dd.sync_env, "h", dd.TWIN_ENV, FULL, local)[1] and os.stat(p).st_mode & 0o777 == 0o600, "a second time changes nothing; the file stays private")
ck(said(dd.sync_env, "h", None, "DATA_DIR=/data\n", lambda *a, **k: 1 / 0)[0] is False, "a PC without the settings writes nothing over the server's")

print("[following GitHub]")


def pipeline(states, can=True, before=None, inputs=None):
    look, wrote = [0], []

    def gh(args):
        i = max(0, min(look[0], len(states)) - 1)
        if "/runs?" in args[1]:
            look[0] += 1
            st, con, _ = states[min(look[0], len(states)) - 1]
            return {"workflow_runs": [] if st is None else [{"id": 7, "run_number": 7 if not inputs or wrote else 6, "status": st, "conclusion": con, "html_url": "u"}]}
        if args[1].endswith("pending_deployments"):
            return [{"environment": {"id": 3}, "current_user_can_approve": can}]
        if "/annotations" in args[1]:
            return []
        return {"jobs": [{"id": 1, "name": n, "conclusion": c, "status": "completed", "steps": [{"name": "Deploy", "conclusion": c}]} for n, c in states[i][2].items()]}
    t = [0.0]
    with put((flow, "_json", gh), (flow, "why_failed", lambda job: []), (flow, "_write", lambda p, m, b=None: (wrote.append((p.rsplit("/", 1)[1], b)), (True, ""))[1])):
        rc, out = said(flow.follow, "c" * 40, before, inputs, sleep=lambda x: t.__setitem__(0, t[0] + x), now=lambda: t[0])
    return rc, wrote, out


W, DONE = ("waiting", None, {}), ("completed", "success", {"production": "success"})
rc, wrote, out = pipeline([("in_progress", None, {"gate": "success"}), W, W, DONE])
ck(rc == 0 and [w[0] for w in wrote] == ["pending_deployments"] and wrote[0][1]["state"] == "approved", "ship.py says yes for the owner, once", wrote)
rc, wrote, out = pipeline([W, DONE], can=False)
ck(rc == 0 and not wrote and "waits for the owner" in out, "a developer waits for the owner")
order = []
rc, wrote, out = pipeline([W, DONE], before=lambda: order.append(1) or False)
ck(rc == 1 and order == [1] and [w[0] for w in wrote] == ["cancel"], "a red apply agent: the run is cancelled, no yes is given", wrote)
rc, wrote, out = pipeline([("in_progress", None, {}), ("completed", "failure", {"production": "failure"})])
ck(rc == 1 and "production: Deploy" in out and "went back" in out, "a failure names its step and what production runs", out)
rc, wrote, out = pipeline([("in_progress", None, {}), ("completed", "failure", {"production": "success", "aftercare (x)": "failure"})])
ck(rc == flow.LIVE_NOT_CLEAN and "IS live" in out, "a failed aftercare is not a failed release")
rc, wrote, out = pipeline([(None, None, {})] * 12 + [DONE])
ck(rc == 0 and [w[0] for w in wrote] == ["dispatches"], "a commit nobody deployed gets one run", wrote)
rc, wrote, out = pipeline([W, W, DONE], inputs={"override_panel": "true"})
ck(rc == 0 and wrote[0] == ("dispatches", {"ref": "main", "inputs": {"override_panel": "true"}}) and wrote[1][0] == "pending_deployments",
   "--override-panel starts a run of its own and follows that one, not the refused one", wrote)

runs = [{"id": 6, "run_number": 6, "status": "waiting", "conclusion": None, "html_url": "old"}]
new = dict(runs[0], id=7, run_number=7, status="completed", conclusion="success", html_url="new")
with put((flow, "_json", lambda a: {"workflow_runs": runs[:1]} if "/runs?" in a[1] else {"jobs": []} if "/jobs" in a[1] else []), (flow, "_write", lambda *a, **k: (True, ""))):
    rc, out = said(flow.follow, "c" * 40, None, {"override_panel": "true"}, sleep=lambda x: runs.insert(0, new), now=lambda: 0.0)
ck(rc == 0 and "waits for the owner" not in out, "...the refused run is still the newest for a moment and is not mistaken for the answer", out)

print("[checks and merge]")
red, merged = [("CodeQL", "u")], []
with put((flow, "subprocess", types.SimpleNamespace(run=lambda *a, **k: R())), (flow, "_git", lambda *a, **k: R("ship/x" if "--abbrev-ref" in a else "")), (flow, "open_pr", lambda b, m: (5, "u")),
                                             (flow, "wait_for_gate", lambda s: (True, "")), (flow, "other_checks", lambda s: red), (flow, "merge_pr", lambda n: merged.append(n) or (True, "")),
                                             (flow, "_gh", lambda *a, **k: R("d" * 40))):
    (ok, info), out = said(flow.run, "m")
    ck(not ok and not merged and "CodeQL" in info["error"], "a red scanner beside a green gate merges nothing", info)
    red = []
    (ok, info), out = said(flow.run, "m")
    ck(ok and merged == [5] and info["merge_sha"] == "d" * 40, "all green: merged, and GitHub says which commit it became", info)
with put((flow, "subprocess", types.SimpleNamespace(run=lambda *a, **k: R())), (flow, "_git", lambda *a, **k: R("ship/x" if "--abbrev-ref" in a else "")), (flow, "open_pr", lambda b, m: (5, "u")),
         (flow, "wait_for_gate", lambda s: (False, "gate concluded failure  https://github.com/a/b/actions/runs/1/job/77")), (flow, "why_failed", lambda job: ["the reason of job %s" % job]), (flow, "_gh", lambda *a, **k: R("d" * 40))):
    (ok, info), out = said(flow.run, "m")
    ck(not ok and "the reason of job 77" in out, "a red gate says its reason in this window, not only a link", out)


def checks(looks):
    n, t = [0], [0.0]

    def js(args):
        n[0] += 1
        return looks[min(n[0], len(looks)) - 1]
    with put((flow, "_json", js)):
        return said(flow.other_checks, "c", sleep=lambda x: t.__setitem__(0, t[0] + x), now=lambda: t[0])[0]


def run_(name, con="success"):
    return {"name": name, "status": "completed" if con else "in_progress", "conclusion": con, "html_url": "u"}


ck(checks([{"check_runs": [run_(flow.GATE), run_("analyze (python)")]}, {"check_runs": [run_("analyze (python)"), run_("CodeQL", "failure")]}]) == [("CodeQL", "u")],
   "a green gate does not hide a red scanner whose verdict comes later")
ck(checks([None]) and checks([{"check_runs": [run_("x", None)]}]), "no answer is not a pass")
for con, want in (("success", "pass"), ("skipped", "fail"), ("cancelled", "fail"), (None, "pending")):
    got = flow.check_state("s", lambda a, c=con: R(json.dumps({"check_runs": [run_(flow.GATE, c)]})))[0]
    ck(got == want, "the gate says %s: %s" % (con, want), got)
ck(flow.check_state("s", lambda a: R("", 1))[0] == "unknown", "GitHub does not answer: unknown, never green")


def merge(admin=True, author="owner", decision="REVIEW_REQUIRED", person=""):
    calls = []

    def js(args):
        if args[0] == "pr":
            return {"author": {"login": author}, "reviewDecision": decision}
        if args[1] == "user":
            return {"login": "owner"}
        nodes = [{"isResolved": False, "comments": {"nodes": [{"author": {"login": person, "__typename": "User"}}]}}] if person else []
        return {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": nodes}}}}}
    with put((flow, "_gh", lambda a, **k: (calls.append(a), R("ok") if "--admin" in a else R("", 1, "the base branch policy prohibits the merge"))[1]),
             (flow, "_json", js), (flow, "is_admin", lambda: admin)):
        ok, words = said(flow.merge_pr, 27)[0]
    return ok, any("--admin" in c for c in calls), words


ck(merge()[:2] == (True, True), "the owner's own change needs no second person")
for case in (dict(admin=False), dict(author="anna"), dict(decision="CHANGES_REQUESTED"), dict(person="anna")):
    ck(merge(**case)[:2] == (False, False), "nobody else's no is ever waived: %s" % case)

print("[the rules of the repository]")


def rules(people=1, protection=None, envs=(), secrets=("DROPLET_SSH_KEY",)):
    wrote = []
    ans = {"collaborators": [{}] * people, "protection": protection, "environments": {"environments": list(envs)}, "user": {"id": 9}}
    with put((flow, "_json", lambda a: ans[a[1].split("?")[0].rsplit("/", 1)[-1]]), (flow, "_write", lambda p, m, b=None: (wrote.append((p.rsplit("/", 1)[1], b)), (True, ""))[1]),
             (ci_key, "secret_names", lambda env=None, **k: set(secrets)), (ci_key, "check", lambda k: False), (ci_key, "find_key", lambda: None)):
        return said(flow.governance)[0], dict(wrote)


changed, w = rules()
ck(set(w) == {"protection", "production", "droplets"} and w["production"]["reviewers"] == [{"type": "User", "id": 9}] and w["droplets"]["reviewers"] is None,
   "main, production and the key's environment get their rules", w)
ck(w["droplets"]["deployment_branch_policy"]["protected_branches"] is True, "a developer's branch cannot use the server key")
now = dict(w["protection"], required_status_checks={"strict": False, "contexts": ["quality-and-secrets"]},
           **{k: {"enabled": w["protection"][k]} for k in ("enforce_admins", "allow_force_pushes", "allow_deletions", "required_conversation_resolution")})
main_only = {"protected_branches": True, "custom_branch_policies": False}
envs = [{"name": "production", "deployment_branch_policy": main_only, "protection_rules": [{"type": "required_reviewers", "reviewers": [{"type": "User", "reviewer": {"id": 43}}]}]},
        {"name": "droplets", "deployment_branch_policy": main_only}]
ck(rules(protection=now, envs=envs) == ([], {}), "written once, then left alone; an existing reviewer is kept")
ck(flow.protection(3)["required_pull_request_reviews"]["required_approving_review_count"] == 1 and flow.protection(1)["enforce_admins"] is False,
   "from the second developer on a review is needed; the emergency road stays open")
ck("server key" in rules(secrets=())[0], "a missing server key is said, and the release goes on with the old copy")
gone = []
with put((flow, "_gh", lambda a, **k: (gone.append(a[2]), R())[1]), (ci_key, "secret_names", lambda env=None, **k: {"DROPLET_SSH_KEY"}), (ci_key, "jobs_without_environment", lambda *a: ["x.yml"])):
    ck(said(flow.isolate_keys)[0] == [] and not gone, "the repository's copy of the key stays while a job still reads it")
    ci_key.jobs_without_environment = lambda *a: []
    ck(said(flow.isolate_keys)[0] == ["DROPLET_SSH_KEY"], "...and goes when none does")
    ci_key.secret_names = lambda env=None, **k: None if env else {"DROPLET_SSH_KEY"}
    ck(said(flow.isolate_keys)[0] == [], "...never when the environment could not be read")
ck(ci_key.jobs_without_environment(ROOT) == [], "every job that reads the server key names its environment", ci_key.jobs_without_environment(ROOT))
ck(ci_key.CI_KEY in ci_key.CANDIDATES[:1], "the key made for GitHub is found before his own, which has a passphrase")

print("[ship.py] the road, step by step")


def road(rc=0, owner=True, agent=True, stage=True, asks=True, ok=True, reach=True, lock=None):
    did = []

    def follow(sha, before, inputs):
        did.append("follow")
        if asks and before and not before():
            return 1
        return rc
    F = types.SimpleNamespace(LIVE_NOT_CLEAN=3, is_admin=lambda: owner, governance=lambda: did.append("rules"), follow=follow, current_sha=lambda: "c" * 40,
                              run=lambda m: (did.append("merge"), (ok, {"merge_sha": "c" * 40} if ok else {"error": "gate red", "url": "u"}))[1],
                              isolate_keys=lambda: did.append("keys"))
    import learned_sync
    with put((ship, "update_from_main", lambda: True), (dd, "sync_env", lambda *a, **k: did.append("twin settings" if a else "settings") or True),
             (apd, "ensure_token", lambda: "t"), (apd, "snapshot", lambda s: ""), (apd, "stage", lambda s, reboot_test=True: did.append("agent") or stage),
             (apd, "worker_reached_production", lambda s: did.append("reach") or reach), (ship, "agent_is_live", lambda: did.append("noted")),
             (ship, "_twin_lock_take", lock or (lambda a: did.append("lock"))), (ship, "_twin_lock_release", lambda t: did.append("unlock")),
             (learned_sync, "push_baseline", lambda say=None: did.append("resume"))):
        a = types.SimpleNamespace(message="", autopilot=agent, no_reboot=False, no_stage=False, override_panel=False)
        got, out = said(ship.do_road, a, F)
    return got, did, out


rc, did, out = road()
ck(rc == 0 and did == ["rules", "twin settings", "merge", "follow", "settings", "lock", "agent", "unlock", "noted", "reach", "keys", "resume"],
   "the owner's release: rules, settings, merge, the agent under the twin's lock BEFORE the yes, the rest after it", did)
ck(out.rstrip().endswith("RELEASED and VERIFIED: https://jobhw.org"), "...and it says so once, at the end")
rc, did, out = road(stage=False)
ck(rc == 1 and "noted" not in did and "keys" not in did and "RELEASED" not in out and did[-1] == "unlock", "a red apply agent: no yes, nothing after it, the lock is free again", did)


def busy(a):
    raise SystemExit("the twin is busy")


rc, did, out = road(lock=busy)
ck(rc == 1 and "agent" not in did and "busy" in out, "a twin that stays busy is a no, not a crash", (rc, did))
rc, did, out = road(asks=False)
ck(did.index("agent") > did.index("follow") and rc == 0, "GitHub did not ask: the agent is still tested, and that is said", did)
ck(road(rc=1, asks=False)[1][-1] == "follow", "a pipeline that failed: nothing after it runs here")
rc, did, out = road(rc=3, agent=False)
ck(rc == 3 and "keys" in did and "[!] RELEASED" in out, "live but the aftercare failed: the PC still does its part", did)
rc, did, out = road(reach=False)
ck(rc == 1 and "RELEASED" not in out, "an agent that never reaches the new site is not a finished release")
rc, did, out = road(owner=False, agent=False)
ck(did == ["merge", "follow"], "a developer's PC touches no server and no rule", did)
rc, did, out = road(ok=False)
ck(rc == 2 and "follow" not in did and "gate red" in out, "a red gate merges nothing", did)

if shutil.which("git"):
    with tempfile.TemporaryDirectory() as t:
        def g(where, *a):
            r = subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t"] + list(a), cwd=where, capture_output=True, text=True)
            return r.stdout.strip()

        def write(where, name, text):
            with open(os.path.join(where, name), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        o, me, anna = (os.path.join(t, n) for n in ("o.git", "me", "anna"))
        g(t, "init", "-q", "--bare", "-b", "main", o)
        g(t, "clone", "-q", o, me)
        g(me, "checkout", "-q", "-B", "main")
        write(me, "a.txt", "one\n")
        write(me, "b.txt", "one\n")
        g(me, "add", "-A")
        g(me, "commit", "-qm", "1")
        g(me, "push", "-q", "origin", "main")
        g(t, "clone", "-q", o, anna)
        write(anna, "b.txt", "anna\n")
        g(anna, "commit", "-qam", "2")
        g(anna, "push", "-q", "origin", "main")
        for k in ("user.email", "user.name"):
            g(me, "config", k, "t@t")
        write(me, "a.txt", "mine\n")
        with put((ship, "HERE", me), (ship, "git", lambda *a: (lambda r: ((r.stdout or "").strip(), r.returncode))(
                subprocess.run(["git"] + list(a), cwd=me, capture_output=True, text=True)))):
            ok, out = said(ship.update_from_main)
            both = [open(os.path.join(me, n), encoding="utf-8").read() for n in ("a.txt", "b.txt")]
            ck(ok and both == ["mine\n", "anna\n"], "another developer's merge comes in first and the open work stays", (out, both))
            write(anna, "a.txt", "anna\n")
            g(anna, "commit", "-qam", "3")
            g(anna, "push", "-q", "origin", "main")
            ok, out = said(ship.update_from_main)
            ck(not ok and "Nothing was shipped" in out and "mine" in open(os.path.join(me, "a.txt"), encoding="utf-8").read(), "the same line changed twice: it stops and nothing is lost", out)

print("[ship.py] who may do what")
argv = sys.argv
try:
    for args in (["--no-stage"], ["--no-reboot"]):
        sys.argv = ["ship.py"] + args
        with put((ship, "do_tests", lambda: 1 / 0), (ship, "unshipped_summary", lambda: "")):
            ck(said(ship.main)[0] == 2, "%s is refused without --direct" % args[0])
finally:
    sys.argv = argv
ck(ship.DIRECT_MARK == "[direct]", "the mark the pipeline looks for")
sent = []
with put((ship, "git", lambda *a: (sent.append(a), ("x" if a[0] in ("status", "remote") else "", 0))[1])):
    said(ship.do_git, "m")
ck(("commit", "-m", "m [direct]") in sent and ("push", "origin", "HEAD:main") in sent, "the emergency commit is marked and lands on main", sent)
ck(ship.do_stage.__code__.co_consts and "NO-GO" in str(ship.do_stage.__code__.co_consts), "a staging gate that crashes is a no")

print("[what is committed is what was tested]")
for marks, want, n in ((["a", "a"], True, 1), (["a", "b", "b", "b"], True, 2), (list("abcdef"), False, 3)):
    runs = []
    with put((ship, "tree_mark", lambda m=marks: m.pop(0)), (ship, "do_tests", lambda: runs.append(1) or True)):
        rc, out = said(ship.tested)
    ck(rc is want and len(runs) == n, "edited during the tests: tested again, never committed untested (%d run)" % n, (rc, runs))
if os.path.isdir(os.path.join(ROOT, ".git")):
    m0 = ship.tree_mark()
    ck(len(m0) == 64 and ship.tree_mark() == m0, "the mark of an untouched tree stays the same")

print("[aftercare]")
did = []


class Ssh:
    PIPE, STDOUT, SubprocessError = subprocess.PIPE, subprocess.STDOUT, subprocess.SubprocessError
    run = staticmethod(lambda *a, **k: R(b"CVE jhw-web critical=1 high=2\nCVE ever-jobs critical=0 high=0\nSEARCH works (m, 2.0 s, 3 pages cited)\n"))


with put((ship, "tag_known_good", lambda: did.append("tag") or "good-1"), (ship, "_pages", lambda: [("/x", "500")]), (ship, "subprocess", Ssh)):
    rc, out = said(ship.aftercare)
ck(rc == 0 and did == ["tag"] and out.count("TO REPAIR:") == 2 and "the page /x" in out, "the safe point, the pages and the findings; repairs are named and do not fail a live release", out)
ck("web search for people: works" in out, "the paid web search is asked one real question", out)
with put((ship, "tag_known_good", lambda: "g"), (ship, "_pages", lambda: []), (ship, "subprocess", type("S", (Ssh,), {"run": staticmethod(lambda *a, **k: R(b"SEARCH DOES NOT WORK: x\n"))}))):
    rc, out = said(ship.aftercare)
ck(rc == 0 and "TO REPAIR: web search for people: DOES NOT WORK" in out, "refused: said in the release window", out)
import urllib.request  # noqa: E402
with put((urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))):
    bad, out = said(ship._pages)
ck(len(bad) >= 10 and {"/", "/login", "/pipeline"} <= {p for p, _ in bad}, "the pages come from the router itself", bad)

from importlib import import_module  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "backend"))
notify, ship_log = import_module("app.notify"), import_module("app.ship_log")
got = {}
with put((notify, "telegram_document", lambda n, d, c: got.update(tg=(n, d, c)) or True), (notify, "email", lambda s, b, attachments=None: got.update(ml=(s, attachments)) or False)):
    rc = said(ship_log.main, ["--name", "a b.log", "--rc", "1", "--what", "promote"], b"x\n  [X] the deploy failed\n")[0]
ck(rc == 0 and got["tg"][0] == "a_b.log" and "the deploy failed" in got["tg"][2] and got["ml"][1][0][1].startswith(b"x"), "the log of a step on GitHub reaches him whole, on two channels", got)

# FILES CHANGED WHILE A RELEASE IS ON ITS WAY (31 Dec 2026, release #31): git refused `checkout main`, nobody read it, the folder stayed
# on the finished branch. Played with a real git repository; GitHub makes one squash commit with the same content.
import shutil  # noqa: E402
import tempfile  # noqa: E402
if shutil.which("git"):
    tmp = tempfile.mkdtemp()
    work, hub, org = os.path.join(tmp, "work"), os.path.join(tmp, "hub"), os.path.join(tmp, "o.git")

    def sh(where, *a):
        return subprocess.run(["git", "-C", where, "-c", "user.email=t@example.invalid", "-c", "user.name=T", "-c", "commit.gpgsign=false"] + list(a), check=True, capture_output=True, text=True).stdout.strip()

    def put_file(name, text):
        with open(os.path.join(work, name), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", org], check=True, capture_output=True)
    subprocess.run(["git", "clone", "-q", org, work], check=True, capture_output=True)
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "T"), ("commit.gpgsign", "false")):
        sh(work, "config", k, v)
    put_file("a.txt", "one\n")
    sh(work, "add", "-A"), sh(work, "commit", "-m", "init"), sh(work, "push", "-q", "-u", "origin", "main")
    put_file("a.txt", "in the release\n")

    def merge(_n):
        subprocess.run(["git", "clone", "-q", org, hub], check=True, capture_output=True)
        sh(hub, "merge", "--squash", "origin/" + sh(work, "rev-parse", "--abbrev-ref", "HEAD")), sh(hub, "commit", "-m", "release"), sh(hub, "push", "-q", "origin", "main")
        put_file("a.txt", "changed meanwhile\n")
        return True, ""
    with put((flow, "HERE", work), (flow, "_json", lambda a: None), (flow, "open_pr", lambda b, m: (31, "u")), (flow, "wait_for_gate", lambda s: (True, "")), (flow, "other_checks", lambda s: []),
             (flow, "merge_pr", merge), (flow, "_gh", lambda *a, **k: R("", 1))):
        (ok, info), out = said(flow.run, "m")
    ck(ok and sh(work, "rev-parse", "--abbrev-ref", "HEAD") == "main" and sh(work, "rev-parse", "HEAD") == sh(work, "rev-parse", "origin/main"), "files changed during a release: the folder is back on main", out)
    with open(os.path.join(work, "a.txt"), encoding="utf-8") as fh:
        ck(fh.read() == "changed meanwhile\n" and "NOT in it" in out and "a.txt" in out, "the open work stays, and he hears that it is not in the release", out)
    sh(work, "checkout", "-q", "-B", "ship/old", "HEAD")
    head = sh(work, "rev-parse", "HEAD")
    for state, oid, good, on in (("OPEN", head, True, "ship/old"), ("MERGED", "0" * 40, False, "ship/old"), ("MERGED", head, True, "main")):
        with put((flow, "HERE", work), (flow, "_json", lambda a: {"state": state, "headRefOid": oid, "number": 31})):
            (ok, why), out = said(flow.leave_merged_branch)
        ck(ok is good and sh(work, "rev-parse", "--abbrev-ref", "HEAD") == on, "a release branch that is %s with %s: %s" % (state, "the same commit" if oid == head else "newer commits", on), why)
    shutil.rmtree(tmp, ignore_errors=True)
else:
    print("  [!] git is not here: the way back to main was NOT checked")

print("-" * 70)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
