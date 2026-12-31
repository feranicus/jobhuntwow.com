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
    # Until 24 Dec 2026 the pull path compiled it too, on production, before the site. That build stood still that day and
    # took the release down. Built by GitHub now; tests/test_road.py has the pull path's own checks.
    check((blk in rs) == (not tagged), "the sidecar is compiled on the emergency road only: %s" % tag)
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
                     "node_modules/deepmerge-ts": {"version": "7.1.5"}, "node_modules/domutils": {"version": "3.2.2"},
                     "node_modules/zod": {"version": "4.6.7"}}}
_pkg = {"overrides": {"qs": "6.17.2"}}
_got = pins.apply(_pkg, _old)
check(sorted(_got) == ["deepmerge-ts", "domutils", "effect", "parse5"] and _old["packages"]["node_modules/zod"]["version"] == "4.6.7",
      "the held-back packages are raised and nothing else is", _got)
check(_pkg["overrides"] == {"qs": "6.17.2", "parse5": "8.1.1", "deepmerge-ts": "8.0.3", "effect": "3.22.6",
                              "domutils": "4.1.2"},
      "package.json gets the matching overrides (npm ci refuses a mismatch)", _pkg)
check("node_modules/parse5/node_modules/entities" in _old["packages"], "a pin brings the nested package it needs")
_new = {"packages": {"node_modules/parse5": {"version": "8.2.0"}}}
check(pins.apply({}, _new) == [] and _new["packages"]["node_modules/parse5"]["version"] == "8.2.0",
      "a newer upstream version is never lowered")

# --- nested pins (30 Dec 2026): semver 6.3.1 under the Babel build tools, CVE-2026-137201 -------------------------
for _k, (_v, _cve, _parent) in pins.NESTED.items():
    _e = pins.LOCK.get(_k) or {}
    check(_k.startswith("node_modules/%s/node_modules/" % _parent) and _e.get("version") == _v
          and _e.get("integrity", "").startswith("sha512-") and _e.get("resolved", "").endswith("-%s.tgz" % _v),
          "%s: nested pin and lockfile entry agree" % _k, _e)
_nl = {"packages": {"": {}, "node_modules/semver": {"version": "7.8.6"},
                    "node_modules/@babel/core/node_modules/semver": {"version": "6.3.1"},
                    "node_modules/@babel/helper-compilation-targets/node_modules/semver": {"version": "6.3.1"}}}
_np = {"overrides": {"glob": "^15.0.3", "cosmiconfig": {"js-yaml": "^4.3.3"}}}
_got = pins.apply(_np, _nl)
check(sorted(_got) == sorted(pins.NESTED), "both nested semver copies are raised", _got)
check(all(_nl["packages"][k]["version"] == "6.3.2" for k in pins.NESTED)
      and _nl["packages"]["node_modules/semver"]["version"] == "7.8.6",
      "the nested copies go to 6.3.2 and the top-level semver 7 is left alone", _nl)
check(_np["overrides"] == {"glob": "^15.0.3", "cosmiconfig": {"js-yaml": "^4.3.3"}, "@babel/core": {"semver": "6.3.2"},
                           "@babel/helper-compilation-targets": {"semver": "6.3.2"}},
      "package.json gets the nested override form and keeps upstream's own overrides", _np)
check(pins.apply(_np, _nl) == [], "a second run raises nothing")
_keep = {"packages": {"node_modules/@babel/core/node_modules/semver": {"version": "6.3.1"}}}
check(pins.apply({"overrides": {"@babel/core": "7.30.0"}}, _keep) == []
      and _keep["packages"]["node_modules/@babel/core/node_modules/semver"]["version"] == "6.3.1",
      "a parent that upstream overrides with a plain version is left alone (npm ci would refuse a mix)")
check(pins.label(list(pins.NESTED)[0]) == "semver 6.3.2 under @babel/core (CVE-2026-137201)", "the deploy log names it")

# --- the build files (24 Dec 2026) -----------------------------------------------------------------------
import json                                                                    # noqa: E402
import tempfile                                                                # noqa: E402
_D = ("FROM node AS builder\nCOPY package*.json ./\nRUN npm ci\nCOPY . .\nRUN npx nest build\n"
      "FROM node:26-alpine AS runtime\nRUN apk add --no-cache curl\nCMD [\"node\", \"dist/apps/api/main.js\"]\n")
