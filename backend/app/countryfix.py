"""countryfix.py - "WRONG COUNTRY RESUME" (28 Dec 2026, his order): he says which country a job is in, and the papers follow.

His words: "our automatic scoring had scored a wrong country and I need to give information like I give reject reason which is the correct country ... when I choose USA or Canada ... a tailor process should initiate".
  * ONE HOME for the correction: the job's location becomes the country he chose, so every reader of a location (header, letter, form, stale check, scoring) agrees without knowing this file.
  * The automatic readers may not take it back: rebuild.undo_wrong_us and backfill_locations ask `of` first.
  * It is learned: the same employer's next job that names no place gets the same country (`learned`). A place in the posting always wins over what was learned."""
from __future__ import annotations

import re
import time

# key -> (what the button says, the location that is written, the language of the papers; "" = the posting's own)
COUNTRIES = {"US": ("USA", "United States", "en"), "CA": ("Canada", "Canada", "en"), "IL": ("Israel", "Israel", "en"), "DE": ("Germany, papers in German", "Germany", "de"),
             "EU": ("Germany or EU, papers in English", "Europe", "en"), "UK": ("United Kingdom", "United Kingdom", "en")}


def _con():
    from . import autopilot as AP
    c = AP._con()
    c.execute("CREATE TABLE IF NOT EXISTS country_fix(item TEXT PRIMARY KEY, job_id TEXT, owner TEXT, company TEXT, title TEXT, was TEXT, country TEXT, ts REAL)")
    return c


def _key(company: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"(?i)\b(inc|llc|ltd|gmbh|ag|se|corp|corporation|company|group|limited)\b", " ", str(company or "").lower()))


def of(job_id: str = "", item: str = "") -> dict:
    """{} or {country, place, lang} he chose for this job."""
    if not (job_id or item):
        return {}
    try:
        from . import autopilot as AP
        with AP._lock, _con() as c:
            r = c.execute("SELECT f.country FROM country_fix f LEFT JOIN items i ON i.id=f.item WHERE (?<>'' AND (f.job_id=? OR i.job_id=?)) OR (?<>'' AND f.item=?) ORDER BY f.ts DESC LIMIT 1",
                          (job_id, job_id, job_id, item, item)).fetchone()          # through the job as well: he may correct it before it has papers
    except Exception as e:
        print('{"service": "jhw-web", "evt": "country_fix", "err": "%s"}' % type(e).__name__, flush=True)
        return {}
    return _as(r["country"]) if r else {}


def _as(k: str) -> dict:
    return {"country": k, "label": COUNTRIES[k][0], "place": COUNTRIES[k][1], "lang": COUNTRIES[k][2]} if k in COUNTRIES else {}


def learned(owner: str, company: str) -> dict:
    """What he said about this employer before. {} when he said two different things."""
    k = _key(company)
    if len(k) < 3 or k == "jobgether":                          # an agency's name says nothing about the job's country
        return {}
    try:
        from . import autopilot as AP
        with AP._lock, _con() as c:
            got = {r["country"] for r in c.execute("SELECT country, company FROM country_fix WHERE owner=?", (str(owner or "").lower(),)) if _key(r["company"]) == k}
    except Exception:
        return {}
    return _as(got.pop()) if len(got) == 1 else {}


def place(owner: str, company: str, location: str, text: str = "", title: str = "") -> str:
    """The location to use for a NEW job: its own when it names a place or its text already says a country, else what he taught us about the employer."""
    from . import usjob as US
    if not US.place_unknown(location) or US.country(location, text, title):
        return location
    return learned(owner, company).get("place") or location


def save(owner: str, item: dict, country: str) -> dict:
    """He pressed the button. -> {ok, why, place}. The job and its card carry the new place from this moment."""
    from . import autopilot as AP, tracker as T, usjob as US
    if country not in COUNTRIES:
        return {"ok": False, "why": "choose a country from the list"}
    label, where, _ = COUNTRIES[country]
    card = T.get(item.get("job_id") or "") if item.get("job_id") else {}
    was = US.country(str((card or {}).get("location") or item.get("location") or ""), str((card or {}).get("jd_text") or ""), str(item.get("title") or "")) or "Germany / EU"
    with AP._lock, _con() as c:
        c.execute("INSERT OR REPLACE INTO country_fix VALUES (?,?,?,?,?,?,?,?)", (item["id"], item.get("job_id") or "", str(owner).lower(), item.get("company") or "", item.get("title") or "", was, country, time.time()))
        c.execute("UPDATE items SET location=? WHERE id=?", (where, item["id"]))
        AP._event(c, item["id"], item.get("campaign") or "", "WRONG COUNTRY, corrected by you: %s (it was read as %s). Learned for %s" % (label, was, item.get("company") or "this employer"))
    if item.get("job_id"):
        T.set_location(item["job_id"], where)
    AP._log(evt="country_fix", item=item["id"], was=was, country=country)
    return {"ok": True, "place": where, "label": label, "was": was}


def shown(owner: str, item: dict) -> dict:
    """For the job's screen: {label, by, papers}. papers = the country the documents on the card were REALLY written for."""
    from . import electronic as EL, tracker as T, usjob as US
    names = {"US": "USA", "CA": "Canada", "IL": "Israel", "": "Germany / EU"}
    f = of(item=str(item.get("id") or ""))
    card = (T.get(item["job_id"]) or {}) if item.get("job_id") else {}
    out = {"label": f.get("label") or names[US.country(str(card.get("location") or item.get("location") or ""), str(card.get("jd_text") or ""), str(item.get("title") or ""))], "by": "you" if f else "code", "papers": ""}
    try:
        import json
        import os
        with open(os.path.join(EL.job_dir(owner, item["job_id"]), "job.json"), encoding="utf-8") as fh:
            m = json.load(fh)
        out["papers"] = "%s, in %s" % (names.get(m.get("country") if m.get("country") is not None else m.get("region") or "", "Germany / EU"), {"de": "German", "en": "English"}.get(str(m.get("language") or "en")[:2], str(m.get("language"))))
    except Exception:
        pass
    return out


def log_text(owner: str) -> str:
    """For the log "What it learned": every correction, newest first."""
    from . import autopilot as AP
    with AP._lock, _con() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM country_fix WHERE owner=? ORDER BY ts DESC LIMIT 200", (str(owner or "").lower(),))]
    if not rows:
        return ""
    return "WRONG COUNTRY, corrected by you (%d)\n" % len(rows) + "\n".join("%s  %s - %s: it was read as %s, you said %s" % (time.strftime("%Y-%m-%d %H:%M", time.gmtime(r["ts"])), r["title"], r["company"], r["was"], COUNTRIES[r["country"]][0]) for r in rows) + "\n\n"
