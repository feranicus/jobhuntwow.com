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

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
