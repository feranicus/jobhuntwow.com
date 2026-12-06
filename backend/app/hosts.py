"""ONE canonical hostname, and every other name we own REDIRECTED BY THE APPLICATION.

WHY THE APP AND NOT THE PROXY. jobhw.org was redirected by a `redir` block in the shared Caddyfile,
which is one line and works -- and means the request never reaches this service, so nobody who
types the short domain appears anywhere in our event record. The operator's question is "show me
every person trying to enter jobhw.org OR jobhuntwow.com", and a redirect that happens upstream of
the only thing that writes events cannot answer it. You cannot protect what you cannot see, and you
cannot see what the proxy answered on your behalf.

So Caddy now PROXIES jobhw.org here like any other host, and this middleware issues the 301. The
request is observed first (this middleware is installed INSIDE observability's, so the 301 gets its
own evt=http line carrying host=jobhw.org), then answered in ONE hop to the canonical host, path
and query preserved.

NO OPEN REDIRECT, STRUCTURALLY. The destination host is a constant in this file; it is never read
from the request. Only hostnames on an explicit list are redirected at all -- an unknown Host that
somehow reaches us is served normally rather than bounced somewhere on its own say-so. A redirector
that takes its target from attacker-controlled input is a phishing endpoint with our certificate on
it (OWASP A01:2021, CWE-601).
"""
import os

# THE CANONICAL HOST IS jobhw.org SINCE 6 DEC 2026, AND THE DIRECTION OF THIS REDIRECT IS THE
# WHOLE POINT OF THE TRANSITION.
#
# It was "jobhuntwow.com", with jobhw.org in REDIRECT_HOSTS below. That was correct while
# jobhuntwow.com was the domain we owned and jobhw.org was the short alias pointing at it. The
# transition reverses which name is the product's address -- and nothing reversed these two lines,
# so every visitor who typed the new domain was 301'd to the OLD one. The operator found it by
# surfing to www.jobhw.org and landing on a domain the company no longer holds.
#
# A redirect to a name we do not control is worse than a dead link: whoever registers it next
# inherits our traffic, our referrers and anything a user had in the URL, under their own
# certificate. So the destination must be the name we hold, and the names we are leaving are the
# ones that bounce -- for as long as their DNS still points here, which is the only window in
# which we can hand our own visitors over.
CANONICAL = (os.environ.get("JHW_CANONICAL_HOST") or "jobhw.org").strip().lower()
# Every other name that still reaches us. Declared, never learned: a learned list is available
# only after the first request, and a Host header is attacker-controlled text.
#
# The jobhuntwow.com pair was listed here for the hand-over and was REMOVED on 6 Dec 2026, the
# same day, because the hand-over was already impossible: measured from the droplet and from
# outside, those names resolve to somebody else's server. Nothing will arrive carrying those
# Hosts, so the entries were inert - but they stay out, and in DEPARTING below, because listing a
# domain we do not control in a redirect table is how it becomes a destination by accident.
REDIRECT_HOSTS = {h.strip().lower() for h in (
    os.environ.get("JHW_REDIRECT_HOSTS") or "www.jobhw.org").split(",") if h.strip()}
# Never redirect these, whatever the Host says: the ACME challenge must answer on the name being
# validated or the certificate for that name cannot be issued, and a scanner bouncing the challenge
# would turn itself into a certificate outage for every domain on this host.
NEVER = ("/.well-known/",)

# NAMES THE COMPANY IS LEAVING, and therefore names this file must never redirect TO. One home, so
# the check below is a real comparison and not a restatement of the constant it guards.
#
# This exists because the failure was not a typo, it was a DIRECTION, and a direction looks
# perfectly reasonable in either orientation when you read one line of it. `target()` is pure and
# well tested, every test passed, and it faithfully computed the wrong destination.
DEPARTING = {"jobhuntwow.com", "www.jobhuntwow.com"}


def canonical_is_sane():
    """(ok, why). The canonical host must be a name we still hold.

    Called at import and by the deploy gate. It does NOT raise: a redirector must never be an
    outage (the same reason `dispatch` swallows). A wrong canonical serves the site un-redirected,
    which is survivable; refusing to start is not.
    """
    if not CANONICAL:
        return False, "JHW_CANONICAL_HOST is empty - nothing to redirect to"
    if CANONICAL in DEPARTING:
        return False, ("canonical host is %r, which is a domain the company is leaving. Every "
                       "visitor who types the live domain would be handed to a name we do not "
                       "control." % CANONICAL)
    if CANONICAL in REDIRECT_HOSTS:
        # Inert rather than harmful (target() returns None when h == CANONICAL), but it means two
        # lists disagree about which name is the address, and the next edit picks the wrong one.
        return False, "canonical host %r is also listed as a host to redirect away" % CANONICAL
    return True, "canonical host %s, %d alias(es) redirected here" % (CANONICAL,
                                                                     len(REDIRECT_HOSTS))


