"""botcheck.py - every hour: errors of the Telegram bot, new failed forms, and is anything going out? (2026-12-25, his order)

25 Dec: he wrote 'send' twice and got "HTTPStatusError, try again in a minute" twice. Nobody but him saw it. The worker already uploads the
conversation (kind "telegram"); this reads it, counts, and mails ONE report. A scheduled task on his PC reads the mail and prepares
the fix. The mail carries the RECORDING of every form that newly failed (agent/flows/failures.py). Nothing new = no mail;
"nothing is going out" alone is said once a day. Never raises into the request that triggered it."""
import json
import os
import re
import threading
import time

EVERY_S = int(os.getenv("JHW_BOTCHECK_S", "3600"))
REPEAT_S = int(os.getenv("JHW_BOTCHECK_REPEAT_S", "6600"))      # open failures are mailed again after this long
BODY_MAX = 60000
_BUSY = threading.Lock()
ERR = re.compile(r"could not|cannot (reach|start)|refused my key|answered with error|did not answer|HTTPStatusError|\b\w+Error\b|failed|unreachable|not saved|timed out|\u26a0", re.I)
BOT = re.compile(r"(?:^(\S+Z?)\s+)?\[chat\] bot -> you: (.*)")
HIM = re.compile(r"\[chat\] you -> bot: (.*)")
ENGINE = re.compile(r"\[(?:ERR|ERROR)\] .*|\[bot\] .*(?:failed|Error).*|\[notify\] (?:TELEGRAM API|send failed).*")
_MASK = re.compile(r"[\w.+-]+@[\w.-]+|\+?\d[\d ]{8,}\d|\b\d{6,10}:AA[\w-]+")


def _state_path():
    from . import autopilot as ap
    return os.path.join(ap.logs_dir(), ".botcheck.json")


def _load() -> dict:
    try:
        with open(_state_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def errors(text: str, after: str = "") -> tuple:
    """PURE. ([{'ts','said','him'}], newest timestamp). docker's timestamps sort as text; a line without one is always new."""
    out, him, newest = [], "", after
    for ln in str(text or "").splitlines():
        ts = ln.split(" ", 1)[0] if re.match(r"\d{4}-\d\d-\d\dT", ln) else ""
        if ts and ts > newest:
            newest = ts
        h = HIM.search(ln)
        if h:
            him = h.group(1)[:120]
            continue
        b = BOT.search(ln)
        e = None if b else ENGINE.search(ln)
        said = b.group(2) if b and ERR.search(b.group(2)) else e.group(0) if e else ""
        if said and (not ts or ts > after):
            out.append({"ts": ts[:19], "said": _MASK.sub("***", said)[:300], "him": _MASK.sub("***", him) if b else ""})
    return out, newest


def numbers(now=None) -> dict:
    """What went out in 24 h, straight from the table. None = could not be read, never 0."""
    from . import autopilot as ap
    now = now or time.time()
    try:
        with ap._con() as c:
            got = dict(c.execute("SELECT state, COUNT(*) FROM items WHERE updated>=? GROUP BY state", (now - 86400,)).fetchall())
            waiting = sum(c.execute("SELECT COUNT(*) FROM items WHERE campaign=? AND state='qualified'", (x,)).fetchone()[0] for x in ap._no_send_campaigns(c))
            why = c.execute("SELECT why, COUNT(*) n FROM items WHERE updated>=? AND state IN ('hold','failed','needs_human') GROUP BY substr(why,1,40) ORDER BY n DESC LIMIT 8",
                            (now - 86400,)).fetchall()
        oc = ap.outcome_counts(1, now)
        w = ap.outcome_counts(7, now)
        tried = w["sent"] + sum(x for x, _ in w["kinds"])
        return {"rate": "%d of %d applications confirmed by the site in 7 days (%d%%)" % (w["sent"], tried, round(100 * w["sent"] / tried)) if tried else "", "kinds": oc["kinds"], "braked": oc["braked"], "confirmed": got.get("applied", 0), "stopped": sum(got.get(k, 0) for k in ("hold", "failed", "needs_human")), "waiting_for_send": waiting,
                "why": [(r[1], _MASK.sub("***", str(r[0] or ""))[:110]) for r in why]}
    except Exception as e:
        return {"confirmed": None, "stopped": None, "waiting_for_send": None, "why": [], "unread": type(e).__name__}


def failed_forms(text: str, after: str = "") -> tuple:
    """PURE. (the entries of failures.log newer than `after`, the newest timestamp)."""
    out, newest = [], after
    for block in re.split(r"(?m)^(?=##### )", str(text or "")):
        m = re.match(r"##### (\S+) \|", block)
        if m and m.group(1) > after:
            out.append(block.rstrip())
            newest = max(newest, m.group(1))
    return out, newest


def still_open(forms: list, now: float) -> list:
    """The failures of the last 24 h whose job is still not sent and not rejected. Unreadable table = all of them, never none.
    (25 Dec, 14:26: the hourly check said "nothing new" beside 46 stopped applications, because it only knew the new ones.)"""
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 86400))
    out = [(b, m.group(2)) for b in forms for m in [re.match(r"##### (\S+) \| (\S+) \|", b)] if m and m.group(1) >= since]
    try:
        from . import autopilot as ap
        with ap._con() as c:
            st = {i: (c.execute("SELECT state FROM items WHERE id=?", (i,)).fetchone() or [""])[0] for _, i in out}
    except Exception as e:
        print("[botcheck] states not read: %s" % type(e).__name__, flush=True)
        st = {}
    return [b for b, i in out if st.get(i, "") not in ("applied", "rejected", "skipped", "emailed")]


