"""ELECTRONIC IN THE SITE - the chat for users WITHOUT Telegram (2026-12-14).

His words: "not everyone has Telegram ... make the Electronic a small popup bot ... able to speak with each
customer and give feedback on every job applied to, like we do now with Telegram, using our own GUI".

The apply engine asks its questions through the ask BRIDGE (agent/ask.py drops out/asks/<id>.json, the
Telegram bot relays it). agent/flows/web_ask.py relays the SAME files here, and writes the user's answer back
into the SAME file, so the engine cannot tell which channel answered. First answer wins.

Scoping, the same rules as every other worker route:
  * a USER sees and answers only questions about items HE owns (owner-checked in SQL, every route);
  * a WORKER token (pool.identity: 'main' = his master token, 'slotN' = a standby slot) may post and
    read only for items it may touch (main.py::_ap_scoped - imported at call time, never copied);
  * every route needs a session or a worker token - nothing here is public.
A model never answers a form question here: the user types the answer, the store keeps it verbatim.
The table lives in the autopilot database (autopilot._con - one home for the DB path)."""
import json
import time

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from .auth import require_user

router = APIRouter(prefix="/api/electronic-chat")

MAX_Q = 4000
# memory._ABOUT_EMPLOYER, copied (the web image ships backend/app only): such an answer is not reused elsewhere
import re as _re
_P_ABOUT = _re.compile(r"why (do|would) you want to (work|join)|why (us|our company|this company)|"
                       r"what (do you know|interests you) about|about (us|our)|"
                       r"why are you interested in (us|this|our)", _re.I)
MAX_A = 2000


def _con():
    from . import autopilot as _ap
    c = _ap._con()
    c.execute("""CREATE TABLE IF NOT EXISTS web_asks(id TEXT PRIMARY KEY, item TEXT, owner TEXT, key TEXT,
      question TEXT, options TEXT, job TEXT, ts REAL, state TEXT, answer TEXT, answered_ts REAL)""")
    c.execute("CREATE INDEX IF NOT EXISTS web_asks_owner ON web_asks(owner, state)")
    return c


def _lock():
    from . import autopilot as _ap
    return _ap._lock


def _worker(request: Request) -> str:
    from .main import require_worker      # at call time: main imports THIS module
    return require_worker(request)


def _scoped(ident: str, item: str) -> dict:
    from .main import _ap_scoped
    return _ap_scoped(ident, item)


def _txt(v, n: int) -> str:
    return ("" if v is None else str(v))[:n]


# ------------------------------------------------------------------------------ the pure store
def post_question(owner: str, item: str, key: str, question: str, options=None, job: str = "",
                  answered_elsewhere: bool = False) -> dict:
    """Idempotent per (item, key). A question answered on another channel (Telegram) is CLOSED here."""
    qid = "%s:%s" % (_txt(item, 80), _txt(key, 120))
    opts = json.dumps([_txt(o, 200) for o in (options or [])][:40])
    with _lock(), _con() as c:
        r = c.execute("SELECT state FROM web_asks WHERE id=?", (qid,)).fetchone()
        if r is None:
            c.execute("INSERT INTO web_asks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (qid, _txt(item, 80), str(owner or "").strip().lower(), _txt(key, 120), _txt(question, MAX_Q),
                       opts, _txt(job, 300), time.time(), "closed" if answered_elsewhere else "open", "", 0))
        elif answered_elsewhere and r["state"] == "open":
            c.execute("UPDATE web_asks SET state='closed' WHERE id=?", (qid,))
        r = c.execute("SELECT state FROM web_asks WHERE id=?", (qid,)).fetchone()
    return {"id": qid, "state": r["state"]}


def open_questions(owner: str) -> list:
    owner = str(owner or "").strip().lower()
    with _lock(), _con() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT id, item, question, options, job, ts FROM web_asks WHERE owner=? AND state='open' "
            "AND NOT EXISTS (SELECT 1 FROM items i WHERE i.id=web_asks.item AND i.state IN ('applied', 'rejected')) "    # its job is over
            "ORDER BY ts DESC LIMIT 20", (owner,))]
    for r in rows:
        try:
            r["options"] = json.loads(r.get("options") or "[]")
        except ValueError:
            r["options"] = []
    return rows


def answer(owner: str, qid: str, text: str) -> bool:
    """Only the item's OWNER, only an OPEN question. -> False otherwise (the route says 404, no hint)."""
    owner = str(owner or "").strip().lower()
    text = _txt(text, MAX_A).strip()
    if not text:
        return False
    with _lock(), _con() as c:
        cur = c.execute("UPDATE web_asks SET state='answered', answer=?, answered_ts=? "
                        "WHERE id=? AND owner=? AND state='open'", (text, time.time(), str(qid), owner))
        return cur.rowcount == 1


def answers_for(item: str) -> list:
    with _lock(), _con() as c:
        return [{"key": r["key"], "answer": r["answer"]} for r in c.execute(
            "SELECT key, answer FROM web_asks WHERE item=? AND state='answered'", (_txt(item, 80),))]


