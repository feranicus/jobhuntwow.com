"""Jev (TypeSafe's "System One" model) as a FAST, CALIBRATED scorer - 2026-12-12, his question:
"Can we use Jev to improve any parts of our application process? for example the scoring part?"

What Jev is (docs.typesafe.ai quickstart, read 2026-12-12): it does not write text. One POST carries a
`state` (the posting) and typed `questions` (noul = yes/no probability, choice = one of a set, score =
a position on a rubric); it answers every question in ONE parallel pass, each with a calibrated
confidence, and it cannot return a value outside the schema. That is exactly the shape of "is this
job his field?" - and later of "which of these dropdown options is his answer?".

THE RULES IT LIVES UNDER (CLAUDE.md):
  * It is one more ADVISOR. A Jev verdict is a VOTE in qualify.decide(), never a decision: no model
    rejects alone, and a low-confidence Jev answer is an ABSTENTION, not a vote.
  * GATED BEFORE, RECORDED AFTER, like every paid call: llm_meter.gate() then llm_meter.record().
  * OFF until configured: no JEV_API_KEY = not called, said once. A feature nobody has seen working is
    OFF (class 53) - `python ship.py` cannot prove it from here, the first real call does.
  * Never raises into the qualifier: any failure is (None, reason).
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

# ON DIGITALOCEAN (docs.digitalocean.com/products/inference/how-to/use-system-one-api, verified 28 Sep):
# POST https://inference.do-ai.run/v1/systemone, model "typesafe-jev-1.13.0", authorised by a DO model
# access key. HIS OWN KEY FOR JEV (2026-12-12, his words: "my existing DO key doesn't work I made special
# new key just for Jev"): JEV_API_KEY, entered at `python ship.py` (keyprompt.py), never reused. Not
# OpenAI-compatible, so it does not go through the chat proxy. A third-party model: an account below
# the qualifying tier gets "this model is not available for your subscription tier" (see _BREAKER).
URL = os.getenv("JEV_URL", "https://inference.do-ai.run/v1/systemone")
MODEL = os.getenv("JEV_MODEL", "typesafe-jev-1.13.0")
_BREAKER = {"until": 0.0, "why": ""}
BREAK_S = int(os.getenv("JEV_BREAK_S", "3600"))
MIN_CONFIDENCE = float(os.getenv("JEV_MIN_CONFIDENCE", "0.6"))
TIMEOUT_S = float(os.getenv("JEV_TIMEOUT_S", "8"))

# Five levels, low to high. Jev returns `score` as a position on this rubric (0..4, fractional).
FIT_RUBRIC = [
    "Unrelated to technology: construction, marketing, healthcare, retail, creative or similar work",
    "A project role whose work is mostly NOT technology (process, operations, events), little IT",
    "Adjacent: some IT or digital delivery, but not his core (e.g. pure software engineering, data science)",
    "His field: technical / IT / digital / cloud / infrastructure / ERP / banking-IT project or programme management",
    "Squarely his field and level: senior IT, cloud, network, security or infrastructure programme management",
]


def key() -> str:
    return os.getenv("JEV_API_KEY", "")


def enabled() -> bool:
    """ON when his Jev key (JEV_API_KEY) is set - and the breaker is not tripped."""
    return bool(key()) and time.time() >= _BREAKER["until"]


def fit_questions() -> dict:
    return {
        "fit": {"type": "score", "instructions": "How well this job fits the candidate described in the state", "criteria": FIT_RUBRIC},
        "tech_pm": {"type": "noul", "instructions": "The job is a technical, IT or digital project or programme management role, in any industry"},
    }


def vote_from(answers: dict) -> tuple:
    """PURE. Jev's answers -> (score 0-10 | None, why). Below MIN_CONFIDENCE it ABSTAINS (None)."""
    fit = (answers or {}).get("fit") or {}
    tech = (answers or {}).get("tech_pm") or {}
    try:
        pos, conf = float(fit.get("score")), float(fit.get("confidence"))
    except (TypeError, ValueError):
        return None, "jev: no usable fit score"
    if conf < MIN_CONFIDENCE:
        return None, "jev unsure (confidence %.2f < %.2f) - abstains" % (conf, MIN_CONFIDENCE)
    score = int(round(max(0.0, min(4.0, pos)) * 2.5))
    lvl = FIT_RUBRIC[min(4, max(0, int(round(pos))))]
    try:
        p_tech = float(tech.get("noul"))
    except (TypeError, ValueError):
        p_tech = None
    why = lvl.split(":")[0].split(" (")[0]
    if p_tech is not None:
        why += " (tech PM p=%.2f)" % p_tech
    return score, why[:120]


