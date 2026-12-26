"""works.py - TEST, DO NOT GUESS (2026-12-26). Which applications bring an interview, counted from his own cards, and those are sent first.

  * `measure`  every application that went out, sorted by posting language, country, kind of role, way it was sent, job board, and whether the letter opened with the employer's task.
  * `winners`  a group is proven only with MIN_SENT applications, MIN_YES interviews and clearly more than the rest. Two lucky interviews prove nothing.
  * `bonus`    the ORDER of sending only: a proven group, a company where he knows somebody, a German posting (fewer people answer it), and a famous name later (everybody applies there).
It never refuses a job and never changes a score."""
from __future__ import annotations

import json
import re
import time

MIN_SENT, MIN_YES, TIMES = 10, 2, 1.5
YES_STAGES = ("hr_screen", "tech", "task", "manager", "final", "offer", "negotiation", "signed")
# names every applicant knows: hundreds of people per opening
CROWDED = re.compile(r"^(google|alphabet|amazon|aws|apple|meta|facebook|microsoft|netflix|nvidia|openai|anthropic|tesla|spotify|airbnb|uber|stripe|bmw|mercedes|porsche|audi|volkswagen|siemens|sap|bosch|adidas|zalando|delivery hero|hellofresh|n26|"
                     r"lufthansa|deutsche bank|allianz|mckinsey|bcg|boston consulting|bain|deloitte|pwc|kpmg|accenture|goldman sachs|j\.?p\.? ?morgan|salesforce|ibm|oracle|cisco|intel|linkedin|tiktok|booking)\b", re.I)
_CACHE: dict = {}


def place(location: str, text: str = "", title: str = "") -> str:
    from . import usjob as _us
    loc = "%s %s" % (location or "", title or "")
    if _us.north_america(location, text, title):
        return "USA / Canada"
    for name, rx in (("Germany", r"germany|deutschland|berlin|m(?:\u00fc|u)n(?:chen|ich)|hamburg|frankfurt|k(?:\u00f6|oe)ln|cologne|stuttgart|d(?:\u00fc|ue)sseldorf|leipzig|bonn|hannover|n(?:\u00fc|ue)rnberg|dresden|\bDE\b"),
                     ("Austria / Switzerland", r"austria|\u00f6sterreich|vienna|wien|switzerland|schweiz|z(?:\u00fc|u|ue)rich|geneva|basel"), ("UK / Ireland", r"united kingdom|england|scotland|london|manchester|ireland|dublin|\bUK\b|\bGB\b"),
                     ("Europe, other", r"europe|\bEU\b|\bEMEA\b|netherlands|amsterdam|france|paris|spain|madrid|barcelona|italy|milan|belgium|brussels|luxembourg|denmark|copenhagen|sweden|stockholm|norway|oslo|finland|helsinki|portugal|lisbon|poland|warsaw|czech|prague")):
        if re.search(rx, loc, re.I):
            return name
    return "remote / not named"


def kind(title: str) -> str:
    t = str(title or "").lower()
    for name, rx in (("Presales / sales engineering", r"pre-?sales|sales engineer|solution\w* (?:engineer|consultant|architect)|vertrieb"), ("Programme management", r"program(?:me|m)?\b|portfolio|pmo"), ("Project management", r"project|projekt|delivery|implementation"),
                     ("Product / innovation", r"product|innovation|transformation|change"), ("Head / director", r"head of|director|leiter|vp\b|chief")):
        if re.search(rx, t):
            return name
    return "other roles"


def groups(r: dict) -> dict:
    """PURE. The groups one application belongs to."""
    from . import doclang
    return {"Posting language": "German" if doclang.detect(r.get("jd_text") or r.get("title") or "") == "de" else "English", "Country": place(r.get("location", ""), r.get("jd_text", ""), r.get("title", "")), "Role": kind(r.get("title", "")),
            "Sent by": "letters by email" if r.get("mailed") else "form", "Job board": r.get("ats") or "not known", "Letter opens with their task": {True: "yes", False: "no"}.get(r.get("task"), "not known")}


def count(rows: list) -> dict:
    """PURE. {sent, answers, interviews, groups:[{by, name, sent, answers, interviews, rate}]}"""
    by: dict = {}
    tot = {"sent": 0, "answers": 0, "interviews": 0}
    for r in rows:
        yes = r.get("stage") in YES_STAGES or bool({"interview", "offer", "task"} & set(r.get("kinds") or []))
        ans = yes or "rejection" in (r.get("kinds") or [])
        for g in [tot] + [by.setdefault((k, v), {"by": k, "name": v, "sent": 0, "answers": 0, "interviews": 0}) for k, v in groups(r).items()]:
            g["sent"] += 1
            g["answers"] += bool(ans)
            g["interviews"] += bool(yes)
    out = sorted(by.values(), key=lambda g: (g["by"], -g["interviews"] / g["sent"], -g["sent"]))
    return dict(tot, groups=[dict(g, rate=round(100 * g["interviews"] / g["sent"], 1)) for g in out])


def winners(m: dict) -> list:
    """PURE. The groups that are proven, compared with everything OUTSIDE the group."""
    out = []
    for g in m.get("groups") or []:
        rest_s, rest_y = m["sent"] - g["sent"], m["interviews"] - g["interviews"]
        if g["name"].startswith("not known") or g["sent"] < MIN_SENT or g["interviews"] < MIN_YES or rest_s < MIN_SENT:
            continue
        if g["interviews"] / g["sent"] >= TIMES * max(rest_y / rest_s, 0.01):
            out.append({"by": g["by"], "name": g["name"], "sent": g["sent"], "interviews": g["interviews"]})
    return out


