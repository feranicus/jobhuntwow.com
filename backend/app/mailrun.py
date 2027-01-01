"""mailrun.py - "RESTART ALT EMAIL" (2026-12-27, his order): the letters for every job that stopped or that had only the general mail.

  * `plan`    sorts his jobs. Letters: failed, on hold, needs you, and any job whose company got only jobs@ / info@. First scored again: no verdict (Models unavailable, Models down) or no papers yet;
              those run the normal way, and a form that then fails sends its four letters by itself. Left alone: rejected, skipped or paused by him, a duplicate, a closed posting, a form whose Submit
              was pressed (it may have arrived).
  * `take`    hands the worker one job at a time, GAP_S apart, so forms go on in between. The job's own state is NEVER touched while it waits or runs: a crash can lose a turn, it can not make an
              applied job look unapplied.
  * It waits by itself at Google's daily limit and when too many guessed addresses came back (mailapply).
Every rule of a mail (his own rules, proven company, one letter a week to a person, never twice) stays in mailapply."""
from __future__ import annotations

import json
import os
import re
import time
import uuid

GAP_S, LEASE_S, TRIES = 15, 2400, 2
_LEFT = re.compile(r"^(Skipped by you|Paused by you|Rejected by you|Duplicate of|Applied by you)", re.I)
GONE = "No longer online"                              # flows/gone.py::PREFIX, the same words
_NO_VERDICT = re.compile(r"models? (unavailable|down|disagree)|AI allowance|no quorum|only \d+ model", re.I)


def _table(c):
    c.execute("CREATE TABLE IF NOT EXISTS mail_run(item TEXT PRIMARY KEY, owner TEXT, run TEXT, ts REAL, state TEXT, worker TEXT, lease REAL, tries INTEGER, result TEXT, done REAL)")


def sort_out(rows: list, general: set, people: set) -> dict:
    """PURE. rows: items with `papers` (are its documents there). general: items whose company got the general mail; people: items where a person was written to. -> {letters, again, left}"""
    from . import autopilot as AP
    out = {"letters": [], "again": [], "left": []}
    for r in rows:
        why, st, only = str(r.get("why") or ""), r["state"], r["id"] in general and r["id"] not in people
        if r["id"] in people or not (st in ("failed", "hold", "needs_human") or (only and st == "applied")):
            continue
        fit = AP.fit_of(r.get("score"), st, "")
        if _LEFT.search(why) or fit.get("by") == "him" or int(r.get("handoff") or 0) or (AP.MAYBE_SENT.search(why) and not only):
            out["left"].append(r)
        elif only:
            out["letters"].append(r)
        elif fit["verdict"] != "qualified" or _NO_VERDICT.search("%s %s" % (why, fit["why"])):
            out["again"].append(dict(r, to="queued"))
        elif not r.get("papers"):
            out["again"].append(dict(r, to="qualified"))
        else:
            out["letters"].append(r)
    return out


OUTAGE = re.compile(r"Submit was pressed|could not be redone|words in common|did not answer|could not be reached|not finished|HTTP 5\d\d|limit of|switched off", re.I)
FILL_DAYS = 7


def missing(rows: list, seen: dict, linkedin: bool = True) -> dict:
    """PURE. HIS BUTTON "SEND ALL MISSING EMAILS" (29 Dec 2026): every job without letters and every job that got only a part, in ANY search, also a paused one.
    seen: general {item: state of the general mail}, people {item: how many persons were written to}, li = items with a profile, tried = items this button had in the last FILL_DAYS, moved = items whose card is past "applied" or rejected.
    rows carry `papers` and `no` (why no letter may leave). -> {new, partly, sent (the form went out or may have, no letter yet), again, li, tried, left}"""
    from . import autopilot as AP
    out = {k: [] for k in ("new", "partly", "sent", "again", "li", "tried", "left")}
    for r in rows:
        i, st, why, g = r["id"], r["state"], str(r.get("why") or ""), seen["general"].get(r["id"], "failed")
        fit = AP.fit_of(r.get("score"), st, "")
        if _LEFT.search(why) or fit.get("by") == "him" or int(r.get("handoff") or 0) or i in seen["moved"] or g not in ("sent", "bounced", "yours", "failed"):
            out["left"].append(r)
        elif st in ("failed", "hold", "needs_human") and not AP.MAYBE_SENT.search(why) and g == "failed" and (fit["verdict"] not in ("qualified", "rejected") or _NO_VERDICT.search("%s %s" % (why, fit["why"]))):
            out["again"].append(dict(r, to="queued"))
        elif r.get("no"):
            out["left"].append(r)
        elif g != "failed" and seen["people"].get(i, 0) >= 3:
            if linkedin and i not in seen["li"]:
                out["li"].append(r)
        elif not r.get("papers"):
            if st in ("failed", "hold", "needs_human") and not AP.MAYBE_SENT.search(why):
                out["again"].append(dict(r, to="qualified"))
            else:
                out["left"].append(r)
        elif i in seen["tried"]:
            out["tried"].append(r)
        else:
            out["partly" if g != "failed" else "sent" if st == "applied" or AP.MAYBE_SENT.search(why) else "new"].append(r)
    return out


