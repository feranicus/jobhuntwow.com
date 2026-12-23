"""The Ever Jobs sidecar is deployed like every other container here: pinned, private, bounded,
and unable to take the site down. Structure is PARSED, never read by eye (CLAUDE.md)."""
import os
import re
import shutil
import subprocess
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FAILS = []


def check(ok, name, detail=""):
    print(("  ok    " if ok else "  FAIL  ") + name + (("   " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)


print("=" * 78)
print("ever-jobs sidecar: pinned, private, bounded, best-effort")
print("=" * 78)
ej = yaml.safe_load(open(os.path.join(ROOT, "docker-compose.everjobs.yml"), encoding="utf-8"))["services"]["ever-jobs"]
check("ports" not in ej, "no published port - only the shared network reaches it")
env = ej.get("environment") or []
check("ENABLE_API_KEY_AUTH=true" in env, "API key auth is ON")
check(not any(e.startswith(("API_KEYS=", "EVER_JOBS_API_KEY=")) for e in env),
      "the key is not in the compose file - it comes from the droplet's everjobs.env")
check(ej.get("cap_drop") == ["ALL"] and "no-new-privileges:true" in (ej.get("security_opt") or []),
      "least privilege: cap_drop ALL + no-new-privileges")
check(ej.get("user") and not str(ej.get("user")).startswith("0"), "runs non-root", ej.get("user"))
check(ej.get("read_only") is True, "read-only root filesystem")
check(bool(ej.get("mem_limit")) and bool(ej.get("cpus")), "memory and CPU limits", (ej.get("mem_limit"), ej.get("cpus")))
check(bool(ej.get("healthcheck")), "has a healthcheck")
check("ENABLE_SWAGGER=false" in env, "no public API docs on a private service")

web = yaml.safe_load(open(os.path.join(ROOT, "docker-compose.web.yml"), encoding="utf-8"))["services"]["jhw-web"]
opt = [e for e in web.get("env_file") or [] if isinstance(e, dict) and e.get("path") == "everjobs.env"]
check(opt and opt[0].get("required") is False,
      "jhw-web reads the key file OPTIONALLY - a missing sidecar never stops the site")

import deploy_direct as dd                                                     # noqa: E402
check(re.fullmatch(r"[0-9a-f]{40}", dd.EVER_JOBS_SHA or "") is not None,
      "the source is PINNED to a full commit sha", dd.EVER_JOBS_SHA)
check("docker-compose.everjobs.yml" in dd.SHIP_FILES, "the compose file ships to the droplet")
blk = "\n".join(dd.everjobs_lines())
# 22 Dec 2026: `npm ci` met a full disk because the room was made only before the NEXT build.
check(blk.count(dd.ROOM) == 1 and blk.index(dd.ROOM) < blk.index("up -d --build")
      and dd.remote_script(False).count(dd.ROOM) == 2,
      "disk room is made before the Ever Jobs build, and before jhw-web's (one home)")
_full = dd.remote_script(False)
check(_full.index(dd.STOP_IF_FULL) < _full.index("docker-compose.web.yml build --pull")
      and "exit 1" in dd.STOP_IF_FULL and "only $F GB free, not built" in blk,
      "a disk still under 3 GB after cleaning builds nothing (22 Dec 2026: it took the CRM database down)")
check(not any(w in dd.ROOM for w in ("image prune -a", "system prune", "volume", "docker rm")),
      "making room never removes a tagged image, a container or a volume")
check(dd.EVER_JOBS_SHA in blk and "codeload.github.com/ever-co/jobs/tar.gz/$EJ_SHA" in blk,
      "the droplet downloads exactly the pinned commit")
check(blk.count("EVER_JOBS_DEPLOY_FAILED") >= 2 and "exit 1" not in blk,
      "every failure is NAMED and none of them stops the deploy")
check("/dev/urandom" in blk and "chmod 600 everjobs.env" in blk and "test -s everjobs.env" in blk,
      "the key is minted ON the box, once, and the file is private")
for tag, tagged in (("build", ""), ("pull", "abc123")):
    rs = dd.remote_script(False, tagged)
    check(blk in rs, "the sidecar block runs on the %s path too" % tag)
    # BYTES ON STDIN, as tests/test_gate_integrity.py::_bash_n does: text mode on Windows turns
    # every \n into \r\n and bash chokes on the \r. That exact false failure stopped a ship.
    if shutil.which("bash"):
        r = subprocess.run(["bash", "-n"], input=rs.encode("utf-8"), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        check(r.returncode == 0, "bash -n accepts the %s payload" % tag, r.stderr.decode("utf-8", "replace").strip()[:200])
    else:
        print("  skip  bash -n on the %s payload - NOT MEASURED: no bash on this machine" % tag)

# --- the security pins (22 Dec 2026) ---------------------------------------------------------------------
import importlib.util                                                          # noqa: E402
_sp = importlib.util.spec_from_file_location("everjobs_pins", os.path.join(ROOT, "deploy", "everjobs_pins.py"))
pins = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(pins)
check("deploy/everjobs_pins.py" in dd.SHIP_FILES, "the pin script ships to the droplet")
check(blk.index("source fetched") < blk.index("deploy/everjobs_pins.py ever-jobs-src") < blk.index("up -d --build"),
      "the pins are applied after the source is fetched and before the image is built")
for _n, (_v, _cve, _why) in pins.PINS.items():
    _e = pins.LOCK.get("node_modules/" + _n) or {}
    check(_e.get("version") == _v and _e.get("integrity", "").startswith("sha512-")
          and _e.get("resolved", "").endswith("/%s-%s.tgz" % (_n, _v)), "%s: pin and lockfile entry agree" % _n, _e)
_old = {"packages": {"": {}, "node_modules/parse5": {"version": "7.3.0"}, "node_modules/effect": {"version": "3.21.0"},
                     "node_modules/deepmerge-ts": {"version": "7.1.5"}, "node_modules/zod": {"version": "4.6.7"}}}
_pkg = {"overrides": {"qs": "6.17.2"}}
_got = pins.apply(_pkg, _old)
check(sorted(_got) == ["deepmerge-ts", "effect", "parse5"] and _old["packages"]["node_modules/zod"]["version"] == "4.6.7",
      "the held-back packages are raised and nothing else is", _got)
check(_pkg["overrides"] == {"qs": "6.17.2", "parse5": "8.1.1", "deepmerge-ts": "8.0.3", "effect": "3.22.6"},
      "package.json gets the matching overrides (npm ci refuses a mismatch)", _pkg)
check("node_modules/parse5/node_modules/entities" in _old["packages"], "a pin brings the nested package it needs")
_new = {"packages": {"node_modules/parse5": {"version": "8.2.0"}}}
check(pins.apply({}, _new) == [] and _new["packages"]["node_modules/parse5"]["version"] == "8.2.0",
      "a newer upstream version is never lowered")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