def recent_jobs(owner: str, n: int = 30) -> list:
    """His own jobs, newest first, with the same FIT/RESULT labels Job Scout shows."""
    from . import autopilot as _ap
    owner = str(owner or "").strip().lower()
    with _lock(), _con() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT id, title, company, url, state, stage, why, score, job_id, updated FROM items "
            "WHERE owner=? ORDER BY updated DESC LIMIT ?", (owner, int(n)))]
    out = []
    for r in rows:
        try:
            out.append(_ap.with_labels(r))
        except Exception as e:          # a label must never cost the list
            r.pop("score", None)
            r["label_error"] = type(e).__name__
            out.append(r)
    return out


# ------------------------------------------------------------------------------------ the routes
class AnswerReq(BaseModel):
    answer: str


class WorkerAskReq(BaseModel):
    item: str
    key: str
    question: str = ""
    options: list = []
    job: str = ""
    answered: bool = False


@router.get("/questions")
def r_questions(user: str = Depends(require_user)):
    return {"questions": open_questions(user)}


@router.post("/questions/{qid}/answer")
def r_answer(qid: str, req: AnswerReq, user: str = Depends(require_user)):
    if not answer(user, qid, req.answer):
        raise HTTPException(status_code=404, detail="no open question with that id")
    # LEARNED, not just relayed (2026-12-14): the user's answer goes into THEIR profile on jobhw.org, so the
    # next form that asks the same question is answered from it - by this user's worker, today or after a
    # slot wipe. A question ABOUT one employer stays scoped to that employer.
    learned = False
    try:
        from . import profiles as _P
        with _lock(), _con() as c:
            r = c.execute("SELECT question, job FROM web_asks WHERE id=?", (str(qid),)).fetchone()
        if r:
            q = str(r["question"] or "")
            scope = (str(r["job"] or "").split(" at ", 1)[-1].strip()[:120] or "global") if _P_ABOUT.search(q) else "global"
            learned, _why = _P.learn(user, q, req.answer, source="web", scope=scope)
    except Exception as e:                      # learning never costs the answer itself
        print("[electronic_chat] could not learn the answer: %s" % type(e).__name__, flush=True)
    return {"ok": True, "learned": bool(learned)}


@router.get("/jobs")
def r_jobs(user: str = Depends(require_user)):
    return {"jobs": recent_jobs(user)}


@router.post("/worker/ask")
def r_worker_ask(req: WorkerAskReq, ident: str = Depends(_worker)):
    it = _scoped(ident, req.item)
    return post_question(it.get("owner", ""), req.item, req.key, req.question, req.options, req.job,
                         answered_elsewhere=req.answered)


@router.get("/worker/answers")
def r_worker_answers(item: str, ident: str = Depends(_worker)):
    _scoped(ident, item)
    return {"answers": answers_for(item)}


# ============================================================================ THE CONVERSATION (2026-12-14)
# His screenshots: the chat on his PC and on his phone showed DIFFERENT histories (it lived in each browser's
# memory), and on the phone he wrote "OK just skip the job" and the model answered "Done - marked as skipped"
# while NOTHING was skipped: the widget only ever streamed /api/chat - there was no action path at all.
#   1. every message is stored HERE, per user, and every device loads the same conversation;
#   2. 'skip / pause / resume / stop' are parsed DETERMINISTICALLY before any model and really performed
#      (autopilot.find_items + skip_item - the same functions Telegram uses); the reply says what was done
#      only AFTER it ran;
#   3. a model reply that CLAIMS an action in a turn where none ran is rewritten - a claimed side effect that
#      never happened is the worst answer this chat can give.
import re as _re2
CHAT_CAP = 500                     # messages kept per user; the oldest go first
CHAT_MAX = 4000

# REJECT is a verdict (with his reason), SKIP is 'not now' (2026-12-14) - two verbs, two paths
REJECT_RX = _re2.compile(r"\b(reject|rejected|drop)\b|\bdon'?t apply\b|\bdo not apply\b|\bnever apply\b|\bnot interested\b|"
                         r"\bshould be rejected\b", _re2.I)
YES_RX = _re2.compile(r"^\s*(yes|y|ja|ok|okay|sure|do it|yes,? reject( them)?( all)?|reject (them )?all)\b", _re2.I)
NO_RX = _re2.compile(r"^\s*(no|n|nein|don'?t|leave (them|it)|keep (them|it))\b", _re2.I)
PENDING_S = 600
SKIP_RX = _re2.compile(r"\b(skip|reject|drop|withdraw|cancel)\b|\bdon'?t apply\b|\bdo not apply\b|\bnot interested\b|"
                       r"\bshould be (rejected|skipped)\b|\bremove (it|this|the job|that job)\b", _re2.I)
# "I applied to X" / "mark X as applied" / "I submitted X myself" (2026-12-14)
APPLIED_RX = _re2.compile(r"^\s*(i('ve| have)?\s+(already\s+)?(applied|submitted)|mark\b.*\bas applied\b|"
                          r"(it|this)\s+(is|was)\s+applied\b|applied (it )?(myself|manually))", _re2.I)
QUESTION_RX = _re2.compile(r"\?\s*$|^\s*(why|what|how|did|was|were|when|which|who)\b", _re2.I)
CAMPAIGN_RX = _re2.compile(r"^\s*(please\s+)?(pause|stop|resume|continue|restart)\b(\s+(the\s+)?(search|applying|applications?|"
                           r"electronic|it|everything|all))?\s*[.!]*\s*$", _re2.I)