def _box(owner: str) -> bool:
    """Is there a way out for this account's letters? The company's service account, or the mailbox the person connected."""
    from . import mailapply as MA, members as MB
    w = MB.route(owner)
    return bool(MA.sender() and os.environ.get("GMAIL_SA_B64")) if w == "workspace" else bool(w)


def _papers(owner: str, job_id: str) -> bool:
    if not job_id:
        return False
    from . import mailapply as MA
    try:
        return bool(MA.documents(owner, job_id)[0])
    except Exception:
        return False


def plan(owner: str) -> dict:
    from . import autopilot as AP, mailapply as MA
    with AP._lock, AP._con() as c:
        MA._table(c)
        _table(c)
        rows = [dict(r) for r in c.execute("SELECT * FROM items WHERE owner=? AND state IN ('failed', 'hold', 'needs_human', 'applied')", (owner,))]
        general = {r[0] for r in c.execute("SELECT item FROM mail_apply WHERE state IN ('sent', 'bounced', 'yours')")}
        people = {r[0] for r in c.execute("SELECT item FROM mail_people WHERE state NOT IN ('nobody', 'failed')")}
        busy = {r[0] for r in c.execute("SELECT item FROM mail_run WHERE state IN ('waiting', 'running')")}
    rows = [r for r in rows if r["id"] not in busy]
    for r in rows:
        r["papers"] = r["state"] != "applied" and r["id"] not in general and _papers(owner, r.get("job_id") or "")
    return dict(sort_out(rows, general, people), busy=len(busy))


def fill_plan(owner: str) -> dict:
    from . import autopilot as AP, linkedin as LI, mailapply as MA, tracker as T
    now = time.time()
    with AP._lock, AP._con() as c:
        MA._table(c)
        _table(c)
        LI._table(c)
        rows = [dict(r) for r in c.execute("SELECT * FROM items WHERE LOWER(owner)=? AND state IN ('qualified', 'failed', 'hold', 'needs_human', 'applied')", (owner,))]
        busy = {r[0] for r in c.execute("SELECT m.item FROM mail_run m JOIN items i ON i.id=m.item WHERE m.state='running' OR (" + _WAITING + ") UNION SELECT item FROM li_search WHERE state='waiting' OR (state='running' AND lease>?)", (True, now))}      # one that waits in a paused search is taken over
        live = {r[0] for r in c.execute("SELECT id FROM campaigns WHERE state='active'")}
        seen = {"general": {r[0]: r[1] for r in c.execute("SELECT item, state FROM mail_apply")},
                "people": {r[0]: r[1] for r in c.execute("SELECT item, COUNT(*) FROM mail_people WHERE state NOT IN ('nobody', 'failed') GROUP BY item")},
                "li": {r[0] for r in c.execute("SELECT item FROM li_people UNION SELECT item FROM mail_people WHERE source LIKE '%linkedin.com/in/%' UNION SELECT item FROM li_search WHERE state='done' AND ts>?", (now - FILL_DAYS * 86400,))},
                "tried": {r[0] for r in c.execute("SELECT item, result FROM mail_run WHERE run LIKE 'all-%' AND state='done' AND done>?", (now - FILL_DAYS * 86400,)) if not OUTAGE.search(r[1] or "")}, "moved": set()}
    n = sum(r["id"] in busy for r in rows)
    # a qualified job without papers in a search that runs gets papers and letters by itself
    rows = [r for r in rows if r["id"] not in busy and not (r["state"] == "qualified" and not r.get("job_id") and r["campaign"] in live)]
    for r in rows:
        r["papers"], r["no"] = _papers(owner, r.get("job_id") or ""), AP.may_mail(dict(r, handoff=0))
        card = T.get(r["job_id"]) if r.get("job_id") else {}
        if card and T.canon_stage(card.get("stage") or "tailored") not in ("tailored", "applied"):
            seen["moved"].add(r["id"])
    return dict(missing(rows, seen, AP.full(owner)), busy=n)


