"""The ONE home for "which requests the apply browser never loads" (2026-12-11).

Ad and tracking networks add seconds to every ATS page and nothing to the form. They are ABORTED
at the browser context. NEVER listed here: a captcha (google.com/recaptcha, gstatic, hcaptcha,
challenges.cloudflare.com) - blocking one would make a human check unsolvable, which is not ours
to decide. tests/test_autopilot.py asserts both directions.
"""
from __future__ import annotations

import re

AD_RX = re.compile(
    r"^https?://([a-z0-9-]+\.)*("
    r"doubleclick\.net|googlesyndication\.com|googleadservices\.com|adservice\.google\.[a-z.]+|"
    r"googletagservices\.com|adsrvr\.org|criteo\.(com|net)|taboola\.com|outbrain\.com|"
    r"adnxs\.com|amazon-adsystem\.com|ads-twitter\.com|ads\.linkedin\.com|"
    r"hotjar\.com|clarity\.ms|fullstory\.com|mouseflow\.com"
    r")(/|:|$)", re.I)


def blocked(url: str) -> bool:
    return bool(AD_RX.match(str(url or "")))


def install_sync(ctx) -> bool:
    """Playwright SYNC context. Never raises: an ad blocker is never a reason not to apply."""
    try:
        ctx.route(AD_RX, lambda route: route.abort())
        return True
    except Exception as e:
        print("[adblock] not installed: %s: %s" % (type(e).__name__, str(e)[:120]))
        return False


async def install(ctx) -> bool:
    """Playwright ASYNC context."""
    try:
        async def _abort(route):
            await route.abort()
        await ctx.route(AD_RX, _abort)
        return True
    except Exception as e:
        print("[adblock] not installed: %s: %s" % (type(e).__name__, str(e)[:120]))
        return False


def selftest() -> int:
    must = ["https://securepubads.g.doubleclick.net/gampad/ads?x", "https://pagead2.googlesyndication.com/a.js",
            "https://www.googleadservices.com/pagead/conversion.js", "https://adservice.google.de/ddm/fls",
            "https://static.hotjar.com/c/hotjar-1.js", "https://www.clarity.ms/tag/x"]
    never = ["https://www.google.com/recaptcha/api.js", "https://www.gstatic.com/recaptcha/releases/x/recaptcha__en.js",
             "https://hcaptcha.com/1/api.js", "https://challenges.cloudflare.com/turnstile/v0/api.js",
             "https://boards.greenhouse.io/x", "https://jobs.ashbyhq.com/n8n", "https://ats.rippling.com/x",
             "https://example.com/?u=doubleclick.net", "https://notdoubleclick.net.evil.io/"]
    bad = [u for u in must if not blocked(u)] + [u for u in never if blocked(u)]
    for u in bad:
        print("[FAIL] adblock", u)
    print("[OK] adblock selftest" if not bad else "[X] adblock selftest: %d wrong" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(selftest())