# what a model says when it PRETENDS to have acted
CLAIM_RX = _re2.compile(r"\bmarked (it |this( one)? |the job |that job )?(as )?(skipped|rejected|withdrawn|done|passed)\b|"
                        r"\bi(?:'ve| have| just)? (skipped|rejected|withdrawn|paused|stopped|resumed|removed|cancelled|"
                        r"marked)\b|\b(has|have) been (skipped|rejected|withdrawn|paused|stopped|marked|removed)\b|"
                        r"^\s*done\b", _re2.I | _re2.M)
NO_CLAIM = ("Nothing was changed - I cannot act from a chat reply on my own. When you ask in plain words I do it "
            "and then say exactly what I did: write 'skip <company or job title>', 'pause' or 'resume'.")


def _chat_con():
    c = _con()
    c.execute("""CREATE TABLE IF NOT EXISTS chat_msgs(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, role TEXT,
      content TEXT, choices TEXT, action TEXT, ts REAL)""")
    c.execute("CREATE INDEX IF NOT EXISTS chat_msgs_owner ON chat_msgs(owner, id)")
    return c


def chat_add(owner: str, role: str, content: str, choices=None, action=None) -> dict:
    owner = str(owner or "").strip().lower()
    with _lock(), _chat_con() as c:
        cur = c.execute("INSERT INTO chat_msgs(owner, role, content, choices, action, ts) VALUES (?,?,?,?,?,?)",
                        (owner, role if role in ("user", "assistant") else "assistant", _txt(content, CHAT_MAX),
                         json.dumps(choices or []), json.dumps(action) if action else "", time.time()))
        mid = cur.lastrowid
        c.execute("DELETE FROM chat_msgs WHERE owner=? AND id NOT IN (SELECT id FROM chat_msgs WHERE owner=? "
                  "ORDER BY id DESC LIMIT ?)", (owner, owner, CHAT_CAP))
    return {"id": mid, "role": role, "content": _txt(content, CHAT_MAX), "choices": choices or [],
            "action": action or None, "ts": time.time()}


def chat_history(owner: str, after: int = 0, limit: int = 200) -> list:
    owner = str(owner or "").strip().lower()
    with _lock(), _chat_con() as c:
        rows = c.execute("SELECT * FROM (SELECT * FROM chat_msgs WHERE owner=? AND id>? ORDER BY id DESC LIMIT ?) "
                         "ORDER BY id", (owner, int(after or 0), int(limit))).fetchall()
    out = []
    for r in rows:
        try:
            ch = json.loads(r["choices"] or "[]")
        except ValueError:
            ch = []
        try:
            ac = json.loads(r["action"]) if r["action"] else None
        except ValueError:
            ac = None
        out.append({"id": r["id"], "role": r["role"], "content": r["content"], "choices": ch, "action": ac, "ts": r["ts"]})
    return out


def _pend_con():
    c = _chat_con()
    c.execute("CREATE TABLE IF NOT EXISTS chat_pending(owner TEXT PRIMARY KEY, kind TEXT, payload TEXT, ts REAL)")
    return c


def pending_get(owner: str) -> dict | None:
    with _lock(), _pend_con() as c:
        r = c.execute("SELECT kind, payload, ts FROM chat_pending WHERE owner=?", (str(owner).lower(),)).fetchone()
    if not r or time.time() - float(r[2] or 0) > PENDING_S:
        return None
    try:
        return {"kind": r[0], **json.loads(r[1] or "{}")}
    except ValueError:
        return None


def pending_set(owner: str, kind: str, **payload) -> None:
    with _lock(), _pend_con() as c:
        c.execute("INSERT OR REPLACE INTO chat_pending VALUES (?,?,?,?)", (str(owner).lower(), kind, json.dumps(payload), time.time()))


def pending_clear(owner: str) -> None:
    with _lock(), _pend_con() as c:
        c.execute("DELETE FROM chat_pending WHERE owner=?", (str(owner).lower(),))


REASON_ASK = "Why reject it? (e.g. French jobs, too junior, wrong field) - or say no reason."


def reject_reply(owner: str, r: dict) -> dict:
    """The words AFTER the server acted (autopilot.reject_by_text) - never before, never instead."""
    m = r.get("matched") or []
    if r.get("needs_reason"):
        pending_set(owner, "reason", ids=[h["id"] for h in m])
        return {"reply": "Reject %s? %s Nothing was changed yet." % (_txt(m[0].get("title"), 80) + " - " + _txt(m[0].get("company"), 60), REASON_ASK),
                "choices": [{"id": "r-fr", "label": "French jobs", "send": "French jobs"},
                            {"id": "r-none", "label": "No reason", "send": "no reason"}],
                "action": {"type": "reject", "ok": False, "needs_reason": True}}
    if not r.get("rejected"):
        if len(m) > 1:
            rs = r.get("reason")
            return {"reply": "%d of your jobs match - which one should I reject? Nothing was rejected yet." % len(m),
                    "choices": [{"id": h["id"], "label": _label(h),
                                 "send": "reject #%s%s" % (h["id"], (" because " + rs) if rs else "")} for h in m],
                    "action": {"type": "reject", "ok": False, "ambiguous": len(m)}}
        return {"reply": "Not rejected: %s." % (r.get("why") or "no job of yours matches those words"), "choices": [],
                "action": {"type": "reject", "ok": False}}
    j = m[0]
    rs = r.get("reason") or ""
    lines = ["Rejected: %s - %s%s. It will not be applied to and is never re-scored." % (
        _txt(j.get("title"), 80), _txt(j.get("company"), 60), (" (reason: %s)" % rs) if rs else " (by you, no reason)")]
    choices = []
    for l in r.get("rule_saved") or []:
        lines.append("Saved as a rule: never apply to jobs that require %s." % l.capitalize())
    v = r.get("vetoable") or []
    if v:
        lines.append("%d more of your jobs look like they need %s:\n%s\nReject them all too?" % (
            len(v), "/".join(x.capitalize() for x in r.get("rule_saved") or []),
            "\n".join("%d. %s" % (i + 1, _label(x)) for i, x in enumerate(v[:12]))))
        pending_set(owner, "bulk", ids=[i for x in v for i in (x.get("ids") or [x["id"]])], reason=rs)
        choices = [{"id": "bulk-yes", "label": "Yes, reject all %d" % len(v), "send": "yes, reject them all"},
                   {"id": "bulk-no", "label": "No, leave them", "send": "no, leave them"}]
    return {"reply": "\n".join(lines), "choices": choices,
            "action": {"type": "reject", "ok": True, "items": r["rejected"], "rule_saved": r.get("rule_saved") or [],
                       "vetoable": len(v)}}