def fill(owner: str, dry: bool = False, sent: bool = False) -> dict:
    """The button "Send all missing emails". sent = also the jobs whose form went out before letters existed (asked separately). No form is opened by this and no search is resumed."""
    from . import autopilot as AP, linkedin as LI, mailapply as MA, members as MB
    owner, now = str(owner or "").strip().lower(), time.time()
    if MB.mail_off(owner):
        return {"ok": False, "why": MB.mail_off(owner)}
    if not MA.enabled() or not _box(owner):
        return {"ok": False, "why": "email applications are switched off, or the mail account is not configured"}
    p = fill_plan(owner)
    out = {"ok": True, "dry": dry, "busy": p["busy"], **{k: len(p[k]) for k in ("new", "partly", "sent", "again", "li", "tried", "left")}}
    if dry:
        return out
    run, go = ("all-yes-" if sent else "all-") + uuid.uuid4().hex[:8], p["new"] + p["partly"] + (p["sent"] if sent else [])
    with AP._lock, AP._con() as c:
        _table(c)
        LI._table(c)
        for r in go:
            c.execute("INSERT OR REPLACE INTO mail_run VALUES (?,?,?,?,'waiting','',0,0,'',0)", (r["id"], owner, run, now))
            AP._event(c, r["id"], r.get("campaign") or "", "ALT EMAIL: you pressed Send all missing emails, this job waits for its letters")
        for r in p["li"]:
            c.execute("INSERT OR REPLACE INTO li_search VALUES (?,?,?,'waiting','',0,'')", (r["id"], owner, now))
            AP._event(c, r["id"], r.get("campaign") or "", "LINKEDIN: you pressed Send all missing emails, the people of this job are looked up")
    AP._log(evt="mailrun_fill", letters=len(go), li=len(p["li"]), left=len(p["left"]))
    return dict(out, letters=len(go))


def start(owner: str, dry: bool = False) -> dict:
    """His button. -> {ok, letters, again, left, busy}; dry = only the numbers."""
    from . import autopilot as AP, mailapply as MA
    owner = str(owner or "").strip().lower()
    from . import members as MB
    if MB.mail_off(owner):
        return {"ok": False, "why": MB.mail_off(owner)}
    if not MA.enabled() or not _box(owner):
        return {"ok": False, "why": "email applications are switched off, or the mail account is not configured"}
    p, now = plan(owner), int(time.time())
    out = {"ok": True, "letters": len(p["letters"]), "again": len(p["again"]), "left": len(p["left"]), "busy": p["busy"], "dry": dry}
    if dry:
        return out
    run = "mr-" + uuid.uuid4().hex[:8]
    with AP._lock, AP._con() as c:
        _table(c)
        for r in p["letters"]:
            c.execute("INSERT OR REPLACE INTO mail_run VALUES (?,?,?,?,'waiting','',0,0,'',0)", (r["id"], owner, run, now))
            AP._event(c, r["id"], r.get("campaign") or "", "ALT EMAIL: you pressed Restart alt email, this job waits for its letters")
        if p["again"]:
            cid = "ap-" + uuid.uuid4().hex[:10]
            c.execute("INSERT INTO campaigns VALUES (?,?,?,?,?,?)", (cid, owner, now, "RESTART ALT EMAIL: %d job(s) without a verdict or without papers" % len(p["again"]), json.dumps({"mailrun": run}), "active"))
            for r in p["again"]:
                done = c.execute("UPDATE items SET campaign=?, state=?, stage='', attempts=0, improve=0, lease_until=0, worker='', why='', updated=? WHERE id=? AND state=?", (cid, r["to"], now, r["id"], r["state"])).rowcount
                if done:
                    c.execute("DELETE FROM skips WHERE item=?", (r["id"],))
                    AP._event(c, r["id"], cid, "SCORED AGAIN (Restart alt email): %s - %s, it had %s" % (r["title"], r["company"], "no verdict" if r["to"] == "queued" else "no papers"))
    AP._log(evt="mailrun_start", letters=out["letters"], again=out["again"], left=out["left"])
    return out


