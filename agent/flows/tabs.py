"""tabs.py - ONE JOB, ONE TAB (2026-12-25, Open Cosmos: 27 steps, ten tabs, and half of them a different job).

"Apply on <employer>" opens the employer's page in a NEW tab. The engine kept looking at the old one, saw "nothing changed", and pressed
again; then it pressed Apply on another job of the same company. Now a click is followed into the tab it opened, a tab that is not the
application is closed, and a page that is clearly another job is left at once. Whether a page is another job is arithmetic, never a model."""
import re

APPLY_RX = re.compile(r"\bappl(y|ication)|bewerb|i.?m interested|postuler|candidat|solicitar|inscri|aplikuj", re.I)
ROLE_RX = re.compile(r"\b(manager\w*|engineer\w*|head|lead\w*|director|developer|analyst|architect|consultant|designer|specialist|officer|coordinator|scientist|"
                     r"administrator|owner|executive|recruiter|accountant|assistant|associate|leiter\w*|berater\w*|entwickler\w*|\w*ingenieur\w*)\b", re.I)
NOT_FORM = re.compile(r"^https?://([\w.-]*\.)?(facebook|twitter|x|instagram|youtube|t|wa|google|goo)\.(com|me|gl)/|/(privacy|terms|cookies?|datenschutz|impressum|agb)\b", re.I)
_FILLER = {"the", "and", "for", "with", "der", "die", "das", "und", "of", "in", "at", "to", "jobs", "job", "remote", "hybrid", "senior", "sr"}
HEAD_JS = "() => [...document.querySelectorAll('h1')].map(e => (e.innerText || '').replace(/\\s+/g, ' ').trim()).filter(Boolean).slice(0, 3)"
WAIT_MS = 3000


def words(t: str) -> list:
    t = re.sub(r"\((?:m/w/d|w/m/d|f/h|h/f|m/f/d|all genders)\)", " ", str(t or "").lower())
    return [w for w in re.findall(r"[a-z0-9\u00c0-\u024f]{2,}", t) if w not in _FILLER]


def other_job(want: str, heads: list) -> str:
    """PURE. The headline that names a DIFFERENT job, or ''. Only a headline that reads like a job title and shares less than half of
    his job's words counts; "Apply now", the company's name or no headline at all say nothing."""
    w = set(words(want))
    if len(w) < 2:                               # "PM", "Projektleiter": one word is no evidence against a page
        return ""
    jobs = [h for h in heads or [] if ROLE_RX.search(h) and len(h) <= 120]
    if not jobs or any(len(w & set(words(h))) * 2 >= len(w) for h in jobs):
        return ""
    return jobs[0]


async def _heads(page) -> list:
    try:
        return list(await page.evaluate(HEAD_JS) or [])
    except Exception:
        return []


async def follow(ctx, page, before, label: str, title: str, filled: bool, log=print) -> tuple:
    """After a click. -> (the page to go on with, what to tell the model or ''). `before` = the tabs that were open before the click."""
    new = []
    if ctx is None:
        return page, ""
    for _ in range(WAIT_MS // 300):
        new = [p for p in ctx.pages if p not in before]
        if new or getattr(page, "is_closed", lambda: False)():
            break
        await page.wait_for_timeout(300)
    if not new:
        return page, ""
    tab, note = new[-1], ""
    for p in new[:-1]:
        await _close(p, log)
    try:
        for _ in range(20):                      # a redirect link starts as about:blank
            if str(tab.url or "").startswith("http"):
                break
            await tab.wait_for_timeout(300)
        await tab.wait_for_load_state("domcontentloaded", timeout=20000)
        await tab.wait_for_timeout(1200)
    except Exception as e:
        log("the new tab is slow: %s" % type(e).__name__)
    url = str(tab.url or "")
    if not url.startswith("http"):
        note = "it opened an empty tab"
    elif NOT_FORM.search(url):
        note = "it opened a page that is not the application (%s)" % url[:80]
    elif filled and not APPLY_RX.search(label or ""):
        note = "it opened an information page; the form is on this page"
    else:
        o = other_job(title, await _heads(tab))
        # HIS OWN POSTING'S APPLY LINK IS RIGHT, whatever the employer calls the job there ("Projektleiter" -> "Project Manager")
        w = set(words(title))
        ours = any(len(w & set(words(h))) * 2 >= len(w) for h in await _heads(page)) if w else False
        if o and not (ours and APPLY_RX.search(label or "")):
            note = "it opened ANOTHER JOB (%s)" % o[:80]
    if note:
        await _close(tab, log)
        log("the new tab was closed: %s" % note)
        return page, "(%r: %s. The tab was closed. Do not press it again.)" % (label[:60], note)
    tab.set_default_timeout(8000)
    await tab.bring_to_front()
    if not filled:                               # nothing of his is in the old one
        await _close(page, log)
    log("the application opened in a new tab - going on there: navigated to %s" % url[:160])
    return tab, "(The application is now on this page.)"


async def _close(p, log=print) -> None:
    try:
        await p.close()
    except Exception as e:
        log("a tab could not be closed: %s" % type(e).__name__)