def _label(it: dict) -> str:
    return "%s - %s (%s)" % (_txt(it.get("title"), 80), _txt(it.get("company"), 60), _txt(it.get("state"), 20))


# ============================================================== ONE CONVERSATION, TWO WINDOWS (2026-12-27, his order: "copy the telegram capabilities")
# Everything Electronic said went to Telegram only; the site chat had its own small command list and a second model that knew nothing of the running form.
# Now the bot on the twin (agent/jhw_bot.py) is the ONE brain for his account: it picks up what he writes here, runs it through the same function as a Telegram
# message and answers here; and whatever it says or hears on Telegram is written here too. Accounts without a bot (the standby slots) get every notice directly.
BOT_ALIVE_S = 30
FILE_MAX = 15 * 1024 * 1024
_SECRET_AFTER = _re2.compile(r"(?i)\b(pass(?:word|wort)?|pw|kennwort|pin|token|api[ _-]?key|secret)\b(\s*(?:is|ist|use|:|=|-)?\s*)(\S+)")
SEND_RX = _re2.compile(r"^\s*/?(send|send (them|all|the repaired( ones)?|repaired))\s*[!.]*\s*$", _re2.I)
TICKS_RX = _re2.compile(r"^\s*/?(ticks?|captchas?|tick (them|session)|start ticking)\s*[!.]*\s*$", _re2.I)
AUTO_RX = _re2.compile(r"^\s*/?auto(?:matic(?:ally)?)?\s*[- ]?(on|off|status)?\s*[!.]*\s*$", _re2.I)
AUTO_YES = _re2.compile(r"^\s*yes,? auto\s*[!.]*\s*$", _re2.I)
BARE_RX = _re2.compile(r"^\W*/?(next|next job|skip|skip it|skip this|move on|cancel)\W*$", _re2.I)


def masked(text: str) -> str:
    """What the conversation keeps of a message: a password is never stored in it."""
    t = str(text or "")
    if t.lower().startswith("/password"):
        return "/password ***"
    x = t.strip()
    if 12 <= len(x) <= 120 and not _re2.search(r"\s|://|^www\.", x) and not _re2.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", x, _re2.I) and all(_re2.search(p, x) for p in ("[A-Z]", "[a-z]", r"\d", r"[^A-Za-z0-9._/-]")):
        return "***"
    return _SECRET_AFTER.sub(lambda m: m.group(1) + m.group(2) + "***", t)


def _link_con():
    c = _chat_con()
    c.execute("PRAGMA secure_delete=ON")                  # a password on its way to the bot leaves nothing behind
    c.execute("CREATE TABLE IF NOT EXISTS chat_inbox(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, text TEXT, file TEXT, ts REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS chat_files(id TEXT PRIMARY KEY, owner TEXT, name TEXT, ts REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS chat_uids(uid TEXT PRIMARY KEY, ts REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS chat_bot(k INTEGER PRIMARY KEY, ts REAL)")
    return c


def bot_alive(owner: str) -> bool:
    from . import autopilot as _ap
    if not _ap.is_main(owner):
        return False
    with _lock(), _link_con() as c:
        r = c.execute("SELECT ts FROM chat_bot WHERE k=1").fetchone()
    return bool(r) and time.time() - float(r["ts"]) < BOT_ALIVE_S


def _file_path(fid: str) -> str:
    import os
    from .settings import DATA_DIR
    d = os.path.join(str(DATA_DIR), "chat_files")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, fid)


def file_put(owner: str, name: str, data: bytes) -> dict:
    """A file of the conversation, kept 30 days. The name is a label, never a path."""
    import os
    import uuid
    fid, now = uuid.uuid4().hex, time.time()
    name = _re2.sub(r"[^\w. ()+-]", "_", str(name or "file").replace("\\", "/").split("/")[-1]).strip(". ")[:120] or "file"
    with open(_file_path(fid), "wb") as fh:
        fh.write(data)
    with _lock(), _link_con() as c:
        old = [r["id"] for r in c.execute("SELECT id FROM chat_files WHERE ts<?", (now - 30 * 86400,))]
        c.executemany("DELETE FROM chat_files WHERE id=?", [(x,) for x in old])
        c.execute("INSERT INTO chat_files VALUES (?,?,?,?)", (fid, str(owner).lower(), name, now))
    for x in old:
        try:
            os.remove(_file_path(x))
        except OSError:
            pass
    return {"type": "file", "id": fid, "name": name}


