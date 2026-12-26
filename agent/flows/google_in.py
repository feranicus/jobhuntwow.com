"""google_in.py - "SIGN IN WITH GOOGLE" WITH THE SESSION HE OPENED HIMSELF (2026-12-26, his words: "in all the other ATS its better to sign in using Google account").

He signs in to Google ONCE in the live browser; every application runs in that browser, so a site's Google button then needs no password at all.
  * no password is typed here, ever. Google asks for one, for a code, or refuses the browser = back to the site, e-mail and ATS password as before;
  * only HIS addresses are picked from Google's account list (candidate.md login_emails);
  * only name, e-mail and picture are shared. A site that wants his mail, files or contacts gets nothing;
  * once per run. Never raises."""
import os
import re

HOST = re.compile(r"^https://accounts\.google\.[a-z.]+/", re.I)
# a sign-in button, not "Apply with Google" / "Autofill with Google"
BUTTON = re.compile(r"^\W*(sign ?-?(in|up)|log ?-?in|continue|register|anmelden|weiter|fortfahren|registrieren|(ü|ue)ber google anmelden|mit google (anmelden|fortfahren))\b.{0,20}(\bgoogle\b|$)", re.I)
MORE = re.compile(r"\b(gmail|google drive|contacts|kontakte|calendar|kalender)\b|see, edit|send e-?mail|\bdelete\b|l(ö|oe)schen", re.I)
ONCE = "sign in to Google once in the live browser (https://jobhw.org/novnc/live)"
LOGIN_JS = r"""() => { const v = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 2 && r.height > 2 && s.visibility !== 'hidden'; };
  const i = [...document.querySelectorAll('input,textarea,select')].filter(e => v(e) && !/^(hidden|button|submit|checkbox|radio|search|file)$/.test(e.type));
  const g = [...document.querySelectorAll('button,a,[role=button]')].filter(e => v(e) && /google/i.test(e.innerText || e.getAttribute('aria-label') || ''));
  return {fields: i.length, pw: i.filter(e => e.type === 'password').length, google: g.map(e => (e.innerText || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim())}; }"""


def allowed() -> bool:
    return os.getenv("JHW_ATS_ALLOW_SSO", "1").lower() not in ("0", "false", "no")


async def offered(page) -> bool:
    """A SIGN-IN page (not an application form) with a Google sign-in button. An open form with a Google button beside it is not one."""
    try:
        d = await page.evaluate(LOGIN_JS) or {}
    except Exception as e:
        print("[google] the page could not be read: %s" % type(e).__name__, flush=True)
        return False
    b = [t for t in d.get("google") or [] if BUTTON.search(t) and re.search("google", t, re.I)]
    login = d.get("pw") or re.search(r"/(login|signin|sign-in|auth|account)\b", page.url or "", re.I)
    return bool(b and login and int(d.get("pw") or 0) < 2 and int(d.get("fields") or 0) <= 3)


async def _google(g, mails: list, log) -> str:
    """'' = Google sent us on, else why not."""
    for _ in range(6):
        if g.is_closed() or not HOST.search(g.url or ""):
            return ""
        try:
            text = " ".join((await g.inner_text("body", timeout=4000)).split())
        except Exception:
            await g.wait_for_timeout(700) if not g.is_closed() else None
            continue
        if re.search(r"browser or app may not be secure|couldn.?t sign you in", text, re.I):
            return "Google refuses this browser"
        if await g.locator("input[type=password]:visible, input[type=email]:visible").count():
            return "Google wants a password: " + ONCE
        if re.search(r"2-step|verify it.?s you|enter the code|passkey", text, re.I):
            return "Google wants a code: " + ONCE
        hit = None
        for m in mails:
            e = g.locator("[data-identifier=%s i], [data-email=%s i]" % (_q(m), _q(m))).first
            if await e.count():
                hit = e
                break
        if hit is not None:
            log("[google] his account is signed in here, choosing it")
            await hit.click(timeout=5000)
        else:
            if MORE.search(text):
                return "the site wants more than his name and e-mail from Google"
            b = g.get_by_role("button", name=re.compile(r"^\s*(continue|allow|weiter|zulassen)\s*$", re.I)).first
            if not await b.count():
                await g.wait_for_timeout(900)
                continue
            log("[google] sharing his name and e-mail with the site")
            await b.click(timeout=5000)
        try:
            await g.wait_for_timeout(1500)
        except Exception:                                # the pop-up closed itself: that is how it ends well
            return ""
    return "" if g.is_closed() or not HOST.search(g.url or "") else "Google showed a page this code does not know"


def _q(s: str) -> str:
    return '"%s"' % re.sub(r'["\\]', "", s)


async def enter(page, mails: list, log=print) -> tuple:
    """(True, 'in') or (False, why). On False the page is back where it was."""
    mails = [m.strip() for m in mails or [] if "@" in m]
    if not (allowed() and mails):
        return False, "switched off" if mails else "none of his addresses is known"
    was, had, pop = page.url, list(page.context.pages), None
    try:
        for role in ("button", "link"):
            b = page.get_by_role(role, name=re.compile(r"google", re.I))
            for i in range(min(await b.count(), 5)):
                name = " ".join(((await b.nth(i).inner_text()) or (await b.nth(i).get_attribute("aria-label")) or "").split())
                if BUTTON.search(name) and re.search("google", name, re.I) and await b.nth(i).is_visible():
                    await b.nth(i).click(timeout=5000)
                    break
            else:
                continue
            break
        else:
            return False, "no Google sign-in button"
        g = None
        for _ in range(12):
            await page.wait_for_timeout(500)
            new = [p for p in page.context.pages if p not in had]
            pop = new[-1] if new else pop
            g = pop if pop is not None else page
            if HOST.search(g.url or "") or (pop is None and page.url != was) or (pop is not None and pop.is_closed()):
                break
        why = await _google(g, mails, log)
        if not why:
            for _ in range(10):                          # the site takes over: the button goes, or the page changes
                await page.wait_for_timeout(700)
                if not HOST.search(page.url or "") and not await offered(page):
                    log("[google] signed in with his Google session, no password typed")
                    return True, "in"
            why = "the site did not accept the Google sign-in"
    except Exception as e:
        why = "%s: %s" % (type(e).__name__, " ".join(str(e).split())[:120])
    log("[google] not this way: %s" % why)
    try:
        if pop is not None and not pop.is_closed():
            await pop.close()
        if page.url != was:
            await page.goto(was, wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_timeout(800)
    except Exception as e:
        log("[google] the way back failed: %s" % type(e).__name__)
    return False, why
