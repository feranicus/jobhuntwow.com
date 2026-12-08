"""ghcr.py - ONE HOME for the jhw-web image reference, and for diagnosing a failed pull.

TWO MESSAGES THAT EACH MEAN TWO UNRELATED THINGS, which is why this file exists rather than an
f-string at each call site:

  "not found" - GHCR answers an unauthorised request for a PRIVATE package with **404, not 401**.
                So a wrong image name and a missing login are the same message with opposite
                repairs. `report()` asks ANONYMOUSLY and WITH A TOKEN, and makes the DIFFERENCE
                the diagnosis.
  "denied"    - docker sends whatever `~/.docker/config.json` holds, so an EXPIRED login on the
                pulling host denies an image that is provably public. The anonymous path must
                `docker logout ghcr.io` first.

Both were paid for on the sibling project, where the repository half of the name was hardcoded in
three files while only the tag was threaded through.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request

REGISTRY = "ghcr.io"
# Accepts "ghcr.io/owner/repo" or "owner/repo"; ref() adds the registry when it is missing, so a
# workflow can pass ${{ github.repository }} unchanged.
# The default is THIS repository's package path. It used to be the sibling's
# (`feranicus/jobhuntwow.com`), which is a different repo serving a different site: a rollback run
# by hand, with no IMAGE_OWNER exported, would have pulled from the wrong namespace and reported
# "never pushed" about an image that exists. GHCR rejects uppercase, so it is lowercased here too.
NAMESPACE = (os.environ.get("IMAGE_OWNER", "ghcr.io/feranicus/jobhuntwow-app")
             .strip().rstrip("/").lower())
WEB_IMAGE = os.environ.get("WEB_IMAGE_NAME", "jhw-web").strip()
TIMEOUT = 20


def ref(image: str = WEB_IMAGE, tag: str = "latest", namespace: str | None = None) -> str:
    """The full image reference, assembled in exactly one place."""
    ns = (namespace or NAMESPACE).strip().rstrip("/")
    if ns.startswith(REGISTRY + "/"):
        ns = ns[len(REGISTRY) + 1:]
    # An image name may already be fully qualified (a workflow passing WEB_IMAGE whole).
    if image.startswith(REGISTRY + "/"):
        return "%s:%s" % (image, tag)
    if "/" in image:
        return "%s/%s:%s" % (REGISTRY, image, tag)
    return "%s/%s/%s:%s" % (REGISTRY, ns, image, tag)


def split(reference: str) -> tuple:
    """`ghcr.io/feranicus/jobhuntwow.com/jhw-web:abc` -> ('feranicus/jobhuntwow.com/jhw-web', 'abc')."""
    r = (reference or "").strip()
    if r.startswith(REGISTRY + "/"):
        r = r[len(REGISTRY) + 1:]
    if ":" in r.rsplit("/", 1)[-1]:
        repo, tag = r.rsplit(":", 1)
    else:
        repo, tag = r, "latest"
    return repo, tag


def _get(url: str, headers: dict, fetch=None) -> tuple:
    """(status, body). Status 0 means the request never completed - never a verdict."""
    if fetch is not None:
        return fetch(url, headers)
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception:
        return 0, b""


def _bearer(repo: str, token: str | None, fetch=None):
    url = "https://%s/token?scope=repository:%s:pull&service=%s" % (REGISTRY, repo, REGISTRY)
    headers = {}
    if token:
        basic = base64.b64encode(("x:%s" % token).encode()).decode()
        headers["Authorization"] = "Basic " + basic
    st, body = _get(url, headers, fetch)
    if st != 200:
        return None
    try:
        return (json.loads(body.decode("utf-8")) or {}).get("token")
    except Exception:
        return None


def manifest(repo: str, tag: str, token: str | None = None, fetch=None) -> int:
    """HTTP status for the manifest. 200 pullable · 404 absent OR forbidden · 0 transport fault."""
    bearer = _bearer(repo, token, fetch)
    headers = {"Accept": "application/vnd.oci.image.index.v1+json,"
                         "application/vnd.docker.distribution.manifest.list.v2+json,"
                         "application/vnd.docker.distribution.manifest.v2+json"}
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    st, _ = _get("https://%s/v2/%s/manifests/%s" % (REGISTRY, repo, tag), headers, fetch)
    return st


def tags(repo: str, token: str | None = None, fetch=None, limit: int = 100) -> list:
    """The tags we can SEE. [] also means 'the listing was refused' - never proof of empty."""
    bearer = _bearer(repo, token, fetch)
    headers = {}
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    st, body = _get("https://%s/v2/%s/tags/list?n=%d" % (REGISTRY, repo, limit), headers, fetch)
    if st != 200:
        return []
    try:
        return list((json.loads(body.decode("utf-8")) or {}).get("tags") or [])
    except Exception:
        return []


def report(reference: str, token: str | None = None, fetch=None) -> str:
    """What was MEASURED, just now, about why a pull failed. Never raises, never prints a token."""
    repo, tag = split(reference)
    lines = ["  GHCR could not serve %s. What was measured, just now:" % reference,
             "    repository      %s" % repo,
             "    tag             %s" % tag]
    anon = manifest(repo, tag, None, fetch)
    lines.append("    anonymous       HTTP %s" % anon)
    auth = None
    if token:
        auth = manifest(repo, tag, token, fetch)
        lines.append("    with token      HTTP %s" % auth)
    else:
        lines.append("    with token      NOT TESTED - no token was given to this check, so "
                     "'private' and 'absent' cannot be told apart here")
    seen = tags(repo, token, fetch)
    if seen:
        lines.append("    tags present    %s" % ", ".join(seen[:12]))

    # ORDER MATTERS, and this is where the sibling's version has a branch it can never reach.
    # ANONYMOUS-200 and WITH-TOKEN-200 are different facts with different repairs, so the
    # difference is tested FIRST; folding them into one "is pullable" line throws away the only
    # thing asking twice bought.
    if auth == 200 and anon != 200:
        lines.append("    => the package is PRIVATE: anonymous is refused, the token works. Give "
                     "the pulling job `packages: read` and a token, or make the package public "
                     "once in the GitHub UI.")
    elif anon == 200 or auth == 200:
        lines.append("    => the image IS pullable. The host doing the pull is not logged in to "
                     "ghcr.io, or is using a stale login: `docker logout ghcr.io` then log in.")
    elif token and anon in (401, 403, 404) and auth in (401, 403, 404):
        lines.append("    => nothing answers under this name. It was most likely never pushed - "
                     "compare IMAGE_OWNER in the build job against WEB_IMAGE in the pull.")
    elif not anon:
        lines.append("    => the registry did not answer at all. Nothing is concluded from this; "
                     "it is a network fault, not a verdict about the image.")
    if seen and tag not in seen:
        lines.append("    => the repository EXISTS and this tag is NOT in it.")
    return "\n".join(lines)


def _selftest() -> int:
    fails = []

    def ck(c, m, extra=""):
        print(("  ok   " if c else "  FAIL ") + m + (("   " + str(extra)[:110]) if extra else ""))
        if not c:
            fails.append(m)

    print("[ghcr] one home for the image name, and a diagnosis that distinguishes two causes")
    ck(ref("jhw-web", "abc123", "feranicus/jobhuntwow.com")
       == "ghcr.io/feranicus/jobhuntwow.com/jhw-web:abc123",
       "a bare namespace gets the registry prefix")
    ck(ref("jhw-web", "abc123", "ghcr.io/feranicus/jobhuntwow.com")
       == "ghcr.io/feranicus/jobhuntwow.com/jhw-web:abc123",
       "...and a namespace that already carries it is not doubled")
    ck(ref("ghcr.io/feranicus/jobhuntwow.com/jhw-web", "t1")
       == "ghcr.io/feranicus/jobhuntwow.com/jhw-web:t1",
       "a fully-qualified image name passes through with just the tag")
    ck(split("ghcr.io/o/r/jhw-web:deadbeef") == ("o/r/jhw-web", "deadbeef"),
       "split() is the inverse")
    ck(split("ghcr.io/o/r/jhw-web") == ("o/r/jhw-web", "latest"),
       "...and a missing tag is 'latest', not a crash")

    # THE FIXTURE IS PROVEN FIRST, because a fixture that does not reproduce the condition under
    # test is a test of the fixture. My first one handed out the SAME bearer whether or not Basic
    # credentials were sent, so "anonymous" and "with token" hit the identical branch and the
    # PRIVATE case could never arise. GHCR really does mint a token either way; what differs is
    # what that token is then allowed to fetch. So the fake mints TWO distinguishable bearers and
    # the manifest handler keys off which one arrives - the same shape as the registry.
    def fake(status_map):
        def _f(url, headers):
            if "/token?" in url:
                had_basic = (headers.get("Authorization", "") or "").startswith("Basic ")
                return 200, json.dumps({"token": "AUTHED" if had_basic else "ANON"}).encode()
            authed = headers.get("Authorization", "") == "Bearer AUTHED"
            for frag, (anon_st, auth_st) in status_map.items():
                if frag in url:
                    return (auth_st if authed else anon_st), b"{}"
            return 404, b""
        return _f

    _f = fake({"/manifests/": (404, 200)})
    ck(manifest("o/r", "t", None, _f) == 404 and manifest("o/r", "t", "tok", _f) == 200,
       "the fixture really does tell an anonymous pull from an authenticated one")

    r = report("ghcr.io/o/r/jhw-web:t", token=None,
               fetch=fake({"/manifests/": (404, 404)}))
    ck("NOT TESTED" in r,
       "with NO token, 'private' and 'absent' are NOT told apart - and it says so")
    r = report("ghcr.io/o/r/jhw-web:t", token="tok",
               fetch=fake({"/manifests/": (404, 200), "/tags/list": (404, 404)}))
    ck("PRIVATE" in r and "anonymous is refused" in r,
       "404 anonymous + 200 with a token = PRIVATE, not 'missing' and not a bare 'pullable'")
    r = report("ghcr.io/o/r/jhw-web:t", token="tok",
               fetch=fake({"/manifests/": (404, 404), "/tags/list": (404, 404)}))
    ck("never pushed" in r, "404 both ways = it was never pushed under this name")
    r = report("ghcr.io/o/r/jhw-web:t", token="tok",
               fetch=fake({"/manifests/": (200, 200), "/tags/list": (404, 404)}))
    ck("not logged in" in r, "200 anonymous = the image is fine; the PULLING HOST is not")
    r = report("ghcr.io/o/r/jhw-web:t", token="tok",
               fetch=fake({"/manifests/": (0, 0), "/tags/list": (404, 404)}))
    ck("Nothing is concluded" in r,
       "a transport fault concludes NOTHING - absence of evidence is never a finding")
    ck(tags("o/r", None, fake({"/tags/list": (403, 403)})) == [],
       "a refused listing returns [] ...")
    ck("tags present" not in report("ghcr.io/o/r/jhw-web:t", None,
                                    fake({"/manifests/": (404, 404), "/tags/list": (403, 403)})),
       "...and [] is never printed as 'the repository is empty'")
    # A DISTINCTIVE value, not "tok": the report legitimately contains the WORD "token", and an
    # assertion that matches a string the text also contains measures nothing. (Same defect class
    # the estate has logged five times; it fired here on the first run.)
    _secret = "ghp_zQ7NOTAREALTOKEN9"
    ck(_secret not in report("ghcr.io/o/r/jhw-web:t", _secret,
                             fake({"/manifests/": (404, 404), "/tags/list": (404, 404)})),
       "the token value never appears in the report")
    print("ghcr selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