def file_get(fid: str, owner: str = "") -> tuple:
    """(name, bytes) or (). With an owner: only his."""
    if not _re2.fullmatch(r"[0-9a-f]{32}", str(fid or "")):
        return ()
    with _lock(), _link_con() as c:
        r = c.execute("SELECT owner, name FROM chat_files WHERE id=?", (fid,)).fetchone()
    if not r or (owner and r["owner"] != str(owner).lower()):
        return ()
    try:
        with open(_file_path(fid), "rb") as fh:
            return r["name"], fh.read()
    except OSError:
        return ()


def to_bot(owner: str, text: str, file: str = "") -> int:
    with _lock(), _link_con() as c:
        c.execute("DELETE FROM chat_inbox WHERE ts<?", (time.time() - 86400,))
        return c.execute("INSERT INTO chat_inbox(owner, text, file, ts) VALUES (?,?,?,?)", (str(owner).lower(), _txt(text, CHAT_MAX), file, time.time())).lastrowid


def hear(owners: list, text: str, uid: str = "", role: str = "assistant", file: dict | None = None, via: str = "") -> int:
    """One line of Electronic (or of his on Telegram) into the conversation of these accounts, once per uid. -> how many got it."""
    if uid:
        with _lock(), _link_con() as c:
            c.execute("DELETE FROM chat_uids WHERE ts<?", (time.time() - 7 * 86400,))
            if not c.execute("INSERT OR IGNORE INTO chat_uids VALUES (?,?)", (_txt(uid, 80), time.time())).rowcount:
                return 0
    n = 0
    for o in owners:
        action = {"via": via} if via else None
        if file:
            import base64
            data = base64.b64decode(str(file.get("b64") or ""))
            if len(data) <= FILE_MAX:
                action = file_put(o, file.get("name"), data)
        if str(text or "").strip() or action:
            chat_add(o, role, masked(text) if role == "user" else text, None, action)
            n += 1
    return n


def bot_sync(out: list, asks: list, done: list) -> dict:
    """The bot's one call, every few seconds: what it said, which questions are open, what it has finished. -> what he wrote here and his answers."""
    from . import autopilot as _ap
    mine = sorted(_ap.USERS)
    for m in out[:50]:
        to = str(m.get("to") or "").lower()
        hear([to] if to and _ap.is_main(to) else [] if to else mine, m.get("text") or "", str(m.get("uid") or ""), "user" if m.get("role") == "user" else "assistant", m.get("file"), str(m.get("via") or ""))
    keys = {_txt(a.get("key"), 120): a for a in asks if a.get("key")}
    marks = ",".join("?" * len(mine))
    with _lock(), _link_con() as c:
        c.execute("INSERT OR REPLACE INTO chat_bot VALUES (1, ?)", (time.time(),))
        c.executemany("DELETE FROM chat_inbox WHERE id=?", [(int(i),) for i in done[:200]])
        have = {r["key"]: r["state"] for r in c.execute("SELECT key, state FROM web_asks WHERE owner IN (%s)" % marks, mine)}
        # THE SAME QUESTIONS IN BOTH WINDOWS: what the engine no longer waits for is closed here (20 dead ones stood in his Questions tab)
        c.executemany("UPDATE web_asks SET state='closed' WHERE key=? AND state='open' AND owner IN (%s)" % marks, [[k] + mine for k, s in have.items() if s == "open" and k not in keys])
        c.executemany("UPDATE web_asks SET state='open' WHERE key=? AND state='closed' AND owner IN (%s)" % marks, [[k] + mine for k, s in have.items() if s == "closed" and k in keys])
        answers = [{"key": r["key"], "answer": r["answer"]} for r in c.execute("SELECT key, answer FROM web_asks WHERE state='answered' AND owner IN (%s)" % marks, mine) if r["key"] in keys]
        inbox = [dict(r) for r in c.execute("SELECT id, owner, text, file FROM chat_inbox ORDER BY id LIMIT 20")]
    for k, a in keys.items():
        if k not in have and mine:
            it = _ap.item_owner(str(a.get("item") or "")) or {}
            post_question(it.get("owner") if _ap.is_main(it.get("owner", "")) else mine[0], str(a.get("item") or "live"), k, a.get("question"), a.get("options"), a.get("job"))
    return {"in": inbox, "answers": answers}


HELP = ("I apply to jobs for you. You can write to me here exactly as on Telegram:\n\n"
        "send - the repaired applications go out\nticks - opens every application that only waits for a captcha\nauto on / auto off - sending without asking you\n"
        "pause / resume / stop\nskip <company>, reject <company> because <reason>, I applied to <company>\n\nOr just ask how an application went.")
HELP_BOT = "\n\nWith your own agent also: /resume and /cover (paste a job description), /profile, /intake, an instruction for the form that is open right now, and any file: I keep it and upload it where a form asks for it."


