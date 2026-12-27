"""people_search.py - THE AI SEARCH FOR THE PEOPLE A LETTER GOES TO (2026-12-27, his order: "powered by AI, smart, fast and accurate ... the best models ... retry").

DuckDuckGo's free page refuses a server ("did not answer", every job this morning), so nobody was found at all. Here the search is DigitalOcean's own web search tool (Exa behind it, on the key we
already pay; docs.digitalocean.com, Use Web Search, read 27 Dec 2026): a model plans the queries, the platform runs them, the model reads the results.
This file makes ONE metered call at a time; the plan, the retries and the proof are the worker's graph (agent/flows/people_graph.py).
  * MODELS are roles in llm.py (search, search2, search3, confirm), three vendors. The ORDER is measured: after MEASURE calls each, the one that finds more CONFIRMED people leads, then the faster one.
  * COST: $10 per 1,000 searches plus tokens. The number of searches is in the meter, so the day's budget stops them like any other call.
  * The tool is a public preview on the key we have. When DigitalOcean refuses it, the letters to PEOPLE wait (mailrun) and the general mail goes; a try every half hour. Each release asks it one real question (check).
  * CACHE: the same company, country and field within 30 days is not searched twice."""
from __future__ import annotations

import json
import os
import re
import time

SEARCH_USD = 0.01
MEASURE, CACHE_DAYS, OFF_S = 8, 30, 1800
DAY_SEARCHES = int(os.getenv("JHW_PEOPLE_DAILY_SEARCHES", "1000"))      # his order, 27 Dec 2026: 1,000 searches a day = $10 for the search alone
ROLES = ("search", "search2", "search3")
OFF = "DigitalOcean refuses the web search for this account"      # their words follow. Two of their pages disagree (read 27 Dec 2026): the blog says no account change is needed, the guide says opt in; his Feature Preview page has no such switch


def _con():
    from . import autopilot as AP
    c = AP._con()
    c.execute("CREATE TABLE IF NOT EXISTS people_calls(ts REAL, model TEXT, kind TEXT, ms INTEGER, ok INTEGER, found INTEGER DEFAULT 0, confirmed INTEGER DEFAULT 0, why TEXT, searches INTEGER DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS people_log(ts REAL, item TEXT, line TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS people_cache(k TEXT PRIMARY KEY, ts REAL, body TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS people_state(k TEXT PRIMARY KEY, ts REAL, v TEXT)")
    return c


def _lock():
    from . import autopilot as AP
    return AP._lock


def say(item: str, *lines) -> None:
    with _lock(), _con() as c:
        c.execute("DELETE FROM people_log WHERE ts<?", (time.time() - 30 * 86400,))
        c.executemany("INSERT INTO people_log VALUES (?,?,?)", [(time.time(), str(item)[:80], str(x)[:1500]) for x in lines])


def off(c=None, now=None) -> str:
    """'' or why no paid search is made right now. One try every half hour finds out by itself that it works again."""
    def read(c):
        r = c.execute("SELECT ts, v FROM people_state WHERE k='off'").fetchone()
        return r["v"] if r and (now or time.time()) - r["ts"] < OFF_S else ""
    if c is not None:
        c.execute("CREATE TABLE IF NOT EXISTS people_state(k TEXT PRIMARY KEY, ts REAL, v TEXT)")
        return read(c)
    with _lock(), _con() as c2:
        return read(c2)


def _set_off(why: str) -> None:
    with _lock(), _con() as c:
        c.execute("INSERT OR REPLACE INTO people_state VALUES ('off', ?, ?)", (time.time(), why)) if why else c.execute("DELETE FROM people_state WHERE k='off'")


def searches_today() -> int:
    with _lock(), _con() as c:
        return int(c.execute("SELECT COALESCE(SUM(searches), 0) FROM people_calls WHERE ts>=?", (time.time() - time.time() % 86400,)).fetchone()[0])


def order() -> list:
    """The searching models, best first: measured when there is enough to measure, else as written."""
    from . import llm
    ms = list(dict.fromkeys(llm.model_for(r) for r in ROLES))
    with _lock(), _con() as c:
        st = {r["model"]: r for r in c.execute("SELECT model, COUNT(*) n, SUM(confirmed) good, SUM(found) found, AVG(ms) ms, SUM(ok) ok FROM people_calls WHERE kind='search' AND ts>? GROUP BY model", (time.time() - 30 * 86400,))}
    if len(ms) < 2 or any(m not in st or st[m]["n"] < MEASURE for m in ms[:2]):
        return ms
    return sorted(ms, key=lambda m: (-round((st[m]["good"] or 0) / st[m]["n"], 1), st[m]["ms"] or 0) if m in st and st[m]["n"] >= MEASURE else (0.5, 0))


def loose(text: str) -> dict:
    """PURE. The JSON object of an answer, with or without words around it."""
    t = re.sub(r"(?is)<think>.*?</think>", " ", str(text or ""))
    for m in re.finditer(r"\{", t):
        try:
            d, _ = json.JSONDecoder().raw_decode(t[m.start():])
            if isinstance(d, dict):
                return d
        except ValueError:
            continue
    return {}