_W = "module.exports = (options) => {\n  return {\n    ...options,\n    externals: [],\n  };\n};\n"
with tempfile.TemporaryDirectory() as _t:
    def _put(name, text):
        with open(os.path.join(_t, name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    def _get(name):
        with open(os.path.join(_t, name), encoding="utf-8") as fh:
            return fh.read()
    _put("package.json", "{}")
    _put("package-lock.json", json.dumps({"packages": {"": {}, "node_modules/domutils": {"version": "3.2.2"}}}))
    _put("Dockerfile", _D)
    _put("webpack.config.js", _W)
    pins.main(_t)
    _d1, _w1 = _get("Dockerfile"), _get("webpack.config.js")
    pins.main(_t)
    check(_d1 == _get("Dockerfile") and _w1 == _get("webpack.config.js") and _d1.count("domutils") == 1,
          "a second run over the same source changes nothing (the droplet keeps the source between deploys)")
    check(_d1.index("RUN npm ci") < _d1.index("node_modules/domutils/dist/index.js") < _d1.index("nest build"),
          "domutils 4 gets back the names cheerio calls, after npm ci and before the build")
    check(_d1.count(pins.RUNTIME_SLIM) == 1 and _d1.index("AS runtime") < _d1.index(pins.RUNTIME_SLIM) < _d1.index("CMD")
          and _d1.index("RUN npm ci") < _d1.index("AS runtime"),
          "the runtime stage upgrades Alpine and drops the bundled npm once; the build stage keeps npm for npm ci")
    check("apk upgrade" in pins.RUNTIME_SLIM and "/usr/local/lib/node_modules/npm" in pins.RUNTIME_SLIM,
          "busybox (Alpine) and tar, undici, http-cache-semantics, brace-expansion (bundled npm) are what it removes")
    for _bad, _why in ((_D.replace(" AS runtime", ""), "no runtime stage"),
                       (_D.replace('CMD [\"node\"', 'CMD [\"npm\", \"start\"'), "a runtime that starts with npm")):
        try:
            pins.build_files(_bad, _W, False)
            _e2 = ""
        except ValueError as e:
            _e2 = str(e)
        check(bool(_e2), "%s: the pins stop instead of building an image that cannot start" % _why, _e2)
    check("ForkTsCheckerWebpackPlugin" in _w1 and _w1.index("...options") < _w1.index("plugins:"),
          "the build runs without the second process that needed 2.7 GB")
    # a changed upstream Dockerfile: nothing at all is written, so package.json and the lockfile still agree
    _put("package.json", "{}")
    _put("package-lock.json", json.dumps({"packages": {"node_modules/domutils": {"version": "3.2.2"}}}))
    _put("Dockerfile", _D.replace("npm ci", "pnpm install"))
    try:
        pins.main(_t)
        _err = ""
    except ValueError as e:
        _err = str(e)
    check(_err and _get("package.json") == "{}", "no place for the bridge: the pins stop and leave the source as it was", _err)
if shutil.which("sh") and os.name != "nt":
    with tempfile.TemporaryDirectory() as _t:
        os.makedirs(os.path.join(_t, "node_modules/domutils/dist"))
        _f = os.path.join(_t, "node_modules/domutils/dist/index.js")
        with open(_f, "wb") as fh:
            fh.write(b"//# sourceMappingURL=index.js.map")
        subprocess.run(["sh", "-c", pins.BRIDGE_RUN[len("RUN "):]], cwd=_t, check=True, timeout=30)
        with open(_f, encoding="utf-8") as fh:
            _l = fh.read().splitlines()
        check(_l[1].startswith("export { isTag") and _l[2].startswith("export function findOneChild"),
              "the added lines are code, not the end of the comment above them", _l)
_inner = int(re.search(r"timeout -k 20 (\d+) docker compose", blk).group(1))
with open(os.path.join(ROOT, "deploy_direct.py"), encoding="utf-8") as fh:
    _src = fh.read()
_outer = int(re.search(r"full_script\(b64, env_body, with_caddy, ghcr_tag\)\.encode\(\),\s+timeout=(\d+)", _src).group(1))
check(_inner * 2 <= _outer, "a build that stands still leaves the site's own release at least half the session", (_inner, _outer))

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