def system_one(state, questions: dict, caller: str = "jev.system_one", post=None) -> dict:
    """One Jev call -> its `answers` dict. Raises on failure (the CALLER decides what failure means).
    `post(url, body, headers, timeout) -> dict` is the network seam the tests use."""
    from . import llm_meter as _meter
    _meter.gate(caller=caller, model=MODEL)
    body = {"state": state, "model": MODEL, "questions": questions}
    headers = {"Authorization": "Bearer " + key(), "Content-Type": "application/json"}
    t0, status, usage, model = time.time(), "error", {}, MODEL

    def _post(url, b, h, timeout):
        req = urllib.request.Request(url, data=json.dumps(b).encode(), headers=h, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    try:
        d = (post or _post)(URL, body, headers, TIMEOUT_S)
        usage, model, status = d.get("usage") or {}, d.get("model") or MODEL, "ok"
        return d.get("answers") or {}
    except urllib.error.HTTPError as e:
        status = str(e.code)
        if e.code in (401, 402, 403, 404):
            # A REFUSAL IS NOT A SCORE, AND IT WILL BE THE SAME REFUSAL NEXT TIME: the tier, the key or the
            # model id. Stop asking for BREAK_S so every job does not pay a round-trip for a known no.
            try:
                body = e.read(300).decode("utf-8", "replace")
            except Exception:
                body = ""
            _BREAKER.update(until=time.time() + BREAK_S, why="HTTP %d %s" % (e.code, body[:160]))
            print('{"evt": "jev_refused", "status": %d, "pause_s": %d}' % (e.code, BREAK_S), flush=True)
        raise
    finally:
        _meter.record(caller, model, usage, ms=int((time.time() - t0) * 1000), status=status)


def yes(state: dict, questions: dict, caller: str = "jev.yes", post=None) -> dict:
    """YES/NO QUESTIONS IN PLAIN WORDS (29 Dec 2026): {name: a statement} -> {name: probability that it is true}. {} when Jev is off, tired or down: the caller then does nothing. Never raises."""
    if post is None and not enabled():
        return {}
    try:
        got = system_one(state, {k: {"type": "noul", "instructions": v} for k, v in questions.items()}, caller, post)
        out = {}
        for k in questions:
            p = float((got.get(k) or {}).get("noul"))
            if 0.0 <= p <= 1.0:
                out[k] = p
        return out
    except Exception as e:
        print(json.dumps({"service": "jhw-web", "evt": "jev_yes", "caller": caller, "err": "%s: %s" % (type(e).__name__, str(e)[:120])}), flush=True)
        return {}


async def vote(title: str, company: str, jd: str, profile: str, post=None) -> tuple:
    """(score|None, why) - the qualifier's Jev vote. Never raises."""
    if not enabled():
        return None, ("jev paused after a refusal: %s" % _BREAKER["why"]) if _BREAKER["why"] and time.time() < _BREAKER["until"] \
            else "jev not configured (no JEV_API_KEY - python ship.py asks for it)"
    import asyncio
    state = {"job_title": str(title or "")[:200], "employer": str(company or "")[:120],
             "job_description": str(jd or "")[:8000], "candidate": str(profile or "")[:8000]}
    try:
        answers = await asyncio.to_thread(system_one, state, fit_questions(), "qualify.jev", post)
    except Exception as e:
        return None, "jev failed: %s: %s" % (type(e).__name__, str(e)[:100])
    return vote_from(answers)