def read(body: dict) -> dict:
    """PURE. A Responses API answer -> {text, urls (what the tool cited), queries, searches}."""
    text, urls, qs, n = [], [], [], 0
    for o in (body or {}).get("output") or []:
        if not isinstance(o, dict):
            continue
        if o.get("type") == "web_search_call":
            n += 1
            a = o.get("action") or {}
            qs += [str(q) for q in (a.get("queries") or [a.get("query")]) if q]
            urls += [str(s.get("url")) for s in a.get("sources") or [] if isinstance(s, dict) and s.get("url")]
        for p in o.get("content") or [] if o.get("type") in (None, "message") else []:
            if isinstance(p, dict) and p.get("text"):
                text.append(str(p["text"]))
                urls += [str(x["url"]) for x in p.get("annotations") or [] if isinstance(x, dict) and x.get("url")]
    return {"text": "\n".join(text), "urls": list(dict.fromkeys(urls)), "queries": qs, "searches": n}


async def call(model: str, prompt: str, uses: int = 3, item: str = "", kind: str = "search", post=None) -> dict:
    """One question to one model with the web search tool. {ok, data, urls, queries, model, ms, why}. Gated before, recorded after, and never raises except for the budget."""
    from . import llm, llm_meter as M
    from .settings import DO_BASE_URL, DO_KEY
    if model not in llm.allowed_models():
        return {"ok": False, "why": "model not allowed", "model": model}
    M.gate(caller="people_search", model=model, user=M.PEOPLE_ID, estimate_usd=uses * SEARCH_USD)
    payload = {"model": model, "input": prompt, "stream": False, "max_output_tokens": 1600, "tools": [{"type": "web_search", "max_uses": max(1, min(5, uses)), "max_results": 10}], "tool_choice": "required"}
    t0, status, body, why = time.time(), 0, {}, ""
    try:
        for _ in range(2):
            if post is None:
                import httpx
                async with httpx.AsyncClient(timeout=90) as c:
                    r = await c.post(DO_BASE_URL + "/responses", headers={"Authorization": "Bearer " + DO_KEY, "Content-Type": "application/json"}, json=payload)
                status, raw = r.status_code, r.text
            else:
                status, raw = await post(payload)
            if status in (400, 422) and "tool_choice" in raw and "tool_choice" in payload:       # repair what it named, nothing else
                payload.pop("tool_choice")
                continue
            break
        try:
            body = json.loads(raw or "{}")
        except ValueError:
            body = {}
        if not 200 <= status < 300:
            why = "HTTP %d: %s" % (status, " ".join(re.sub(r"[{}\"]", " ", raw or "").split())[:200])
    except Exception as e:
        why = type(e).__name__
    ms, got = int((time.time() - t0) * 1000), read(body)
    M.record("people_search", model, body.get("usage") if isinstance(body, dict) else None, ms=ms, status=str(status or why)[:24], user=M.PEOPLE_ID, extra_usd=got["searches"] * SEARCH_USD)
    if re.search(r"preview|opt[- ]?in|not enabled|feature flag|web_search[^.]{0,60}(not (supported|available|allowed)|unknown|invalid)", why, re.I) and status in (400, 401, 403, 404, 422):
        why = "%s (%s)" % (OFF, why[:160])
        _set_off(why)
    elif not why:
        _set_off("")
    data = loose(got["text"])
    if not why and not data:
        why = "the model gave no list"
    with _lock(), _con() as c:
        c.execute("INSERT INTO people_calls(ts, model, kind, ms, ok, found, why, searches) VALUES (?,?,?,?,?,?,?,?)", (time.time(), model, kind, ms, int(not why), len(data.get("people") or []) if isinstance(data.get("people"), list) else 0, why[:200], got["searches"]))
    say(item, "%s %s: %s in %.1f s, %d search%s%s" % (kind, model, "answered" if not why else "FAILED (%s)" % why, ms / 1000, got["searches"], "" if got["searches"] == 1 else "es", ": " + " | ".join(got["queries"][:5]) if got["queries"] else ""))
    return {"ok": not why, "data": data, "urls": got["urls"][:40], "queries": got["queries"][:8], "model": model, "ms": ms, "why": why, "off": why.startswith(OFF)}


async def check(post=None) -> str:
    """ONE real search, after every release ($0.01): does the tool work on this account and this key? -> one line without anything private."""
    from . import llm_meter as M
    try:
        r = await call(order()[0], 'Search the web: who is the chief executive officer of DigitalOcean today? Reply with ONLY {"people": [{"name": "", "role": "", "source": "the page"}]}', 1, "check", "check", post)
    except M.BudgetExceeded as e:
        return "not asked, %s" % str(e)[:80]
    if r["ok"] and r["urls"]:
        return "works (%s, %.1f s, %d pages cited)" % (r["model"], r["ms"] / 1000, len(r["urls"]))
    return "DOES NOT WORK: %s" % (r["why"] or "an answer without a single page")


