"""ONE JOB, ONE APPLICATION (29 Dec 2026, his order: "remove duplicate roles in general"). Is this the job he already has?

MEASURED on his Telegram export: of 2,498 "New job description" messages in December only 863 were different jobs. Most of the rest were the same card written again
after a release (rebuild.py), some were several cards of one job: Stord's "Senior Deployment Leader" had seven, jobgether's French project manager six.

  1. CODE decides what is certain: the same link, the same title at the same employer, or nearly the same words in the posting (also under another employer's name:
     recruiters post one job twice). The words are compared by a fingerprint of every five-word piece, kept per job, so a search of 400 jobs costs nothing.
  2. JEV decides what is close but not certain ("Project Manager (ERP Automation)" and "Strategic Project Manager (ERP automation)"): one yes/no question, about $0.0002.
     Not sure, or Jev is down = NOT a duplicate: a job shown twice costs less than a job lost.
Asked twice: when a job is scored, before any paid model (`check`), and over everything that waits, every half hour (`tidy`). What was sent is never touched."""
from __future__ import annotations

import hashlib
import json
import re
import time

SAME, NEAR, YES = 0.80, 0.55, 0.80                 # share of equal five-word pieces: the same posting / ask Jev; and how sure Jev has to be
KEEP = 96                                          # pieces kept per posting
ASK_MAX = 40                                       # questions to Jev in one round of tidy
PLACE = set("""germany deutschland german dach europe european emea eu uk gb usa us united states kingdom america canada france french paris spain spanish italy italian netherlands belgium austria
switzerland ireland sweden denmark norway finland poland portugal israel india japan apac nordics benelux iberia berlin munich muenchen hamburg frankfurt cologne koeln duesseldorf stuttgart london manchester dublin amsterdam
madrid barcelona zurich vienna east west north south eastern western northern southern central region regional speaking speaker language required home office homeoffice remote deutsch english englisch""".split())


def sketch(text: str) -> list:
    """The fingerprint of a posting, [] when it is too short to say anything."""
    from .lowpay import own_part
    w = re.findall(r"[^\W_]+", own_part(text).lower())[:4000]
    if len(w) < 80:
        return []
    return sorted({int.from_bytes(hashlib.blake2b(" ".join(w[i:i + 5]).encode(), digest_size=6).digest(), "big") for i in range(len(w) - 4)})[:KEEP]


def alike(a: list, b: list):
    """0..1, or None when one of the two could not be read."""
    if not a or not b:
        return None
    low = sorted(set(a) | set(b))[:KEEP]
    return len(set(low) & set(a) & set(b)) / len(low)


def _words(title: str) -> set:
    from .autopilot import title_key
    return {x for x in title_key(title).split() if not x.isdigit()}


def compare(a: dict, b: dict) -> str:
    """PURE. 'same', 'ask' or ''. a, b: {title, company, url, sk}"""
    from .autopilot import company_key, title_key, url_key
    if a.get("url") and b.get("url") and url_key(a["url"]) == url_key(b["url"]):
        return "same"
    s, ta, tb = alike(a.get("sk"), b.get("sk")), title_key(a.get("title")), title_key(b.get("title"))
    wa, wb = _words(a.get("title")), _words(b.get("title"))
    if not wa or not wb:
        return "same" if s is not None and s >= 0.95 else ""
    ca, cb = company_key(a.get("company")), company_key(b.get("company"))
    firm = bool(ca and cb) and (ca == cb or (min(len(ca), len(cb)) >= 5 and (ca.startswith(cb) or cb.startswith(ca))))
    core, over = (wa - PLACE) == (wb - PLACE) and bool(wa - PLACE), len(wa & wb) / len(wa | wb)
    if firm:
        if ta == tb:
            return "same"
        if s is None:
            return ""
        if s >= SAME and (core or over >= 0.5):       # one role in three countries: one application
            return "same"
        return "ask" if s >= NEAR or (core and s >= 0.3) or (over >= 0.6 and s >= 0.3) else ""
    if s is None:
        return ""
    if s >= SAME and over >= 0.5:
        return "same"
    return "ask" if s >= NEAR and over >= 0.5 else ""