def rows(owner: str) -> list:
    """Every application of this account that went out: by form (sent_ts) or by email. Raises when the store cannot be read: an empty list would say "nothing sent"."""
    from . import autopilot as AP, mailapply as MA, tracker as T
    with AP._lock, AP._con() as c:
        MA._table(c)
        mailed = {r["job_id"] for r in c.execute("SELECT i.job_id FROM mail_apply m JOIN items i ON i.id=m.item WHERE i.owner=? AND m.state='sent' AND i.job_id<>''", (owner,))}
    with T._conn() as c:
        c.executescript(T._SCHEMA)
        got = [dict(r) for r in c.execute("SELECT job_id, title, employer, location, ats, stage, sent_ts, jd_text, note FROM applications WHERE email=?", (owner,))]
        kinds: dict = {}
        for r in c.execute("SELECT job_id, kind FROM mails WHERE job_id<>''"):
            kinds.setdefault(r["job_id"], []).append(r["kind"])
    out = []
    for r in got:
        r["mailed"], r["kinds"] = r["job_id"] in mailed, kinds.get(r["job_id"], [])
        if not (r["sent_ts"] or r["mailed"] or r["stage"] in YES_STAGES):
            continue
        r["jd_text"], r["task"] = (r["jd_text"] or "")[:6000], _task(owner, r["job_id"])
        out.append(r)
    return out


def _task(owner: str, job_id: str):
    """Did this letter open with the employer's task? True / False / None (written before it was measured)."""
    try:
        import os
        from . import electronic as EL
        with open(os.path.join(EL.job_dir(owner, job_id), "job.json"), encoding="utf-8") as fh:
            a = (json.load(fh) or {}).get("approach")
        return bool(a.get("opening_ok")) if isinstance(a, dict) else None
    except Exception:
        return None


def measure(owner: str) -> dict:
    m = count(rows(owner))
    return dict(m, winners=winners(m), rule="a group counts as proven from %d applications and %d interviews, at %s times the rest" % (MIN_SENT, MIN_YES, TIMES))


def points(item: dict, card: dict, won: set, people: list) -> tuple:
    """PURE. (points for the order, why) for one waiting job."""
    from . import network
    r = {"title": item.get("title", ""), "location": item.get("location") or card.get("location") or "", "jd_text": str(card.get("jd_text") or "")[:6000], "ats": card.get("ats") or ""}
    co, pts, why = str(item.get("company") or card.get("employer") or ""), 0, []
    g = groups(r)
    hits = [v for k, v in g.items() if (k, v) in won and k in ("Posting language", "Country", "Role", "Job board")]
    if hits:
        pts, why = pts + 10, why + ["jobs like this brought you interviews (%s)" % ", ".join(hits)]
    if people and network.at(people, co):
        pts, why = pts + 10, why + ["you know somebody there"]
    if r["jd_text"] and g["Posting language"] == "German":
        pts, why = pts + 4, why + ["a German posting, fewer people apply"]
    if CROWDED.search(co.strip()):
        pts, why = pts - 4, why + ["a famous name, hundreds apply"]
    return pts, "; ".join(why)


def order(owners=None, now=None) -> dict:
    """{item id: (points, why)} of every waiting job. Called BEFORE the queue takes its lock (`measure` takes the same one). {} when something cannot be read: the order is the score alone, as before."""
    try:
        from . import autopilot as AP, network, tracker as T
        now = now or time.time()
        with AP._con() as c:
            wait = [dict(r) for r in c.execute("SELECT i.id, i.owner, i.title, i.company, i.location, i.job_id FROM items i JOIN campaigns cp ON cp.id=i.campaign WHERE cp.state='active' AND i.state='qualified' LIMIT 3000")]
        out: dict = {}
        for owner in {str(w["owner"] or "").lower() for w in wait}:
            if owners is not None and owner not in [str(o).lower() for o in owners]:
                continue
            hit = _CACHE.get(owner)
            if not hit or now - hit[0] >= 600:
                hit = (now, {(w["by"], w["name"]) for w in measure(owner)["winners"]}, network.load(owner).get("people") or [], {})
                _CACHE[owner] = hit
            _, won, people, memo = hit
            new = [w for w in wait if str(w["owner"] or "").lower() == owner and (w["id"], w["job_id"]) not in memo]
            cards: dict = {}
            with T._conn() as c:
                c.executescript(T._SCHEMA)
                ids = [w["job_id"] for w in new if w["job_id"]]
                for k in range(0, len(ids), 400):
                    part = ids[k:k + 400]
                    cards.update({r["job_id"]: dict(r) for r in c.execute("SELECT job_id, employer, location, ats, substr(jd_text, 1, 6000) AS jd_text FROM applications WHERE job_id IN (%s)" % ",".join("?" * len(part)), part)})
            for w in new:
                memo[(w["id"], w["job_id"])] = points(w, cards.get(w["job_id"]) or {}, won, people)
            out.update({w["id"]: memo[(w["id"], w["job_id"])] for w in wait if (w["id"], w["job_id"]) in memo})
        return out
    except Exception as e:
        print(json.dumps({"service": "jhw-web", "evt": "works_order", "err": "%s: %s" % (type(e).__name__, str(e)[:100])}), flush=True)
        return {}