def gone(worker: str, item_id: str, why: str, job_id: str = "") -> str:
    """The posting does not exist any more (27 Dec 2026, his order: no form, "switching to email send and next"). It fits and its papers are there: the company gets the letters. Everything else is over, without a model."""
    from . import autopilot as AP, mailapply as MA, tracker as T
    now = time.time()
    with AP._lock, AP._con() as c:
        MA._table(c)
        _table(c)
        r = dict(c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone())
        had = c.execute("SELECT 1 FROM mail_people WHERE item=? AND state NOT IN ('nobody', 'failed')", (item_id,)).fetchone()
    why, jid = ("%s: %s" % (GONE, why))[:400], r.get("job_id") or job_id
    from . import members as MB
    letters = not MB.mail_off(r["owner"]) and MA.enabled() and not had and AP.fit_of(r.get("score"), "hold", "")["verdict"] == "qualified" and _papers(r["owner"], jid) and not AP.his_no(dict(r, job_id=jid))
    with AP._lock, AP._con() as c:
        c.execute("UPDATE items SET state=?, why=?, stage='', handoff=0, lease_until=0, worker='', job_id=?, updated=? WHERE id=?", ("hold" if letters else "rejected", why, jid, int(now), item_id))
        c.execute("DELETE FROM handoffs WHERE item=?", (item_id,))
        if letters:
            c.execute("INSERT OR REPLACE INTO mail_run VALUES (?,?,'gone',?,'waiting','',0,0,'',0)", (item_id, r["owner"], now))
        AP._event(c, item_id, r["campaign"], "%s. %s" % (why, "No form is opened, the company gets your letters" if letters else "Taken off the list, no model and no form was used for it"))
    if jid and not letters and AP.letters(r["owner"]):
        T.set_stage(jid, "rejected", note=why)
    AP._log(evt="autopilot_gone", item=item_id, letters=bool(letters))
    return "letters" if letters else "rejected"


def stop(owner: str) -> dict:
    from . import autopilot as AP
    with AP._lock, AP._con() as c:
        _table(c)
        n = c.execute("UPDATE mail_run SET state='stopped', done=? WHERE owner=? AND state='waiting'", (time.time(), str(owner or "").lower())).rowcount
        from . import linkedin as LI
        LI._table(c)
        n += c.execute("DELETE FROM li_search WHERE owner=? AND state='waiting'", (str(owner or "").lower(),)).rowcount
    return {"ok": True, "stopped": n}


def waits(c, now: float, people: bool = True, owner: str = "") -> str:
    """'' or why no letter goes out right now."""
    from . import autopilot as AP, mailapply as MA
    MA._table(c)
    if not MA.enabled():
        return "email applications are switched off"
    from . import people_search as PS
    no = PS.off(c, now) if people else ""
    if no:
        return no
    from . import members as MB
    if owner and MB.mail_off(owner):
        return MB.mail_off(owner)
    if not MA._room(c, now, 5, owner):
        return "today's limit of %s is reached, it goes on by itself" % ("Google" if MB.route(owner) in ("workspace", "") else "your mailbox")
    if owner and not AP.full(owner):                        # a connected user: the search for the company and its people is paid by the site
        from . import mailconnect as MC
        _table(c)
        rows = c.execute("SELECT LOWER(owner) o, COUNT(*) n FROM mail_run WHERE (state='done' AND done>?) OR (state='running' AND lease>?) GROUP BY 1", (now - 86400, now)).fetchall()
        n = {r["o"]: r["n"] for r in rows}
        if n.get(owner, 0) >= MC.JOBS_DAY:
            return "today's %d jobs with letters are done, it goes on by itself tomorrow" % MC.JOBS_DAY
        if sum(v for o, v in n.items() if not AP.full(o)) >= MC.JOBS_ALL:
            return "all free letters of today are used, it goes on by itself tomorrow"
    return MA.guess_brake(c, now, owner)


def first(c, rows: list, now: float) -> int:
    """HIS ORDER OF 27 DEC: every qualified job with its papers gets its letters BEFORE a form is opened. Once per job; a job whose company already had a mail is not written to again by this."""
    from . import autopilot as AP, mailapply as MA
    if not MA.enabled():
        return 0
    _table(c)
    MA._table(c)
    from . import members as MB
    n, day = 0, "first-" + time.strftime("%Y%m%d", time.gmtime(now))
    for r in rows:
        if MB.mail_off(r["owner"]) or not _box(r["owner"]) or not r["job_id"] or c.execute("SELECT 1 FROM mail_run WHERE item=? UNION SELECT 1 FROM mail_apply WHERE item=? AND state<>'failed'", (r["id"], r["id"])).fetchone() or AP.may_mail(dict(r)):
            continue
        c.execute("INSERT INTO mail_run VALUES (?,?,?,?,'waiting','',0,0,'',0)", (r["id"], str(r["owner"]).lower(), day, now))
        AP._event(c, r["id"], r["campaign"], "ALT EMAIL: this job's letters go out now, its form comes after all letters")
        n += 1
    return n


