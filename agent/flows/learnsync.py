"""LEARN ONCE, KNOW EVERYWHERE (2026-12-14). The twin worker <-> jobhw.org's per-user profile store.

His words: "every answer of mine needs to go eventually to candidate.md and our databases to be used in the
future, otherwise I will be asked and all our users will be asked the same questions over and over".

  push(call)  memory.sqlite answers a PERSON gave or a SITE confirmed (source='human' or confirmed=1),
              newer than the last push, + out/rules.json standing rules
              -> POST /api/autopilot/worker/learned   (stored on DO under the worker's owner: his worker ->
                 his account, a standby slot -> its leaseholder; the SERVER decides who, from the token)
  pull(call)  GET  /api/autopilot/worker/learned -> seeds memory.sqlite (source='server') and rules.json,
              so a NEW slot, a wiped slot or a rebuilt twin answers from everything learned before.
              A local answer NEWER than the server's copy is never overwritten.
  tick(call)  both, at most once per JHW_LEARNSYNC_S (60 s). NEVER raises: learning must not stop a run.
No model, no decision: it moves the user's own answers between two stores. Secrets are refused at BOTH
ends (learned.is_secret here, profiles.refuse_reason on the server).
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.append(_HERE)

EVERY_S = int(os.getenv("JHW_LEARNSYNC_S", "60"))
_LAST = {"t": 0.0}


def _out() -> str:
    return os.getenv("JHW_OUT", "/agent/out")


def _mark() -> str:
    return os.path.join(_out(), "learnsync.mark")


def _db() -> str:
    try:
        import memory as MEM
        return MEM.DB
    except Exception:
        return os.getenv("JHW_MEMORY", os.path.join(_out(), "memory.sqlite"))


def _rules_path() -> str:
    try:
        import standing as ST
        return os.getenv("JHW_RULES_FILE", "") or ST.RULES_FILE
    except Exception:
        return os.path.join(_out(), "rules.json")


def _watermark() -> float:
    try:
        return float(open(_mark(), encoding="utf-8").read().strip() or 0)
    except (OSError, ValueError):
        return 0.0


def collect(since: float = 0.0) -> tuple:
    """(answers, rules, newest_ts) a person gave / a site confirmed since `since`."""
    answers, newest = [], since
    try:
        c = sqlite3.connect(_db(), timeout=5)
        try:
            rows = c.execute("SELECT question, answer, scope, source, confirmed, last_ts FROM answers "
                             "WHERE COALESCE(source,'')!='server' AND (source='human' OR confirmed=1) AND last_ts > ? "
                             "ORDER BY last_ts",
                             (since,)).fetchall()
        finally:
            c.close()
    except Exception:
        rows = []
    try:
        import learned as LN
        secret, junk = LN.is_secret, LN.is_junk
    except Exception:
        secret, junk = (lambda q, a="": True), (lambda q, a="": "")      # cannot check -> send nothing
    for q, a, scope, src, conf, ts in rows:
        if secret(str(q), str(a)) or junk(str(q), str(a)):
            continue
        answers.append({"question": q, "answer": a, "scope": scope or "global",
                        "source": "learned", "confirmed": int(conf or 0), "ts": ts})
        newest = max(newest, float(ts or 0))
    rules = []
    try:
        d = json.load(open(_rules_path(), encoding="utf-8"))
        for lang in (d.get("avoid_languages") or []):
            rules.append({"kind": "reject_language:%s" % str(lang).lower(), "text": "stored on the twin"})
    except (OSError, ValueError):
        pass
    return answers, rules, newest


def push(call, log=print) -> int:
    since = _watermark()
    answers, rules, newest = collect(since)
    if not answers and not rules:
        return 0
    r = call("/api/autopilot/worker/learned", {"answers": answers, "rules": rules}) or {}
    if r.get("ok"):
        try:
            os.makedirs(_out(), exist_ok=True)
            with open(_mark(), "w", encoding="utf-8") as fh:
                fh.write(repr(newest))
        except OSError:
            pass
        if answers:
            log("[learn] %d answer(s) saved to your profile on jobhw.org" % int(r.get("stored", 0)))
    return int(r.get("stored", 0) or 0)


def seed(d: dict) -> tuple:
    """Server answers/rules -> memory.sqlite + rules.json. -> (answers seeded, rules added)."""
    import memory as MEM
    n = 0
    for a in (d or {}).get("answers") or []:
        q, ans, scope = str(a.get("question") or ""), str(a.get("answer") or ""), str(a.get("scope") or "global")
        if not q or not ans:
            continue
        c = MEM.conn()
        if c is None:
            break
        row = c.execute("SELECT answer, last_ts FROM answers WHERE key=? AND scope=?", (MEM._norm(q), scope)).fetchone()
        if row and (row[0] == ans or float(row[1] or 0) >= float(a.get("ts") or 0)):
            continue                              # same, or OUR copy is newer: never overwrite a newer local answer
        n += bool(MEM.remember(q, ans, scope=scope, source="server", confirmed=bool(a.get("confirmed"))))
    langs = sorted({r["kind"].split(":", 1)[1] for r in (d or {}).get("rules") or []
                    if isinstance(r, dict) and str(r.get("kind", "")).startswith("reject_language:")})
    added = 0
    if langs:
        p = _rules_path()
        try:
            cur = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            cur = {}
        lst = cur.setdefault("avoid_languages", [])
        for lang in langs:
            if lang not in lst:
                lst.append(lang)
                added += 1
        if added:
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            tmp = p + ".tmp"
            json.dump(cur, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            os.replace(tmp, p)
    return n, added


def pull(call, log=print) -> tuple:
    d = call("/api/autopilot/worker/learned") or {}
    n, added = seed(d)
    if n or added:
        log("[learn] from your profile on jobhw.org: %d answer(s), %d rule(s) - not asked again" % (n, added))
    return n, added


def tick(call, log=print, force: bool = False) -> bool:
    """Push then pull, at most once per EVERY_S. Never raises."""
    if not force and time.time() - _LAST["t"] < EVERY_S:
        return False
    _LAST["t"] = time.time()
    for name, fn in (("push", push), ("pull", pull)):
        try:
            fn(call, log)
        except Exception as e:
            log("[warn] learnsync %s: %s: %s" % (name, type(e).__name__, str(e)[:120]))
    return True