_ok, _why = canonical_is_sane()
if not _ok:
    # Printed once at import, on the only stream the container collects. Class 37: a feature
    # guarded by a derived value must say so out loud rather than fail by construction.
    print("CANONICAL HOST MISCONFIGURED: %s" % _why, flush=True)


def host_of(raw):
    """The bare hostname from a Host header: no port, lowercased, bounded."""
    return (str(raw or "").split(",")[0].split(":")[0].strip().lower())[:80]


def target(raw_host, path="/", query=""):
    """The absolute URL this request should be sent to, or None to serve it normally.

    Pure, so the property that matters -- the destination is always our canonical host -- is
    testable without a server.
    """
    h = host_of(raw_host)
    if not h or h == CANONICAL or h not in REDIRECT_HOSTS:
        return None
    p = "/" + str(path or "/").lstrip("/")          # collapse "//evil.com" to "/evil.com"
    q = str(query or "")
    if any(p.startswith(n) for n in NEVER):
        return None
    return "https://%s%s%s" % (CANONICAL, p, ("?" + q) if q else "")


def install(app):
    """Install INSIDE the observability middleware, so the redirect is an observed request.

    Starlette runs the LAST-ADDED middleware outermost, so this must be added BEFORE
    observability.install_middleware(). If it were added after, the 301 would be answered above the
    only writer of evt=http and jobhw.org would be invisible again -- the exact failure this file
    exists to fix.
    """
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import RedirectResponse

    class _Canonical(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            try:
                url = target(request.headers.get("host"), request.url.path,
                             request.url.query)
            except Exception:
                url = None                      # a redirector must never be an outage
            if url:
                return RedirectResponse(url, status_code=301)
            return await call_next(request)

    app.add_middleware(_Canonical)
    return app


def _selftest():
    fails = []

    def ck(name, cond, detail=""):
        print(("  ok   " if cond else "  FAIL ") + name + ((" - " + detail) if detail else ""))
        if not cond:
            fails.append(name)

    # DERIVED FROM THE CONSTANTS, NOT RETYPED (6 Dec 2026).
    #
    # This block named jobhuntwow.com as the canonical host and jobhw.org as the alias, because
    # that is what they were. When the move reversed them, every one of these assertions failed -
    # and the assertions were the only thing that was wrong. A selftest that hardcodes the very
    # value it is checking has to be rewritten by hand on exactly the day the value changes, and
    # it is read as a fault in the code instead (class 17).
    #
    # Worse, the ACME check below used to probe `jobhw.org`, which is now the canonical host and
    # therefore never redirects for any path at all. That check would have gone on passing while
    # measuring nothing (class 3). It now probes a host that REALLY redirects.
    alias = sorted(REDIRECT_HOSTS)[0] if REDIRECT_HOSTS else ""

    ck("the canonical host is served, never redirected", target(CANONICAL, "/tailor") is None)
    ck("an unknown host is served, never bounced on its own say-so",
       target("evil.example", "/") is None)
    ck("the canonical host is one we still hold", canonical_is_sane()[0], canonical_is_sane()[1])
    ck("there is at least one alias to redirect - otherwise everything below is vacuous",
       bool(alias), "REDIRECT_HOSTS=%s" % sorted(REDIRECT_HOSTS))

    if alias:
        ck("an alias lands on the canonical host in ONE hop, path and query intact",
           target(alias, "/pipeline", "job=7") == "https://%s/pipeline?job=7" % CANONICAL,
           str(target(alias, "/pipeline", "job=7")))
        ck("a port on the Host header is ignored", target(alias + ":443", "/") is not None)
        ck("the Host is case-insensitive", target(alias.upper(), "/") is not None)
        # THE PROPERTY, not the spelling: whatever the input, the destination is OUR host.
        evil = ["//evil.example/x", "/\\evil.example", "/x?next=https://evil.example",
                "https://evil.example/x"]
        bad = [target(alias, e, "") for e in evil]
        ck("no input can move the destination off the canonical host",
           all(u is not None and u.startswith("https://" + CANONICAL + "/") for u in bad),
           str(bad))
        ck("the ACME challenge is never redirected (a bounced challenge is a certificate outage)",
           target(alias, "/.well-known/acme-challenge/tok") is None)

    for gone in sorted(DEPARTING):
        ck("a domain we no longer control is never a destination: " + gone,
           gone not in REDIRECT_HOSTS and gone != CANONICAL)

    print("hosts selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
