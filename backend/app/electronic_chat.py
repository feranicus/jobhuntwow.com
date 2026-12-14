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

from fastapi import APIRouter, Depends, HTTPException, Request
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
