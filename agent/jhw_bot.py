#!/usr/bin/env python3
"""JobHuntWOW candidate agent — Cassandra-style (modelled on cybergod.ai's cassandra_bot.py).

NARROW BY DESIGN. It does exactly four things and nothing else:
  1. /intake   interview the candidate to fill the gaps in candidate.md (asks only what's missing)
  2. /resume   write a tailored resume for a given job description
  3. /cover    write a tailored cover letter for that job
  4. /profile  (re)build candidate.md from the resume + answers and send it back as an artifact

Security posture (why this replaced Hermes): NO browser, NO terminal, NO computer-use, no host
filesystem beyond its own out/ dir, and it serves exactly ONE Telegram chat. The apply engine is a
separate local container that only READS the artifacts this bot produces.

Stdlib + httpx only. Single Telegram poller.
"""
from __future__ import annotations
import os, re, json, time, glob, traceback, base64, queue, threading
import httpx
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "flows"))
try:
    import docstore as DOCS      # bot image: COPY flows/docstore.py next to this file
except Exception as _e:          # never take the bot down for it - but say so
    DOCS = None
    print("[bot] docstore unavailable (%s) - files he sends cannot be kept" % type(_e).__name__, flush=True)

TOKEN   = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT    = str(os.getenv("TELEGRAM_CHAT_ID", "")).strip()
PROXY   = os.getenv("JHW_PROXY_BASE", "http://host.docker.internal:8000/v1").rstrip("/")
PTOK    = os.getenv("AGENT_PROXY_TOKEN", "none")
OUT     = os.getenv("JHW_OUT_DIR", "/agent/out")
PROFILE = os.getenv("JHW_PROFILE", "/data/candidate.md")
MODELS  = [m.strip() for m in os.getenv("JHW_BOT_MODELS", "deepseek-v4.1-flash-1214,mistral-3-14B,kimi-k2.6").split(",") if m.strip()]
API     = f"https://api.telegram.org/bot{TOKEN}"
MAXTOK  = int(os.getenv("JHW_BOT_MAX_TOKENS", "3000"))

CONVO: dict[str, list] = {}
STATE: dict = {"mode": None, "gap": None, "jd": ""}    # /intake + /resume flow state

SYSTEM = """You are Electronic, the JobHuntWOW candidate agent. You help ONE job seeker with exactly three things:
writing an excellent resume, writing an excellent cover letter, and maintaining their candidate
profile (candidate.md) that an automated apply-engine uses to fill job application forms.

HARD RULES:
1. NEVER invent facts about the candidate — no fabricated employers, dates, degrees, titles, metrics
   or salaries. Use ONLY the profile and what the candidate tells you. If something is missing, ASK.
2. Write like a strong human career writer: concrete, specific, achievement-led, no fluff, no
   buzzword soup, no "results-driven professional". Every bullet carries a fact, number or outcome.
3. Mirror the job description's real requirements and language (ATS keyword alignment) WITHOUT lying.
4. Keep resumes ATS-safe: plain structure, standard section headings, no tables/columns/graphics.
5. Be brief in chat; put the substance in the artifact."""


# ----------------------------- plumbing -----------------------------
def _llm(messages: list, max_tokens: int = MAXTOK) -> str:
    last = "unknown error"
    for model in MODELS:
        for attempt in range(2):
            try:
                with httpx.Client(timeout=180) as c:
                    r = c.post(f"{PROXY}/chat/completions",
                               headers={"Authorization": f"Bearer {PTOK}", "Content-Type": "application/json"},
                               json={"model": model, "messages": messages,
                                     "temperature": 0.4, "max_tokens": max_tokens})
                if r.status_code == 429:
                    time.sleep(1.5 * (attempt + 1)); last = f"429 {model}"; continue
                r.raise_for_status()
                txt = (r.json()["choices"][0]["message"].get("content") or "").strip()
                if txt:
                    return txt
                last = f"empty from {model}"
            except Exception as e:
                last = f"{type(e).__name__} {model}: {str(e)[:70]}"
                time.sleep(1.0 * (attempt + 1))
    return f"⚠ Model unavailable (tried {', '.join(MODELS)}). Last: {last}"


# ONE CONVERSATION, TWO WINDOWS (2026-12-27, his order: the chat on jobhw.org can do what Telegram can). _CH.owner is set while a message from the
# SITE is handled: the answer then goes to the site only (his phone does not ring for what he does on the PC). Everything else goes to Telegram AND to the site.
_CH = threading.local()
_HANDLE = threading.RLock()              # one message at a time, whichever window it came from
_TODO: "queue.Queue" = queue.Queue()
_SEEN, _DONE = set(), []


def _site_out(text: str = "", role: str = "assistant", file: str = "", via: str = "") -> None:
    """A line for the chat on the site: a file in out/site_out, carried over by site_sync. Written only when that folder exists (site_loop makes it)."""
    d = os.path.join(OUT, "site_out")
    if not os.path.isdir(d):
        return
    uid = "%d-b" % time.time_ns()
    row = {"uid": uid, "text": str(text)[:3900], "role": role, "to": getattr(_CH, "owner", ""), "via": via}
    try:
        if file and os.path.getsize(file) < 8_000_000:
            with open(file, "rb") as fh:
                row["file"] = {"name": os.path.basename(file), "b64": base64.b64encode(fh.read()).decode()}
        with open(os.path.join(d, uid + ".part"), "w", encoding="utf-8") as fh:
            json.dump(row, fh)
        os.replace(os.path.join(d, uid + ".part"), os.path.join(d, uid + ".json"))
    except OSError as e:
        print("[bot] not passed to the site: %s" % type(e).__name__, flush=True)


def _send(text: str) -> None:
    # THE CONVERSATION IS THE LOG (2026-12-13, "I do not think we have this log from the jhw telegram bot"):
    # every message out is printed (redacted), so the Telegram button shows what he was told.
    try:
        print("[chat] bot -> you: %s" % _mask_secrets(str(text)).replace("\n", " / ")[:600], flush=True)
    except Exception:
        pass
    _site_out(text)
    if getattr(_CH, "owner", ""):
        return
    for i in range(0, max(len(text), 1), 3900):
        try:
            with httpx.Client(timeout=25) as c:
                c.get(f"{API}/sendMessage", params={"chat_id": CHAT, "text": text[i:i+3900] or " "})
        except Exception as e:
            print(f"[bot] send failed: {e}", flush=True)


def _send_doc(path: str, caption: str = "") -> None:
    """Deliver an artifact to the candidate as a real file."""
    _site_out(caption, file=path)
    if getattr(_CH, "owner", ""):
        return
    try:
        with httpx.Client(timeout=60) as c:
            with open(path, "rb") as fh:
                c.post(f"{API}/sendDocument",
                       data={"chat_id": CHAT, "caption": caption[:900]},
                       files={"document": (os.path.basename(path), fh)})
    except Exception as e:
        print(f"[bot] sendDocument failed: {e}", flush=True)
        _send(f"(couldn't attach {os.path.basename(path)}: {e})")


def _profile() -> str:
    # live (updated) copy first, then the read-only seed shipped in userdata/
    for p in (os.path.join(OUT, "candidate.md"), PROFILE):
        try:
            return open(p, encoding="utf-8").read()
        except Exception:
            continue
    return ""


def _write(name: str, text: str) -> str:
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    open(path, "w", encoding="utf-8").write(text)
    return path


def _gaps(profile: str) -> list:
    """Fields the profile explicitly marks unknown -> the only things we should ask about."""
    return [ln.strip("- ").split(":")[0].strip()
            for ln in profile.splitlines() if re.search(r":\s*ASK\s*$", ln)]


# ----------------------------- the four jobs -----------------------------
def do_profile() -> None:
    prof = _profile()
    if not prof:
        _send("I don't have a candidate.md yet. Send me your resume (PDF/text) or run /intake and I'll build one.")
        return
    path = _write("candidate.md", prof)
    missing = _gaps(prof)
    _send_doc(path, "Your candidate profile — the apply engine reads this for every application.")
    _send(("Still missing: " + ", ".join(missing) + "\nRun /intake and I'll fill them.") if missing
          else "Profile is complete — no gaps.")


def do_intake() -> None:
    prof = _profile()
    missing = _gaps(prof)
    if not missing:
        _send("No gaps — your profile is complete. Use /resume <job description> when you're ready.")
        STATE["mode"] = None
        return
    STATE["mode"], STATE["gap"] = "intake", missing[0]
    _send(f"Filling profile gaps ({len(missing)} left).\n\n**{missing[0]}** — what should I put here?")


def _apply_answer(field: str, answer: str) -> None:
    """Persist the candidate's answer into candidate.md so it is never asked again."""
    prof = _profile()
    out, done = [], False
    for ln in prof.splitlines():
        if not done and re.match(rf"^\s*-\s*{re.escape(field)}\s*:\s*ASK\s*$", ln):
            out.append(f"- {field}: {answer}"); done = True
        else:
            out.append(ln)
    if not done:
        out.append(f"- {field}: {answer}")
    _write("candidate.md", "\n".join(out))


