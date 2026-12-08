"""estate.py - the droplets this project deploys to. ONE HOME, read by everything.

Why this file exists at all: `JHW_STAGING_HOST` was an env var with no default, so
`gate.staging_host()` returned "" on every machine that had not exported it, the gate printed
SKIP, and the release continued UNVALIDATED. It said so out loud, which is the only reason this
was a known gap and not a silent one - but a safety net that is off by default on every machine
is not a safety net, it is a note. The twin is paid for (same size, image and region as
production, on purpose, because the gate REBOOTS it) and it has one address. That address belongs
in the repo, next to the production address that has always been in the repo.

The sibling project does exactly this: `stagegate.STAGING` carries the literal, overridable by
`STAGING_HOST`. Mirroring it here means `ci_key.deploy_hosts()`-shaped code on either side reads
the same shape, and an operator who learns one learns both.

NOTHING SECRET LIVES HERE. An IP address is not a credential; the credential is the key that
opens it, which is never in git. Committing the address makes it auditable and makes a change to
it a reviewable diff instead of an env var somebody set once on one laptop.
"""
from __future__ import annotations

import os

# --------------------------------------------------------------------------- the two droplets
PRODUCTION = "64.225.108.200"          # FRA1. Every live site, behind ONE shared Caddy.
STAGING = "165.245.244.174"            # FRA1, same size/image/region. The gate reboots THIS one.

# The names an operator or a CI job may use to override either address. BOTH spellings are
# accepted for staging: this repo has always said JHW_STAGING_HOST, the sibling's CI says
# STAGING_HOST, and a job copied from one to the other must not silently deploy to the default.
STAGING_ENV = ("JHW_STAGING_HOST", "STAGING_HOST")
PRODUCTION_ENV = ("DROPLET_HOST",)

# The one value that turns the gate OFF, and it has to be typed. "" no longer means "skip" -
# that is how every release came to be unvalidated.
OFF = ("none", "off", "0", "skip", "-")


def _first(names, default):
    for n in names:
        v = (os.environ.get(n) or "").strip()
        if v:
            return v
    return default


def staging_host() -> str:
    """The twin's address, or "" when somebody has deliberately switched the gate off.

    "" is reachable ONLY by typing JHW_STAGING_HOST=none (or off/0/skip/-). An unset variable
    gives the committed twin, because the common case must be the safe one."""
    v = _first(STAGING_ENV, STAGING)
    return "" if v.lower() in OFF else v


def production_host() -> str:
    return _first(PRODUCTION_ENV, PRODUCTION)


def twin_is_production() -> bool:
    """A gate that reboots PRODUCTION is not a gate, it is an outage with a verdict attached."""
    return staging_host() == production_host() and staging_host() != ""


def _selftest() -> int:
    fails = []

    def ck(c, m):
        print(("  ok   " if c else "  FAIL ") + m)
        if not c:
            fails.append(m)

    print("[estate] the twin is configured by default")
    keep = {n: os.environ.pop(n, None) for n in STAGING_ENV + PRODUCTION_ENV}
    try:
        ck(staging_host() == STAGING,
           "an UNSET environment gives the committed twin, not '' - this is the whole fix")
        ck(production_host() == PRODUCTION, "...and production likewise")
        ck(not twin_is_production(),
           "the twin is not production (a gate that reboots production is an outage)")

        os.environ["JHW_STAGING_HOST"] = "10.0.0.9"
        ck(staging_host() == "10.0.0.9", "this repo's own variable still overrides")
        os.environ.pop("JHW_STAGING_HOST")

        os.environ["STAGING_HOST"] = "10.0.0.8"
        ck(staging_host() == "10.0.0.8",
           "the SIBLING's variable name works too - a CI job copied across must not deploy to "
           "the default twin by accident")
        os.environ.pop("STAGING_HOST")

        for off in OFF:
            os.environ["JHW_STAGING_HOST"] = off
            ck(staging_host() == "", "the gate can be switched off, but only by typing %r" % off)
            os.environ.pop("JHW_STAGING_HOST")

        os.environ["JHW_STAGING_HOST"] = "  "
        ck(staging_host() == STAGING,
           "whitespace is not a decision - it falls back to the committed twin")
        os.environ.pop("JHW_STAGING_HOST")

        os.environ["JHW_STAGING_HOST"] = PRODUCTION
        ck(twin_is_production(),
           "pointing the twin at production is DETECTABLE, so the gate can refuse it")
        os.environ.pop("JHW_STAGING_HOST")
    finally:
        for n, v in keep.items():
            if v is not None:
                os.environ[n] = v
    print("estate selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
