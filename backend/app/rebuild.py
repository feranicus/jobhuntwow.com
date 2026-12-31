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
_tasks: set = set()          # STRONG references: asyncio keeps only a weak one, and a garbage-collected task simply
                             # stops mid-run with nothing logged - his "after a few it stops" (2026-12-20)
JOB_TIMEOUT_S = int(os.environ.get("JHW_REBUILD_JOB_TIMEOUT_S", "900"))
LOG_MAX = 2_000_000
_state: dict = {}            # owner -> {state, total, done, failed, left, current, note, started, finished, items}


def log_path(owner: str) -> str:
    import hashlib
    from . import autopilot as _ap
    d = os.path.join(os.path.dirname(_ap.db_path()) or ".", "rebuild")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, hashlib.sha256(str(owner or "").lower().encode()).hexdigest()[:20] + ".log")


def say(owner: str, line: str) -> None:
    """One line of the rebuild's LIVE log (his order: "I need also live log here and a possibility to download")."""
    try:
        p = log_path(owner)
        if os.path.exists(p) and os.path.getsize(p) > LOG_MAX:
            with open(p, "rb") as f:
                keep = f.read()[-LOG_MAX // 2:]
            with open(p, "wb") as f:
                f.write(keep)
        with open(p, "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except Exception as e:
        _log(evt="rebuild_log_unwritable", err="%s: %s" % (type(e).__name__, str(e)[:120]))


def read_log(owner: str, tail: int = 0) -> str:
    try:
        with open(log_path(owner), encoding="utf-8", errors="replace") as f:
            t = f.read()
    except OSError:
        return ""
    if tail:
        t = "\n".join(t.splitlines()[-tail:])
    return t


def start(owner: str, generate=None) -> bool:
    """Start a run in the background, holding a STRONG reference to its task. False if one is already running."""
    owner = str(owner or "").strip().lower()
    if owner in _running:
        return False
    t = asyncio.get_event_loop().create_task(run(owner, generate=generate))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return True


def _sha(owner: str, card: dict) -> str:
    """The baseline THIS card's papers have to come from: his Israeli one for a job in Israel, else the main one."""
    from . import baseline as _bl, usjob as _us
    c = card or {}
    return (_bl.info(owner, _us.country(str(c.get("location") or ""), str(c.get("jd_text") or ""), str(c.get("title") or ""))) or {}).get("sha") or ""


def stale_reasons(manifest: dict, card: dict) -> list:
    """PURE. [] = the documents are current."""
    m = manifest if isinstance(manifest, dict) else {}
    out = []
    h = m.get("header") if isinstance(m.get("header"), dict) else None
    # THE HEADER RECORD, NOT ITS 'Application for' TEXT (2026-12-20): a card whose posting names no role gets an
    # EMPTY application line by design (doclang.application_line), so "no application text" called every rebuilt
    # copy of such a card old again - "rebuilt but still: made before the header fix", forever.
    if h is None:
        out.append("made before the header fix (no header record)")
        h = {}
    if re.search(r"certified|practitioner|candidate$", str(h.get("name") or ""), re.I):
        out.append("the header's name is '%s'" % h.get("name"))
    from .resolve import BOARD_NAME as _board
    if card.get("employer") and _board.fullmatch(str((m.get("jd") or {}).get("company") or "")) and not _board.fullmatch(str(card["employer"])):
        out.append("the letter is written to the job board %s, the employer is %s" % (m["jd"]["company"], card["employer"]))
    if m.get("cover_format") != "top5":
        out.append("the cover letter is not the top-5 format")
    # HIS EXAMPLE LETTERS ARE THE LAYOUT (2026-12-20): a letter made before that rule, or one whose rendered
    # .docx differed from it, is redone. The value lives in electronic.COVER_LAYOUT (one home).
    try:
        from .electronic import COVER_LAYOUT as _layout
    except Exception:
        _layout = "example-2026-12-20"
    if m.get("cover_layout") != _layout:
        out.append("the cover letter is not in the layout of his example letters")
    elif m.get("cover_shape") == "FAILED":
        out.append("the cover letter differs from his example: %s"
                   % "; ".join(m.get("cover_shape_problems") or [])[:200])
    bsha = card.get("_baseline_sha") or ""
    if bsha and m.get("baseline_sha") != bsha:
        out.append("made before his baseline resume (%s)" % bsha)
    try:
        from . import usjob as _us
        jd = m.get("jd") if isinstance(m.get("jd"), dict) else {}
        loc = str(card.get("location") or jd.get("location") or "")
        na = _us.north_america(loc, str(card.get("jd_text") or ""), str(card.get("title") or jd.get("title") or ""))
    except Exception:
        na = ""
    try:
        il = not na and _us.region(loc, str(card.get("jd_text") or ""), str(card.get("title") or jd.get("title") or "")) == "IL"
    except Exception:
        il = False
    if il and m.get("country") != "IL":
        out.append("an Israel job without his Israeli address and paragraph")
    if card.get("_lang") and str(m.get("language") or "en")[:2] != card["_lang"]:
        out.append("you chose papers in %s" % {"de": "German", "en": "English"}.get(card["_lang"], card["_lang"]))
    if not na and m.get("region") == "US" and m.get("region_contact"):
        out.append("made with his US address, but this is not a US job")
    if not na and card.get("_b2b_note") and not m.get("region_note_used") and str(m.get("language") or "en").startswith("en"):
        from . import coverguard as _cg
        far = _cg.b2b(loc, str(card.get("jd_text") or ""), str(card.get("title") or jd.get("title") or ""))
        if far:
            out.append("a %s job without his paragraph about his own company" % far)
    out += [x for x in card.get("_letter") or []]
    if not na and m.get("region_check") == "FAILED":
        out.append("the wrong address or phone for this country stands in the papers")
    if na and m.get("region_check") != "ok":
        out.append("a %s job without his US paragraph and US address" % na)
    return out


def old_papers(owner: str, job_id: str) -> list:
    """The hard signs only: these papers show an old CV. Never mailed, and the card says so (27 Dec 2026, his words on a card of 12 Dec: "this is super old resume")."""
    from . import tracker as _t
    if not job_id or not _files(owner, job_id):
        return []
    sha = _sha(owner, _t.get(job_id) or {})
    return [w for w in stale_reasons(_manifest(owner, job_id), {"_baseline_sha": sha}) if re.search(r"header|baseline", w)]


def card_state(row: dict) -> dict:
    """For the card on his screen: {why, sent, redoing}. Empty = today's papers. A rejected card is not redone by itself (it costs a tailoring each); his button does one."""
    owner, jid = str(row.get("email") or "").strip().lower(), str(row.get("job_id") or "")
    if jid in _busy:
        return {"why": ["being written now"], "sent": False, "redoing": True}
    why = old_papers(owner, jid)
    return {"why": why, "sent": bool(int(row.get("sent_ts") or 0)), "redoing": False} if why else {}


def redo(owner: str, job_id: str, generate=None) -> bool:
    """HIS BUTTON on one card, whatever its stage. Nothing is sent and the stage stays. A card that was SENT keeps what the employer got."""
    from . import tracker as _t
    owner, card = str(owner or "").strip().lower(), _t.get(job_id) or {}
    if str(card.get("email") or "").strip().lower() != owner or int(card.get("sent_ts") or 0) or job_id in _busy:
        return False
    job = {"job_id": job_id, "item": "", "campaign": "", "baseline_sha": _sha(owner, card), "fresh": True}      # his click: new words

    async def go():
        say(owner, "=== your button: %s - %s is written again" % (card.get("title", ""), card.get("employer", "")))
        try:
            ok, why = await rebuild_one(owner, job, profile_for(owner), generate=generate)
        except Exception as e:
            ok, why = False, "%s: %s" % (type(e).__name__, str(e)[:200])
        _state.setdefault(owner, {}).setdefault("last", {})[job_id] = "" if ok else why
        say(owner, "      %s: %s" % ("REBUILT" if ok else "FAILED", why))
    t = asyncio.get_running_loop().create_task(go())
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return True


_READ: dict = {}                 # (file, mtime) -> what is wrong with that letter


def letter_defects(owner: str, job_id: str, m: dict, his: list) -> list:
    """A LETTER WRITTEN BEFORE 26 DEC 2026 was never checked for what it says against him: its own file is read, once."""
    from . import coverguard as _cg, electronic as _el
    if int((m or {}).get("cover_clean") or 0) >= _cg.CLEAN_V:
        return []
    try:
        d = _el.job_dir(owner, job_id)
        f = next((x for x in m.get("files") or [] if str(x).startswith("cover_letter") and str(x).endswith(".docx")), "")
        if not f:
            return []
        p = os.path.join(d, os.path.basename(f))
        k = (p, os.path.getmtime(p))
        if k not in _READ:
            from docx import Document
            _READ[k] = _cg.defects([x.text for x in Document(p).paragraphs], his=his)
        return _READ[k]
    except Exception as e:
        _log(evt="rebuild_letter", result="not read", err=type(e).__name__)
        return []


def nameless(m: dict) -> bool:
    """PURE. The documents of this card were made before 19 Dec 2026, when a certificate was printed where his name belongs."""
    h = (m or {}).get("header") if isinstance((m or {}).get("header"), dict) else None
    return bool(m) and (h is None or not str(h.get("name") or "").strip()
                        or bool(re.search(r"certified|practitioner|candidate$", str(h.get("name") or ""), re.I)))


def his_name(owner: str) -> str:
    from . import electronic as _el
    try:
        return str(_el._basics(profile_for(owner)).get("name") or "").strip()
    except Exception as e:
        _log(evt="rebuild_name", result="error", err="%s: %s" % (type(e).__name__, str(e)[:120]))
        return ""


def headed(top: str, name: str) -> bool:
    """PURE. Is his name the heading? The FIRST line may have the headline glued to it: a PDF reader joins the two when the headline is long
    ("Eva ExampleSenior Project and Programme Manager | Cloud..."). That right document was refused on 25 Dec, twice. Lines 2 to 4 only
    when they are little more than the name: a sentence that mentions him is no heading."""
    flat = lambda s: re.sub(r"\W+", "", str(s).lower())  # noqa: E731
    n, lines = flat(name), [flat(x) for x in str(top or "").splitlines() if flat(x)][:4]
    if n and any(x.startswith(n) and (k == 0 or len(x) <= len(n) + 40) for k, x in enumerate(lines)):
        return True
    # "Example Eva", "EXAMPLE, Eva Maria": every part of the name opens the page, in any order
    parts = [flat(w) for w in str(name or "").split() if len(flat(w)) >= 3]
    return len(parts) >= 2 and bool(lines) and all(w in lines[0][:len(n) + 12] for w in parts)


NOT_A_NAME = re.compile(r"\d|@|certif|practition|candidate|expertise|summary|experience|profile|resume|curriculum|skills|manager|engineer|professional|"
                        r"consultant|developer|architect|director|specialist|application|letter", re.I)


def names_of(owner: str, job_id: str) -> list:
    """Every spelling of this person's name we hold: the profile, the baseline CV, this search's own CV, and what the Tailor wrote on this
    card when it reads like a person. 26 Dec: 23 applications were refused because only the first one counted."""
    from . import electronic as _el, baseline as _bl, autopilot as _ap
    out = [his_name(owner)]
    try:
        texts = [(_bl.get(owner) or {}).get("text") or ""]
        with _ap._con() as c:
            for r in c.execute("SELECT DISTINCT id, campaign FROM items WHERE job_id=? AND owner=? LIMIT 3", (job_id, owner)).fetchall():
                texts.append(str(((_ap.baseline_of(_ap.baseline_campaign(r["campaign"], r["id"])) or {}).get("resume") or {}).get("text") or ""))
        out += [str(_el._basics(t).get("name") or "") for t in texts if t]
    except Exception as e:
        _log(evt="rebuild_name", result="error", err="%s: %s" % (type(e).__name__, str(e)[:120]))
    h = _manifest(owner, job_id).get("header")
    out.append(str(h.get("name") or "") if isinstance(h, dict) else "")
    return [n for k, n in enumerate(out) if n.strip() and n not in out[:k] and (k == 0 or (2 <= len(n.split()) <= 5 and not NOT_A_NAME.search(n)))]


def wrong_heading(owner: str, job_id: str, name: str = "") -> str:
    """READ THE DELIVERED FILES (2026-12-25): both PDFs must carry his name at the top. '' = they do. The record beside them is
    not proof: Planet got a CV headed "AWS Certified Cloud Practitioner" six days after that fault was "fixed"."""
    from . import electronic as _el
    from pypdf import PdfReader
    known = [name] if name else (names_of(owner, job_id) if his_name(owner) else [])
    if not known:
        return "his name is not known here, so the documents cannot be checked"
    d = _el.job_dir(owner, job_id)
    names = _files(owner, job_id)
    for kind in ("resume", "cover_letter"):
        hit = [f for f in names if f.startswith(kind) and f.endswith(".pdf")]
        if not hit:
            return "there is no %s PDF" % kind
        for f in hit:
            try:
                top = PdfReader(os.path.join(d, f)).pages[0].extract_text() or ""
            except Exception as e:
                return "%s cannot be read (%s)" % (f, type(e).__name__)
            if not any(headed(top, n) for n in known):
                return "'%s' is where his name belongs: %s is not headed with his name" % (" ".join(top.split())[:60], f)
    return ""


def _files(owner: str, job_id: str) -> list:
    from . import electronic as _el
    d = _el.job_dir(owner, job_id)
    got = sorted(f for f in (os.listdir(d) if os.path.isdir(d) else []) if f.endswith((".pdf", ".docx")))
    # THE CARD'S OWN FILES: an older numbered copy left beside them was checked, and could have been the one that is sent
    mine = [f for f in got if f in {os.path.basename(str(x)) for x in _manifest(owner, job_id).get("files") or []}]
    return mine if all(any(f.startswith(k) and f.endswith(".pdf") for f in mine) for k in ("resume", "cover_letter")) else got


REFUSED = re.compile(r"documents are not right \(.*(not headed|name is not known)", re.I)


def release_refused(now=None) -> int:
    """A JOB MY CHECK STOPPED GOES ON BY ITSELF once the check reads its files as right. Every account; sent and moved cards never."""
    from . import autopilot as _ap, tracker as _t
    n = 0
    with _ap._con() as c:
        rows = [dict(r) for r in c.execute("SELECT id, owner, job_id, why FROM items WHERE state='hold' AND job_id<>'' AND why LIKE '%documents are not right%'").fetchall()]
    for r in rows:
        card = _t.get(r["job_id"]) or {}
        if not REFUSED.search(r["why"] or "") or int(card.get("sent_ts") or 0) or _t.canon_stage(card.get("stage") or "tailored") != "tailored":
            continue
        if wrong_heading(r["owner"], r["job_id"]) == "" and _ap.requeue("server", r["id"], "its documents are right - the check that stopped it was wrong"):
            n += 1
    if rows:
        _log(evt="refused_released", held=len(rows), released=n)
    return n


def _put_aside(owner: str, job_id: str) -> None:
    """Submit was clicked with these files: what may have reached the employer is kept in before/ when they are redone."""
    import shutil
    from . import electronic as _el
    d = _el.job_dir(owner, job_id)
    to = os.path.join(d, "before")
    if _files(owner, job_id) and not os.path.isdir(to):
        os.makedirs(to)
        for f in _files(owner, job_id) + ["job.json"]:
            if os.path.isfile(os.path.join(d, f)):
                shutil.copy2(os.path.join(d, f), os.path.join(to, f))


async def fresh(owner: str, item: dict, generate=None) -> dict:
    """RIGHT BEFORE A JOB IS SENT: {'ok', 'files', 'region', 'why'}. Documents that are old or do not carry his name are redone
    now, whatever kept the half-hourly rebuild from this card. ok False = nothing may be uploaded."""
    from . import tracker as _t, usjob as _us
    jid = str(item.get("job_id") or "")
    if not jid:
        return {"ok": True, "files": [], "region": "", "why": "no documents yet"}
    card = _t.get(jid) or {}
    if _us.place_unknown(card.get("location")):           # "Remote" says nothing: is it a US job? Asked now, not in half an hour
        from . import jd_ingest as _ji
        loc = await _ji.posting_location(str(card.get("location") or ""), str(card.get("jd_url") or item.get("url") or ""), lookup=_LOCATE,
                                         title=str(item.get("title") or ""), company=str(item.get("company") or ""), text=str(card.get("jd_text") or ""))
        if not _us.place_unknown(loc) and _t.set_location(jid, loc):
            say(owner, "      %s - %s is a job in: %s (the card did not say)" % (item.get("title", ""), item.get("company", ""), loc))
            card = _t.get(jid) or dict(card, location=loc)
    region = _us.region(str(card.get("location") or item.get("location") or ""), str(card.get("jd_text") or ""), str(item.get("title") or ""))

    sha = _sha(owner, card)

    def bad() -> str:
        old = stale_reasons(_manifest(owner, jid), dict(card, _baseline_sha=sha))
        return "; ".join(old) or wrong_heading(owner, jid)
    for _ in range(60):                               # the half-hourly rebuild may be writing this very card
        if jid not in _busy:
            break
        await asyncio.sleep(5)
    why = await asyncio.to_thread(bad)
    if not why:
        return {"ok": True, "files": _files(owner, jid), "region": region, "why": ""}
    say(owner, "=== before sending: %s - %s is redone now (%s)" % (item.get("title", ""), item.get("company", ""), why))
    job = {"job_id": jid, "item": item.get("id") or "", "campaign": item.get("campaign") or "", "baseline_sha": sha}
    try:
        ok, said = await rebuild_one(owner, job, profile_for(owner), generate=generate)
    except Exception as e:
        ok, said = False, "%s: %s" % (type(e).__name__, str(e)[:200])
    left = await asyncio.to_thread(wrong_heading, owner, jid)
    if left:
        ok, said = False, left
    say(owner, "      %s" % ("redone" if ok else "NOT redone: %s" % said))
    return {"ok": ok, "files": _files(owner, jid) if ok else [], "region": region, "why": why if ok else said}


def report_nameless(owner: str, mail=None) -> list:
    """WHAT WENT OUT WITHOUT HIS NAME, said once by mail (2026-12-25): he decides whether to write to those employers. The sent
    files stay as they were sent."""
    from . import tracker as _t, notify as _nt
    sent = []
    for row in _t.rows(email=owner, limit=20000):
        jid = str(row.get("job_id") or "")
        stage = _t.canon_stage(row.get("stage") or "tailored")
        if jid and stage != "rejected" and (int(row.get("sent_ts") or 0) > 0 or stage != "tailored") \
                and nameless(_manifest(owner, jid)) and "is not headed" in wrong_heading(owner, jid):      # the file decides, not its age
            sent.append({"job_id": jid, "title": str(row.get("title") or ""), "company": str(row.get("employer") or ""), "ts": int(row.get("sent_ts") or 0)})
    p = log_path(owner) + ".nameless.json"
    try:
        with open(p, encoding="utf-8") as fh:
            told = set(json.load(fh))
    except (OSError, ValueError):
        told = set()
    new = [s for s in sent if s["job_id"] not in told]
    if new:
        body = ["The documents on these cards carry another heading (for example \"AWS Certified Cloud Practitioner\") where your name belongs.",
                "They are marked as sent or moved on. The form itself carried your name, or you attached another file by hand: only you know that.", ""]
        body += ["- %s - %s%s" % (s["title"], s["company"], time.strftime(" (%d %b %Y)", time.gmtime(s["ts"])) if s["ts"] else "") for s in new]
        if (mail or _nt.email)("[jobhw.org] %d application(s) with documents that lack your name" % len(new), "\n".join(body)):
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(sorted(told | {s["job_id"] for s in new}), fh)
    return new


def _manifest(owner: str, job_id: str) -> dict:
    from . import electronic as _el
    try:
        with open(os.path.join(_el.job_dir(owner, job_id), "job.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


AUTO_EVERY_S = int(os.environ.get("JHW_REBUILD_CARD_EVERY_S", str(24 * 3600)))


def _auto(owner: str, jid: str, it: dict, active: set) -> bool:
    """MAY THE SERVER WRITE THIS CARD AGAIN BY ITSELF? (29 Dec 2026: on 28 Dec four releases wrote every old card four times, French ones and jobs mailed long ago too: 351 papers for 176 jobs.)
    Only a job that is about to go out, and once a day. Everything else is written when it is used: `fresh()` before a mail or a form, his button, "Rebuild them now"."""
    from . import electronic as _el
    if it.get("state") != "qualified" or it.get("campaign") not in active:
        return False
    try:
        return time.time() - os.path.getmtime(os.path.join(_el.job_dir(owner, jid), "job.json")) > AUTO_EVERY_S
    except OSError:
        return True


def plan(owner: str, auto: bool = False) -> list:
    """[{job_id, title, company, location, why:[...]}] - the stale, unsent cards of this account, US jobs first."""
    from . import tracker as _t, autopilot as _ap, electronic as _el
    owner = str(owner or "").strip().lower()
    items, active = {}, set()
    try:
        with _ap._lock, _ap._con() as c:
            for r in c.execute("SELECT job_id, why, id, campaign, state FROM items WHERE owner=? AND COALESCE(job_id,'')<>'' ORDER BY state<>'rejected'", (owner,)):
                items[r["job_id"]] = dict(r)              # a living item of the card wins over a rejected one
            active = {r[0] for r in c.execute("SELECT id FROM campaigns WHERE state='active'")}
    except Exception:
        pass
    out = []
    try:
        from . import countryfix as _cf, usjob as _us
        prof = profile_for(owner)
        note, us_note = _us.presence(prof, "b2b_presence").get("b2b_cover_letter_note", ""), _us.presence(prof).get("us_cover_letter_note", "")
        il_note = _us.presence(prof, "il_presence").get("il_cover_letter_note", "")
    except Exception as e:
        _log(evt="rebuild_notes", result="error", err=type(e).__name__)
        note, us_note, il_note = "", "", ""
    for row in _t.rows(email=owner, limit=20000):
        jid = str(row.get("job_id") or "")
        if not jid or int(row.get("sent_ts") or 0) > 0 or _t.canon_stage(row.get("stage") or "tailored") != "tailored":
            continue
        it = items.get(jid) or {}
        if it.get("state") == "rejected" or (auto and not _auto(owner, jid, it, active)):
            continue
        if not os.path.isdir(_el.job_dir(owner, jid)):
            continue
        m = _manifest(owner, jid)
        if _ap.MAYBE_SENT.search(str(it.get("why") or "")) and not (nameless(m) and "is not headed" in wrong_heading(owner, jid)):
            continue                                  # Submit was clicked: it may already be with the employer
        card = _t.get(jid) or row
        bsha = _sha(owner, card)                       # a NEW baseline makes every unsent card of its country old
        card = dict(card, _baseline_sha=bsha, _b2b_note=note, _lang=_cf.of(job_id=jid).get("lang", ""))
        card["_letter"] = letter_defects(owner, jid, m, [note, us_note, il_note])
        why = stale_reasons(m, card)
        if why:
            out.append({"job_id": jid, "title": row.get("title") or "", "company": row.get("employer") or "",
                        "location": card.get("location") or "", "why": why, "item": it.get("id") or "",
                        "campaign": it.get("campaign") or "", "baseline_sha": bsha})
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


_FETCH = None        # tests inject a stub; None = jd_ingest.from_url (the Tailor page's own URL reader)
_LOCATE = None       # tests inject a stub; None = jd_ingest.location_of (the posting's own location, from its ATS)
_located: set = set()   # cards whose posting location was already asked this process (one lookup each)
BACKFILL_MAX = int(os.environ.get("JHW_REBUILD_LOCATE_MAX", "150"))


async def backfill_locations(owner: str) -> int:
    """HIS BASK HEALTH CARD (2026-12-20): the card said 'Remote', the posting says 'New York, New York, United
    States' - so the card was never seen as a US job, and 45 cards came back 'rebuilt' still without his US paragraph.
    Every unsent card whose location names NO place, and that has a link, gets the posting's own location from its
    ATS, written onto the card - THEN the stale check runs, and a US job is rebuilt as one. Returns how many changed."""
    from . import tracker as _t, jd_ingest as _ji, usjob as _us
    todo = []
    for row in _t.rows(email=owner, limit=20000):
        jid, url = str(row.get("job_id") or ""), str(row.get("jd_url") or "")
        if (jid and url and jid not in _located and not int(row.get("sent_ts") or 0)
                and _t.canon_stage(row.get("stage") or "tailored") == "tailored" and _us.place_unknown(row.get("location"))):
            c = _t.get(jid) or row
            todo.append((jid, url, str(row.get("location") or ""), {"title": str(c.get("title") or ""), "company": str(c.get("employer") or ""), "text": str(c.get("jd_text") or "")}))
    todo = todo[:BACKFILL_MAX]
    changed = 0
    for i in range(0, len(todo), 5):
        batch = todo[i:i + 5]
        locs = await asyncio.gather(*[_ji.posting_location(old, url, lookup=_LOCATE, **more)
                                      for jid, url, old, more in batch], return_exceptions=True)
        for (jid, url, old, _more), loc in zip(batch, locs):
            _located.add(jid)
            if isinstance(loc, str) and loc and loc != old:
                _t.set_location(jid, loc)
                changed += 1
                say(owner, "      location of %s read from the posting: '%s' (the card said '%s')" % (jid, loc, old or "-"))
    if todo:
        say(owner, "=== posting locations checked for %d card(s) that said only 'Remote' or nothing: %d now name a place"
            % (len(todo), changed))
    return changed


def undo_wrong_us(owner: str) -> int:
    """CARDS I CALLED AMERICAN BY MISTAKE (25 and 26 Dec): "United States" was written on a card that had said only "Remote", because the posting
    mentions the USA. Where the posting is clearly from elsewhere the card says "Remote" again, and its US documents are redone. Unsent cards only."""
    from . import countryfix as _cf, tracker as _t, usjob as _us
    n = 0
    for row in _t.rows(email=owner, limit=20000):
        jid = str(row.get("job_id") or "")
        if str(row.get("location") or "").strip() != "United States" or int(row.get("sent_ts") or 0) or _t.canon_stage(row.get("stage") or "tailored") != "tailored":
            continue
        c = _t.get(jid) or row
        if _cf.of(job_id=jid):                         # he said himself that it is in the US
            continue
        if _us.elsewhere(str(c.get("jd_text") or ""), str(c.get("title") or "")) and not _us.us_host(str(c.get("jd_url") or "")):
            _t.set_location(jid, "Remote")
            _located.add(jid)
            n += 1
            say(owner, "      %s - %s is not a US job: the card says 'Remote' again" % (c.get("title", ""), c.get("employer", "")))
    return n


async def _read_posting(card: dict) -> tuple:
    """(text, how, location) - the card's stored posting; if that is thin, the posting READ AGAIN from its link
    (Greenhouse / Lever / Ashby / SmartRecruiters / Workday APIs, else the page); if that fails too, the card's own
    title, employer, location and link - exactly what the worker pads a thin scrape with. ('' , why, '') only
    when there is not even a title."""
    stored = str(card.get("jd_text") or "").strip()
    url = str(card.get("jd_url") or card.get("sent_url") or "").strip()
    if len(stored) >= 400:
        return stored, "stored on the card", ""
    got, note = {}, ""
    if url:
        try:
            from . import jd_ingest as _ji
            got = await asyncio.wait_for((_FETCH or _ji.from_url)(url), timeout=60) or {}
        except Exception as e:
            note = "%s: %s" % (type(e).__name__, str(e)[:120])
        ftxt = str(got.get("text") or "").strip()
        if got.get("status") == "ok" and len(ftxt) > len(stored) and len(ftxt) >= 200:
            return ftxt, "read again from the posting (%s)" % url[:120], str(got.get("location") or "")
        note = note or str(got.get("note") or got.get("status") or "")[:160]
    title, emp = str(card.get("title") or "").strip(), str(card.get("employer") or "").strip()
    if not (title or stored):
        return "", "no posting text, no title and the link could not be read (%s)" % (note or "no link"), ""
    pad = ("Job title: %s\nEmployer: %s\nLocation: %s\nPosting: %s\n\n%s"
           % (title, emp, card.get("location") or "", url, stored)).strip()
    return pad, ("the card's own text, thin (%d chars) - the link could not be read: %s"
                 % (len(stored), note or "no link") if url else "the card's title and employer only - it has no link"), ""


def refresh_names(owner: str) -> int:
    """Unsent cards whose documents name a site that is gone: printed again from their own saved text, same file names, no
    model and no cost (backend names.py). -> how many. A card that fails keeps its files and is named in the log."""
    import tempfile
    from . import tracker as _t, electronic as _el, documents as _d, names as _n
    n = 0
    for row in _t.rows(email=owner, limit=20000):
        jid = str(row.get("job_id") or "")
        if not jid or int(row.get("sent_ts") or 0) > 0 or _t.canon_stage(row.get("stage") or "tailored") != "tailored":
            continue
        d = _el.job_dir(owner, jid)
        tp = os.path.join(d, "tailored.json")
        try:
            with open(tp, encoding="utf-8") as fh:
                raw = fh.read()
            if not _n.stale(raw):
                continue
            cur, m = _n.current(json.loads(raw)), _manifest(owner, jid)
            old = [str(f) for f in m.get("files") or []]
            with tempfile.TemporaryDirectory(dir=d) as tmp:
                got = _d.write_all(cur.get("resume"), cur.get("cover"), tmp, photo=_el._photo_path(owner) if m.get("photo_used") else "")
                if got.get("errors"):
                    raise ValueError(str(got["errors"])[:200])
                for new in got["files"].values():
                    kind, ext = ("cover_letter" if "cover_letter" in os.path.basename(new) else "resume"), os.path.splitext(new)[1]
                    for name in [f for f in old if f.startswith(kind) and f.endswith(ext)][:1]:
                        os.replace(new, os.path.join(d, os.path.basename(name)))
            _el._write_json(tp, cur)                       # last: a run that was cut is done again
            n += 1
        except FileNotFoundError:
            continue
        except Exception as e:
            say(owner, "      %s: the old web address could not be replaced (%s: %s)" % (jid, type(e).__name__, str(e)[:160]))
    if n:
        say(owner, "=== %d unsent card(s) printed again with today's web address (no model was used)" % n)
    return n


_busy = set()                         # cards being redone right now


async def rebuild_one(owner: str, job: dict, profile: str, generate=None) -> tuple:
    if job["job_id"] in _busy:
        return False, "it is being redone already"
    _busy.add(job["job_id"])
    try:
        _put_aside(owner, job["job_id"])
        return await _rebuild_one(owner, job, profile, generate=generate)
    finally:
        _busy.discard(job["job_id"])


async def _rebuild_one(owner: str, job: dict, profile: str, generate=None) -> tuple:
    """(ok, why). The SAME path as the worker's tailor: in place, the search's baseline, the card's own posting."""
    from . import tracker as _t, electronic as _el, jd_ingest as _ji, autopilot as _ap, llm_meter as _lm
    card = _t.get(job["job_id"]) or {}
    text, how, loc = await _read_posting(card)
    if not text:
        return False, how
    say(owner, "      posting: %s (%d chars)" % (how, len(text)))
    jd = _ji.from_text(text, title=card.get("title", ""), company=card.get("employer", ""), url=card.get("jd_url", ""))
    if jd.get("status") != "ok":
        return False, "the posting could not be parsed: %s" % jd.get("note", "")
    jd["title"] = card.get("title") or jd.get("title", "")
    jd["company"] = card.get("employer") or jd.get("company", "")
    if card.get("location") or loc:
        jd["location"] = card.get("location") or loc
    prof, answers, evidence = profile, None, None
    if job.get("campaign"):
        from . import usjob as _us
        prof, extra, evidence = _ap.baseline_tailor_inputs(_ap.baseline_campaign(job["campaign"], job.get("item", "")), profile, _us.country(str(jd.get("location") or ""), text, str(jd.get("title") or "")))
        answers = extra or None
    _lm.set_current_user(owner, lane="electronic")
    g = _el.GenerateReq(jd=jd, profile=prof, cover_format="top5", answers=answers, evidence=evidence or None,
                        job_id=job["job_id"], fresh=bool(job.get("fresh")))
    try:
        out = await asyncio.wait_for((generate or _el.generate)(g, _user=owner), timeout=JOB_TIMEOUT_S)
    except asyncio.TimeoutError:
        return False, "the tailor did not finish within %d s - skipped, the next round tries again" % JOB_TIMEOUT_S
    except Exception as e:
        d = getattr(e, "detail", None)
        msg = json.dumps(d)[:600] if d is not None else "%s: %s" % (type(e).__name__, str(e)[:300])
        return False, msg
    for w in (out.get("warnings") or [])[:6]:
        say(owner, "      warning: %s" % str(w)[:200])
    left = stale_reasons(_manifest(owner, job["job_id"]),
                         dict(_t.get(job["job_id"]) or card, _baseline_sha=job.get("baseline_sha", "")))
    if left:
        return False, "rebuilt but still: " + "; ".join(left)
    return True, "rebuilt: " + ", ".join(sorted(f for f in (out.get("files") or []) if f.endswith(".pdf")))


def _budget_refused(why: str) -> bool:
    return bool(re.search(r"BudgetExceeded|budget|allowance|429", str(why or ""), re.I))


async def run(owner: str, generate=None, limit: int = 0, auto: bool = False) -> dict:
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
            auto = False                              # his button means every card
        try:
            await backfill_locations(owner)
        except Exception as e:
            say(owner, "=== the location check failed (%s: %s) - continuing without it" % (type(e).__name__, str(e)[:160]))
        try:
            await asyncio.to_thread(refresh_names, owner)
        except Exception as e:
            say(owner, "=== the web addresses were not checked (%s: %s)" % (type(e).__name__, str(e)[:160]))
        jobs = [j for j in plan(owner, auto) if j["job_id"] not in gave_up]
        if limit:
            jobs = jobs[:limit]
        st.update(state="running", total=len(jobs), done=0, failed=0, left=len(jobs), current="", note="",
                  started=time.time(), finished=0, items=[])
        _log(evt="rebuild_start", owner=owner, total=len(jobs))
        profile = profile_for(owner)
        say(owner, "=== rebuild started: %d old card(s) (%d skipped after failing before - the button retries them); "
                   "profile: %s, %d chars" % (len(jobs), len(gave_up), "the twin's candidate.md" if "## " in profile[:4000]
                                              else "the profile bank", len(profile)))
        for n, j in enumerate(jobs, 1):
            label = "%s - %s" % (j["title"] or "(no title)", j["company"] or "(no employer)")
            st["current"] = label
            say(owner, "[%d/%d] %s  (%s)  why: %s" % (n, len(jobs), label, j["job_id"], "; ".join(j["why"])))
            t0 = time.time()
            try:
                ok, why = await rebuild_one(owner, j, profile, generate=generate)
            except Exception as e:                   # one card must never end the run for all the others
                ok, why = False, "%s: %s" % (type(e).__name__, str(e)[:300])
            say(owner, "      %s in %ds: %s" % ("REBUILT" if ok else "FAILED", int(time.time() - t0), why))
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
                say(owner, "=== PAUSED: %s" % st["note"])
                break
        else:
            st["state"] = "done"
        say(owner, "=== rebuild %s: %d rebuilt, %d failed, %d left" % (st["state"], st["done"], st["failed"], st["left"]))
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
    st["skipped"] = len(st.pop("gave_up", None) or {})
    st["log"] = read_log(owner, tail=40)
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
            await asyncio.to_thread(release_refused)
            owners = set(_ap.USERS) | {o for o, s in _state.items() if s.get("requested")}
            from . import members as _mb, samejob as _sj
            for o in sorted(set(_ap.USERS) | {m for m in _mb.listed() if _mb.member(m)}):       # duplicates and jobs his rules refuse leave the list BEFORE a paper is written again
                got = await asyncio.to_thread(_sj.tidy, o)
                if any(got.values()):
                    say(o, "=== the waiting jobs: %(rules)d refused by the rules, %(same)d the same job twice, %(closed)d cards of jobs that were rejected before" % got)
            for o in sorted(owners):
                if o in _running:
                    continue
                await asyncio.to_thread(undo_wrong_us, o)
                await backfill_locations(o)          # a 'Remote' card may be a US job: ask its posting first
                await asyncio.to_thread(refresh_names, o)     # a web address that is gone leaves the unsent documents
                await asyncio.to_thread(report_nameless, o)
                if (_state.get(o) or {}).get("requested") or plan(o, auto=True):
                    await run(o, auto=True)
        except Exception as e:
            _log(evt="rebuild_auto", result="error", err="%s: %s" % (type(e).__name__, str(e)[:160]))
        await asyncio.sleep(REBUILD_EVERY_S)


def _log(**k):
    try:
        print(json.dumps(dict(k, ts=time.time(), service="jhw-web")), flush=True)
    except Exception:
        pass