def do_resume(jd: str) -> None:
    prof = _profile()
    if not prof:
        _send("I need your profile first — run /profile or send me your resume."); return
    _send("Writing your tailored resume…")
    md = _llm([{"role": "system", "content": SYSTEM},
               {"role": "user", "content":
                f"Write a tailored, ATS-safe resume in Markdown for this job.\n\n"
                f"CANDIDATE PROFILE (the only facts you may use):\n{prof[:9000]}\n\n"
                f"JOB DESCRIPTION:\n{jd[:6000]}\n\n"
                "Rules: reorder and re-weight the candidate's REAL experience to match this JD; mirror its "
                "language where truthful; lead every bullet with an achievement and a concrete fact/number; "
                "one page unless the seniority justifies two. Output ONLY the resume Markdown."}])
    path = _write("resume_tailored.md", md)
    _send_doc(path, "Tailored resume — drop it in the apply engine's out/ folder.")


def do_cover(jd: str) -> None:
    prof = _profile()
    if not prof:
        _send("I need your profile first — run /profile."); return
    _send("Writing your cover letter…")
    md = _llm([{"role": "system", "content": SYSTEM},
               {"role": "user", "content":
                f"Write a tailored cover letter in Markdown.\n\nCANDIDATE PROFILE:\n{prof[:9000]}\n\n"
                f"JOB DESCRIPTION:\n{jd[:6000]}\n\n"
                "Rules: max ~320 words, specific to THIS role and company, opens with why them (not 'I am "
                "writing to apply'), 2-3 concrete proof points from the candidate's real history, closes with "
                "a clear ask. No invented facts. Output ONLY the letter."}], max_tokens=1400)
    path = _write("cover_letter_tailored.md", md)
    _send_doc(path, "Tailored cover letter.")


# ----------------------------- dispatch -----------------------------
def _handle(text: str) -> None:
    t = text.strip()

    if STATE.get("mode") == "intake" and not t.startswith("/"):
        _apply_answer(STATE["gap"], t)
        _send(f"✓ saved {STATE['gap']}")
        do_intake(); return

    if STATE.get("mode") in ("resume", "cover") and not t.startswith("/"):
        mode = STATE["mode"]; STATE["mode"] = None
        (do_resume if mode == "resume" else do_cover)(t); return

    if t in ("/start", "/help"):
        _send("Electronic - your JobHuntWOW agent. I do four things:\n\n"
              "/intake — I ask only what's missing and fill your profile\n"
              "/resume — send the job description, I write a tailored resume\n"
              "/cover — same, for a cover letter\n"
              "/profile — send you your candidate.md\n\n"
              "The artifacts go into the local apply engine, which does the actual applying."); return
    if t == "/profile": do_profile(); return
    if t == "/intake":  do_intake();  return
    if t.startswith("/resume"):
        jd = t[len("/resume"):].strip()
        if jd: do_resume(jd)
        else: STATE["mode"] = "resume"; _send("Paste the job description.")
        return
    if t.startswith("/cover"):
        jd = t[len("/cover"):].strip()
        if jd: do_cover(jd)
        else: STATE["mode"] = "cover"; _send("Paste the job description.")
        return

    hist = CONVO.setdefault(CHAT, [])
    hist.append({"role": "user", "content": t}); CONVO[CHAT] = hist[-10:]
    reply = _llm([{"role": "system", "content": SYSTEM + "\n\nPROFILE:\n" + _profile()[:6000]}] + CONVO[CHAT],
                 max_tokens=900)
    CONVO[CHAT].append({"role": "assistant", "content": reply}); CONVO[CHAT] = CONVO[CHAT][-10:]
    _send(reply)


ASK_DIR = os.getenv("JHW_ASK_DIR", "/agent/out/asks")


def _asks():
    """Pending questions dropped by the apply engine (ask.py bridge mode), oldest first."""
    try:
        out = []
        for f in sorted(os.listdir(ASK_DIR)):
            # `_`-prefixed files are the bot's OWN state, not questions. _volunteered.json used to
            # be read as an ask, and because it holds a LIST the `.get()` below raised
            # AttributeError -- swallowed by the outer except into `return []`, which silently
            # stopped EVERY apply question from being relayed. One bad file must not blind the
            # bridge, so the loop is also per-file fault-tolerant now.
            if not f.endswith(".json") or f.startswith("_"):
                continue
            p = os.path.join(ASK_DIR, f)
            try:
                d = json.load(open(p, encoding="utf-8"))
                if not isinstance(d, dict):
                    continue
                if not d.get("answered"):
                    out.append((p, d))
            except Exception:
                continue
        return out
    except Exception:
        return []


# HUMAN LANGUAGE (2026-12-12, his words: "The integration with telegram is not in human language its
# still dumb"). The engine writes a raw question ("Q: Secure Password", "Q: Select"); HE should read
# what a colleague would write: which job, which page, what the form asks, the options, and what to
# type back. A model rewrites it from the job the worker publishes - it may REPHRASE, never decide:
# the answer is still his, and a rewrite that fails falls back to a plain template, never to nothing.
_ASK_TAIL = "\n\nJust reply here in normal words. Say \"skip\" to drop this job, or tell me what to do instead."


def humanize_ask(raw: str, llm=None, cur: dict | None = None, job: str = "") -> str:
    raw = str(raw or "").strip()
    cur = _current() if cur is None else cur
    job = job or (("%s at %s" % (cur.get("title", ""), cur.get("company", ""))).strip(" at") if cur else "")
    plain = "🤖 %s%s%s" % (("Applying to %s.\n" % job) if job else "", raw[:3000], _ASK_TAIL)
    import concurrent.futures as _cf
    try:
        _pool = _cf.ThreadPoolExecutor(max_workers=1)
        _fut = _pool.submit(lambda: (llm or _llm)([
            {"role": "system", "content":
             "You are the AI agent filling a job application for Evgeny right now. Rewrite the engine's raw "
             "question below as ONE short Telegram message to him, the way a helpful colleague would write it: "
             "say which job and what the form is asking, in plain words (never widget words like 'textbox', "
             "'Select', 'combobox' or field ids); list the options if there are any, numbered; if the field "
             "is a password, say his ATS password is handled automatically and he only needs to confirm "
             "nothing. Do NOT answer the question yourself and do NOT invent options. 2-5 lines, no "
             "headings, no markdown."},
            {"role": "user", "content": "JOB: %s\nURL: %s\nLAST STEPS:\n%s\n\nRAW QUESTION:\n%s" % (
                job or "(unknown)", (cur or {}).get("url", ""),
                "\n".join(str(x) for x in (cur or {}).get("lines", [])[-8:])[:1500], raw[:2500])}],
            max_tokens=300))
        _pool.shutdown(wait=False)
        # NEVER HOLD HIS QUESTION FOR A REWRITE: past HUMANIZE_S the plain question goes out
        out = str(_fut.result(timeout=float(os.getenv("JHW_HUMANIZE_S", "8"))) or "").strip()
    except Exception as e:
        print("[bot] humanize failed: %s: %s - sending the plain question" % (type(e).__name__, str(e)[:80]), flush=True)
        out = ""
    if not out or len(out) > 1500 or "unknown error" in out.lower():
        return plain
    return "🤖 " + out + _ASK_TAIL


def _open_unanswered(exclude: str = "", now=None) -> bool:
    """True while a question he has been SENT is neither answered nor expired (and is under 10 min old)."""
    now = now or time.time()
    for p, d in _asks():
        if p != exclude and d.get("sent") and not d.get("answered") and not d.get("expired") \
                and now - int(d.get("ts") or 0) < 600:
            return True
    return False