# a letter that waits: not the ones of a paused run, of a job that is no longer qualified, or (while the search for people is down) of a company that has its general mail
_WAITING = ("m.state='waiting' AND i.state NOT IN ('working', 'rejected') AND (? OR m.item NOT IN (SELECT item FROM mail_apply WHERE state IN ('sent', 'bounced'))) "
            "AND ((m.run NOT LIKE 'first-%' AND m.run NOT LIKE 'again-%') OR (m.run LIKE 'again-%' AND i.state IN ('hold', 'failed', 'needs_human')) OR (i.state='qualified' AND i.campaign IN (SELECT id FROM campaigns WHERE state='active')))")


_AGAIN: dict = {}


def again(c, owners, now: float) -> int:
    """29 Dec 2026, "Really its impossible to find wix.com?": jobs that got no letter because the company's website was not found have ONE more turn with the better search. Only a worker that has that search triggers it (it says so when it
    claims). A search that did not answer is tried again after a day. And a job that was mailed to a job board gets its real employer from the title, new papers and its letters."""
    from . import autopilot as AP, linkedin as LI, mailapply as MA, tracker as T
    from .resolve import true_employer
    who = [str(o).lower() for o in owners or []]
    if not who or now - _AGAIN.get(tuple(who), 0) < 1800:
        return 0
    _AGAIN[tuple(who)] = now
    _table(c)
    MA._table(c)
    LI._table(c)
    inq, day, n = "LOWER(i.owner) IN (%s)" % ",".join("?" * len(who)), "again-" + time.strftime("%Y%m%d", time.gmtime(now)), 0
    may = lambda r: not (_LEFT.search(str(r["why"] or "")) or AP.MAYBE_SENT.search(str(r["why"] or "")) or int(r["handoff"] or 0) or AP.may_mail(dict(r)))  # noqa: E731
    for r in c.execute("SELECT i.* FROM items i WHERE i.state IN ('queued', 'qualified', 'hold', 'failed', 'needs_human') AND " + inq, who).fetchall():
        title, firm = true_employer(r["title"], r["company"])
        if firm == r["company"]:
            continue
        c.execute("UPDATE items SET title=?, company=? WHERE id=?", (title, firm, r["id"]))
        if r["job_id"]:
            T.set_fields(r["job_id"], employer=firm, title=title)
        AP._event(c, r["id"], r["campaign"], "THE EMPLOYER IS %s, not the job board %s: %s" % (firm, r["company"], title))
        g = c.execute("SELECT domain FROM mail_apply WHERE item=?", (r["id"],)).fetchone()
        if g and MA.NOT_AN_EMPLOYER.search(g["domain"] or ""):           # the board had the letters, the employer has nothing yet
            c.execute("UPDATE mail_apply SET state='failed' WHERE item=?", (r["id"],))
            c.execute("DELETE FROM mail_people WHERE item=?", (r["id"],))
            c.execute("DELETE FROM li_people WHERE item=?", (r["id"],))
            if r["job_id"] and may(dict(r, title=title, company=firm)):
                c.execute("INSERT OR REPLACE INTO mail_run VALUES (?,?,?,?,'waiting','',0,0,'',0)", (r["id"], r["owner"].lower(), day, now))
                n += 1
    for r in c.execute("SELECT i.*, m.result FROM mail_run m JOIN items i ON i.id=m.item WHERE m.state='done' AND i.state IN ('qualified', 'hold', 'failed', 'needs_human') AND m.result LIKE 'no address found%' AND " + inq +
                       " AND (m.result NOT LIKE '%web search%' OR (m.result LIKE '%web search did not answer%' AND m.done<? AND m.done>?))", who + [now - 72000, now - 14 * 86400]).fetchall():
        if r["job_id"] and may(r):
            c.execute("UPDATE mail_run SET run=?, ts=?, state='waiting', worker='', lease=0, tries=0, result='', done=0 WHERE item=?", (day, now, r["id"]))
            AP._event(c, r["id"], r["campaign"], "ALT EMAIL: the company's website is looked for once more, now with a web search")
            n += 1
    if n:
        AP._log(evt="mailrun_again", jobs=n)
    return n


