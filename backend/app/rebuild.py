"""rebuild.py - every unsent Pipeline card whose documents are OLD is rebuilt, in place, on jobhw.org itself.

2026-12-20, his words: "why this resume and cover letter is not redone? ... this is old shit with AWS Practicioner
and also shitty cover letter. Can you make an automated script now to go over all those resumes and cover letters
and change them accordingly". The Repair button depended on the twin's worker claiming each job; this does not.
The server rebuilds the documents itself, through the SAME electronic.generate the Tailor page and the worker use,
with the profile the twin really uses (his candidate.md as the worker uploaded it; another account's own profile).

WHAT IS "OLD" (stale_reasons, PURE - every reason is printed on the card's run log):
  - the manifest has no `header` / `Application for` record      -> made before the 2026-12-19 header fix
  - the header's name is a certification ("AWS Certified ...")   -> the bug he saw
  - the cover letter is not the top-5 format
  - a US / Canadian job whose letter lacks his paragraph or whose documents lack his US address
Never touched: a card he moved past Tailored, a sent card, a job whose Submit was clicked (it may be with the
employer). Nothing is SENT by this - it only replaces the files on the card.

AUTOMATIC: on start, and every REBUILD_EVERY_S, for every main account (and anyone who pressed the button). Runs
one job at a time; a refused budget PAUSES it (said so) and the next round carries on. Off on the staging twin
(JHW_BOARDS_SWEEP=0) and with JHW_REBUILD_AUTO=0.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time

REBUILD_EVERY_S = int(os.environ.get("JHW_REBUILD_EVERY_S", "1800"))
_running: set = set()
_state: dict = {}            # owner -> {state, total, done, failed, left, current, note, started, finished, items}


def stale_reasons(manifest: dict, card: dict) -> list:
    """PURE. [] = the documents are current."""
    m = manifest if isinstance(manifest, dict) else {}
    out = []
    h = m.get("header") if isinstance(m.get("header"), dict) else {}
    if not h or not str(h.get("application") or "").strip():
        out.append("made before the header fix (no 'Application for' line)")
    if re.search(r"certified|practitioner|candidate$", str(h.get("name") or ""), re.I):
        out.append("the header's name is '%s'" % h.get("name"))
    if m.get("cover_format") != "top5":
        out.append("the cover letter is not the top-5 format")
    try:
        from . import usjob as _us
        jd = m.get("jd") if isinstance(m.get("jd"), dict) else {}
        loc = str(card.get("location") or jd.get("location") or "")
        na = _us.north_america(loc, str(card.get("jd_text") or ""), str(card.get("title") or jd.get("title") or ""))
    except Exception:
        na = ""
    if na and m.get("region_check") != "ok":
        out.append("a %s job without his US paragraph and US address" % na)
    return out


def _manifest(owner: str, job_id: str) -> dict:
    from . import electronic as _el
    try:
        with open(os.path.join(_el.job_dir(owner, job_id), "job.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def plan(owner: str) -> list:
    """[{job_id, title, company, location, why:[...]}] - the stale, unsent cards of this account, US jobs first."""
    from . import tracker as _t, autopilot as _ap, electronic as _el
    owner = str(owner or "").strip().lower()
    items = {}
    try:
        with _ap._lock, _ap._con() as c:
            for r in c.execute("SELECT job_id, why, id, campaign FROM items WHERE owner=? AND COALESCE(job_id,'')<>''", (owner,)):
                items[r["job_id"]] = dict(r)
    except Exception:
        pass
    out = []
    for row in _t.rows(email=owner, limit=20000):
        jid = str(row.get("job_id") or "")
        if not jid or int(row.get("sent_ts") or 0) > 0 or _t.canon_stage(row.get("stage") or "tailored") != "tailored":
            continue
        it = items.get(jid) or {}
        if _ap.MAYBE_SENT.search(str(it.get("why") or "")):
            continue                                  # Submit was clicked: it may already be with the employer
        if not os.path.isdir(_el.job_dir(owner, jid)):
            continue
        card = _t.get(jid) or row
        why = stale_reasons(_manifest(owner, jid), card)
        if why:
            out.append({"job_id": jid, "title": row.get("title") or "", "company": row.get("employer") or "",
                        "location": card.get("location") or "", "why": why, "item": it.get("id") or "",
                        "campaign": it.get("campaign") or ""})
    out.sort(key=lambda x: (not any("US" in w or "CA job" in w for w in x["why"]), x["job_id"]), reverse=False)
    return out


def profile_for(owner: str) -> str:
    """The profile the twin REALLY uses: his candidate.md as the worker uploaded it; another account's own."""
    from . import autopilot as _ap
    if _ap.is_main(owner):
        try:
            t = _ap.read_user_log(owner, "candidate").decode("utf-8", "replace")
            if "## " in t and len(t) > 400:
                return t
        except Exception:
            pass
    from . import profiles as _prof
    return _prof.render_candidate_md(owner, owner)