def _pump_asks() -> None:
    """Relay unsent apply-engine questions into Telegram.

    THE BOT IS THE ONLY PROCESS THAT MAY POLL getUpdates. Telegram allows a single consumer per
    token: when the agent polled getUpdates itself (JHW_ASK_CHANNEL=auto -> 'telegram') the two
    pollers stole each other's messages, which is why replies went missing. The agent now only
    writes a question file and waits; this relays it and writes the answer back.
    """
    now_item = str((_current() or {}).get("item") or "")
    for path, d in _asks():
        if d.get("later"):
            continue                              # waits for the one list (autopilot_worker.ask_batch)
        if not d.get("sent") and (d.get("expired") or (d.get("item") and now_item and d["item"] != now_item and not d.get("labels"))):
            try:                                  # a question of a job that is over is never shown over the next one
                os.remove(path)
            except OSError:
                pass
            continue
        if not d.get("sent"):
            # ONE OPEN QUESTION AT A TIME (2026-12-13): b4dynamics asked "Geburtsdatum" and "Verfügbar ab" a
            # second apart; his "01/02/1970" was the birth date and was routed to the NEWER question, so his
            # birth date was learned as his start date. A second question waits until the first is answered
            # or the engine stops waiting for it - then it goes out. One question on screen = no misroute.
            if _open_unanswered(exclude=path):
                continue
            # CLAIM IT FIRST (2026-12-12): the engine waits 10 s for `sent`, then sends the raw question
            # itself. Rewriting it in human words takes a model call, so the file is marked before the
            # rewrite - one message, not two.
            d["sent"] = True
            try:
                json.dump(d, open(path, "w", encoding="utf-8"))
            except Exception:
                pass
            if d.get("plain"):
                _send("🤖 " + str(d.get("q", "")))
            else:
                _send(humanize_ask(str(d.get("q", "")), job=str(d.get("job") or "")))
            print(f"[bot] relayed apply question {os.path.basename(path)} to Telegram", flush=True)
            late = _late_take(str(d.get("q") or ""))
            if late:
                d["answer"], d["answered"] = late["a"], True
                try:
                    json.dump(d, open(path, "w", encoding="utf-8"))
                except Exception:
                    pass
                _fp = DOCS.file_answer(late["a"]) if DOCS else ""
                _send("↩ Same question again - I used the answer you sent a moment ago"
                      + (" (the file %s)." % os.path.basename(_fp) if _fp else ": %s" % late["a"][:80]))
                print(f"[bot] re-ask answered from his late reply", flush=True)
                continue
            # He may have ALREADY sent this (an answer arriving in pieces). Use it rather than
            # making him type it twice -- the whole point of a 24/7 agent.
            vol = _vol_take(str(d.get("q") or ""))
            if vol:
                d["answer"], d["answered"] = vol["text"], True
                try:
                    json.dump(d, open(path, "w", encoding="utf-8"))
                except Exception:
                    pass
                shown = _redact(vol["text"]) if vol.get("secret") else vol["text"][:60]
                _send(f"↩ Used what you already sent: {shown}")
                print(f"[bot] auto-answered from the volunteered store ({'secret' if vol.get('secret') else 'plain'})",
                      flush=True)


# ---------------------------------------------------------------------------------------------
# VOLUNTEERED ANSWERS + THE CREDENTIAL GUARD
#
# MEASURED 2026-08-16, from the candidate's own Telegram transcript. The apply engine asked for the
# Workday password. He answered in THREE messages:
#     "Use google sso"                  -> consumed correctly, "Passed to the apply engine"
#     "Username : feranicus@s4biz.io"   -> fell through to the CHAT model
#     "Password : @Q4sD9i..."           -> fell through to the CHAT model
# The ask was already closed by the first reply, so messages 2 and 3 hit _handle() and the assistant
# replied with chit-chat about profile e-mails and "please don't paste passwords here" — while the
# apply engine sat at the gate and then gave up. Two defects in one exchange:
#   1. AN ANSWER ARRIVING IN PIECES IS STILL AN ANSWER. A follow-up window keeps the next lines for
#      the engine instead of handing them to a chatbot.
#   2. A CREDENTIAL MUST NEVER REACH THE CHAT MODEL. It is a third-party inference endpoint and the
#      reply is logged in the chat. It is now refused before _handle() is ever called.
_VOL = os.path.join(ASK_DIR, "_volunteered.json")
_FOLLOWUP_S = int(os.environ.get("JHW_FOLLOWUP_WINDOW", "600"))
_LAST_ANSWER = [0.0]

_SECRETISH = re.compile(
    r"\bpass\s*word\b|\bpasswort\b|\bpwd\b|\bsecret\b|\btoken\b|\bapi[\s_-]?key\b|"
    r"\bcredential", re.I)


def _looks_secret(t: str) -> bool:
    """Is this message carrying a credential? Conservative on BOTH sides: a false positive only
       costs a chat reply, a false negative ships a password to an inference endpoint."""
    if _SECRETISH.search(t or ""):
        return True
    # A bare high-entropy string with no spaces is almost certainly a generated password.
    # BUT A URL AND AN E-MAIL FIT THAT DESCRIPTION TOO, and he pastes job links constantly -- my own
    # test caught this classifying a myworkdayjobs.com URL as a credential, which would have refused
    # to chat about every job he ever sends. Exclude them by SHAPE before measuring entropy.
    x = (t or "").strip()
    if re.match(r"^[a-z][a-z0-9+.-]*://", x, re.I) or x.lower().startswith("www."):
        return False                                        # a URL
    if re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", x, re.I):
        return False                                        # an e-mail address
    if re.match(r"^[\w.-]+\.[a-z]{2,24}(/\S*)?$", x, re.I):
        return False                                        # a bare host / path
    return (12 <= len(x) <= 120 and " " not in x
            and bool(re.search(r"[A-Z]", x)) and bool(re.search(r"[a-z]", x))
            and bool(re.search(r"\d", x)) and bool(re.search(r"[^A-Za-z0-9]", x)))


_SECRET_AFTER = re.compile(r"(?i)\b(pass(?:word|wort)?|pw|kennwort|pin|token|api[ _-]?key|secret)\b(\s*(?:is|ist|use|:|=|-)?\s*)(\S+)")
_LONG_NUMBER = re.compile(r"\b\d[\d -]{5,}\d\b")


def _mask_secrets(t: str) -> str:
    """For the CHAT LOG: the words stay readable, the secrets do not - whatever follows 'password' /
    'passwort' / 'pin' / 'token' / 'api key', and every long number (ID, passport, card)."""
    t = _SECRET_AFTER.sub(lambda m: m.group(1) + m.group(2) + "***", str(t or ""))
    return _LONG_NUMBER.sub(lambda m: "#" * 3 + m.group(0)[-2:], t)


def _redact(t: str) -> str:
    return re.sub(r"\S", "*", (t or ""))[:12] + " (redacted)"


def _vol_load() -> list:
    try:
        return json.load(open(_VOL, encoding="utf-8"))
    except Exception:
        return []


def _vol_add(text: str) -> None:
    """Park a line the candidate volunteered while the engine was mid-question."""
    v = [x for x in _vol_load() if time.time() - x.get("ts", 0) < 1800][-8:]
    v.append({"text": text, "ts": int(time.time()), "secret": _looks_secret(text), "used": False})
    try:
        os.makedirs(ASK_DIR, exist_ok=True)
        json.dump(v, open(_VOL, "w", encoding="utf-8"))
    except Exception:
        pass


def _vol_take(question: str):
    """A volunteered line that ANSWERS this question, or None.

    The match is deliberately crude and one-dimensional: does the question want a SECRET, and is
    this line one? Anything cleverer would silently type the wrong thing into a real employer's
    form, and a wrong guess here is worse than asking again."""
    wants_secret = bool(_SECRETISH.search(question or ""))
    for x in sorted(_vol_load(), key=lambda y: -y.get("ts", 0)):
        if x.get("used") or time.time() - x.get("ts", 0) > 1800:
            continue
        if bool(x.get("secret")) != wants_secret:
            continue
        v = _vol_load()
        for y in v:
            if y.get("ts") == x.get("ts") and y.get("text") == x.get("text"):
                y["used"] = True
        try:
            json.dump(v, open(_VOL, "w", encoding="utf-8"))
        except Exception:
            pass
        return x
    return None


LIVE_URL = os.getenv("JHW_LIVE_URL", "https://jobhw.org/novnc/live")
GUIDE_DIR = os.path.join(OUT, "guidance")


def _current() -> dict:
    """The application the worker is running right now (autopilot_worker.publish_current), or {}."""
    try:
        with open(os.path.join(OUT, "autopilot.current.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if time.time() - float(d.get("ts") or 0) < 120 else {}
    except (OSError, ValueError):
        return {}


def _to_agent(text: str) -> None:
    """His instruction -> the agent filling the form (llm_driver reads out/guidance/ every step)."""
    os.makedirs(GUIDE_DIR, exist_ok=True)
    tmp = os.path.join(GUIDE_DIR, "%d.part" % int(time.time() * 1000))
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"text": text, "ts": time.time()}, fh)
    os.replace(tmp, tmp[:-5] + ".json")


def _converse(text: str, open_q: str = "") -> None:
    """HE TALKS TO THE AGENT (2026-12-11, his words: "convey prompts to our LLM that is filling the form
    ... like a real conversation, not a stupid bot that knows only specific answers"). A model answers
    him from what the agent sees: the job, the open question, the last lines of the run."""
    cur = _current()
    ctx = ("JOB: %s - %s\n%s\n" % (cur.get("title", ""), cur.get("company", ""), cur.get("url", ""))) if cur else "No application is running right now.\n"
    if open_q:
        ctx += "THE QUESTION YOU ASKED HIM: %s\n" % open_q[:800]
    if cur.get("lines"):
        ctx += "LAST STEPS OF THE RUN:\n" + "\n".join(str(x) for x in cur["lines"][-25:])[:3500]
    reply = _llm([
        {"role": "system", "content":
         "You are the AI agent that is filling a job application form in a browser for Evgeny, right now. "
         "He is talking to you in Telegram. Answer him like a capable colleague: short, concrete, in his "
         "language. Explain what you see on the form and what you need from him, in plain words (never "
         "widget names like 'textbox' or field ids). If he gave you data or an instruction, say in one line "
         "what you will do with it. Never ask for or repeat a password. Live browser: " + LIVE_URL},
        {"role": "user", "content": ctx + "\n\nHIS MESSAGE: " + text}], max_tokens=350)
    _send("🤖 " + reply[:3500])