def question(a: dict, b: dict, post=None):
    """Jev: is it one job? The probability, or None when it was not asked or did not answer."""
    from . import jev
    st = {k: {"title": str(x.get("title") or "")[:200], "employer": str(x.get("company") or "")[:120], "location": str(x.get("location") or "")[:120], "text": str(x.get("text") or "")[:3500]} for k, x in (("posting_1", a), ("posting_2", b))}
    return jev.yes(st, {"same": "posting_1 and posting_2 advertise the same job opening: the same role with the same tasks for the same employer or client. Another city, another wording or another job board is still the same opening. Two different roles of one company are not."},
                   "samejob.jev", post).get("same")


def _table(c) -> None:
    c.execute("CREATE TABLE IF NOT EXISTS samejob(item TEXT PRIMARY KEY, owner TEXT, title TEXT, company TEXT, url TEXT, location TEXT, sk TEXT, text TEXT, ts REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS samejob_asked(a TEXT, b TEXT, p REAL, ts REAL, PRIMARY KEY(a, b))")


def _asked(a: dict, b: dict, ask) -> float:
    """One pair is asked once."""
    from . import autopilot as AP
    k = tuple(sorted((str(a["id"]), str(b["id"]))))
    with AP._lock, AP._con() as c:
        _table(c)
        r = c.execute("SELECT p FROM samejob_asked WHERE a=? AND b=?", k).fetchone()
    if r:
        return r["p"]
    p = (ask or question)(a, b)
    if p is None:
        return 0.0                                    # not answered: asked again next time, and until then it is no duplicate
    with AP._lock, AP._con() as c:
        c.execute("INSERT OR REPLACE INTO samejob_asked VALUES (?,?,?,?)", (*k, float(p), time.time()))
    return float(p)


def why_of(keep: dict) -> str:
    from . import autopilot as AP
    return "%s %s%s - %s (#%s)" % (AP.DUPLICATE_OF, "a job you rejected: " if keep.get("no") else "", keep.get("title"), keep.get("company"), keep.get("id"))


def check(item: dict, text: str, ask=None) -> str:
    """BEFORE A JOB IS SCORED: '' or "Duplicate of ...". Never raises: a broken memory finds no duplicate."""
    from . import autopilot as AP
    try:
        me = dict(id=item["id"], title=item.get("title") or "", company=item.get("company") or "", url=item.get("url") or "", location=item.get("location") or "", text=str(text or ""), sk=sketch(text))
        with AP._lock, AP._con() as c:
            _table(c)
            c.execute("DELETE FROM samejob WHERE ts<?", (time.time() - 120 * 86400,))
            rows = [dict(r) for r in c.execute("SELECT s.*, i.state, i.why FROM samejob s JOIN items i ON i.id=s.item WHERE s.owner=? AND s.item<>?", (str(item.get("owner") or "").lower(), me["id"]))]
            c.execute("INSERT OR REPLACE INTO samejob VALUES (?,?,?,?,?,?,?,?,?)", (me["id"], str(item.get("owner") or "").lower(), me["title"], me["company"], me["url"], me["location"], json.dumps(me["sk"]), me["text"][:3500], time.time()))
        if int(item.get("handoff") or 0) or item.get("job_id"):
            return ""                                 # he picked it himself, or its papers are written: tidy() decides about those
        near = []
        for r in rows:
            why = str(r["why"] or "")
            no = why.startswith((AP.REJECTED_BY_YOU, "Skipped by you"))
            if (r["state"] == "rejected" and not no) or why.startswith("No longer online"):
                continue
            o = dict(r, id=r["item"], sk=json.loads(r["sk"] or "[]"), no=no)
            got = compare(me, o)
            if got == "same":
                return why_of(o)
            if got == "ask":
                near.append((alike(me["sk"], o["sk"]) or 0, o))
        for _s, o in sorted(near, key=lambda x: -x[0])[:3]:
            if _asked(me, o, ask) >= YES:
                return why_of(o)
    except Exception as e:
        print(json.dumps({"service": "jhw-web", "evt": "samejob", "err": "%s: %s" % (type(e).__name__, str(e)[:160])}), flush=True)
    return ""


_SK: dict = {}
_RANK = {"working": 0, "qualified": 1, "needs_human": 2, "queued": 3, "hold": 4, "failed": 5}
_HOME = re.compile(r"\b(germany|deutschland|dach|de|berlin|munich|m\u00fcnchen|hamburg|frankfurt|k\u00f6ln|d\u00fcsseldorf|stuttgart)\b", re.I)