def commands(owner: str, t: str) -> dict | None:
    """The Telegram words that need no bot: help, send, ticks, auto. For every account."""
    from . import autopilot as _ap
    say = lambda reply, kind, ok=True, choices=None: {"reply": reply, "choices": choices or [], "action": {"type": kind, "ok": ok}}  # noqa: E731
    if _re2.fullmatch(r"\s*/?(help|start)\s*", t, _re2.I):
        return say(HELP + (HELP_BOT if bot_alive(owner) else ""), "help")
    if SEND_RX.match(t):
        n = _ap.send_all_repaired(owner)
        return say("%d repaired application%s go out now, best score first." % (n, "" if n == 1 else "s") if n else "No repaired application is waiting.", "send", bool(n))
    if TICKS_RX.match(t):
        n = _ap.start_ticks(owner)
        return say("%d application%s. Open https://jobhw.org/novnc/live - each form is filled in first (about a minute), then its captcha shows. Only tick it: I submit and open the next." % (n, "" if n == 1 else "s") if n
                   else "Nothing is waiting for a tick right now.", "ticks", bool(n))
    m = AUTO_RX.match(t)
    if AUTO_YES.match(t):
        p = pending_get(owner)
        if not p or p.get("kind") != "auto":
            return say("First write: auto on", "auto", False)
        pending_clear(owner)
        r = _ap.set_consent(owner, True, "website chat")
        return say("Automatic sending is ON since %s. Stop it any time: auto off" % (r.get("since") or "now"), "auto")
    if m:
        what = (m.group(1) or "status").lower()
        if what == "off":
            _ap.set_consent(owner, False, "website chat")
            return say("Automatic sending is OFF. Repaired applications wait for your 'send' again.", "auto")
        r = _ap.consent(owner)
        if what == "status" or r.get("on"):
            return say("Automatic sending is %s." % ("ON since %s" % r.get("since") if r.get("on") else "OFF"), "auto")
        pending_set(owner, "auto")
        return say(_ap.CONSENT_WORDS + "\nYou can stop it any time with: auto off", "auto", False, [{"id": "auto-yes", "label": "Yes, switch it on", "send": "yes auto"}])
    return None


