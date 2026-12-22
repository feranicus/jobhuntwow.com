"""THE CVE FIXES CANNOT QUIETLY COME BACK (2026-12-20, JOBHW_CVE_STATUS_2026-12-20.md). Offline: reads the
committed manifests and lockfiles - exactly what the images install (`pip install -r`, `npm ci`).

  backend   starlette 0.46.2 (7 CVEs, upload-reachable) -> 1.7.0 via fastapi 0.141; pypdf 5.9.0 (67 CVEs,
            PdfReader on uploaded CVs) -> 6.21.4; EVERY line an exact pin (a range froze an unknown version).
  frontend  vite 5.4.21 (CRITICAL) -> 6.4.6; postcss / source-map-js / semver / esbuild lifted; npm ci.
  stagehand undici 5.29.0 + @fastify/busboy (HIGH) -> undici 6.29.2 override; a committed lockfile; npm ci.
  bot       httpx unpinned -> 0.29.0."""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


def V(s):
    return tuple(int(x) for x in re.findall(r"\d+", str(s))[:3])


def read(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


def code(*p):
    """The file without its comment lines - a check must not match its own explanation (class 10)."""
    return "\n".join(l for l in read(*p).splitlines() if not l.lstrip().startswith("#"))


# --- backend ------------------------------------------------------------------------------------------------
PY_FLOORS = {"starlette": "1.3.1", "fastapi": "0.141.0", "pypdf": "6.21.4", "pillow": "13.0.0",
             "python-multipart": "0.0.18"}
pins, ranges = {}, []
for raw in read("backend", "requirements.txt").splitlines():
    line = raw.split("#", 1)[0].strip()
    if not line:
        continue
    m = re.match(r"^([A-Za-z0-9_.\-]+)(\[[^\]]+\])?\s*==\s*([0-9][0-9A-Za-z.]*)\s*(;.*)?$", line)
    if not m or "*" in line:
        ranges.append(line)
        continue
    pins[m.group(1).lower()] = m.group(3)
ck(len(pins) >= 30, "the backend requirements were read (direct AND transitive)", len(pins))
ck(not ranges, "EVERY backend line is an exact pin - no range, no wildcard", ranges)
for name, floor in PY_FLOORS.items():
    ck(name in pins and V(pins[name]) >= V(floor), "%s >= %s" % (name, floor), pins.get(name))
ck(V(pins.get("fastapi", "0")) >= (0, 141), "fastapi no longer caps starlette below the fixes", pins.get("fastapi"))

# --- frontend -----------------------------------------------------------------------------------------------
JS_FLOORS = {"vite": "6.4.6", "postcss": "8.5.23", "source-map-js": "1.3.0", "semver": "6.3.2",
             "esbuild": "0.25.0", "react-router": "7.18.3", "react-router-dom": "7.18.3"}


def lock_versions(rel):
    lk = json.loads(read(*rel))
    out = {}
    for path, meta in (lk.get("packages") or {}).items():
        if "node_modules/" in path:
            out.setdefault(path.rsplit("node_modules/", 1)[1], []).append(meta.get("version", "0"))
    return lk, out


lk, fe = lock_versions(("frontend", "package-lock.json"))
ck(lk.get("lockfileVersion", 0) >= 2 and len(fe) > 20, "the frontend lockfile was read", len(fe))
for name, floor in JS_FLOORS.items():
    vs = fe.get(name) or []
    ck(vs and all(V(v) >= V(floor) for v in vs), "frontend %s >= %s (every copy in the tree)" % (name, floor), vs)
pj = json.loads(read("frontend", "package.json"))
loose = {k: v for sec in ("dependencies", "devDependencies") for k, v in (pj.get(sec) or {}).items()
         if not re.fullmatch(r"\d+\.\d+\.\d+", v)}
ck(not loose, "frontend package.json: every dependency an exact version", loose)
ck("--host" not in json.dumps(pj.get("scripts")), "the dev/preview servers no longer listen on the LAN (vite --host)")
dw = code("Dockerfile.web")
ck("RUN npm ci" in dw and "npm install" not in dw.split("FROM python")[0] and "package-lock.json*" not in dw,
   "Dockerfile.web builds the COMMITTED lockfile (npm ci, lockfile required)")

# --- the base of the shipped image (22 Dec 2026: Debian 13 under python:3.12-slim had 65 HIGH with no fix) ----
final = dw[dw.rindex("\nFROM "):]
ck(final.startswith("\nFROM ubuntu:24.04"), "jhw-web runs on ubuntu:24.04, where the OS packages are patched", final[:40])
ck(re.search(r"ARG OS_PATCH_LEVEL=\d{4}-\d\d-\d\d", final) and "$OS_PATCH_LEVEL" in final
   and final.index("$OS_PATCH_LEVEL") < final.index("apt-get upgrade -y"),
   "the OS upgrade layer is keyed by a committed date (a cached layer upgrades nothing)")
ck("/usr/local/bin/python" in final and "tzdata" in final, "`python` and tzdata are there, as on the slim image")
ck(0 < final.index("-r requirements.txt") < final.index("pip uninstall -y") < final.index("purge -y python3-pip"),
   "pip and its vendored certifi leave the image once the manifest is installed")
ck(any("--ignore-installed" in ln and "-r requirements.txt" in ln for ln in final.splitlines()),
   "the pinned pip goes in BESIDE Ubuntu's (22 Dec 2026: 'Cannot uninstall pip 24.0 ... installed by debian')")

# --- stagehand ----------------------------------------------------------------------------------------------
lk2, sh = lock_versions(("agent", "stagehand-svc", "package-lock.json"))
ck(sh.get("undici") and all(V(v) >= (6, 29, 1) for v in sh["undici"]), "stagehand: undici >= 6.29.1 everywhere", sh.get("undici"))
ck(not sh.get("@fastify/busboy"), "stagehand: @fastify/busboy (undici 5's multipart parser) is gone", sh.get("@fastify/busboy"))
spj = json.loads(read("agent", "stagehand-svc", "package.json"))
ck(all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in (spj.get("dependencies") or {}).values())
   and (spj.get("overrides") or {}).get("undici"), "stagehand package.json: exact pins and the undici override", spj)
sd = code("agent", "stagehand-svc", "Dockerfile")
ck("npm ci" in sd and "package-lock.json" in sd and "npm install" not in sd, "stagehand Dockerfile: npm ci on the lockfile")
gi = read("agent", ".gitignore")
ck("!stagehand-svc/package-lock.json" in gi, "...and the lockfile is not swallowed by agent/.gitignore's *.json")

# --- bot ----------------------------------------------------------------------------------------------------
bd = code("agent", "bot", "Dockerfile")
ck(re.search(r"pip install[^\n]*\bhttpx==\d+\.\d+\.\d+", bd) is not None, "bot image: httpx is an exact pin")

# --- the checks can fail ------------------------------------------------------------------------------------
ck(V("0.46.2") < V(PY_FLOORS["starlette"]) and V("5.9.0") < V(PY_FLOORS["pypdf"]) and V("5.4.21") < V(JS_FLOORS["vite"])
   and not re.fullmatch(r"\d+\.\d+\.\d+", "^5.4.8"), "NEGATIVE: the old versions and a caret range are refused")
print("-" * 70)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
