"""promote - put one scanned jhw-web on production, prove it, go back by itself when it does not work.

A BUILDING BLOCK: pipeline.yml runs `python ship.py --promote TAG` while it holds the deploy lock.
  1. refuse a commit that is not the head of main
  2. keep what runs now: images, compose files, and a backup of the data, opened and counted
  3. deploy_direct.py --ghcr TAG: the bytes that were scanned and that ran on the twin
  4. verify the public site and the code inside the container
  5. anything wrong: the kept images start again and are checked; the job fails and says both facts
"""
import os
import re
import subprocess
import sys
import time

NO_SERVER = "NO_SERVER"                          # what ssh() answers when nobody is there
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = "/opt/jobhuntwow"
KEEP = "jhw-rollback/jhw-web:previous"          # "rollback" in the name: herkos.net's storage cleaning leaves it alone

# Runs on the droplet. The SQLite online backup API is safe while the site writes; a plain copy is not.
# The three *_index.sqlite files are job lists downloaded again every day, and large: not copied.
BACKUP = r'''
import glob, os, shutil, sqlite3, subprocess, sys, tarfile, time
src = os.environ.get("JHW_BACKUP_SRC") or subprocess.run(["docker", "inspect", "-f",
    '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}', "jhw-web"], capture_output=True, text=True).stdout.strip()
root = os.environ.get("JHW_BACKUP_TO") or "/var/backups/jhw"
if not src:
    sys.exit("NO_DATA_VOLUME")
dbs, small = [], []
for p in sorted(glob.glob(src + "/**/*", recursive=True)):
    if not os.path.isfile(p) or p.endswith("_index.sqlite"):
        continue
    with open(p, "rb") as fh:
        if fh.read(16) == b"SQLite format 3\0":
            dbs.append(p)
        elif p.endswith(".json") and os.path.getsize(p) < 2000000:
            small.append(p)
os.makedirs(root, mode=0o700, exist_ok=True)
need, free = sum(os.path.getsize(p) for p in dbs + small), shutil.disk_usage(root).free
if free < need + 2 * 10**9:
    sys.exit("BACKUP_NO_ROOM: %d MB needed, %d MB free" % (need // 10**6, free // 10**6))
out = os.path.join(root, time.strftime("%Y%m%d-%H%M%S"))
os.makedirs(out, mode=0o700)
def count(p):
    c = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
    try:
        names = [r[0] for r in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
        return c.execute("pragma integrity_check").fetchone()[0], len(names), sum(c.execute('select count(*) from "%s"' % n).fetchone()[0] for n in names)
    finally:
        c.close()
for p in dbs:
    to = os.path.join(out, os.path.relpath(p, src).replace("/", "__"))
    was = count(p)
    a, b = sqlite3.connect("file:%s?mode=ro" % p, uri=True), sqlite3.connect(to)
    a.backup(b)
    b.execute("pragma journal_mode=delete")          # one file, nothing beside it
    b.close()
    a.close()
    ok, tables, rows = count(to)
    print("backup %s: %s, %d tables, %d rows" % (os.path.basename(to), ok, tables, rows))
    if ok != "ok" or tables < was[1] or was[2] and not rows:
        sys.exit("BACKUP_BAD")
if small:
    with tarfile.open(os.path.join(out, "json.tgz"), "w:gz") as t:
        for p in small:
            t.add(p, arcname=os.path.relpath(p, src))
    with tarfile.open(os.path.join(out, "json.tgz")) as t:
        n = len(t.getnames())
    print("backup json.tgz: %d files" % n)
    if n != len(small):
        sys.exit("BACKUP_BAD")
for old in sorted(d for d in os.listdir(root) if len(d) == 15 and d[8] == "-")[:-7]:
    shutil.rmtree(os.path.join(root, old), ignore_errors=True)
print("BACKUP_OK %d" % len(dbs) if dbs else "BACKUP_NOTHING_FOUND")
'''

