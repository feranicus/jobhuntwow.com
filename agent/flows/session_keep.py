"""THE BROWSER REMEMBERS ITS SESSIONS (2026-12-25). One folder per person and country, off unless a canary or a flag is on.

What was there already: the live window is real Google Chrome, headed, with its profile on a docker volume, so ordinary cookies
survive a restart. What got lost:
  * SESSION cookies (no expiry date). Chrome drops them at every restart, and we restart it every 10 jobs;
  * EVERYTHING in the private window of a job that goes through his PC: it closes together with the engine;
  * sessionStorage of a half-filled wizard, when he finishes the form later (snapshot.py keeps that one per job).

    OUT/browser_profiles/<person>_<country>/  meta.json (person, country, Chrome, last use) + state_backup.json (chmod 600)

One person, one folder: a standby slot has its own OUT, which is wiped after use. A folder made in one country is refused in another.
Nothing here is printed except counts. Never raises: a lost session costs a login, never an application."""
from __future__ import annotations

import asyncio
import json
import os
import re
import time

STATE, META = "state_backup.json", "meta.json"
MAX_AGE_S = 7 * 86400
MAX_BYTES = 20_000_000
SAVE_S = 60


def _read(p: str) -> dict:
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(p: str, d: dict) -> None:
    fd = os.open(p + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh)
    os.replace(p + ".part", p)


def profile(out: str, person: str, country: str, chrome: str = "", now=None) -> tuple:
    """-> (folder, '') or ('', why not). Unknown country = no folder: a session is never bound to a guess."""
    person, country = re.sub(r"[^a-z0-9-]", "", person.lower()) or "main", str(country or "").upper()
    if not re.fullmatch(r"[A-Z]{2}", country):
        return "", "the country could not be measured"
    d = os.path.join(out, "browser_profiles", "candidate_%s_%s" % (person, country))
    try:
        os.makedirs(d, mode=0o700, exist_ok=True)
        m = _read(os.path.join(d, META))
        if m and (m.get("person") != person or m.get("country") != country):
            return "", "this folder belongs to %s in %s" % (m.get("person"), m.get("country"))
        _write(os.path.join(d, META), {"person": person, "country": country, "chrome": chrome or m.get("chrome", ""),
                                       "made_ts": m.get("made_ts") or int(now or time.time()), "last_used_ts": int(now or time.time())})
        return d, ""
    except OSError as e:
        return "", type(e).__name__


def merge(old: dict, new: dict) -> dict:
    """PURE. The newer cookie or origin wins; what the new look did not see is kept."""
    ck = {(c.get("name"), c.get("domain"), c.get("path")): c for c in (old.get("cookies") or []) + (new.get("cookies") or [])}
    og = {o.get("origin"): o for o in (old.get("origins") or []) + (new.get("origins") or [])}
    return {"cookies": list(ck.values()), "origins": list(og.values())}


def store(d: str, state: dict, now=None) -> int:
    """-> cookies kept, 0 when nothing was written."""
    if not d or not state:
        return 0
    try:
        p = os.path.join(d, STATE)
        st = merge(load(d, now), state)
        if len(json.dumps(st)) > MAX_BYTES:
            for o in st["origins"]:
                o.pop("indexedDB", None)
        if len(json.dumps(st)) > MAX_BYTES:
            st["origins"] = []
        st["ts"] = int(now or time.time())
        _write(p, st)
        return len(st["cookies"])
    except (OSError, TypeError, ValueError) as e:
        print("[session] not saved: %s" % type(e).__name__, flush=True)
        return 0


def load(d: str, now=None) -> dict:
    """{'cookies', 'origins'} without what has expired; {} when there is none or it is older than a week."""
    now = now or time.time()
    st = _read(os.path.join(d, STATE)) if d else {}
    if not st or now - float(st.get("ts") or 0) > MAX_AGE_S:
        return {}
    return {"cookies": [c for c in st.get("cookies") or [] if float(c.get("expires") or -1) < 0 or float(c["expires"]) > now],
            "origins": st.get("origins") or []}


def lost(saved: dict, have: list) -> list:
    """PURE. The session cookies a Chrome restart dropped. A cookie the browser holds now is never overwritten."""
    seen = {(c.get("name"), c.get("domain"), c.get("path")) for c in have or []}
    return [c for c in (saved or {}).get("cookies") or [] if float(c.get("expires") or -1) < 0 and (c.get("name"), c.get("domain"), c.get("path")) not in seen]


# --- the live window: called by the worker between jobs (sync Playwright, connected over CDP)
def _live(cdp: str, connect, do):
    if connect is not None:
        return do(connect(cdp))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        return do(pw.chromium.connect_over_cdp(cdp))


def save_live(cdp: str, d: str, connect=None) -> int:
    def do(b):
        return store(d, b.contexts[0].storage_state(indexed_db=True)) if b.contexts else 0
    try:
        return _live(cdp, connect, do) if d else 0
    except Exception as e:
        print("[session] live window not saved: %s" % type(e).__name__, flush=True)
        return 0


def restore_live(cdp: str, d: str, connect=None) -> int:
    """After a restart of Chrome: the dropped session cookies go back. -> how many"""
    def do(b):
        back = lost(load(d), b.contexts[0].cookies()) if b.contexts else []
        if back:
            b.contexts[0].add_cookies(back)
        return len(back)
    try:
        return _live(cdp, connect, do) if d else 0
    except Exception as e:
        print("[session] live window not restored: %s" % type(e).__name__, flush=True)
        return 0


# --- the private window of one job: called by the engine (async Playwright), folder in JHW_KEEP_DIR
def engine_dir() -> str:
    d = os.getenv("JHW_KEEP_DIR", "")
    return d if d and os.path.isdir(d) else ""


def context_args(d: str) -> dict:
    st = load(d) if d else {}
    return {"storage_state": st} if st.get("cookies") or st.get("origins") else {}


async def save(ctx, d: str) -> int:
    try:
        return store(d, await asyncio.wait_for(ctx.storage_state(indexed_db=True), 20)) if d else 0
    except Exception as e:
        print("[session] window not saved: %s" % type(e).__name__, flush=True)
        return 0


def autosave(ctx, d: str, every: float = SAVE_S):
    """The worker may stop the engine at any moment, so the window is saved while it runs. -> the task or None"""
    if not d:
        return None

    async def run():
        while True:
            await asyncio.sleep(every)
            await save(ctx, d)
    return asyncio.create_task(run())
