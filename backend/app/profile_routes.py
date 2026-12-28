"""The routes over profiles.py (2026-12-14). Session routes: the signed-in user's OWN profile only.
Worker routes: the twin worker's token - 'main' = HIS account, 'slotN' = that slot's leaseholder
(pool.identity / pool.owner_for, the same scoping as every other worker route). Nothing here is public."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from . import profiles as P
from .auth import require_user

router = APIRouter()


class AnswerReq(BaseModel):
    key: str = ""
    question: str = ""
    answer: str = ""


class SkipReq(BaseModel):
    key: str


class LearnedReq(BaseModel):
    answers: list = []
    rules: list = []


def _view(user: str) -> dict:
    """HIS account is not onboarded here (2026-12-14: he saw 'Set up your profile (0 of 38)' and the robot's '!'
    although his candidate.md has existed for months). His profile IS candidate.md on the twin - it answers
    every form, and Job Scout's 'candidate.md' button downloads it. The Q&A is for OTHER users."""
    v = P.state(user)
    try:
        from . import autopilot as _ap
        main = _ap.is_main(user)
    except Exception:
        main = False
    if main:
        v = dict(v, complete=True, missing_required=0, next=None, main=True,
                 note="Your profile is candidate.md on the twin - it answers every form. Download it from Job Scout "
                      "(the candidate.md button); everything Electronic learns is added to it.")
    from . import members
    v["more"] = members.member(user) and bool(v["next"])          # the optional questions of a full member are asked too, after the required ones
    v["can_restart"] = members.test_account(user)
    return v


@router.get("/api/profile")
def r_profile(user: str = Depends(require_user)):
    return _view(user)


@router.post("/api/profile/answer")
def r_answer(req: AnswerReq, user: str = Depends(require_user)):
    if req.key == "project_portfolio" and len((req.answer or "").strip()) >= 80:
        # PASTED PROJECTS ARE HIS OWN WORDS, so typing them is his save: split deterministically
        # (portfolio.parse_text - every field a substring of what he typed), ADD to what is stored, and
        # record in the bank how many projects that gave. A short answer ("12 projects saved from x.pdf",
        # sent by the chat after an upload) is stored as it is.
        from . import portfolio as _pf
        got = _pf.parse_text(req.answer, "pasted in Electronic")
        have = _pf.load(user)
        stored = _pf.save(user, have + list(got.get("items") or []))
        if not got.get("items"):
            raise HTTPException(status_code=400, detail="I could not find a project in that text - put each project "
                                                        "under its own title line, or upload the PDF/Word file")
        ok, why = P.answer_bank(user, req.key, "%d project(s) in your portfolio: %s" % (
            len(stored), "; ".join(str(i.get("title") or "")[:60] for i in stored[:6])))
    elif req.key and req.key in P.BANK_BY_KEY:
        ok, why = P.answer_bank(user, req.key, req.answer)
    elif req.question.strip():
        ok, why = P.learn(user, req.question, req.answer, source="web")
    else:
        raise HTTPException(status_code=400, detail="a bank key or a question is required")
    if not ok:
        raise HTTPException(status_code=400, detail=why)
    return _view(user)


@router.post("/api/profile/skip")
def r_skip(req: SkipReq, user: str = Depends(require_user)):
    if not P.skip(user, req.key):
        raise HTTPException(status_code=400, detail="only an optional question can be skipped")
    return _view(user)


@router.delete("/api/profile/answer/{key}")
def r_forget(key: str, user: str = Depends(require_user)):
    P.forget(user, key)
    return _view(user)


@router.post("/api/profile/start-over")
def r_start_over(user: str = Depends(require_user)):
    """A TEST ACCOUNT shows the onboarding from question 1, again and again (28 Dec 2026). Its own profile only."""
    from . import members
    if not members.test_account(user):
        raise HTTPException(status_code=403, detail="only a test account may delete its whole profile")
    n = members.start_over(user).get("paused", 0)        # first, then the empty profile is read
    return dict(_view(user), paused=n)


@router.get("/api/profile/contract")
def r_contract(user: str = Depends(require_user)):
    """HIS CONTRACT TERMS AND THE CARD A COMPANY WOULD READ (2026-12-18) - the first brick of 'companies
    finding contractors'. Owner-only; nothing here is published. The questions are the bank's own items,
    so the same answers reach candidate.md, the qualifier and the forms."""
    from . import engagement as E
    ba = P.bank_answers(user)
    prefs = {k: str(ba.get(k) or "") for k in P.CONTRACT_KEYS if str(ba.get(k) or "").strip()}
    return {"prefs": prefs, "card": E.contractor_card(prefs, ba),
            "questions": [P._item(b) for b in P.BANK if b["key"] in P.CONTRACT_KEYS],
            "modes": [{"value": k, "label": v[0]} for k, v in E.MODES.items()]}


@router.get("/api/profile/candidate.md")
def r_candidate(user: str = Depends(require_user)):
    return Response(P.render_candidate_md(user, user), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="candidate.md"'})


# ------------------------------------------------------------------------------------ the twin
def _worker(request: Request) -> str:
    from .main import require_worker      # at call time: main imports THIS module
    return require_worker(request)


def worker_owner(ident: str) -> str:
    """'main' -> HIS account; 'slotN' -> its leaseholder; '' -> nobody (a slot between leases)."""
    from . import autopilot as _ap, pool as _pool
    if ident == "main":
        return sorted(_ap.USERS)[0] if _ap.USERS else ""
    return _pool.owner_for(ident) or ""


def ingest(owner: str, answers: list, rules: list) -> dict:
    stored, refused = 0, []
    for a in (answers or [])[:500]:
        if not isinstance(a, dict):
            continue
        src = str(a.get("source") or "learned")
        src = {"human": "telegram", "server": "learned"}.get(src, src)
        ok, why = P.learn(owner, a.get("question", ""), a.get("answer", ""), source=src,
                          scope=str(a.get("scope") or "global"), confirmed=bool(a.get("confirmed")))
        stored += ok
        if not ok:
            refused.append(why)
    nrules = 0
    for r in (rules or [])[:100]:
        kind = str((r or {}).get("kind") if isinstance(r, dict) else r or "").strip().lower()
        if kind and ":" in kind:
            nrules += P.add_rule(owner, kind, str((r or {}).get("text", "") if isinstance(r, dict) else ""))
    return {"ok": True, "stored": stored, "refused": len(refused), "rules": nrules}


@router.post("/api/autopilot/worker/learned")
def r_worker_learned_post(req: LearnedReq, ident: str = Depends(_worker)):
    owner = worker_owner(ident)
    if not owner:
        raise HTTPException(status_code=409, detail="this slot has no leaseholder")
    return ingest(owner, req.answers, req.rules)


@router.get("/api/autopilot/worker/learned")
def r_worker_learned_get(ident: str = Depends(_worker)):
    owner = worker_owner(ident)
    if not owner:
        raise HTTPException(status_code=409, detail="this slot has no leaseholder")
    d = P.learned_for_worker(owner)
    d["candidate_md"] = P.render_candidate_md(owner, owner)
    d["owner"] = owner
    return d