REMEMBER = "\n".join([
    "set -e", "cd " + APP, "mkdir -p .previous",
    "id=$(docker inspect -f '{{.Image}}' jhw-web 2>/dev/null || true)",
    "[ -n \"$id\" ] || { echo NOTHING_RUNS; exit 1; }",
    "docker tag \"$id\" " + KEEP,
    "ej=$(docker inspect -f '{{.Image}}' ever-jobs 2>/dev/null || true); [ -z \"$ej\" ] || docker tag \"$ej\" ever-jobs:previous",
    "for f in docker-compose.web.yml docker-compose.everjobs.yml; do [ ! -f $f ] || cp -p $f .previous/$f; done",
    "python3 - <<'PY'", BACKUP.strip(), "PY",
    "echo KEPT_OK"])

BACK = "\n".join([
    "set -e", "cd " + APP,
    "docker tag %s jhw-web:local" % KEEP,
    "docker compose -p jobhuntwow --project-directory %s -f .previous/docker-compose.web.yml "
    "up -d --no-build --pull never --force-recreate" % APP,
    "if docker image inspect ever-jobs:previous >/dev/null 2>&1 && [ -f .previous/docker-compose.everjobs.yml ]; then "
    "EVER_JOBS_SHA=previous docker compose -p jobhuntwow-everjobs --project-directory %s "
    "-f .previous/docker-compose.everjobs.yml up -d --no-build --pull never || echo '[!] ever-jobs did not go back'; fi" % APP,
    "for i in $(seq 1 24); do docker exec jhw-web curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1 "
    "&& { echo BACK_OK; exit 0; }; sleep 5; done",
    "echo 'jhw-web does not answer'; exit 1"])


def newest(run=subprocess.run):
    """-> (True | False, words). Unknown is not a yes."""
    def out(*a):
        r = run(["git"] + list(a), cwd=ROOT, capture_output=True, text=True, timeout=60)
        return (r.stdout or "").split()[0] if r.returncode == 0 and (r.stdout or "").strip() else ""
    here, main = out("rev-parse", "HEAD"), out("ls-remote", "origin", "refs/heads/main")
    if not here or not main:
        return False, "it could not be read which commit is the newest"
    return here == main, "this is commit %s, main is at %s" % (here[:7], main[:7])


def go(tag, verify, ssh, going_back=False, run=subprocess.run, sleep=time.sleep):
    """-> 0 live, 1 went back, 2 not started, 3 broken and the way back failed too. The caller holds the deploy lock."""
    if not going_back:
        ok, words = newest(run)
        if not ok:
            print("  [X] NOT DEPLOYED: %s. Only the newest version may go live." % words)
            return 2
    kept = ssh(REMEMBER, 900)
    for _ in range(2):                            # a second and third look: one lost connection is not a dead server
        if kept != NO_SERVER:
            break
        sleep(30)
        kept = ssh(REMEMBER, 900)
    if kept == NO_SERVER:                         # 1 Jan 2027: this was told as "could not be kept" while all sites were down
        print("  [X] NOT DEPLOYED: the production server does not answer. Nothing was changed by this release.")
        print("  [X] Open the site. If it does not open: DigitalOcean, the production droplet, Power, Power cycle. Then python ship.py again.")
        return 2
    if "KEPT_OK" not in kept or "BACKUP_OK" not in kept:
        why = re.search(r"NO_DATA_VOLUME|BACKUP_NO_ROOM: \d+ MB needed, \d+ MB free|BACKUP_BAD|BACKUP_NOTHING_FOUND|NOTHING_RUNS", kept)
        print("  [X] NOT DEPLOYED: the running version or its data could not be kept, so there would be no way back. Reason: %s"
              % (why.group(0) if why else "not named, see the whole log"))
        return 2
    broken = ""
    try:
        if run([sys.executable, "deploy_direct.py", "--ghcr", tag], cwd=ROOT).returncode != 0:
            broken = "the deploy"
        elif not verify():
            broken = "the check of the live site"
    except (Exception, SystemExit) as e:          # a check that crashes has not said yes
        broken = "the check of the live site (%s)" % type(e).__name__
    if not broken:
        print("  LIVE: %s" % tag)
        return 0
    print("  [X] %s failed - going back to the version that ran before" % broken)
    back = "BACK_OK" in ssh(BACK, 600)
    print("  %s" % ("the previous version runs again and answers" if back else
                    "[X] THE WAY BACK FAILED TOO. On the owner's PC: python ship.py --rollback"))
    return 1 if back else 3