def act(owner: str, text: str, history: list | None = None) -> dict | None:
    """THE DETERMINISTIC TURN. Returns {"reply", "choices", "action"} when the sentence asks for an action this
    code can PERFORM (and performs it), or None - then the model may talk, but never claim to have acted."""
    from . import autopilot as _ap
    t = str(text or "").strip()
    if not t:
        return None
    done = commands(owner, t)
    if done:
        return done
    alive = bot_alive(owner)
    if alive and (BARE_RX.match(t) or t.startswith("/") or (APPLIED_RX.search(t) and open_questions(owner) and not _re2.search(r"(?i)\b(myself|manually)\b|\bas applied\b", t))):
        return None                                      # the job on screen, a bot command, or the answer to an open form question: the bot knows, this code does not
    # A PENDING QUESTION OWNS HIS NEXT MESSAGE: the reason for a reject, or yes/no to the bulk offer.
    # A new command (skip / reject / pause...) cancels it instead.
    pend = pending_get(owner)
    if pend and not (SKIP_RX.search(t) or REJECT_RX.search(t) or CAMPAIGN_RX.match(t)) or \
            (pend and pend.get("kind") == "bulk" and YES_RX.match(t)):
        if pend["kind"] == "reason":
            pending_clear(owner)
            return reject_reply(owner, _ap.reject_by_text(owner, "", reason=t, ids=pend.get("ids"), via="Electronic chat"))
        if pend["kind"] == "bulk":
            pending_clear(owner)
            if YES_RX.match(t):
                r = _ap.reject_by_text(owner, "", reason=pend.get("reason") or "", ids=pend.get("ids"), via="Electronic chat")
                n = len(r.get("rejected") or [])
                return {"reply": "Done: %d more job(s) rejected (reason: %s)." % (n, pend.get("reason") or "by you") if n
                        else "Nothing was rejected - %s." % (r.get("why") or "those jobs could not be changed"),
                        "choices": [], "action": {"type": "reject", "ok": bool(n), "items": r.get("rejected") or []}}
            if NO_RX.match(t):
                return {"reply": "OK - those jobs stay as they are. The rule still applies to every new job.",
                        "choices": [], "action": {"type": "reject", "ok": False, "declined": True}}
    elif pend:
        pending_clear(owner)
    m = CAMPAIGN_RX.match(t)
    if m:
        verb = m.group(2).lower()
        action = {"pause": "pause", "stop": "stop", "resume": "resume", "continue": "resume", "restart": "resume"}[verb]
        cp = _ap.latest_campaign(str(owner).lower())
        if not cp:
            return {"reply": "You have no search running, so there is nothing to %s." % action, "choices": [], "action": None}
        try:
            from .main import autopilot_control       # the SAME path as the Pause/Resume/Stop buttons (pool slot included)
            ok = bool(autopilot_control(cp["id"], action, user=str(owner).lower()).get("ok"))
        except Exception as e:
            ok = False
            print("[electronic_chat] campaign %s failed: %s" % (action, type(e).__name__), flush=True)
        done = {"pause": "paused", "stop": "stopped", "resume": "resumed"}[action]
        return {"reply": ("Done: your search '%s' is %s." % (_txt(cp.get("query"), 80) or cp["id"], done)) if ok
                else "I could not %s the search - nothing was changed." % action,
                "choices": [], "action": {"type": action, "campaign": cp["id"], "ok": ok}}
    if APPLIED_RX.search(t):
        hits = _ap.find_items(owner, t)
        if not hits:          # "I applied it myself": the job this conversation was just about
            for h in reversed((history or [])[-6:]):
                back = _ap.find_items(owner, str(h.get("content") or ""))
                if len(back) == 1 or _ap.same_job(back):
                    hits = back[:1]
                    break
        if not hits:
            return {"reply": "Which job did you apply to? Nothing was changed. Write the company or the title, "
                             "e.g. 'I applied to 87seconds'.", "choices": [], "action": {"type": "applied", "ok": False}}
        if len(hits) > 1 and not _ap.same_job(hits):
            return {"reply": "%d of your jobs match - which one did you apply to? Nothing was changed yet." % len(hits),
                    "choices": [{"id": h["id"], "label": _label(h), "send": "I applied #%s" % h["id"]} for h in hits],
                    "action": {"type": "applied", "ok": False, "ambiguous": len(hits)}}
        it = hits[0]
        out = _ap.mark_applied_by_him(owner, it["id"], via="Electronic chat")
        return {"reply": ("Done: %s - %s is marked APPLIED (by you) and is in your Pipeline." if out["ok"]
                          else "Not changed: %s - %s - " + out["why"] + ".") % (_txt(it.get("title"), 80), _txt(it.get("company"), 60)),
                "choices": [], "action": {"type": "applied", "item": it["id"], "ok": bool(out["ok"])}}
    if REJECT_RX.search(t) and not QUESTION_RX.search(t):
        hits = _ap.find_items(owner, t)
        if not hits:          # "OK just reject the job": the job this conversation was just about
            for h in reversed((history or [])[-6:]):
                back = _ap.find_items(owner, str(h.get("content") or ""))
                if len(back) == 1 or _ap.same_job(back):
                    rs = _ap.split_reason(t)
                    return reject_reply(owner, _ap.reject_by_text(owner, "", reason=rs, ids=[b["id"] for b in back],
                                                                  via="Electronic chat"))
        return reject_reply(owner, _ap.reject_by_text(owner, t, via="Electronic chat"))
    if not SKIP_RX.search(t) or QUESTION_RX.search(t):
        return None
    hits = _ap.find_items(owner, t)
    if not hits:
        # "OK just skip the job": no job words - the job is the one this conversation was just about
        for h in reversed((history or [])[-6:]):
            back = _ap.find_items(owner, str(h.get("content") or ""))
            if len(back) == 1:
                hits = back
                break
    if not hits:
        return {"reply": "I could not tell which job you mean - nothing was skipped. Write the company or the job "
                         "title, e.g. 'skip 87seconds'.", "choices": [], "action": {"type": "skip", "ok": False}}
    if len(hits) > 1:
        return {"reply": "%d of your jobs match - which one should I skip? Nothing was skipped yet." % len(hits),
                "choices": [{"id": h["id"], "label": _label(h), "send": "skip #%s" % h["id"]} for h in hits],
                "action": {"type": "skip", "ok": False, "ambiguous": len(hits)}}
    it = hits[0]
    out = _ap.skip_item(owner, it["id"], via="Electronic chat")
    if out.get("ok"):
        reply = "Done: %s - %s is skipped (%s)." % (_txt(it.get("title"), 80), _txt(it.get("company"), 60), out.get("why"))
    else:
        reply = "Not skipped: %s - %s - %s." % (_txt(it.get("title"), 80), _txt(it.get("company"), 60), out.get("why"))
    return {"reply": reply, "choices": [], "action": {"type": "skip", "item": it["id"], "ok": bool(out.get("ok"))}}


def guard_claim(reply: str, acted: bool) -> str:
    """A model reply that claims an action in a turn where NOTHING was performed is replaced, never shown."""
    if not acted and CLAIM_RX.search(str(reply or "")):
        return NO_CLAIM
    return str(reply or "")


SYSTEM = ("You are Electronic, the user's job-application agent on jobhw.org. Answer in short, plain words. "
          "Give honest feedback on their applications using ONLY the job list below; if a job is not in it, say you do "
          "not see it. Never invent an employer, a result or a date. YOU CANNOT PERFORM ANY ACTION: you cannot skip, "
          "reject, withdraw, pause, send or mark anything, and you must NEVER say you did. If the user wants a job "
          "skipped, tell them to write 'skip <company or job title>' (the system does it and confirms). Never answer "
          "a form question for the user (salary, gender, race, veteran or disability status, passwords): tell them "
          "to answer it in the Questions tab.")


async def _model_reply(owner: str, history: list) -> str:
    from . import qwen
    jobs = recent_jobs(owner, 25)
    ctx = "\n".join("- %s - %s: %s" % (_txt(j.get("title"), 80), _txt(j.get("company"), 60),
                                       _txt((j.get("result") or {}).get("short") or j.get("state"), 40)) for j in jobs)
    msgs = [{"role": "system", "content": SYSTEM + "\n\nTHEIR RECENT JOBS:\n" + (ctx or "(none yet)")}]
    msgs += [{"role": h["role"], "content": h["content"]} for h in history[-20:] if h.get("role") in ("user", "assistant")]
    out = ""
    async for chunk in qwen.chat_stream(msgs, user=owner):
        out += str(chunk)
    return out.strip() or "I could not reach the model just now - try again in a minute."