def employer(worker: str, item_id: str, name: str) -> bool:
    """The worker found the employer an agency had hidden (its own page carries the same text). Only a name that hides somebody is replaced."""
    from . import autopilot as AP, tracker as T
    from .resolve import BOARD_NAME
    name = " ".join(str(name or "").split())[:80]
    with AP._lock, AP._con() as c:
        r = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        if not r or not holds(c, worker, item_id) or len(name) < 2 or not BOARD_NAME.fullmatch(r["company"] or "") or BOARD_NAME.fullmatch(name):
            return False
        c.execute("UPDATE items SET company=? WHERE id=?", (name, item_id))
        AP._event(c, item_id, r["campaign"], "THE EMPLOYER IS %s, %s had hidden it: its own page carries the same text" % (name, r["company"]))
    if r["job_id"]:
        T.set_fields(r["job_id"], employer=name)
    return True


def due(c, owners, now: float) -> int:
    """How many jobs still get letters that CAN go out now. 0 when Google's limit or the brake for guessed addresses holds them: then the forms go on meanwhile."""
    from . import autopilot as AP, mailapply as MA, people_search as PS
    _table(c)
    MA._table(c)
    mine = None if owners is None else [str(o).lower() for o in owners]
    rows = c.execute("SELECT i.owner, m.state FROM mail_run m JOIN items i ON i.id=m.item WHERE (" + _WAITING + ") OR (m.state='running' AND m.lease>?)", (not PS.off(c, now), now)).fetchall()
    ok = {o: AP.letters(o) and not waits(c, now, people=False, owner=o) for o in {r["owner"].lower() for r in rows} if mine is None or o in mine}
    return sum(ok.get(r["owner"].lower(), False) for r in rows)


def one(owner: str, item_id: str) -> dict:
    """HIS BUTTON "Send alt emails" on one job (28 Dec 2026): this job is next, before the scoring and before every form. Also when Submit was pressed and the site confirmed nothing: his click is the decision."""
    from . import autopilot as AP, mailapply as MA
    owner, now = str(owner or "").strip().lower(), time.time()
    from . import members as MB
    if MB.mail_off(owner):
        return {"ok": False, "why": MB.mail_off(owner)}
    if not MA.enabled() or not _box(owner):
        return {"ok": False, "why": "email applications are switched off, or the mail account is not configured"}
    with AP._lock, AP._con() as c:
        _table(c)
        MA._table(c)
        r = c.execute("SELECT * FROM items WHERE id=? AND owner=?", (item_id, owner)).fetchone()
        if not r:
            return {"ok": False, "why": "no such job"}
        r = dict(r)
        run = c.execute("SELECT state FROM mail_run WHERE item=?", (item_id,)).fetchone()
        if run and run["state"] == "running":
            return {"ok": False, "why": "the company and its people are being looked up right now"}
    no = AP.may_mail(dict(r, handoff=0))
    if no:
        return {"ok": False, "why": "No email: %s" % no}
    if not _papers(owner, r.get("job_id") or ""):
        return {"ok": False, "why": "this job has no resume and cover letter yet. It gets its emails by itself as soon as they are written"}
    with AP._lock, AP._con() as c:
        _table(c)
        MA._table(c)
        c.execute("INSERT OR REPLACE INTO mail_run VALUES (?,?,?,?,'waiting','',0,0,'',0)", (item_id, owner, "his-" + str(int(now)), now))
        AP._event(c, item_id, r["campaign"], "ALT EMAIL: you pressed Send alt emails, this job is next")
        why = waits(c, now, owner=owner) or ("Electronic is on this job right now, its letters go out when that ends" if r["state"] == "working" else "")
    return {"ok": True, "why": why}