async def rebuild_one(owner: str, job: dict, profile: str, generate=None) -> tuple:
    """(ok, why). The SAME path as the worker's tailor: in place, the search's baseline, the card's own posting."""
    from . import tracker as _t, electronic as _el, jd_ingest as _ji, autopilot as _ap, llm_meter as _lm
    card = _t.get(job["job_id"]) or {}
    text = str(card.get("jd_text") or "").strip()
    if len(text) < 200:
        return False, "the posting text was never stored on this card - re-read it on the card first"
    jd = _ji.from_text(text, title=card.get("title", ""), company=card.get("employer", ""), url=card.get("jd_url", ""))
    jd["title"] = card.get("title") or jd.get("title", "")
    jd["company"] = card.get("employer") or jd.get("company", "")
    if card.get("location"):
        jd["location"] = card["location"]
    prof, answers, evidence = profile, None, None
    if job.get("campaign"):
        prof, extra, evidence = _ap.baseline_tailor_inputs(_ap.baseline_campaign(job["campaign"], job.get("item", "")), profile)
        answers = extra or None
    _lm.set_current_user(owner, lane="electronic")
    g = _el.GenerateReq(jd=jd, profile=prof, cover_format="top5", answers=answers, evidence=evidence or None,
                        job_id=job["job_id"])
    try:
        out = await (generate or _el.generate)(g, _user=owner)
    except Exception as e:
        d = getattr(e, "detail", None)
        msg = json.dumps(d)[:300] if d is not None else "%s: %s" % (type(e).__name__, str(e)[:200])
        return False, msg
    left = stale_reasons(_manifest(owner, job["job_id"]), _t.get(job["job_id"]) or card)
    if left:
        return False, "rebuilt but still: " + "; ".join(left)
    return True, "rebuilt: " + ", ".join(sorted(f for f in (out.get("files") or []) if f.endswith(".pdf")))


def _budget_refused(why: str) -> bool:
    return bool(re.search(r"BudgetExceeded|budget|allowance|429", str(why or ""), re.I))


async def run(owner: str, generate=None, limit: int = 0) -> dict:
    owner = str(owner or "").strip().lower()
    if owner in _running:
        return dict(_state.get(owner) or {}, note="already running")
    _running.add(owner)
    st = _state.setdefault(owner, {})
    try:
        # A job that failed for a reason OTHER than the allowance is not paid for again every round (it would be
        # re-tailored every 30 minutes forever); the button (request) clears that list and tries them all again.
        gave_up = st.setdefault("gave_up", {})
        if st.pop("requested", False):
            gave_up.clear()
        jobs = [j for j in plan(owner) if j["job_id"] not in gave_up]
        if limit:
            jobs = jobs[:limit]
        st.update(state="running", total=len(jobs), done=0, failed=0, left=len(jobs), current="", note="",
                  started=time.time(), finished=0, items=[])
        _log(evt="rebuild_start", owner=owner, total=len(jobs))
        profile = profile_for(owner)
        for j in jobs:
            st["current"] = "%s - %s" % (j["title"], j["company"])
            ok, why = await rebuild_one(owner, j, profile, generate=generate)
            st["items"] = (st["items"] + [{"job_id": j["job_id"], "title": j["title"], "company": j["company"],
                                           "was": j["why"], "ok": ok, "why": why}])[-200:]
            st["done" if ok else "failed"] += 1
            st["left"] -= 1
            _log(evt="rebuild_job", owner=owner, job=j["job_id"], ok=ok, why=why[:160])
            if not ok and not _budget_refused(why):
                gave_up[j["job_id"]] = why[:200]
            if not ok and _budget_refused(why):
                st.update(state="paused", note="paused: the daily AI allowance is spent - it continues by itself "
                                               "in the next round (%d min)" % (REBUILD_EVERY_S // 60))
                break
        else:
            st["state"] = "done"
        st["current"], st["finished"] = "", time.time()
        _log(evt="rebuild_end", owner=owner, state=st["state"], done=st["done"], failed=st["failed"], left=st["left"])
        return dict(st)
    finally:
        _running.discard(owner)


def status(owner: str) -> dict:
    owner = str(owner or "").strip().lower()
    st = dict(_state.get(owner) or {"state": "idle"})
    try:
        st["stale_now"] = len(plan(owner))
    except Exception as e:
        st["stale_now"] = None
        st["note"] = (st.get("note") or "") + " (could not count: %s)" % type(e).__name__
    st["running"] = owner in _running
    st.pop("gave_up", None)
    return st


def request(owner: str) -> None:
    _state.setdefault(str(owner or "").strip().lower(), {})["requested"] = True


async def scheduler():
    if os.environ.get("JHW_REBUILD_AUTO", "1") == "0" or os.environ.get("JHW_BOARDS_SWEEP") == "0":
        _log(evt="rebuild_auto", result="disabled")
        return
    await asyncio.sleep(90)                       # let the app boot first
    while True:
        try:
            from . import autopilot as _ap
            owners = set(_ap.USERS) | {o for o, s in _state.items() if s.get("requested")}
            for o in sorted(owners):
                if o not in _running and plan(o):
                    await run(o)
        except Exception as e:
            _log(evt="rebuild_auto", result="error", err="%s: %s" % (type(e).__name__, str(e)[:160]))
        await asyncio.sleep(REBUILD_EVERY_S)


def _log(**k):
    try:
        print(json.dumps(dict(k, ts=time.time(), service="jhw-web")), flush=True)
    except Exception:
        pass