LATE_S = int(os.getenv("JHW_LATE_S", "1800"))
_LATE = os.path.join(ASK_DIR, "_late.json")
_WORD = re.compile(r"[a-zA-Z\u00c0-\u024f]{4,}")


def _late_load() -> list:
    try:
        d = json.load(open(_LATE, encoding="utf-8"))
        return [x for x in d if isinstance(x, dict) and time.time() - x.get("ts", 0) < LATE_S]
    except Exception:
        return []


def _late_add(q: str, a: str) -> None:
    rows = _late_load() + [{"q": q, "a": a, "ts": time.time()}]
    try:
        os.makedirs(os.path.dirname(_LATE), exist_ok=True)
        json.dump(rows, open(_LATE, "w", encoding="utf-8"))
    except Exception as e:
        print("[bot] could not keep a late answer: %s" % type(e).__name__, flush=True)


def same_question(a: str, b: str) -> bool:
    """PURE. Is the re-ask the same question? Shared document KIND (reference letter) or enough shared
    words. Crude on purpose: the cost of a miss is one more question, the cost of a false hit is a
    wrong value in a real form."""
    if DOCS and (DOCS.kinds_of(a) & DOCS.kinds_of(b)):
        return True
    wa, wb = set(w.lower() for w in _WORD.findall(a or "")), set(w.lower() for w in _WORD.findall(b or ""))
    if not wa or not wb:
        return False
    return len(wa & wb) / float(len(wa | wb)) >= 0.35


def _late_take(q: str):
    rows = _late_load()
    for i, x in sorted(enumerate(rows), key=lambda t: -t[1].get("ts", 0)):
        if same_question(x.get("q", ""), q):
            rows.pop(i)
            try:
                json.dump(rows, open(_LATE, "w", encoding="utf-8"))
            except Exception:
                pass
            return x
    return None


def _is_question_back(t: str) -> bool:
    """PURE. A short message ending in '?' is him asking us, not an answer to put in a form."""
    t = str(t or "").strip()
    return t.endswith("?") and len(t) <= 120


def _answer_ask(text: str) -> bool:
    """True if this message was consumed as the answer to a pending apply question."""
    allp = [(p, d) for p, d in _asks() if d.get("sent")]
    pend = [(p, d) for p, d in allp if not d.get("expired")]
    if not pend:
        # LATE (2026-12-12, DIGIT4U): the engine had stopped waiting at 2:57:54, his answer came at
        # 2:58, the bot wrote it into the dead file and said "Passed to the apply engine" - a lie, and
        # 36 s later the engine asked the same thing again. Keep it for that re-ask instead.
        dead = sorted(allp, key=lambda x: int(x[1].get("ts") or 0), reverse=True)
        if dead and time.time() - int(dead[0][1].get("ts") or 0) < LATE_S and not _is_question_back(text):
            _late_add(str(dead[0][1].get("q") or ""), text)
            try:
                os.remove(dead[0][0])
            except Exception:
                pass
            _send("⏱ The form had already stopped waiting for that one, so it was NOT typed in yet. "
                  "I kept your answer: when the engine asks it again (it usually does within a minute, "
                  "or on the retry) I give it this answer straight away.")
            return True
        return False
    # NEWEST first. A question left unanswered by an earlier run stays pending forever, and
    # answering the OLDEST sent your reply to that ghost instead of the question on screen.
    pend.sort(key=lambda x: int(x[1].get("ts") or 0), reverse=True)
    path, d = pend[0]
    if _is_question_back(text):
        # HE ASKED THE AGENT SOMETHING - that is a conversation, not a value for the form (2026-12-11:
        # "what is the question?" was typed into a Rippling field). The agent answers him from what it
        # sees, and the question stays open for his real answer. (The bot did NOT put it into the form.)
        _converse(text, str(d.get("question") or d.get("q") or ""))
        return True
    d["answer"], d["answered"] = text, True
    try:
        json.dump(d, open(path, "w", encoding="utf-8"))
    except Exception:
        return False
    _LAST_ANSWER[0] = time.time()
    _send("✅ Passed to the apply engine. Anything else you send in the next "
          f"{_FOLLOWUP_S // 60} min goes to the application too, not to chat.")
    return True


SKIP_WORDS = ("next", "next job", "skip", "skip it", "skip this", "move on", "cancel", "/skip", "/next")
PAUSE_WORDS = ("stop", "pause", "stop it", "/stop", "/pause")


def _tg_file(m: dict):
    """(file name, bytes, caption) of a document/photo message, or None. Telegram: getFile -> file_path,
    then GET /file/bot<token>/<file_path> (bots may download up to 20 MB)."""
    doc = m.get("document")
    if doc:
        fid, name = doc.get("file_id"), doc.get("file_name") or "document.pdf"
    elif m.get("photo"):
        ph = sorted(m["photo"], key=lambda x: x.get("file_size") or 0)[-1]
        fid, name = ph.get("file_id"), "photo_%s.jpg" % str(m.get("message_id") or int(time.time()))
    else:
        return None
    r = httpx.get(f"{API}/getFile", params={"file_id": fid}, timeout=20).json()
    fp = (r.get("result") or {}).get("file_path")
    if not fp:
        raise RuntimeError("getFile gave no file_path: %s" % str(r.get("description", ""))[:120])
    data = httpx.get(f"https://api.telegram.org/file/bot{TOKEN}/{fp}", timeout=60).content
    return name, data, str(m.get("caption") or "")


BASELINE_ASK_S = 24 * 3600
COVER_RX = re.compile(r"cover|letter|anschreiben|motivation|lettre", re.I)