def take(c, worker: str, owners, now: float, his: bool = False, only=None) -> dict:
    """The next job for its letters, or {}. Called inside the queue's own lock. his = only the ones he asked for by the button on the job."""
    from . import autopilot as AP
    _table(c)
    c.execute("UPDATE mail_run SET state='waiting', worker='' WHERE state='running' AND lease<? AND tries<?", (now, TRIES))
    c.execute("UPDATE mail_run SET state='done', result='not finished, the worker stopped twice', done=? WHERE state='running' AND lease<?", (now, now))
    mine = [str(o).lower() for o in owners] if owners is not None else [str(r[0]).lower() for r in c.execute("SELECT DISTINCT owner FROM mail_run")]      # each worker its own accounts: one person's letters never hold another's
    who = " IN (%s)" % ",".join("?" * len(mine))
    if not mine or c.execute("SELECT 1 FROM mail_run WHERE lease>? AND state='running' AND LOWER(owner)" + who, [now] + mine).fetchone() or (not his and (c.execute("SELECT MAX(done) FROM mail_run WHERE state='done' AND LOWER(owner)" + who, mine).fetchone()[0] or 0) > now - GAP_S):
        return {}
    from . import mailapply as MA, people_search as PS
    MA._table(c)
    off = PS.off(c, now)                       # the search for people is down: the company still gets its general mail now, only the letters to people wait
    r = c.execute("SELECT m.item FROM mail_run m JOIN items i ON i.id=m.item WHERE " + _WAITING + " AND LOWER(i.owner)" + who + (" AND m.run LIKE 'his-%'" if his else "") + (" AND i.campaign IN (%s)" % ",".join("?" * len(only)) if only else "") + " ORDER BY m.ts, i.updated DESC LIMIT 1", [not off] + mine + list(only or [])).fetchone()
    if not r:
        return {}
    it = dict(c.execute("SELECT * FROM items WHERE id=?", (r["item"],)).fetchone())
    if not AP.letters(it["owner"]) or waits(c, now, people=False, owner=it["owner"].lower()):
        return {}
    c.execute("UPDATE mail_run SET state='running', worker=?, lease=?, tries=tries+1 WHERE item=?", (str(worker)[:60], now + LEASE_S, it["id"]))
    run = str(c.execute("SELECT run FROM mail_run WHERE item=?", (it["id"],)).fetchone()[0])
    # his click decides about a pressed Submit: on the job itself, by his yes to "also the jobs whose form went out", or when the company has the general mail already
    it["his"] = run.startswith("his-") or run.startswith("all-yes-") or (run.startswith("all-") and (bool(c.execute("SELECT 1 FROM mail_apply WHERE item=? AND state IN ('sent', 'bounced', 'yours')", (it["id"],)).fetchone())))
    AP._event(c, it["id"], it["campaign"], "ALT EMAIL: looking for the company and its people: %s - %s" % (it["title"], it["company"]))
    return dict(it, phase="mail")


def holds(c, worker: str, item_id: str, now=None) -> bool:
    _table(c)
    return bool(c.execute("SELECT 1 FROM mail_run WHERE item=? AND state='running' AND worker=? AND lease>?", (item_id, str(worker)[:60], now or time.time())).fetchone())


def is_mine(worker: str, item_id: str) -> bool:
    from . import autopilot as AP, linkedin as LI
    with AP._lock, AP._con() as c:
        return holds(c, worker, item_id) or LI.holds(c, worker, item_id)


def release(c, worker: str) -> None:
    """The worker has just started: its unfinished letter job waits again."""
    _table(c)
    c.execute("UPDATE mail_run SET state='waiting', worker='', lease=0 WHERE state='running' AND worker=?", (str(worker)[:60],))


def finish(worker: str, item_id: str, state: str, why: str) -> bool:
    """The worker is done with one job. state: applied (an address from the posting took it) / emailed / anything else = nothing went out."""
    from . import autopilot as AP, mailapply as MA
    now = time.time()
    with AP._lock, AP._con() as c:
        if not holds(c, worker, item_id):
            return False
        r = dict(c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone())
        n = MA.status_of(c, item_id)["sent"]
        from . import people_search as PS
        if PS.off(c, now) and c.execute("SELECT 1 FROM mail_apply WHERE item=? AND state IN ('sent', 'bounced')", (item_id,)).fetchone() and not c.execute("SELECT 1 FROM mail_people WHERE item=? AND state<>'nobody'", (item_id,)).fetchone():
            c.execute("UPDATE mail_run SET state='waiting', worker='', lease=0, tries=0, ts=? WHERE item=?", (now, item_id))      # its people come when the search works again
            AP._event(c, item_id, r["campaign"], "ALT EMAIL: the letters to people wait: " + PS.off(c, now))
            return True
        if state == "ready":
            res = "written, you press Send"
        elif state in ("applied", "emailed"):
            res = "sent"
        else:
            e = c.execute("SELECT line FROM events WHERE item=? AND line LIKE 'ALT EMAIL not %' AND ts>? ORDER BY ts DESC LIMIT 1", (item_id, now - LEASE_S)).fetchone()
            res = re.sub(r"^ALT EMAIL not (sent|known if sent)(, |: )?", "", e["line"])[:300] if e else "no reason was given"
        c.execute("UPDATE mail_run SET state='done', result=?, done=? WHERE item=?", (res, now, item_id))
        if res != "sent" and str(r["why"] or "").startswith(GONE) and r["state"] == "hold":      # no job and nobody to write to: it is over, not "on hold" for ever
            c.execute("UPDATE items SET state='rejected', updated=? WHERE id=?", (int(now), item_id))
        if state == "emailed" and r["state"] in ("failed", "hold", "needs_human"):
            c.execute("UPDATE items SET state='hold', why=?, updated=? WHERE id=?", (str(why)[:500], int(now), item_id))
        AP._event(c, item_id, r["campaign"], "ALT EMAIL: finished, the letters are written and wait for you to press Send" if state == "ready" else "ALT EMAIL: finished, %d of 4 sent%s" % (n, "" if res == "sent" else ". Nothing new went out: " + res))
    if state == "applied" and r["state"] in ("failed", "hold", "needs_human", "qualified"):      # the posting itself names this address: that IS the application, no form as well
        AP.confirm_applied(worker, item_id, why)
    return True


