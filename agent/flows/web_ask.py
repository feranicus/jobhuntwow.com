"""THE WEB CHANNEL for the engine's questions (2026-12-14) - Electronic in the site, for users with no Telegram.

The engine (ask.py, bridge mode) drops out/asks/<id>.json = {"q", "ts", "sent", "answered", ...} and waits
until the file says answered. The Telegram bot (jhw_bot.py) relays it and writes {"answer", "answered": true}
back. THIS module does the same over jobhw.org: it posts every open question of the CURRENT item to
/api/electronic-chat/worker/ask and writes the user's web answer into the same file. First answer wins:
a file Telegram already answered is reported as answered, so the web closes it.

Rules carried over:
  * it NEVER touches "sent" while a Telegram bot relays (his stack) - "sent" is the bot's flag, and setting
    it would stop the bot from relaying. In a SLOT (no bot) it sets "sent" so ask.py does not warn;
  * `_`-prefixed files are the bot's own state, never questions;
  * a model never answers here - the text is the user's, verbatim;
  * it never raises: a bookkeeping relay must never stop an application.
The worker calls pump(call, item_id) from the loop that watches the engine."""
import json
import os
import time
import urllib.parse

ASK_DIR = os.getenv("JHW_ASK_DIR", os.path.join(os.getenv("JHW_OUT", "/agent/out"), "asks"))
EVERY_S = float(os.getenv("JHW_WEB_ASK_EVERY_S", "5"))
_LAST = {"t": 0.0}


def enabled() -> bool:
    return os.getenv("JHW_WEB_ASK", "1") != "0"


def _no_bot() -> bool:
    """A standby slot has no Telegram bot: nobody else marks a question sent."""
    return bool(os.getenv("JHW_SLOT", "").strip())


def _files(ask_dir: str):
    try:
        names = sorted(os.listdir(ask_dir))
    except OSError:
        return []
    out = []
    for f in names:
        if not f.endswith(".json") or f.startswith("_"):
            continue
        p = os.path.join(ask_dir, f)
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            out.append((f[:-5], p, d))
    return out


def _write_answer(path: str, text: str, slot: bool) -> bool:
    """Re-read right before writing (the bot may have answered a moment ago) - first answer wins."""
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        if d.get("answered"):
            return False
        d["answer"], d["answered"], d["via"] = text, True, "web"
        if slot:
            d["sent"] = True
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        os.replace(tmp, path)
        return True
    except (OSError, ValueError):
        return False


def pump(call, item_id: str, job: str = "", ask_dir: str = "", force: bool = False, log=print) -> int:
    """Post this item's open questions, deliver the web answers. -> answers written into ask files."""
    if not enabled() or not item_id:
        return 0
    now = time.time()
    if not force and now - _LAST["t"] < EVERY_S:
        return 0
    _LAST["t"] = now
    ask_dir = ask_dir or ASK_DIR
    slot = _no_bot()
    files = _files(ask_dir)
    if not files:
        return 0
    try:
        for key, path, d in files:
            # a follow-up names its own item; a live ask belongs to the item the engine is running
            if d.get("item") and str(d.get("item")) != str(item_id):
                continue
            q = str(d.get("q") or d.get("question") or "")
            if not q:
                continue
            call("/api/electronic-chat/worker/ask",
                 {"item": item_id, "key": key, "question": q[:4000], "options": d.get("options") or [],
                  "job": str(d.get("job") or job)[:300], "answered": bool(d.get("answered"))})
            if slot and not d.get("sent") and not d.get("answered"):
                d["sent"] = True
                try:
                    with open(path, "w", encoding="utf-8") as fh:
                        json.dump(d, fh)
                except OSError:
                    pass
        got = call("/api/electronic-chat/worker/answers?item=" + urllib.parse.quote(str(item_id)))
    except Exception as e:
        log("[web-ask] relay failed: %s %s" % (type(e).__name__, str(e)[:120]))
        return 0
    by_key = {key: path for key, path, d in files if not d.get("answered")}
    n = 0
    for a in (got or {}).get("answers") or []:
        p = by_key.get(str(a.get("key") or ""))
        if p and str(a.get("answer") or "").strip() and _write_answer(p, str(a["answer"]).strip(), slot):
            n += 1
            log("[web-ask] answer from the site passed to the engine (%s)" % a.get("key"))
    return n