def baseline_upload(name: str, data: bytes, caption: str = "", post=None) -> str:
    """'' unless a search asked for its baseline in the last 24 h - then the file IS that baseline."""
    try:
        st = json.load(open(os.path.join(OUT, "baseline_ask.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not st.get("open") or time.time() - int(st.get("ts") or 0) > BASELINE_ASK_S:
        return ""
    if not re.search(r"\.(pdf|docx?|txt|md)$", name, re.I):
        return ""
    import base64 as _b64
    kind = "cover" if COVER_RX.search(name + " " + caption) else "resume"
    body = {"worker": "bot", "kind": kind, "name": name, "b64": _b64.b64encode(data).decode()}

    def _post(b):
        r = httpx.post(os.getenv("JHW_AUTOPILOT_API", "https://jobhw.org").rstrip("/") + "/api/autopilot/worker/baseline",
                       json=b, headers={"Authorization": "Bearer " + os.getenv("AUTOPILOT_TOKEN", "")}, timeout=60)
        return r.json()
    try:
        r = (post or _post)(body)
    except Exception as e:
        _send("⚠ I could not attach %s to the search (%s) - upload it on Job Scout instead." % (name, type(e).__name__))
        return "baseline-failed"
    if r.get("ok"):
        _send("📄 %s is now the BASELINE %s for the search '%s'. Every %s of that search is tailored from it."
              % (name, "cover letter" if kind == "cover" else "resume", str(r.get("query") or "")[:60],
                 "cover letter" if kind == "cover" else "resume"))
        return "baseline-" + kind
    _send("⚠ %s was not taken as the baseline: %s" % (name, str(r.get("why") or "refused")[:200]))
    return "baseline-refused"


def on_file(name: str, data: bytes, caption: str = "") -> str:
    """He sent a FILE. Keep it for every future form; if a question is open, it IS the answer.
    Returns what was done (for the log). Split from the download so it is testable with no Telegram."""
    if DOCS is None:
        _send("⚠ I could not keep that file (the document store is not installed in the bot). Nothing was saved.")
        return "no-docstore"
    row = DOCS.save(name, data, caption, OUT)
    if row.get("error"):
        _send("⚠ I did not keep %s: %s." % (name, row["error"]))
        return "refused"
    ans = DOCS.PREFIX + row["path"] + (("\n" + caption) if caption else "")
    pend = sorted([(p, d) for p, d in _asks() if d.get("sent") and not d.get("expired")],
                  key=lambda x: int(x[1].get("ts") or 0), reverse=True)
    if not pend:
        bl = baseline_upload(name, data, caption)
        if bl:
            return bl
    if pend:
        path, d = pend[0]
        DOCS.remember_kind(row["path"], str(d.get("q") or ""), OUT)
        d["answer"], d["answered"] = ans, True
        json.dump(d, open(path, "w", encoding="utf-8"))
        _LAST_ANSWER[0] = time.time()
        _send("📎 Got %s - the form uploads it into the box it asked about. I also keep it: the next "
              "form that asks for this kind of document gets it without asking you." % row["name"])
        return "answered"
    allp = sorted([(p, d) for p, d in _asks() if d.get("sent")], key=lambda x: int(x[1].get("ts") or 0), reverse=True)
    if allp and time.time() - int(allp[0][1].get("ts") or 0) < LATE_S:
        DOCS.remember_kind(row["path"], str(allp[0][1].get("q") or ""), OUT)
        _late_add(str(allp[0][1].get("q") or ""), ans)
        _send("📎 Kept %s. The form had already stopped waiting, so it goes in when the engine asks "
              "again - and on every future form that asks for this kind of document." % row["name"])
        return "late"
    if _current():
        _to_agent("He just sent a document: %s (%s). If the form has an upload box for it, it is "
                  "attached automatically." % (row["name"], ", ".join(row.get("kinds") or []) or "no kind recognised"))
    kinds = ", ".join(row.get("kinds") or [])
    _send("📎 Kept %s%s. Any form that asks for %s gets it automatically." % (
        row["name"], " as a " + kinds + " document" if kinds else "",
        "this kind of document" if kinds else "a document whose name matches"))
    return "kept"


def _set_password(pw: str, message_id=None) -> None:
    """`/password <value>` - his one password for every NEW ATS account. Dropped for atscreds (mode
    600, out/ only, never git, never a model, never a log line) and his message is DELETED from the
    chat so the value does not sit in the history."""
    if message_id is not None:
        try:
            httpx.post(f"{API}/deleteMessage", data={"chat_id": CHAT, "message_id": message_id}, timeout=10)
        except Exception:
            pass
    if len(pw) < 6:
        _send("Send it as: /password <your password> (at least 6 characters). Nothing was saved.")
        return
    path = os.path.join(OUT, ".set_password")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(pw)
    _send("🔑 Saved. Every NEW account on an ATS uses it from now on (" + ("the chat does not keep it" if message_id is None else "I deleted your message") + "). "
          "Accounts that already exist keep the password they were made with.")


def _standing_rule(t: str) -> bool:
    """HIS STANDING INSTRUCTION IS STORED, NOT CHATTED ABOUT (2026-12-14). He wrote four times not to apply
    to French jobs; the chat model answered "noted for future runs" (nothing was stored) and the form agent
    took the sentence as guidance and CLICKED 'APPLY FOR THIS JOB'. Now flows/standing.py parses it into
    out/rules.json - which the worker's qualify step reads on every job - and a running job that breaks the
    rule is skipped at once. True = handled (the message goes nowhere else)."""
    try:
        import standing as ST
    except Exception as e:
        print("[bot] standing rules unavailable (%s)" % type(e).__name__, flush=True)
        return False
    rule = ST.remember_instruction(t)
    if not rule:
        return False
    lang = rule.get("avoid_language", "")
    cur = _current()
    hit = bool(cur) and bool(ST.language_veto(cur.get("title", ""), "", [lang]))
    _send("📌 Saved as a standing rule: Electronic never applies to a job that requires %s. "
          "Every job is checked against it before anything is tailored or sent%s"
          % (lang.capitalize(), " - and the job on screen breaks it, so I am skipping it now." if hit else "."))
    if hit:
        _control("skip")
    return True


# REJECTING A JOB FROM THE CHAT (2026-12-14). He wrote "this job should be rejected its in French" while the
# 87seconds form was open; the bot answered "Passed to the apply engine" - his reject became GUIDANCE for the
# form agent, and the job stayed. A reject names the job on screen ("this job") or another job by its company
# or title ("reject 87seconds", "skip the Del Oro job"); a named one is matched by jobhw.org, never guessed.
# NOT "decline" (an EEO answer is "Decline to self-identify") and NOT "not interested in relocation": an answer
# to an open form question must never become a reject
REJECT_RX = re.compile(r"(?i)\b(reject(ed)?|(don'?t|do not|never) apply|"
                       r"skip (the|this|that)\b|(cancel|drop) (the|this|that) (job|application|one|position|role))")
_JOBWORD_RX = re.compile(r"(?i)\b(job|jobs|position|role|posting|application|stelle)\b")
_FILLER = set("""a an the this that it its it's is was be been should please pls just ok okay and or to for of
on in at job jobs one position role posting application stelle reject rejected decline declined not interested
don't dont do never apply skip cancel drop communicate back tell them they say that's thats so also with
what we are doing here i you me my it him her - , . ! ? speak spoken u told times now""".split())


def _reject_target(t: str, langs=()) -> str:
    """PURE. The words that NAME the job ('87 seconds technical project manager'), '' for 'this job'."""
    words = re.findall(r"[\w'&.-]+", str(t or "").lower())
    lw = set()
    for l in langs:
        lw |= {l, l.capitalize().lower()}
    keep = [w for w in words if w not in _FILLER and w not in lw and not re.fullmatch(r"(in)?french|fran(ç|c)ais", w)]
    return " ".join(keep).strip()


def _skip_by_text(text: str, post=None) -> dict:
    """jobhw.org matches the job he named among HIS jobs and skips it only on ONE match."""
    def _post(b):
        r = httpx.post(os.getenv("JHW_AUTOPILOT_API", "https://jobhw.org").rstrip("/") + "/api/autopilot/worker/skip-by-text",
                       json=b, headers={"Authorization": "Bearer " + os.getenv("AUTOPILOT_TOKEN", "")}, timeout=30)
        r.raise_for_status()
        return r.json()
    try:
        return (post or _post)({"text": str(text)[:300]}) or {}
    except Exception as e:
        return {"matched": [], "skipped": None, "why": "jobhw.org did not answer (%s)" % type(e).__name__}


_APPLIED_TG_RX = re.compile(r"(?i)^\s*(i('ve| have)?\s+(already\s+)?(applied|submitted)|mark\b.*\bas applied\b|"
                            r"applied (it )?(myself|manually))")


def _applied(t: str, post=None) -> bool:
    """'I applied to 87seconds' / 'I applied it myself' (the job on screen) -> jobhw.org marks it APPLIED by him.
    True = handled. Only says 'Applied' when the site says it changed."""
    if not _APPLIED_TG_RX.search(str(t or "")):
        return False
    # AN OPEN FORM QUESTION OWNS THE REPLY: "I have applied before" answers "Have you applied to us
    # before?" - only an unmistakable claim (myself / manually / mark .. as applied) overrides it.
    try:
        _open = any(d.get("sent") and not d.get("expired") for _, d in _asks())
    except Exception:
        _open = False
    if _open and not re.search(r"(?i)\b(myself|manually)\b|\bas applied\b", str(t)):
        return False
    words = re.sub(_APPLIED_TG_RX, "", str(t)).strip(" .!-")
    words = re.sub(r"(?i)^(to|for|at|it|this( job)?|myself|manually)\b\s*", "", words).strip()
    cur = _current()
    text = words if len(words) >= 3 else ("%s - %s" % (cur.get("title", ""), cur.get("company", "")) if cur else "")
    if not text:
        _send("Which job did you apply to? Nothing was changed - e.g. 'I applied to 87seconds'.")
        return True
    def _post(b):
        r = httpx.post(os.getenv("JHW_AUTOPILOT_API", "https://jobhw.org").rstrip("/") + "/api/autopilot/worker/applied-by-text",
                       json=b, headers={"Authorization": "Bearer " + os.getenv("AUTOPILOT_TOKEN", "")}, timeout=30)
        r.raise_for_status()
        return r.json()
    try:
        r = (post or _post)({"text": text[:300]}) or {}
    except Exception as e:
        r = {"matched": [], "applied": None, "why": "jobhw.org did not answer (%s)" % type(e).__name__}
    if r.get("applied"):
        m = (r.get("matched") or [{}])[0]
        if cur and len(words) < 3:
            _control("skip")                # it was the job on screen: the engine lets go of it
        _send("✅ Marked APPLIED (by you): %s - %s. It is in your Pipeline." % (m.get("title", ""), m.get("company", "")))
    elif len(r.get("matched") or []) > 1:
        _send("Which one did you apply to? Nothing was changed yet:\n" + "\n".join(
            "%d. %s - %s" % (i + 1, h.get("title", ""), h.get("company", "")) for i, h in enumerate(r["matched"][:6])))
    else:
        _send("Nothing was changed: %s." % (r.get("why") or "no job matched"))
    return True


def _reject_by_text(body: dict, post=None) -> dict:
    """jobhw.org's ONE reject implementation (the web chat uses the same): reclassify with HIS reason."""
    def _post(b):
        r = httpx.post(os.getenv("JHW_AUTOPILOT_API", "https://jobhw.org").rstrip("/") + "/api/autopilot/worker/reject-by-text",
                       json=b, headers={"Authorization": "Bearer " + os.getenv("AUTOPILOT_TOKEN", "")}, timeout=30)
        r.raise_for_status()
        return r.json()
    try:
        return (post or _post)(body) or {}
    except Exception as e:
        return {"matched": [], "rejected": [], "needs_reason": False, "why": "jobhw.org did not answer (%s)" % type(e).__name__}


# HIS NEXT MESSAGE after "Why reject it?" or after the bulk offer belongs to that question (2026-12-14)
_PENDING = {}
PENDING_S = 600
_NO_REASON_RX = re.compile(r"(?i)^\s*(no|none|no reason|nothing|-|n/?a|just reject( it)?)\s*[.!]*\s*$")
_YES_RX = re.compile(r"(?i)^\s*(yes|y|ja|ok|okay|sure|do it|reject (them )?all|yes,? reject( them)?( all)?)\b")
_NO_RX = re.compile(r"(?i)^\s*(no|n|nein|don'?t|leave (them|it)|keep (them|it))\b")


def _reason_inline(t: str, langs=()) -> str | None:
    """PURE. His reason in the same message ('... because French', a language named), or None = ask him."""
    m = re.search(r"(?i)\b(because|since|reason\s*[:=-]?)\s+(.+)$", str(t or ""))
    if m:
        r = m.group(2).strip(" .!-")
        return "" if _NO_REASON_RX.match(r) else r[:160]
    if langs:
        return "%s jobs" % langs[0].capitalize()
    return None


def _reject_result(r: dict) -> None:
    """Say what jobhw.org DID - never more. Sets the pending question when one is needed."""
    m = r.get("matched") or []
    if r.get("needs_reason"):
        _PENDING.clear()
        _PENDING.update(kind="reason", ids=[x.get("id") for x in m], ts=time.time())
        j = m[0] if m else {}
        _send("Reject %s - %s? Why? (e.g. French jobs, too junior, wrong field) - or say 'no reason'. "
              "Nothing was changed yet." % (j.get("title", ""), j.get("company", "")))
        return
    if not r.get("rejected"):
        if len(m) > 1:
            _send("Which one? I found %d jobs:\n%s\nReply e.g. 'reject <company> <title>'."
                  % (len(m), "\n".join("%d. %s - %s (%s)" % (i + 1, x.get("title", ""), x.get("company", ""), x.get("state", ""))
                                       for i, x in enumerate(m[:8]))))
        else:
            _send("Nothing was rejected - %s." % (r.get("why") or "no job of yours matches those words"))
        return
    j = m[0] if m else {}
    rs = r.get("reason") or ""
    msg = ["⛔ Rejected: %s - %s%s. It will not be applied to and is never re-scored."
           % (j.get("title", ""), j.get("company", ""), (" (reason: %s)" % rs) if rs else " (by you)")]
    for l in r.get("rule_saved") or []:
        msg.append("📌 Saved as a rule: never apply to jobs that require %s." % str(l).capitalize())
    v = r.get("vetoable") or []
    if v:
        msg.append("%d more of your jobs look like they need it:\n%s\nReply 'yes' to reject them all, 'no' to leave them."
                   % (len(v), "\n".join("%d. %s - %s" % (i + 1, x.get("title", ""), x.get("company", "")) for i, x in enumerate(v[:12]))))
        _PENDING.clear()
        _PENDING.update(kind="bulk", ids=[i for x in v for i in (x.get("ids") or [x.get("id")])], reason=rs, ts=time.time())
    _send("\n".join(msg))


def _pending_reject(t: str, post=None) -> bool:
    """True = his message answered the pending reason / bulk question. A new command cancels it."""
    if not _PENDING or time.time() - float(_PENDING.get("ts") or 0) > PENDING_S:
        _PENDING.clear()
        return False
    p = dict(_PENDING)
    if p.get("kind") == "bulk":
        _PENDING.clear()
        if _YES_RX.match(t):
            r = _reject_by_text({"ids": p.get("ids"), "reason": p.get("reason") or ""}, post)
            n = len(r.get("rejected") or [])
            _send("⛔ Done: %d more job(s) rejected (reason: %s)." % (n, p.get("reason") or "by you") if n
                  else "Nothing was rejected - %s." % (r.get("why") or "those jobs could not be changed"))
            return True
        if _NO_RX.match(t):
            _send("OK - those jobs stay as they are. The rule still applies to every new job.")
            return True
        return False
    if REJECT_RX.search(t) or _control_word(t):
        _PENDING.clear()
        return False
    _PENDING.clear()
    _reject_result(_reject_by_text({"ids": p.get("ids"), "reason": t.strip()}, post))
    return True


def _reject(t: str, post=None) -> bool:
    """True = handled. The job on screen is skipped by the worker; a NAMED job by jobhw.org. A language in
    the complaint ('it's in French') is stored as a standing rule too - and never chatted about."""
    try:
        import standing as ST
        langs = [l for l in ST.mentioned_languages(t) if l in ST.not_spoken() or REJECT_RX.search(t)]
    except Exception:
        ST, langs = None, []
    complaint = bool(langs) and bool(_JOBWORD_RX.search(t) or REJECT_RX.search(t))
    if not REJECT_RX.search(t) and not complaint:
        return False
    if re.search(r"(?i)\b(question|field|step|box)\b", t):
        return False                        # "skip this question" belongs to the form, not the job
    if ST is not None and ST.parse_instruction(t):
        return False                        # "never apply to French jobs" = a standing rule (_standing_rule)
    for l in langs:
        if ST is not None and ST.remember_language(l, t):
            _send("📌 Saved as a standing rule: Electronic never applies to a job in %s or that requires it." % l.capitalize())
    name = _reject_target(t, langs)
    cur = _current()
    reason = _reason_inline(t, langs)
    # REJECT RECLASSIFIES (2026-12-14, his words: "I choose reject and it's skipping jobs - reclassify them as
    # rejected"): jobhw.org rewrites the verdict with HIS reason. "this job" = the job on screen, named exactly.
    if len(name) < 3:
        if not cur:
            if not langs:
                _send("No job is running right now - tell me which one, e.g. 'reject <company>'.")
            return True
        text = "%s - %s" % (cur.get("title", ""), cur.get("company", ""))
    else:
        text = name
    body = {"text": text}
    if reason is not None:
        body["reason"] = reason
    r = _reject_by_text(body, post)
    if r.get("rejected") and cur and (len(name) < 3 or str(cur.get("company", "")).lower() in text.lower()):
        _control("skip")                    # it is the one on screen right now: the engine stops
    _reject_result(r)
    return True


TICKS_RX = re.compile(r"^\s*/?(ticks?|captchas?|tick (them|session)|start ticking)\s*[!.]*\s*$", re.I)


SEND_RX = re.compile(r"^\s*/?(send|send (them|all|the repaired( ones)?|repaired))\s*[!.]*\s*$", re.I)


def send_repaired(post=None) -> str:
    """'send': the repaired applications that wait for his word go out."""
    try:
        n = int((post() if post else _site("send-repaired")).get("queued") or 0)
    except Exception as e:
        return _site_error(e)
    return "%d repaired application%s go out now, best score first.\nTo let this happen by itself from now on: auto on" % (n, "" if n == 1 else "s") if n else "No repaired application is waiting."


def _site(path: str, body=None) -> dict:
    """jobhw.org, with the WORKER token. 25 Dec 2026: 'send' and 'ticks' carried the token of the model proxy, jobhw.org said 401 every
    time, and he read "HTTPStatusError, try again in a minute". One home for every call of the bot to the site."""
    r = httpx.post(os.getenv("JHW_AUTOPILOT_API", "https://jobhw.org").rstrip("/") + "/api/autopilot/worker/" + path, json=body or {},
                   headers={"Authorization": "Bearer " + os.getenv("AUTOPILOT_TOKEN", "")}, timeout=30)
    r.raise_for_status()
    return r.json() or {}


def _site_error(e: Exception) -> str:
    """What happened, in words he can act on. Trying again helps against an outage, never against a refusal."""
    code = getattr(getattr(e, "response", None), "status_code", 0)
    if code in (401, 403):
        return "jobhw.org refused my key (%d). That is our fault, trying again will not help. Until it is fixed use the button on Job Scout." % code
    if code:
        return "jobhw.org answered with error %d. I note it for the next check. Try again in a few minutes." % code
    return "I cannot reach jobhw.org right now (%s). Try again in a few minutes." % type(e).__name__


AUTO_RX = re.compile(r"^\s*/?auto(?:matic(?:ally)?)?\s*[- ]?(on|off|status)?\s*[!.]*\s*$", re.I)
AUTO_YES = re.compile(r"^\s*yes,? auto\s*[!.]*\s*$", re.I)
_AUTO = {"asked": 0.0}
AUTO_ASK_S = 600


def auto_send(t: str, now=None, post=None) -> str:
    """'auto on' -> what it means and one confirmation; 'yes auto' -> stored on jobhw.org with the time; 'auto off' -> at once. '' = not for me."""
    now = now or time.time()
    m, yes = AUTO_RX.match(t), AUTO_YES.match(t)
    if not m and not yes:
        return ""
    call_ = post or (lambda b: _site("consent", b))
    try:
        if yes:
            if now - _AUTO["asked"] > AUTO_ASK_S:
                return "First write: auto on"
            _AUTO["asked"] = 0.0
            r = call_({"action": "on", "confirm": "yes"})
            return "Automatic sending is ON since %s. Repaired applications go out by themselves. Stop it any time: auto off" % (r.get("since") or "now")
        what = (m.group(1) or "status").lower()
        if what == "off":
            _AUTO["asked"] = 0.0
            call_({"action": "off"})
            return "Automatic sending is OFF. Repaired applications wait for your 'send' again. A form that is open right now is finished."
        r = call_({"action": "status"})
        if what == "status" or r.get("on"):
            return "Automatic sending is %s.%s" % ("ON since %s" % r.get("since") if r.get("on") else "OFF", " Stop it: auto off" if r.get("on") else " Switch it on: auto on")
        _AUTO["asked"] = now
        return ("Automatic sending means: when Electronic has repaired and re-tailored applications, it sends them in your name, best score first, WITHOUT asking you.%s\n"
                "Low-pay, language and 'never again' rules still apply. You can stop it any time with: auto off\n\nTo agree, write: yes auto" % (
                    " %d are waiting right now." % r["waiting"] if r.get("waiting") else ""))
    except Exception as e:
        return _site_error(e)


def start_ticks(post=None) -> str:
    """'ticks': every application that waits only for a captcha is queued for the live browser, one after another."""
    try:
        n = int((post() if post else _site("ticks")).get("queued") or 0)
    except Exception as e:
        return _site_error(e)
    return ("Nothing is waiting for a tick right now." if not n else
            "%d application%s. Open https://jobhw.org/novnc/live - each form is filled in first (about a minute), then its captcha shows. "
            "Only tick it: I submit and open the next. If you leave, the rest stay saved." % (n, "" if n == 1 else "s"))


def _control_word(t: str) -> str:
    """PURE. 'skip' / 'pause' for a bare command word (case, punctuation and an emoji ignored), else ''."""
    w = re.sub(r"[^\w/ ]", "", str(t or "").lower()).strip()
    return "skip" if w in SKIP_WORDS else "pause" if w in PAUSE_WORDS else ""


def _control(action: str) -> None:
    """Tell the worker (a file on the shared OUT volume - it checks every 2 s) and unblock the engine:
    every open question is answered empty so nothing waits for a reply that will never come."""
    tmp = os.path.join(OUT, "autopilot.control.part")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"action": action, "ts": time.time()}, fh)
    os.replace(tmp, os.path.join(OUT, "autopilot.control"))
    for p_, d_ in _asks():
        d_["answered"], d_["answer"] = True, ""
        json.dump(d_, open(p_, "w", encoding="utf-8"))
    _send("⏭ Skipping this job - Electronic moves to the next one now." if action == "skip" else
          "⏸ Paused. The current job stops now; press Resume on Job Scout to continue.")


def main() -> None:
    if not TOKEN or not CHAT:
        print("[bot] TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set — idle.", flush=True); return
    os.makedirs(OUT, exist_ok=True)
    print(f"[bot] candidate agent up. chat={CHAT} models={MODELS}", flush=True)
    offset = 0
    try:
        with httpx.Client(timeout=15) as c:
            for u in c.get(f"{API}/getUpdates", params={"timeout": 0}).json().get("result", []):
                offset = max(offset, u["update_id"] + 1)
    except Exception:
        pass
    # Announce "online" at most once per JHW_BOT_ONLINE_THROTTLE seconds (default 6h). The bot
    # is recreated on every `jhw.py local`/`apply` rebuild; without this throttle it spammed
    # the chat with "Candidate agent online" on each restart. The marker lives on the shared
    # OUT volume so it survives restarts.
    _mk = os.path.join(OUT, ".bot_online_ts")
    _throttle = int(os.environ.get("JHW_BOT_ONLINE_THROTTLE", "21600"))
    try:
        _last = os.path.getmtime(_mk)
    except Exception:
        _last = 0.0
    if time.time() - _last > _throttle:
        _send("👋 Electronic is online. /help for what I do.")
        try:
            open(_mk, "w").close()
        except Exception:
            pass
    else:
        print("[bot] online banner throttled (last sent %ds ago)" % int(time.time() - _last),
              flush=True)
    if os.getenv("AUTOPILOT_TOKEN", ""):
        threading.Thread(target=site_loop, daemon=True).start()
        threading.Thread(target=site_worker, daemon=True).start()
    while True:
        try:
            with _HANDLE:
                _pump_asks()             # relay apply-engine questions before waiting for input
            # 25s of long-polling meant a question written just after a pump waited up to 25s
            # before reaching the phone, which reads as "the bot never asked me".
            with httpx.Client(timeout=25) as c:
                rr = c.get(f"{API}/getUpdates", params={"offset": offset, "timeout": 10}).json()
        except Exception:
            time.sleep(2); continue
        for u in rr.get("result", []):
            offset = u["update_id"] + 1
            m = u.get("message") or u.get("edited_message") or {}
            if str(m.get("chat", {}).get("id")) != CHAT:
                continue
            here()
            if m.get("document") or m.get("photo"):
                try:
                    got = _tg_file(m)
                    if got:
                        _site_out("📎 " + got[0] + (("\n" + got[2]) if got[2] else ""), role="user", via="Telegram")
                        with _HANDLE:
                            print("[bot] file from him: %s -> %s" % (got[0], on_file(*got)), flush=True)
                except Exception as e:
                    print("[bot] file download failed: %s: %s" % (type(e).__name__, str(e)[:120]), flush=True)
                    _send("⚠ I could not download that file (%s). Please send it again." % type(e).__name__)
                continue
            txt = m.get("text")
            if not txt:
                continue
            _site_out(txt if not _looks_secret(txt) else "***", role="user", via="Telegram")
            with _HANDLE:
                on_text(txt, m.get("message_id"))


def here() -> None:
    """He is at his phone or at the site chat: the worker holds a captcha page for him now."""
    try:
        with open(os.path.join(OUT, ".he_is_here"), "w", encoding="utf-8") as fh:
            fh.write(str(int(time.time())))
    except OSError as e:
        print("[bot] presence not written: %s" % type(e).__name__, flush=True)


def on_text(txt: str, message_id=None) -> None:
    """ONE message of his, from Telegram or from the site: the same rules in the same order. Never raises."""
    try:
        shown = _mask_secrets(str(txt))
        shown = "***" if shown == str(txt) and _looks_secret(shown) else shown            # a bare password stood readable in the log
        print("[chat] you -> bot: %s" % shown.replace("\n", " / ")[:600], flush=True)
    except Exception:
        pass
    try:
        t = txt.strip()
        if SEND_RX.match(t):
            _send(send_repaired())
            return
        _au = auto_send(t)
        if _au:
            _send(_au)
            return
        if TICKS_RX.match(t):
            _send(start_ticks())
            return
        if t == "/cancel":
            for p_, d_ in _asks():
                d_["answered"], d_["answer"] = True, ""
                json.dump(d_, open(p_, "w", encoding="utf-8"))
            _send("Dropped any pending apply questions.")
            return
        # HE CAN STEER THE AUTOPILOT FROM THE CHAT (2026-12-11: "Next job" was handed to the engine
        # as an ANSWER, and the model went browsing Jobicy for other jobs). These words are
        # COMMANDS, checked before any open question can swallow them.
        if t.lower().startswith("/password"):
            _set_password(t[len("/password"):].strip(), message_id)
            return
        # the answer to "Why reject it?" / "reject them all?" - before anything can swallow it
        if not t.startswith("/") and _pending_reject(t):
            return
        cmd = _control_word(t)
        if cmd:
            _control(cmd)
            return
        # A REJECT ("reject 87seconds", "this job should be rejected its in French") is acted on -
        # never handed to the form agent as guidance (it was, 2026-12-14)
        # "I applied to X / I applied it myself" - he did it himself; mark it APPLIED (2026-12-14)
        if not t.startswith("/") and _applied(t):
            return
        if not t.startswith("/") and _reject(t):
            return
        # a STANDING RULE ("never apply to French jobs") is stored and enforced - never handed to
        # the form agent as guidance, never answered by a chat model's promise
        if not t.startswith("/") and _standing_rule(t):
            return
        # An open apply question owns the next reply — no magic word needed.
        if not t.startswith("/") and _answer_ask(t):
            return
        # AN APPLICATION IS RUNNING: what he writes is FOR THE AGENT - an instruction it acts on
        # at its next step, and a question it answers - never the generic chat model.
        if not t.startswith("/") and _current() and not _looks_secret(t):
            if not t.rstrip().endswith("?"):
                _to_agent(t)
            _converse(t)
            return
        # THE FOLLOW-UP WINDOW. An answer that arrives in pieces is still an answer: it
        # belongs to the apply engine, never to the chat model.
        if not t.startswith("/") and time.time() - _LAST_ANSWER[0] < _FOLLOWUP_S:
            _vol_add(t)
            _send("✅ Noted for the application"
                  + (" (credential — kept out of chat, never sent to a model)."
                     if _looks_secret(t) else "."))
            return
        # A CREDENTIAL NEVER REACHES THE CHAT MODEL. That endpoint is a third party and its
        # reply is logged in this chat; the transcript already shows the assistant
        # discussing a pasted password back at him.
        if not t.startswith("/") and _looks_secret(t):
            _vol_add(t)
            print(f"[bot] refused to chat about a credential-shaped message "
                  f"({_redact(t)})", flush=True)
            _send("🔒 That looks like a credential, so I have NOT sent it to any model.\n"
                  "I have kept it for the next thing the apply engine asks. To store it "
                  "permanently in the vault instead:\n"
                  "python jhw.py atspw <host> '<password>' <login-email>")
            return
        _handle(txt)
    except Exception:
        print("[bot] handler error:\n" + traceback.format_exc(), flush=True)
        _send("⚠ internal error — logged.")


def _chat_api(path: str, body=None) -> dict:
    """The site chat's own routes, with the worker token."""
    url, h = os.getenv("JHW_AUTOPILOT_API", "https://jobhw.org").rstrip("/") + "/api/electronic-chat/" + path, {"Authorization": "Bearer " + os.getenv("AUTOPILOT_TOKEN", "")}
    r = httpx.get(url, headers=h, timeout=60) if body is None else httpx.post(url, json=body, headers=h, timeout=60)
    r.raise_for_status()
    return r.json() or {}


def site_sync(api=None) -> int:
    """One round with jobhw.org: my lines and the open questions go there, his messages and answers come back. -> new messages of his. Raises when the site is away: nothing is lost then."""
    d, out, size = os.path.join(OUT, "site_out"), [], 0
    names = sorted(f for f in os.listdir(d) if f.endswith(".json"))[:20]
    for f in names:
        try:
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                raw = fh.read()
            if out and size + len(raw) > 9_000_000:
                break
            size += len(raw)
            out.append((f, json.loads(raw)))
        except (OSError, ValueError):
            out.append((f, {}))
    cur = _current()
    asks = [{"key": os.path.basename(p)[:-5], "item": str(q.get("item") or cur.get("item") or ""), "question": str(q.get("q") or ""), "options": q.get("options") or [],
             "job": str(q.get("job") or "%s at %s" % (cur.get("title", ""), cur.get("company", "")) if cur or q.get("job") else "")} for p, q in _asks() if q.get("q") and not q.get("later") and not q.get("expired")]
    done = list(_DONE)
    try:
        r = (api or _chat_api)("bot/sync", {"out": [x for _, x in out if x], "asks": asks, "done": done})
    except httpx.HTTPStatusError as e:
        if out and getattr(e.response, "status_code", 0) in (400, 413, 422):      # a line the site can not take must not stop the others for ever
            print("[bot] %d line(s) refused by the site (%d), dropped" % (len(out), e.response.status_code), flush=True)
            for f, _ in out:
                os.remove(os.path.join(d, f))
        raise
    for f, _ in out:
        try:
            os.remove(os.path.join(d, f))
        except OSError:
            pass
    del _DONE[:len(done)]
    for a in r.get("answers") or []:
        path = os.path.join(ASK_DIR, os.path.basename(str(a.get("key") or "")) + ".json")
        with _HANDLE:
            try:
                with open(path, encoding="utf-8") as fh:
                    q = json.load(fh)
                if not q.get("answered") and str(a.get("answer") or "").strip():         # first answer wins
                    q.update(answer=str(a["answer"]).strip(), answered=True, via="web", sent=True)
                    with open(path, "w", encoding="utf-8") as fh:
                        json.dump(q, fh)
                    print("[bot] answer from the site passed on (%s)" % a["key"], flush=True)
            except (OSError, ValueError) as e:
                print("[bot] answer from the site not written: %s" % type(e).__name__, flush=True)
    n = 0
    for m in r.get("in") or []:
        if m.get("id") not in _SEEN:
            _SEEN.add(m["id"])
            _TODO.put(m)
            n += 1
    return n


def site_one(m: dict, api=None) -> None:
    """One message he wrote on the site, handled like one from Telegram; the answer goes to the site. Always marked as done: a message that breaks something is not repeated for ever."""
    with _HANDLE:
        _CH.owner = str(m.get("owner") or "")
        try:
            here()
            if m.get("file"):
                f = (api or _chat_api)("bot/file/" + str(m["file"]))
                print("[bot] file from the site: %s -> %s" % (f["name"], on_file(f["name"], base64.b64decode(f["b64"]), str(m.get("text") or ""))), flush=True)
            elif str(m.get("text") or "").strip():
                on_text(str(m["text"]))
        except Exception as e:
            print("[bot] site message failed: %s: %s" % (type(e).__name__, str(e)[:120]), flush=True)
            _send("⚠ That did not work (%s). Please send it again." % type(e).__name__)
        finally:
            _CH.owner = ""
            _DONE.append(m.get("id"))


def site_worker() -> None:
    while True:
        site_one(_TODO.get())


def site_loop() -> None:
    os.makedirs(os.path.join(OUT, "site_out"), exist_ok=True)
    was = ""
    while True:
        try:
            site_sync()
            now = ""
        except Exception as e:
            now = type(e).__name__
        if now != was:                                 # said when it changes, never every three seconds
            print("[bot] the chat on jobhw.org: %s" % ("connected again" if not now else "not reachable (%s), my lines wait" % now), flush=True)
            was = now
        time.sleep(3 if not now else 15)


def _selftest() -> int:
    """Contracts for the Telegram side, provable with no Telegram and no models.

    Every case below is a line from the candidate's real 2026-08-16 transcript."""
    import tempfile
    global ASK_DIR, _VOL
    ASK_DIR = tempfile.mkdtemp()
    _VOL = os.path.join(ASK_DIR, "_volunteered.json")
    fails = []

    def check(n, c, extra=""):
        print(("  OK   " if c else "  FAIL ") + n + (f"   {extra}" if extra and not c else ""))
        if not c:
            fails.append(n)

    print("\n[1] the credential guard (the message that was chatted about)")
    check("his real generated password is recognised",
          _looks_secret("@Q4sD9igY!mzW5u@TNtv7Ib@U0fZP6icN3"))
    check("a labelled password line is recognised",
          _looks_secret("Password : hunter2"))
    check("'Passwort' (German) is recognised", _looks_secret("Passwort: abc"))
    check("an api key is recognised", _looks_secret("api_key sk-abc123"))
    check("'Use google sso' is NOT a credential", not _looks_secret("Use google sso"))
    check("a plain username is NOT a credential", not _looks_secret("Username : feranicus@s4biz.io"))
    check("ordinary chat is NOT a credential",
          not _looks_secret("what should I apply for next?"))
    check("a job URL is NOT a credential",
          not _looks_secret("https://accenture.wd103.myworkdayjobs.com/AccentureCareers"))
    print("\n[2] redaction never leaks the value")
    r = _redact("@Q4sD9igY!mzW5u")
    check("no original character survives", not any(c in r for c in "Q4sD9igY"), r)
    check("and it says it is redacted", "redacted" in r, r)

    print("\n[3] a volunteered line is matched by KIND, not by guesswork")
    _vol_add("Username : feranicus@s4biz.io")
    _vol_add("@Q4sD9igY!mzW5u@TNtv7Ib")
    got = _vol_take("Reply with its PASSWORD (or reset via 'Forgot your password?')")
    check("a password question takes the SECRET line",
          got and got["secret"] is True, str(got))
    got2 = _vol_take("Which e-mail do you use for this employer?")
    check("a non-secret question takes the PLAIN line",
          got2 and got2["secret"] is False and "feranicus" in got2["text"], str(got2))
    check("a consumed line is not handed out twice", _vol_take("password?") is None)

    print("\n[4] a stale volunteered line is never used")
    json.dump([{"text": "old", "ts": int(time.time()) - 4000, "secret": False, "used": False}],
              open(_VOL, "w"))
    check("older than 30 min is ignored", _vol_take("what is your city?") is None)

    print("\n[5] an ask answered in pieces reaches the engine")
    os.makedirs(ASK_DIR, exist_ok=True)
    qp = os.path.join(ASK_DIR, "1.json")
    json.dump({"q": "Reply with its PASSWORD", "ts": int(time.time()), "sent": True,
               "answered": False}, open(qp, "w"))
    sent = []
    global _send
    _real_send, _send = _send, lambda t: sent.append(t)
    try:
        consumed = _answer_ask("Use google sso")
        d = json.load(open(qp))
        check("the first reply is passed to the engine",
              consumed and d.get("answered") and d["answer"] == "Use google sso", str(d))
        check("and he is told the follow-up window is open",
              any("goes to the application" in x for x in sent), str(sent))
        check("the window is actually open now", time.time() - _LAST_ANSWER[0] < 5)
    finally:
        _send = _real_send

    print("\n" + "=" * 78)
    if fails:
        print(f"[X] {len(fails)} BOT CONTRACT(S) BROKEN: {fails}")
        return 1
    print("ALL BOT CONTRACTS HOLD")
    return 0


if __name__ == "__main__":
    import sys
    if "--logic" in sys.argv:
        sys.exit(_selftest())
    main()