def report(errs: list, n: dict, forms=(), new=None) -> tuple:
    """PURE. (subject, body)."""
    new = len(forms) if new is None else new
    by = {}
    for e in errs:
        k = re.sub(r"\d+", "#", e["said"])[:90]
        by.setdefault(k, []).append(e)
    L = ["Errors in the Telegram conversation: %d (%d different)" % (len(errs), len(by))]
    for es in sorted(by.values(), key=len, reverse=True)[:15]:
        L.append("  %dx  %s  last %s%s" % (len(es), es[-1]["said"], es[-1]["ts"] or "?", ("  after you wrote: %s" % es[-1]["him"]) if es[-1]["him"] else ""))
    f = lambda x: "could not be read" if x is None else x  # noqa: E731
    L += ["", "Last 24 hours", "  confirmed by the site: %s" % f(n["confirmed"]), "  stopped before the end: %s" % f(n["stopped"]), "  waiting for your 'send': %s" % f(n["waiting_for_send"])]
    if n.get("rate"):                                 # THE ONE NUMBER THAT COUNTS (26 Dec: 36 of 1,003 runs, and no report had ever said so)
        L.insert(0, "RESULT: %s\n" % n["rate"])
    if n.get("braked"):
        L += ["", "BRAKE: sending is stopped, %s. The same fault hit several jobs in a row; repair it first." % ", ".join(n["braked"])]
    L += ["", "Kinds of failure (jobs, kind)"] + ["  %dx  %s" % x for x in n["kinds"]] if n.get("kinds") else []
    L += ["", "Why applications stopped"] + ["  %dx  %s" % x for x in n["why"]] if n["why"] else []
    if forms:
        L += ["", "Failed forms still open: %d, new since the last mail: %d. [x] = filled, [ ] = empty when the run ended" % (len(forms), new), ""]
        size, shown = 0, 0
        for b in forms:
            if shown and size + len(b) > BODY_MAX:
                break
            L += [b, ""]
            size, shown = size + len(b), shown + 1
        if shown < len(forms):
            L.append("%d more: Job Scout, button 'Failed forms'" % (len(forms) - shown))
    return "[jobhw.org] bot check: %d error(s), %d failed form(s) open, %d new, %s confirmed in 24 h" % (len(errs), len(forms), new, f(n["confirmed"])), "\n".join(L)


def check(now=None, mail=None) -> dict:
    from . import autopilot as ap, notify
    st, now = _load(), now or time.time()
    raw = ap.read_log("telegram")
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw or "")
    errs, newest = errors(text, str(st.get("newest") or ""))
    n = numbers(now)
    raw = ap.read_log("failures")
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw or "")
    fresh, newest_form = failed_forms(text, str(st.get("newest_form") or ""))
    forms = still_open(failed_forms(text)[0], now)
    fresh = [b for b in fresh if b in forms]
    waited = now - float(st.get("mailed") or 0)
    quiet = not errs and not fresh and not (forms and waited >= REPEAT_S) and ((n["confirmed"] or 0) > 0 or now - float(st.get("mailed") or 0) < 86400)
    sent = False
    if not quiet:
        s, b = report(errs, n, forms, len(fresh))
        sent = bool((mail or notify.email)(s, b))
    if sent or quiet:                                   # a mail that did not go out is tried again with the same errors
        st["newest"], st["newest_form"] = newest, newest_form
    if sent:
        st["mailed"] = now
    st["ts"] = now
    p = _state_path()
    with open(p + ".part", "w", encoding="utf-8") as fh:
        json.dump(st, fh)
    os.replace(p + ".part", p)
    notify._log(evt="bot_check", errors=len(errs), confirmed=n["confirmed"], mailed=sent, forms=len(forms))
    return {"errors": len(errs), "forms": len(forms), "mailed": sent, "quiet": quiet}


def maybe(now=None, start=None) -> bool:
    """Called at every upload (once a minute): starts one check in the background when the last is an hour old."""
    try:
        now = now or time.time()
        if os.getenv("ALERT_DELIVERY", "1") == "0" or now - float(_load().get("ts") or 0) < EVERY_S or not _BUSY.acquire(blocking=False):
            return False

        def run():
            try:
                check(now)
            except Exception as e:
                from . import notify
                notify._log(evt="bot_check", result="error", err=repr(e)[:160])
            finally:
                _BUSY.release()
        (start or (lambda f: threading.Thread(target=f, daemon=True).start()))(run)
        return True
    except Exception:
        return False