def tidy(owner: str, ask=None) -> dict:
    """EVERYTHING THAT WAITS, every half hour before any paper is written again. {closed: cards whose job was rejected long ago, rules, same}. Sent, mailed and moved cards are never touched."""
    from . import autopilot as AP, mailapply as MA, tracker as T
    owner = str(owner or "").strip().lower()
    out = {"closed": 0, "rules": 0, "same": 0, "asked": 0}
    if AP.full(owner):
        got = AP.lowpay_reject(owner, rescore=False)
        out["rules"] = int(got.get("rejected") or 0) + int(got.get("cards") or 0)
    items: dict = {}
    with AP._lock, AP._con() as c:
        MA._table(c)
        mailed = {r[0] for r in c.execute("SELECT item FROM mail_apply WHERE state<>'failed'")}
        for r in c.execute("SELECT id, job_id, state, why, handoff FROM items WHERE LOWER(owner)=? AND COALESCE(job_id, '')<>''", (owner,)):
            items.setdefault(r["job_id"], []).append(dict(r))
    wait, ahead = [], []
    for row in T.rows(email=owner, limit=20000):
        jid, its = str(row.get("job_id") or ""), items.get(str(row.get("job_id") or "")) or []
        stage = T.canon_stage(row.get("stage") or "tailored")
        no = stage == "rejected" and str(row.get("note") or "").startswith(AP.REJECTED_BY_YOU)
        if not jid or stage == "rejected" and not no:
            continue
        full = row if row.get("jd_text") else (T.get(jid) or row)
        d = dict(id=jid, title=row.get("title") or "", company=row.get("employer") or "", url=str(row.get("jd_url") or ""), location=str(row.get("location") or ""), text=str(full.get("jd_text") or ""), no=no, items=its, ts=int(row.get("created_ts") or 0))
        if no or stage != "tailored" or int(row.get("sent_ts") or 0) or any(i["id"] in mailed or i["state"] in ("applied", "working") or int(i["handoff"] or 0) or AP.MAYBE_SENT.search(str(i["why"] or "")) for i in its):
            ahead.append(d)
        elif its and all(i["state"] == "rejected" for i in its):
            T.set_stage(jid, "rejected", note=str(its[0]["why"] or "")[:300])      # its job was rejected, the card stayed and was written again after every release
            out["closed"] += 1
        else:
            wait.append(d)
    # the best copy stays: furthest along, then the one in Germany, then the newest
    wait.sort(key=lambda d: (min([_RANK.get(i["state"], 6) for i in d["items"]] or [6]), not _HOME.search(d["location"] + " " + d["title"]), -d["ts"]))
    by: dict = {}

    def keys(d):
        w = _words(d["title"]) - PLACE
        return {"c:" + AP.company_key(d["company"])[:5], "t:" + " ".join(sorted(w)), "u:" + (AP.url_key(d["url"]) if d["url"].startswith("http") else d["id"])} - {"c:", "t:"}
    for d in ahead + wait:
        k = (d["id"], len(d["text"]))
        d["sk"] = _SK[k] = _SK[k] if k in _SK else sketch(d["text"])          # read once per start of the server
        d["url"] = d["url"] if d["url"].startswith("http") else ""
    for d in ahead:
        for k in keys(d):
            by.setdefault(k, []).append(d)
    for d in wait:
        keep, near, seen = None, [], set()
        for o in (o for k in keys(d) for o in by.get(k, [])):
            if o["id"] in seen:
                continue
            seen.add(o["id"])
            got = compare(d, o)
            if got == "same":
                keep = o
                break
            if got == "ask":
                near.append((alike(d["sk"], o["sk"]) or 0, o))
        for _s, o in sorted(near, key=lambda x: -x[0])[:2] if not keep else []:
            if out["asked"] >= ASK_MAX:
                break
            out["asked"] += 1
            if _asked(d, o, ask) >= YES:
                keep = o
                break
        if not keep:
            for k in keys(d):
                by.setdefault(k, []).append(d)
            continue
        why = why_of(keep)
        with AP._lock, AP._con() as c:
            for i in d["items"]:
                if c.execute("UPDATE items SET state='rejected', stage='', lease_until=0, worker='', why=?, updated=? WHERE id=? AND state=?", (why[:500], int(time.time()), i["id"], i["state"] if i["state"] != "working" else "")).rowcount:
                    AP._event(c, i["id"], "", "DUPLICATE: %s - %s is the same job as %s - %s, one application is enough" % (d["title"], d["company"], keep["title"], keep["company"]))
        T.set_stage(d["id"], "rejected", note=why)
        out["same"] += 1
    if any(out.values()):
        AP._log(evt="samejob_tidy", owner=owner, **out)
    return out