def view(c, owner: str) -> dict:
    """What the page shows beside the button: the numbers of the newest run."""
    _table(c)
    last = c.execute("SELECT run FROM mail_run WHERE owner=? AND run<>'gone' AND run NOT LIKE 'his-%' ORDER BY ts DESC LIMIT 1", (owner,)).fetchone()
    if not last:
        return {}
    n = {r["state"]: r["n"] for r in c.execute("SELECT state, COUNT(*) n FROM mail_run WHERE owner=? AND (run=? OR state IN ('waiting', 'running')) GROUP BY state", (owner, last["run"]))}
    # 29 Dec 2026: "3 job(s) left" stood there for hours, they belonged to a paused search and could not go out
    can = c.execute("SELECT COUNT(*) FROM mail_run m JOIN items i ON i.id=m.item WHERE m.owner=? AND (i.state='working' AND m.state='waiting' OR " + _WAITING + ")", (owner, True)).fetchone()[0]
    left, held = can + n.get("running", 0), max(0, n.get("waiting", 0) - can)
    sent = c.execute("SELECT COUNT(*) FROM mail_run WHERE owner=? AND run=? AND state='done' AND result='sent'", (owner, last["run"])).fetchone()[0]
    cur = c.execute("SELECT i.title, i.company FROM mail_run m JOIN items i ON i.id=m.item WHERE m.owner=? AND m.state='running'", (owner,)).fetchone()
    from . import linkedin as LI
    LI._table(c)
    li = c.execute("SELECT COUNT(*) FROM li_search WHERE owner=? AND state IN ('waiting', 'running')", (owner,)).fetchone()[0]
    return {"left": left, "held": held, "li": li, "done": n.get("done", 0), "sent": sent, "nothing": n.get("done", 0) - sent, "stopped": n.get("stopped", 0), "now": "%s - %s" % (cur["title"], cur["company"]) if cur else "", "waits": waits(c, time.time(), owner=owner) if left else ""}


def idle(c, owner: str) -> dict:
    """29 Dec 2026, "the system is not doing anything since 16:19?": {text, search} in plain words when every running search is finished, {} while there is work."""
    from . import autopilot as AP
    parked = set(AP._no_send_campaigns(c))
    act = [r for r in c.execute("SELECT i.state, i.campaign FROM items i JOIN campaigns cp ON cp.id=i.campaign WHERE cp.owner=? AND cp.state='active' AND i.state IN ('queued', 'qualified', 'working')", (owner,))]
    v = view(c, owner)
    if any(not (r["state"] == "qualified" and r["campaign"] in parked) for r in act) or v.get("left") or v.get("li"):
        return {}
    wait = [dict(r) for r in c.execute("SELECT cp.id, cp.query, cp.state, COUNT(*) n FROM items i JOIN campaigns cp ON cp.id=i.campaign WHERE cp.owner=? AND cp.state IN ('paused', 'stopped') AND i.state IN ('queued', 'qualified') GROUP BY cp.id ORDER BY n DESC", (owner,))]
    if not wait and not act:
        return {"text": "Everything is done. Start a new search to go on.", "search": "", "name": ""} if c.execute("SELECT 1 FROM campaigns WHERE owner=?", (owner,)).fetchone() else {}
    t = "Nothing is running: every job of your running searches is finished."
    for w in wait[:3]:
        t += ' %d job(s) wait in the search "%s", it is %s.' % (w["n"], (w["query"] or "without a name")[:60], w["state"])
    if act:
        t += " %d repaired application(s) wait for your Send." % len(act)
    first_ = next((w for w in wait if w["state"] == "paused"), {})
    return {"text": t, "search": first_.get("id", ""), "name": str(first_.get("query") or "without a name")[:60] if first_ else ""}


def of_item(c, item_id: str) -> dict:
    _table(c)
    r = c.execute("SELECT state, result, done FROM mail_run WHERE item=?", (item_id,)).fetchone()
    return dict(r) if r else {}