async def ask(req: dict, post=None) -> dict:
    """The worker's one door. kind=search: round 0, 1, 2 takes the next best model. kind=confirm: a model of ANOTHER vendor than the one that found the person."""
    from . import llm
    kind, item = "confirm" if req.get("kind") == "confirm" else "search", str(req.get("item") or "")
    no = off()
    if not no and searches_today() >= DAY_SEARCHES:
        no = "today's %d searches are used, it goes on by itself tomorrow" % DAY_SEARCHES
        _set_off(no)
    if no:
        return {"ok": False, "why": no, "off": True}
    if kind == "confirm":
        maker = lambda m: re.split(r"[-/]", str(m))[0]  # noqa: E731
        ms = [m for m in [llm.model_for("confirm")] + order() if maker(m) != maker(req.get("not_model") or "")]
    else:
        ms = order()
    n = max(0, int(req.get("round") or 0))
    return await call(ms[n % len(ms)], str(req.get("prompt") or "")[:9000], int(req.get("uses") or 3), item, kind, post)


def cache_get(k: str) -> dict:
    with _lock(), _con() as c:
        r = c.execute("SELECT body FROM people_cache WHERE k=? AND ts>?", (k[:300], time.time() - CACHE_DAYS * 86400)).fetchone()
    return json.loads(r["body"]) if r else {}


def finished(item: str, k: str, result: dict, by: dict, lines: list) -> None:
    """The worker's result: into the log, into the cache when somebody was found, and the confirmed people to the model that found them."""
    say(item, *(lines or [])[:80])
    with _lock(), _con() as c:
        c.execute("DELETE FROM people_cache WHERE ts<?", (time.time() - CACHE_DAYS * 86400,))
        if (result or {}).get("people") and k:
            c.execute("INSERT OR REPLACE INTO people_cache VALUES (?,?,?)", (k[:300], time.time(), json.dumps(result)[:20000]))
        for m, n in (by or {}).items():
            c.execute("UPDATE people_calls SET confirmed=? WHERE rowid=(SELECT rowid FROM people_calls WHERE model=? AND kind='search' ORDER BY ts DESC LIMIT 1)", (int(n), str(m)))


def log_text() -> str:
    """The "Search for people" log: first how good each model is, then every job with each step."""
    t = lambda x: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(float(x or 0)))  # noqa: E731
    try:
        with _lock(), _con() as c:
            st = [dict(r) for r in c.execute("SELECT kind, model, COUNT(*) n, SUM(ok) ok, SUM(found) found, SUM(confirmed) good, AVG(ms) ms, MAX(ts) ts FROM people_calls WHERE ts>? GROUP BY kind, model ORDER BY kind DESC, good DESC", (time.time() - 30 * 86400,))]
            bad = [dict(r) for r in c.execute("SELECT ts, model, why FROM people_calls WHERE why<>'' ORDER BY ts DESC LIMIT 12")]
            ls = [dict(r) for r in c.execute("SELECT * FROM (SELECT p.ts, p.item, p.line, i.title, i.company FROM people_log p LEFT JOIN items i ON i.id=p.item ORDER BY p.ts DESC, p.rowid DESC LIMIT 6000) ORDER BY ts")]
            n = c.execute("SELECT COUNT(*) FROM people_cache").fetchone()[0]
            day = c.execute("SELECT COALESCE(SUM(searches), 0) FROM people_calls WHERE ts>=?", (time.time() - time.time() % 86400,)).fetchone()[0]
        no = off()
    except Exception as e:
        return "the search log could not be read: %s\n" % type(e).__name__
    out = ["SEARCH FOR PEOPLE: who gets email2VP, email2Head, email2HR and email2Manager, and how they were found", "%s UTC   web search: %s   companies remembered: %d   searches today: %d of %d ($%.2f)" % (t(time.time()), "OFF: " + no if no else "on", n, day, DAY_SEARCHES, day * SEARCH_USD), "",
           "THE MODELS, LAST 30 DAYS", "%-8s %-28s %6s %9s %6s %10s %8s" % ("step", "model", "calls", "answered", "found", "confirmed", "avg s")]
    out += ["%-8s %-28s %6d %9d %6d %10d %8.1f" % (r["kind"], r["model"], r["n"], r["ok"] or 0, r["found"] or 0, r["good"] or 0, (r["ms"] or 0) / 1000) for r in st] or ["no search yet"]
    if bad:
        out += ["", "LAST FAILURES"] + ["%s  %-28s %s" % (t(r["ts"]), r["model"], r["why"]) for r in bad]
    out += ["", "EVERY JOB, OLDEST FIRST"]
    last = None
    for r in ls:
        if r["item"] != last:
            out += ["", "=== %s - %s  (#%s)" % (r["title"] or "?", r["company"] or "?", r["item"])]
            last = r["item"]
        out.append("%s  %s" % (t(r["ts"]), r["line"]))
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    import asyncio
    print("SEARCH " + asyncio.run(check()))