class SayReq(BaseModel):
    text: str


@router.get("/history")
def r_history(after: int = 0, user: str = Depends(require_user)):
    """The SAME conversation on every device: the PC and the phone read this, never their own memory."""
    return {"messages": chat_history(user, after), "bot": bot_alive(user)}


@router.get("/unread")
def r_unread(after: int = 0, user: str = Depends(require_user)):
    """How many lines of Electronic are newer than the last one he saw (the number on the robot)."""
    with _lock(), _chat_con() as c:
        n, last = c.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM chat_msgs WHERE owner=? AND id>? AND role='assistant'", (str(user).lower(), int(after or 0))).fetchone()
    return {"n": n, "last": last}


@router.get("/file/{fid}")
def r_file(fid: str, user: str = Depends(require_user)):
    from fastapi.responses import Response
    got = file_get(fid, user)
    if not got:
        raise HTTPException(status_code=404, detail="no such file")
    return Response(got[1], media_type="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="%s"' % got[0].encode("ascii", "replace").decode().replace('"', ""), "X-Content-Type-Options": "nosniff"})


@router.post("/upload")
async def r_upload(file: UploadFile = File(...), caption: str = Form(""), user: str = Depends(require_user)):
    """A file for Electronic, as on Telegram: it answers the open question, or is kept for every form that asks for it."""
    if not bot_alive(user):
        raise HTTPException(status_code=409, detail="Electronic is not reachable right now, the file was not kept. Try again in a minute.")
    data = await file.read(FILE_MAX + 1)
    if len(data) > FILE_MAX:
        raise HTTPException(status_code=400, detail="The file is larger than 15 MB.")
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty.")
    f = file_put(user, file.filename or "file", data)
    m = chat_add(user, "user", masked(_txt(caption, 500)), None, f)
    to_bot(user, _txt(caption, 500), f["id"])
    return {"messages": [m], "waiting": True}


class BotSyncReq(BaseModel):
    out: list[dict] = []
    asks: list[dict] = []
    done: list[int] = []


@router.post("/bot/sync")
def r_bot_sync(req: BotSyncReq, ident: str = Depends(_worker)):
    from .main import _main_worker_only
    _main_worker_only(ident)
    return bot_sync(req.out, req.asks[:200], req.done)


@router.get("/bot/file/{fid}")
def r_bot_file(fid: str, ident: str = Depends(_worker)):
    import base64
    from .main import _main_worker_only
    _main_worker_only(ident)
    got = file_get(fid)
    if not got:
        raise HTTPException(status_code=404, detail="no such file")
    return {"name": got[0], "b64": base64.b64encode(got[1]).decode()}


class WorkerSayReq(BaseModel):
    text: str
    uid: str = ""


@router.post("/worker/say")
def r_worker_say(req: WorkerSayReq, ident: str = Depends(_worker)):
    """A notice of a worker without a Telegram bot (a standby slot): it goes to the account the slot works for, and to nobody else."""
    from . import autopilot as _ap, pool as _pool
    owners = sorted(_ap.USERS) if ident == "main" else [o for o in [_pool.owner_for(ident)] if o]
    return {"ok": bool(hear(owners, _txt(req.text, CHAT_MAX), ("%s:%s" % (ident, req.uid)) if req.uid else ""))}


@router.post("/say")
async def r_say(req: SayReq, user: str = Depends(require_user)):
    text = _txt(req.text, CHAT_MAX).strip()
    if not text:
        raise HTTPException(status_code=400, detail="empty message")
    hist = chat_history(user, 0, 40)
    um = chat_add(user, "user", masked(text))
    done = act(user, text, hist)
    if done is not None:
        am = chat_add(user, "assistant", done["reply"], done.get("choices"), done.get("action"))
        return {"messages": [um, am], "action": done.get("action")}
    if bot_alive(user):                                   # the same brain as on Telegram: it knows the open form, his questions and his files
        to_bot(user, text)
        return {"messages": [um], "action": None, "waiting": True}
    if masked(text) != text:                              # a password never reaches a model
        am = chat_add(user, "assistant", "That looks like a password, so I did not pass it to anybody and did not keep it. Accounts and passwords belong in Connections, ATS passwords.")
        return {"messages": [um, am], "action": None}
    try:
        reply = await _model_reply(user, hist + [um])
    except Exception as e:
        reply = "I could not reach the model just now (%s) - try again in a minute." % type(e).__name__
    am = chat_add(user, "assistant", guard_claim(reply, acted=False))
    return {"messages": [um, am], "action": None}


def reset_owner(owner: str) -> dict:
    """The Electronic conversation of one user, gone (paired with profiles.reset): the chat history, a pending
    question to him, and the open form questions waiting in the site chat. -> {table: rows deleted}."""
    owner = str(owner or "").strip().lower()
    if not owner:
        return {}
    out = {}
    with _lock(), _pend_con() as c:
        import os
        with _link_con() as f:
            for r in f.execute("SELECT id FROM chat_files WHERE owner=?", (owner,)).fetchall():
                try:
                    os.remove(_file_path(r["id"]))
                except OSError:
                    pass
        for t in ("chat_msgs", "chat_pending", "web_asks", "chat_inbox", "chat_files"):
            out[t] = c.execute("DELETE FROM %s WHERE owner=?" % t, (owner,)).rowcount
    return out
