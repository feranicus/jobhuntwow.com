"""build_architecture_svg.py - docs/autopilot_architecture.svg (+ .png) for jobhw.org / Electronic.

Labels follow docs/onboarding/FACTS.md (the traced inventory); model names, budgets and limits are READ from the code. tests/test_architecture_docs.py stops a
release whose code has a part this drawing or FACTS.md does not know. Text is wrapped by MEASURING it with
the same DejaVu Sans font the renderer uses, and box heights are computed from the wrapped text, so nothing can
overflow or overlap. Re-run after FACTS.md changes:   python docs/build_architecture_svg.py
"""
import ast
import os
import re
import sys
import time
from xml.sax.saxutils import escape

from PIL import ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))


def model_roles() -> dict:
    """{role: model} READ from backend/app/llm.py. The diagram once kept showing a model weeks after the code had
    left it (22 Dec 2026), because the names were typed here a second time."""
    tree = ast.parse(open(os.path.join(HERE, "..", "backend", "app", "llm.py"), encoding="utf-8").read())
    node = next(n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "DEFAULT_MODELS")
    return ast.literal_eval(node)


def model_lines() -> list:
    by = {}
    for role, m in model_roles().items():
        by.setdefault(m, []).append(role)
    return ["%s: %s" % (m, ", ".join(r)) for m, r in by.items()]


def num(path: str, rx: str) -> str:
    """A NUMBER IS READ FROM THE CODE, never typed here (29 Dec 2026: the drawing said $34 a day while the code said $40). No match stops the build."""
    m = re.search(rx, open(os.path.join(HERE, "..", path), encoding="utf-8").read())
    if not m:
        raise SystemExit("build_architecture_svg: %s no longer has %s" % (path, rx))
    v = m.group(1)
    return v[:-3] if v.endswith(".00") else v


def usd(name: str) -> str:
    return "$" + num("backend/app/llm_meter.py", r'"%s", "([\d.]+)"' % name)


SEARCHES = "{:,}".format(int(num("backend/app/people_search.py", r'"JHW_PEOPLE_DAILY_SEARCHES", "(\d+)"')))
MAILS = "{:,}".format(int(num("backend/app/mailapply.py", r'"AUTOPILOT_EMAIL_DAY_MAX", "(\d+)"')))

FONT_DIR = "/usr/share/fonts/truetype/dejavu"
_F = {}


def font(size, bold=False):
    k = (size, bold)
    if k not in _F:
        name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        try:
            _F[k] = ImageFont.truetype(os.path.join(FONT_DIR, name), size)
        except OSError:                       # a machine without DejaVu: approximate, never crash
            _F[k] = None
    return _F[k]


def tw(s, size, bold=False):
    f = font(size, bold)
    return f.getlength(s) if f else len(s) * size * (0.64 if bold else 0.58)


def wrap(s, width, size, bold=False, indent=""):
    words, out, cur = s.split(" "), [], ""
    for w in words:
        t = (cur + " " + w) if cur else w
        if tw(t, size, bold) * 1.03 <= width or not cur:   # cairo draws ~1-2% wider than PIL measures
            cur = t
        else:
            out.append(cur)
            cur = indent + w
    if cur:
        out.append(cur)
    return out


FF = "DejaVu Sans, Arial, sans-serif"
INK, BODY, MUTED = "#1d2a3a", "#33475b", "#4a5d70"
RED = "#c0392b"
STY = {   # header, card fill, card stroke
    "host": ("#2b4a6f", "#f4f8fc", "#5b7ea6"),
    "green": ("#2b4a6f", "#eef7ee", "#3f8f4f"),
    "orange": ("#2b4a6f", "#fff6ea", "#d08a2c"),
    "red": ("#2b4a6f", "#fdf0ee", "#c0392b"),
    "violet": ("#7b3a98", "#f5ecfa", "#8e44ad"),
    "grey": ("#5d6d7e", "#f4f8fc", "#5b7ea6"),
    "blue": ("#2b4a6f", "#eaf3fb", "#2e7bbf"),
}
SVG = []


def T(x, y, s, size=11, bold=False, fill=BODY, anchor="start", italic=False):
    SVG.append("<text x='%.1f' y='%.1f' font-family='%s' font-size='%d' font-weight='%s'%s fill='%s' "
               "text-anchor='%s'>%s</text>" % (x, y, FF, size, "bold" if bold else "normal",
                                               " font-style='italic'" if italic else "", fill, anchor, escape(s)))


def R(x, y, w, h, fill, stroke=None, sw=1.5, rx=6, dash=None):
    SVG.append("<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' rx='%d' fill='%s'%s%s/>" % (
        x, y, w, h, rx, fill, (" stroke='%s' stroke-width='%.1f'" % (stroke, sw)) if stroke else "",
        (" stroke-dasharray='%s'" % dash) if dash else ""))


LH, TS = 15, 11          # body line height and size


def card_lines(w, lines):
    out = []
    for ln in lines:
        if ln.startswith("# "):            # a bold sub-heading inside a card
            out.extend(("B", s) for s in wrap(ln[2:], w - 30, TS, True))
        else:
            ind = "    " if ln[:2] in ("- ", "• ") or (ln[:1].isdigit() and ln[1:3] in (". ", " ")) else "  "
            out.extend(("N", s) for s in wrap(ln, w - 30, TS, False, ind))
    return out


def card_h(w, title, lines):
    tl = wrap(title, w - 30, 13, True)
    return 12 + len(tl) * 17 + 4 + len(card_lines(w, lines)) * LH + 8


def card(x, y, w, h, title, lines, sty="host"):
    _, fill, stroke = STY[sty]
    R(x, y, w, h, fill, stroke)
    cy = y + 12
    for t in wrap(title, w - 30, 13, True):
        cy += 17
        T(x + 9, cy - 3, t, 13, True, INK)
    cy += 4
    for kind, s in card_lines(w, lines):
        cy += LH
        T(x + 9, cy - 3, s, TS, kind == "B", INK if kind == "B" else BODY)


def panel(x, y, w, h, title, sub, sty="host"):
    head = STY[sty][0]
    R(x, y, w, h, "#ffffff", head, 2)
    subl = wrap(sub, w - 30, 11) if sub else []
    hh = 26 + 15 * len(subl) + 6
    R(x, y, w, hh, head)
    R(x, y + hh - 8, w, 8, head, rx=0)
    T(x + 10, y + 19, title, 14, True, "#ffffff")
    for i, s in enumerate(subl):
        T(x + 10, y + 35 + 15 * i, s, 11, False, "#dbe7f5")
    return hh


def head_h(w, sub):
    return 26 + 15 * len(wrap(sub, w - 30, 11)) + 6 if sub else 32


def stack(x, y, w, items, gap=8):
    """cards stacked vertically; returns (bottom, [(title, y, h)])"""
    pos = []
    for title, lines, sty in items:
        h = card_h(w, title, lines)
        card(x, y, w, h, title, lines, sty)
        pos.append((title, y, h))
        y += h + gap
    return y - gap, pos


def grid_row(x, y, colw, gap, items):
    h = max(card_h(colw, t, l) for t, l, s in items)
    out = []
    for i, (t, l, s) in enumerate(items):
        cx = x + i * (colw + gap)
        card(cx, y, colw, h, t, l, s)
        out.append((cx, y, colw, h))
    return y + h, out


def badge(x, y, n):
    SVG.append("<circle cx='%.1f' cy='%.1f' r='11' fill='%s'/>" % (x, y, RED))
    T(x, y + 4, str(n), 12, True, "#ffffff", "middle")


def arrow(pts, dashed=False, both=False):
    d = "M" + " L".join("%.1f,%.1f" % p for p in pts)
    SVG.append("<path d='%s' fill='none' stroke='%s' stroke-width='2'%s marker-end='url(#ah)'%s/>" % (
        d, RED, " stroke-dasharray='6,4'" if dashed else "", " marker-start='url(#ah_s)'" if both else ""))


# =====================================================================================================
W = 2640
LX, LW = 20, 350                     # left column
PX, PW = LX + LW + 60, 1560          # production / twin column
RX = PX + PW + 60                    # right column
RW = W - RX - 20
TOP = 92

# ---------------------------------------------------------------- THE BUSINESS PROCESS, the first thing a reader sees (29 Dec 2026, his words: "fetch, qualify, tailor, browser, apply, finish is now wrong because we changed it")
PROCESS = [   # (step, what happens, which AI, who decides, look)
    ("1 FIND", ["he searches in Job Scout, or the daily watch does it by itself: LinkedIn, own index, X-ray (watch.py)", "a new job enters with its real employer, not the job board (resolve.py)"],
     "Exa.ai for the X-ray, else no AI", "he presses Start, or switched the watch on", "host"),
    ("2 SORT OUT + SCORE", ["the same job twice is removed (samejob.py)", "his rules: languages he does not speak, France, low pay, roles he never wants (lowpay.py, lessons.py)", "then 2 yes votes qualify it, 2 no votes reject it (qualify.py)"],
     "Jev: same job? language needed? score. Then DeepSeek, Mistral, Nemotron, Kimi until two agree", "code counts the votes", "green"),
    ("3 TAILOR", ["finished papers of a similar job are used again (reuse.py); else models write from his baseline resume", "a card on the Pipeline"],
     "DeepSeek writes, a model of another vendor checks", "code refuses a bad draft", "green"),
    ("4 FIND THE COMPANY AND ITS PEOPLE", ["the company's website and mail address (employer_mail.py)", "VP or Head, HR, hiring manager (people_graph.py)", "a hidden employer behind an agency"],
     "Exa.ai web search through DigitalOcean; DeepSeek, Nemotron, Kimi read the results", "code: no proof, no mail", "violet"),
    ("5 EMAILS", ["up to 4 letters a job: jobs@ / info@ and three people, before any form is opened (mailrun.py)", "from the person's OWN mailbox: company Workspace, connected Gmail or Outlook, or the person presses Send (mailconnect.py)"],
     "no AI", "code asks may_mail before every letter", "orange"),
    ("6 LINKEDIN", ["people he knows there, and the three found people, each with a finished message (linkedin.py, network.py)"],
     "no AI", "HE presses Send on LinkedIn; no program writes there", "blue"),
    ("7 FORMS", ["the employer's own applicant system in a real Chrome, best score first; never a job board", "a site that blocks the server is opened through his home"],
     "his stored answers first, then Jev, Nemotron (sees the page), DeepSeek", "code presses Submit; salary and personal questions never by AI", "orange"),
    ("8 PROOF", ["APPLIED only when the site confirms it; CONFIRMED when the employer's mail arrives (confirm.py, mailmatch.py)", "one message per job on Telegram and in the chat on the site"],
     "no AI", "the employer's words", "green"),
    ("9 LEARN", ["an unfinished form: up to 3 repair rounds (fixplan.py)", "once a day: why he rejected jobs (whyno.py), what brought interviews (works.py)"],
     "three vendors propose a repair", "code; his answers are kept for every next job", "green"),
]


def process_band(y0):
    sub = "one job from left to right. Steps 2 and 3 are finished for ALL jobs before 4 and 5 start, and all emails go out before the first form is opened (his order, 27 Dec 2026)"
    w, g = W - 40, 22
    hh = head_h(w, sub)
    n = len(PROCESS)
    sw = (w - 24 - g * (n - 1)) / n
    cards = [(t, d + ["# AI: " + ai, "# Decides: " + who], sty) for t, d, ai, who, sty in PROCESS]
    sh = max(card_h(sw, t, d) for t, d, s in cards)
    side = ["Rejected in step 2: no papers, no mail, no form.", "No website proven in step 4: no mail; the form still goes, a search that was down is repeated a day later.",
            "The posting is gone: no form; if the job fits and its papers are ready, the company gets the letters.", "The posting names its own mail address: that letter IS the application, no form.",
            "LinkedIn and the home address: the main account and the named members (members.py). Every other user has steps 1, 2, 3, 7, 8 and the repair rounds of 9, and steps 4 and 5 after connecting a mailbox."]
    lines = [x for s in side for x in wrap("- " + s, w - 40, 11, False, "  ")]
    h = hh + 12 + sh + 14 + 15 * len(lines) + 10
    panel(20, y0, w, h, "THE BUSINESS PROCESS - what happens to one job", sub)
    for i, (t, d, sty) in enumerate(cards):
        x = 32 + i * (sw + g)
        card(x, y0 + hh + 12, sw, sh, t, d, sty)
        if i:
            arrow([(x - g + 2, y0 + hh + 12 + sh / 2), (x - 2, y0 + hh + 12 + sh / 2)])
    for i, s in enumerate(lines):
        T(34, y0 + hh + 12 + sh + 26 + 15 * i, s, 11, False, BODY)
    return y0 + h


# ---------------------------------------------------------------- left column
def left_column():
    y = TOP
    blocks = [
        ("EVGENY - the main account", "his account (autopilot.is_main): his stack, Telegram, home IP, logs", "host", [
            ("Browser -> jobhw.org", [
                "Job Scout: search, then 'Start Qualifying & Applying'",
                "Pause / Resume / Stop / Re-score / Skip",
                "live window + 21 log kinds (candidate.md is one)",
                "Restart worker / browser / everything",
                "route: auto / home / server (what sites see)"], "host"),
            ("Live browser (noVNC)", [
                "/novnc/live -> the twin's Chrome",
                "'Finish it myself', 'I submitted it', 'Give up', 'Stop waiting'"], "host"),
            ("Pipeline (CRM board)", [
                "11 stages: tailored, applied, hr_screen, tech, task, manager, final, offer, negotiation, signed, rejected",
                "drag-and-drop is optimistic and REVERTS on refusal"], "host"),
            ("Electronic chat (robot, every page)", [
                "ONE history on PC and phone (500 messages)",
                "skip / reject <job>, pause, resume, stop run BEFORE any model",
                "claim guard: never 'done' unless it ran",
                "tabs: Chat, Questions, Jobs, Profile"], "blue")]),
        ("MEMBERS", "named accounts with every feature, each with THEIR OWN mailbox and rules (members.py)", "blue", [
            ("nick@ and evgeny@s4biz.io", [
                "a private browser of the standby pool, letters from their own mailbox after a yes, home address, LinkedIn",
                "their messages: in the chat on the site, never on his Telegram"], "blue")]),
        ("OTHER USERS", "open self-signup + 6-digit email OTP on every login", "grey", [
            ("Onboarding Q&A with Electronic", [
                "38 questions, 22 required, 10 sensitive, 8 groups",
                "salary + self-declarations ARE asked ('Prefer not to say' allowed) - their own answer, never generated",
                "Start refused until complete: 409 profile_incomplete",
                "their candidate.md: download on Job Scout",
                "run on a standby slot; questions in the site chat, no Telegram",
                "Connections, My email: Gmail, Outlook or 'I send it myself' -> letters from their own mailbox"], "blue")]),
        ("TELEGRAM (his only)", "his phone <-> jhw-ap-bot on the twin", "host", [
            ("Talk to Electronic", [
                "engine questions from out/asks, rewritten in plain words (a model may rephrase, never answer)",
                "a file is an answer -> docstore",
                "next / skip / stop / pause, /password",
                "'never apply to French jobs' -> stored rule (rules.json)",
                "'reject <job>' -> worker/skip-by-text; says 'Skipped' only when it ran",
                "TICK NEEDED, READY FOR YOU, EMAILED (one per job, with every address), APPLIED",
                "everything said here also stands in the site chat"], "orange")]),
        ("HIS PC", "Windows; no Docker needed for the website", "grey", [
            ("python ship.py", ["the ONE command: live search test, tests, pull request, then GitHub", "Electronic ships with it when agent/ changed"], "host"),
            ("Tailscale exit node (home bridge)", ["sites that block the server see his home IP (route auto / home)"], "host")]),
    ]
    anchors = {}
    for title, sub, sty, cards in blocks:
        # measure first
        hh = head_h(LW, sub)
        inner = sum(card_h(LW - 24, t, l) for t, l, s in cards) + 8 * (len(cards) - 1)
        ph = hh + 12 + inner + 12
        panel(LX, y, LW, ph, title, sub, sty)
        _, pos = stack(LX + 12, y + hh + 12, LW - 24, cards)
        for t, cy, ch in pos:
            anchors[t] = (cy, ch)
        anchors[title] = (y, ph)
        y += ph + 16
    return y, anchors


# ---------------------------------------------------------------- production
def production():
    sub = ("shared Caddy :443 -> jhw-web (FastAPI + React 18/Vite; 1g, cap_drop ALL, uid 10001, no published port) "
           "+ ever-jobs sidecar (1g, read-only, pinned) - every route except 7 public ones answers 401 to a stranger - "
           "all state in SQLite under /data")
    hh = head_h(PW, sub)
    y0 = TOP
    cols, gap = 5, 10
    colw = (PW - 24 - gap * (cols - 1)) / cols
    x0 = PX + 12
    rows = [
        [("Control plane (autopilot.py)", [
            "Electronic's brain; autopilot.sqlite; lease 30 min = the checkpoint; 3 attempts",
            "# phase_for + claim, in order",
            "1 hand-offs he asked for jump the queue",
            "2 expired leases resume where they were",
            "3 SCREEN every queued job - nothing tailored or sent while any is unscored",
            "4 TAILOR every qualified job (Pipeline card + resume + cover); rejected get nothing",
            "5 LETTERS: every tailored job gets its emails before any form is opened (mailrun.py)",
            "6 FORMS, best score first; a site that ended at a captcha 3 times goes last",
            "a mail to the posting's own address = applied, no form; to jobs@/info@ = emailed",
            "7 IMPROVE up to 3 rounds (fixplan)",
            "states: queued, working, qualified, applied, rejected, hold, needs_human, failed"], "green"),
          ("Qualifier (qualify.py)", [
            "title veto + keyword gate (free, no model)",
            "samejob.check, his rules (lowpay.py, wanted.py, lessons.py) before any model",
            "one yes/no to Jev when the posting names a language he does not speak",
            "votes: Jev, deepseek, mistral; nemotron, then kimi only on a split",
            "2 yes win, 2 no reject - one model never decides alone",
            "bar 6 (5 for a technical title)",
            "why = two words on Job Scout; every vote on the job's screen"], "host"),
          ("Tailor (electronic.py + resume_consensus.py)", [
            "an AUTHOR drafts; an auditor of a DIFFERENT model AND vendor reviews",
            "reviewer: Nemotron 3.5 Super VL, 35 s; no review from it -> mistral-3-14B",
            "floors: resume 900, cover 700, top-5 500 chars of prose",
            "a revision that drops an employer or loses >20% is refused",
            "portfolio selected by arithmetic, labelled matched",
            "DOCX + PDF + run log: resume_<employer>_<role>[_N]",
            "his baseline resume leads (baseline.py); the letter opens with THEIR task (approach.py)",
            "last look: coverguard.py, firsthand.py, truth.py",
            "US job: + his US paragraph (usjob.py); wrong country corrected by him (countryfix.py)"], "host"),
          ("Worker API (Bearer token)", [
            "claim, heartbeat, report, qualify, tailor, attach, artifact, resolve, pause, requeue, confirm, kit, skip-by-text, learned",
            "his token only: logs, baseline, answers, home, pool/desired, pool/wiped, pool/restarted",
            "his token only, for the letters: email, email-people, people-search, people-cache, people-done, employer, mail-done",
            "gone: no job behind the link -> letters or rejected",
            "items scoped by _ap_scoped: a slot token sees only its leaseholder's",
            "report -> stop: stopped / handoff:gave_up / handoff:superseded / not_holder"], "green"),
          ("LLM proxy /v1 + the wallet", [
            "/v1/chat/completions, /v1/models, /v1/systemone (Jev)",
            "llm_meter gates BEFORE every call, 4 chokepoints",
            "%s/day for everything; per user %s/day" % (usd("JHW_DAILY_USD"), usd("JHW_USER_DAILY_USD")),
            "his account + the twin: %s/day" % usd("JHW_AUTOPILOT_DAILY_USD"),
            "web search for companies and people: its own purse, %s/day and %s searches" % (usd("JHW_PEOPLE_DAILY_USD"), SEARCHES),
            "a pool user's Electronic work: %s/day" % usd("JHW_ELECTRONIC_DAILY_USD"),
            "unknown tokens charged $0.01 (estimated)",
            "refusal = 429 + Retry-After; spend_watch vs DO balance"], "red")],
        [("Electronic chat (electronic_chat.py)", [
            "history per user (CHAT_CAP 500) - PC and phone see one conversation",
            "deterministic actions BEFORE any model: skip/reject <job>, pause, resume, stop",
            "CLAIM_RX rewrites a reply that claims an action that never ran",
            "one conversation, two windows: bot/sync hands his messages, files and answers to jhw-ap-bot and brings its lines back",
            "bot silent for 30 s -> the site answers by itself; a password is masked and goes to no model",
            "worker/ask + worker/answers: the engine's questions (web_ask); first answer, web or Telegram, wins"], "blue"),
          ("Learning store on DO (profiles.py)", [
            "profiles.sqlite: every user's answers + rules, owner-scoped",
            "sources: onboarding, web, telegram, form, learned",
            "worker/learned: push + pull (token-scoped)",
            "render_candidate_md -> slot kit; his candidate.md at ship (learned_sync, add-only)",
            "secrets refused; a model's value is never stored as the user's"], "blue"),
          ("Standby pool (pool.py)", [
            "2 slots, asleep until leased; then a waitlist",
            "derived tokens HMAC(master, 'worker:slotN')[:48]",
            "release: 600 s idle, 2 h when someone waits, logout / pause / stop",
            "a slot is charged to its leaseholder; never his tokens, Telegram, home IP, candidate.md, logs",
            "wipe is MEASURED before reuse"], "host"),
          ("Hand-off: 'Finish it myself'", [
            "request_handoff: one at a time; a second press is refused",
            "restores the saved state (snapshot.restore): URL, values, site cookies - else refills with Submit off",
            "waits max 15 min; ends on I submitted it, Give up, Stop waiting, skip, stopped search, another hand-off",
            "French veto runs again at hand-off",
            "TICK SESSION ('ticks' on Telegram, or Job Scout): every form parked at a captcha is filled again, submitted and held 4 min; he only ticks; he leaves -> the rest wait"], "orange"),
          ("Logs + restart (his account)", [
            "21 log kinds: 15 uploaded every 60 s, 6 computed here (llm, models, cost, alt_email, whyno, people)",
            "candidate = the candidate.md the twin uses now",
            "POST /api/autopilot/restart {worker|browser|all} -> ONE pending -> pool/desired -> host agent -> pool/restarted {id, ok, out}"], "host")],
        [("Frontend (React 18 + Vite)", [
            "11 pages + ElectronicChat, ProfileBanner",
            "phone: top bar, drawer, bottom tabs, 44px targets",
            "Pipeline board: own scroll area, 244px columns",
            "same-origin fetch only (CSP connect-src 'self')"], "host"),
          ("Pipeline + mail proof", [
            "tracker.py: one row per application; notes, attachments, mail",
            "gmail_read: gmail.readonly, 2 boxes; mailmatch floor 5, a tie stays unfiled",
            "Confirmed = the employer's mail filed; thank-you page only = Site only (amber)",
            "digest: daily with sends, weekly after a quiet week"], "host"),
          ("Observability + security", [
            "events.log -> promtail -> Loki -> Grafana",
            "alerts -> Telegram + email (ALERT_DELIVERY=0 on the twin)",
            "Perseus shield, HTTP layer only",
            "CSP script-src 'self', HSTS, spa_guard 404s probes",
            "admin console: unreadable = None, never 0"], "host"),
          ("noVNC proxy (novnc.py)", [
            "/novnc/live -> his 9090, slot N 9090+N",
            "on the twin's VPC address 10.114.0.3",
            "never on the public internet"], "host"),
          ("Job Scout (scout.py, scout_run.py)", [
            "a search is a RUN: 122 boards, 161 with a company; Stop / Continue",
            "boards sweep: 31,647 boards on 12 ATS, every 24 h",
            "ats_feed 6 h, Stapply 2 d, Israeli Tech Map 2 d, startup-db 7 d, careers JSON-LD",
            "ever-jobs live: 107 boards, 39 ATS, 15 other, 100 per board",
            "last 30 days only; a title in 32 forms"], "host")],
        [("Application by email (mailapply.py)", [
            "from the mailbox of the account itself, with this job's resume and cover letter; members.route decides the road",
            "mailconnect.py: Gmail and Outlook of any user, send only, %s mails a day; or 'I send it myself'" % num("backend/app/mailconnect.py", r'"JHW_CONNECTED_MAILS_DAY", "(\d+)"'),
            "up to 4 letters a job: jobs@/info@ or the posting's address, VP or Head, HR, manager",
            "%s mails in 24 h per mailbox (Google allows 2,000)" % MAILS,
            "never to a job board",
            "a guessed address that comes back gets the next pattern, three at most",
            "one letter a week to a person; the next one waits (late)"], "orange"),
          ("Letters queue (mailrun.py)", [
            "table mail_run in autopilot.sqlite; one job at a time, 15 s apart",
            "no form while a letter can still go out; Google's limit or the guess brake -> forms go on",
            "'Send all missing emails' (fill), 'Restart alt email', 'Send alt emails' on one job",
            "again(): a job without an address has one more turn with the web search"], "orange"),
          ("May this letter leave? (autopilot.may_mail)", [
            "asked before every letter: qualified NOW, his own rules, not rejected",
            "papers from an old CV are never mailed (rebuild.py)",
            "his own 'Finish it' stays his decision"], "red"),
          ("Web search: companies + people (people_search.py)", [
            "Exa.ai through DigitalOcean's web_search tool: $10 per 1,000 searches",
            "kind site: the company's website, when code alone can not prove it",
            "kind search / confirm: the three people, and a second vendor as proof",
            "three models take turns, their order is measured",
            "the same company, country and field is remembered 30 days",
            "refused -> a try every 30 min, the general mail still goes"], "violet"),
          ("LinkedIn: who can open the door (linkedin.py + network.py)", [
            "his contacts from LinkedIn's own export; the proven people with their profile link",
            "a finished personal message per person; HE presses Send",
            "one person is asked once in 21 days; a follow-up after 6 days",
            "'Find them on LinkedIn': the people only, no mail"], "blue")],
    ]
    # measure
    hs = [max(card_h(colw, t, l) for t, l, s in r) for r in rows]
    outcome = ("then IMPROVE (fixplan, up to 3 rounds; his answers first, then the 3-vendor panel)  |  outcomes: APPLIED only on the site's confirmation | needs_human "
               "(filled to Review) | stuck 240 s without progress | human check held 300 s -> TICK NEEDED | board only | site blocked -> home bridge | "
               "no longer online -> letters or rejected | skipped / paused by him | failed attempt -> retried (max 3)")
    out_l = wrap(outcome, PW - 24 - 30, 10)
    graph_h = 42 + 62 + 66 + 40 + 14 * len(out_l) + 30
    ph = hh + 12 + sum(hs) + 10 * (len(rows) - 1) + 12 + graph_h + 12
    panel(PX, y0, PW, ph, "PRODUCTION DROPLET 64.225.108.200 - jobhw.org (website + Electronic's control plane)", sub)
    y = y0 + hh + 12
    rects = []
    for r in rows:
        y2, rr = grid_row(x0, y, colw, gap, r)
        rects.append(rr)
        y = y2 + 10
    # ---- the graph strip
    gy = y + 2
    gw = PW - 24
    R(x0, gy, gw, graph_h, "#fafcff", "#b8c6d6", 1.5, dash="6,4")
    T(x0 + 12, gy + 22, "HOW THE WORKER RUNS STEPS 2 TO 9 - LangGraph on the twin (SqliteSaver checkpoint), every decision made here on jobhw.org",
      13, True, "#2b4a6f")
    nodes = [("fetch", "posting text; gone? WAF page -> home bridge"), ("qualify", "jobhw.org decides; models advise"),
             ("tailor", "his documents + Pipeline card"),
             ("letters", "company, people, emails, LinkedIn texts"), ("browser_ok", "Chrome answers CDP?"),
             ("apply", "engine under watchdogs"), ("finish", "report, proof, Telegram if APPLIED")]
    nw, ng = 178, 34
    tot = len(nodes) * nw + (len(nodes) - 1) * ng
    nx = x0 + (gw - tot) / 2
    ny = gy + 42
    centers = []
    for i, (n, d) in enumerate(nodes):
        xx = nx + i * (nw + ng)
        sty = "orange" if n == "apply" else "violet" if n == "letters" else "green"
        R(xx, ny, nw, 62, STY[sty][1], STY[sty][2], 1.5)
        T(xx + nw / 2, ny + 22, n, 14, True, INK, "middle")
        for j, s in enumerate(wrap(d, nw - 14, 10)):
            T(xx + nw / 2, ny + 40 + 13 * j, s, 10, False, BODY, "middle")
        centers.append(xx)
        if i:
            arrow([(xx - ng + 2, ny + 31), (xx - 2, ny + 31)])
    # reset loop apply -> browser_ok
    ax, bx = centers[5] + nw / 2, centers[4] + nw / 2
    SVG.append("<path d='M%.1f,%.1f C%.1f,%.1f %.1f,%.1f %.1f,%.1f' fill='none' stroke='#d08a2c' stroke-width='2' "
               "stroke-dasharray='5,4' marker-end='url(#ah)'/>" % (ax, ny + 62, ax, ny + 100, bx, ny + 100, bx, ny + 66))
    T((ax + bx) / 2, ny + 112, "reset_browser (stalled -> retry once)", 11, False, "#b0651a", "middle")
    # phase lanes
    py = ny + 128
    lanes = [("SCREEN (every job first)", "fetch + qualify, then parked as 'qualified'", 0, 1),
             ("TAILOR-ALL", "papers + card, parked", 2, 2),
             ("LETTERS-ALL", "own graph, no browser", 3, 3),
             ("FORMS (best score first)", "browser_ok -> apply -> finish, only when no letter can still go out", 4, 6)]
    for name, d, a, b in lanes:
        xa, xb = centers[a], centers[b] + nw
        R(xa, py, xb - xa, 38, "#e8f0f9", "#9fb4cc", 1, rx=4)
        T(xa + 8, py + 15, name, 11, True, "#2b4a6f")
        T(xa + 8, py + 30, d, 10, False, "#2b4a6f")
    for i, s_ in enumerate(out_l):
        T(x0 + 12, py + 58 + 14 * i, s_, 10, False, BODY)
    T(x0 + 12, py + 58 + 14 * len(out_l) + 4, "LangGraph RetryPolicy on the network nodes: a crashed job resumes at its node; a dead worker's job resumes at the lease (30 min).", 10, True, INK)
    return y0 + ph, rects, (x0, colw, gap)


# ---------------------------------------------------------------- right column
def right_column():
    y = TOP
    blocks = [
        ("DIGITALOCEAN SERVERLESS INFERENCE", "OpenAI-compatible; every call through jobhw.org's metered /v1", "violet", [
            ("Models by role (llm.py) - separate vendors, no shared failure domain", model_lines() + [
                "openai-gpt-oss-120b: release auditor, resume consensus",
                "web_search + web_fetch: DigitalOcean's own tools, used by the search roles",
                "retired, kept as DATA: deepseek-3.2, gemma-4-31B-it, llama-4-maverick",
                "release panel: 2 soldiers (deepseek, mistral) + 2 auditors (gpt-oss, kimi); halts a green gate only on >= 2 dissent incl. >= 1 NO-GO"], "violet"),
            ("FORM AGENT - NVIDIA Nemotron 3.5 Super VL (role form)", [
                "one screenshot with numbered marks -> one short plan for every field still open; code executes it",
                "never submits, never opens a link, never writes a salary or a self-declaration; his own answer beats its answer",
                "measured 23 Dec 2026: ~240 output tokens = about 2 s; 2,000+ = 10-13 s, so answers are capped",
                "falls back to deepseek-v4.1-flash-1214 (native vision)"], "violet"),
            ("JEV - TypeSafe System One (typesafe-jev-1.13.0)", [
                "POST /v1/systemone: typed answers (yes/no, choice, score) with calibrated confidence - never text",
                "abstains below confidence 0.6; timeout 8 s",
                "breaker: 401 / 402 / 403 / 404 -> paused 3600 s (evt=jev_refused)",
                "$0.042 per million input tokens, output free",
                "his JEV_API_KEY (asked once by ship.py); no key = OFF",
                "# used for",
                "- is this the same job? (samejob.py)",
                "- does the job need a language he does not speak? (qualify.py)",
                "- one vote on the score (qualify.py)",
                "- which stored answer fits this form question (intents.py)",
                "- where values go on the form (PlayJev), the next step on it (jevstep.py)"], "violet")]),
        ("EXA.AI - WEB SEARCH", "called as the web_search tool of DigitalOcean, with the same key and one bill", "violet", [
            ("What it finds", [
                "the company's own website, and the employer behind an agency (employer_mail.py)",
                "the VP or Head, the HR lead, the hiring manager (people_graph.py)",
                "it returns whole pages and profiles; CODE reads them and decides what is proven",
                "$0.01 a search, %s a day; without an answer nobody is written to" % SEARCHES], "violet")]),
        ("LINKEDIN", "read by the search engine and by him; no program signs in to write", "blue", [
            ("People", [
                "his contacts: the export he uploads", "messages: written here, sent by him"], "blue")]),
        ("THE INTERNET", "where the jobs are, and the mailboxes", "grey", [
            ("Job data + Gmail", [
                "storesignalhq boards, job-board-aggregator, Stapply, Israeli Tech Map, startup-db, ever-co/jobs (7 credited sources)",
                "Gmail (send) and Outlook (Mail.Send): the letters, from the account's own mailbox",
                "Gmail (readonly): the employers' answers; nick@ and evgeny@ after their yes"], "host"),
            ("Employer ATS (applied ON)", [
                "Workday, Greenhouse, Ashby, Lever, iCIMS, Rippling, BambooHR, Breezy, Personio, Phenom, LinkedIn Easy Apply ...",
                "schema-first: Greenhouse API, Ashby GraphQL, Rippling, Lever baseTemplate",
                "seen through his home IP when the server's address is blocked"], "green"),
            ("Job boards (NEVER applied on)", [
                "Jobicy, Himalayas, WTTJ, Indeed sign-in ... -> board_redirect stops the run",
                "the employer's own posting: our ATS index, then a DuckDuckGo X-ray (company + whole title on the page) - else Board only"], "red")]),
        ("CI - .github/workflows (3)", "GitHub builds and deploys; the PC deploys nothing", "grey", [
            ("Workflows", [
                "ci.yml quality-and-secrets: python ship.py --test in Dockerfile.ci, no secrets, --network none, read-only checkout",
                "pipeline.yml: gate + build -> scan + signature -> twin + reboot -> the owner's yes -> production (goes back by itself)",
                "ship.py on the PC opens the pull request and follows; it deploys nothing (--direct = emergency)",
                "codeql.yml: code scanning after each release and weekly"], "host")]),
    ]
    anchors = {}
    for title, sub, sty, cards in blocks:
        hh = head_h(RW, sub)
        inner = sum(card_h(RW - 24, t, l) for t, l, s in cards) + 8 * (len(cards) - 1)
        ph = hh + 12 + inner + 12
        panel(RX, y, RW, ph, title, sub, sty)
        _, pos = stack(RX + 12, y + hh + 12, RW - 24, cards)
        for t, cy, ch in pos:
            anchors[t] = (cy, ch)
        anchors[title] = (y, ph)
        y += ph + 16
    return y, anchors


# ---------------------------------------------------------------- twin
def twin(y0):
    sub = ("compose project jhw-autopilot, /opt/jhw-autopilot - 9 services: browser, stagehand, worker, bot always; "
           "tailscale (profile home); 2 slots x (browser + worker) (profile pool) - 4 GB swap")
    hh = head_h(PW, sub)
    x0, gap = PX + 12, 10
    cw = [330, 430, 380, PW - 24 - 330 - 430 - 380 - 3 * gap]
    xs = [x0]
    for w in cw[:-1]:
        xs.append(xs[-1] + w + gap)
    colA = [("jhw-ap-worker (autopilot_worker.py, 768m)", [
                "first every pass: learn_sync (push + pull), then claim",
                "LangGraph per job; idle poll 10 s; outage back-off max 60 s",
                "a letters job (phase mail) runs without the form graph and the browser: letters() -> employer_mail.py -> people_graph.py",
                "gone.py: is the job still there? asked at fetch and right before the form",
                "watchdogs: no progress 240 s, silence 420 s, human check held 300 s, loop 600 s",
                "web_ask: relays open questions to the site every 5 s",
                "board_redirect: never signs in to a board",
                "uploads 15 log kinds every 60 s",
                "init: true; force-recreated every deploy (code is bind-mounted)"], "green"),
            ("jhw-ap-bot (jhw_bot.py, 256m)", ["the ONE Telegram poller; the same rules for Telegram and the site chat (on_text)", "site_loop: bot/sync with jobhw.org every 3 s"], "orange"),
            ("jhw-ap-tailscale (profile home)", [
                "tailscale v1.104.7: exit node = his PC, proxy :1055",
                "on only when autopilot.env has TS_AUTHKEY",
                "route home -> Chrome relaunched with --proxy-server"], "host")]
    colB = [("Apply engine (agent.py -> drivers), routing order", [
                "1 resume tab (a continuation on the open form) -> llm_driver",
                "2 LinkedIn Easy Apply  3 GE Vernova Workday  4 Greenhouse (from 2 recordings)  5 Ashby  6 iCIMS  7 Workday",
                "8 schema-first ATS (Greenhouse API, Ashby GraphQL, Rippling, Lever) -> llm_driver + formschema",
                "9 anything else -> llm_driver (Stagehand only if JHW_STAGEHAND=1, default off)"], "orange"),
            ("Answer ladder, per page (llm_driver.run), IN ORDER", [
                "0 KNOWN ANSWERS (known.py): candidate.md in any wording, no model, ~1 ms - every ladder, radio groups, and the one door to his phone (ask.py)",
                "web components: every reader crosses shadow roots (deepdom.py) - SmartRecruiters' whole form",
                "1 schema prefill (formschema): the ATS's own form; deterministic fields from his facts, the rest in ONE batched call; self-declarations never in the prompt",
                "2 intents: Jev routes each required question to one of HIS stored answers; code types it",
                "3 PlayJev: Jev places values, Playwright fills and reads back",
                "4 ladder per field: US presence -> place -> salary -> languages -> recorded -> learned -> start date -> written facts -> profile; closed lists: rule -> 3-LLM panel -> the human",
                "5 FORM AGENT (formagent.py): two or more fields still open -> Nemotron 3.5 Super VL plans the page in one look",
                "6 jev-step: Jev picks the next action",
                "7 text model jhw-driver -> driver2 -> driver3 (via /v1) only when Jev abstains",
                "8 ANSWER BOOK (answerbook.py): an open question is answered from candidate.md + portfolio + LinkedIn + cover letter",
                "his phone: only a fact nobody wrote down, or a code. Page trouble is parked, never asked",
                "Submit only on a recognised button; the SITE's words decide (confirm.py)",
                "salary, gender, race, veteran, disability, visa: never a model (choose.SENSITIVE)"], "orange")]
    colC = [("Standing rules (standing.py - ONE home)", [
                "French veto: requires French, written in French, or a French title (F/H, H/F, Chef de projet, Confirme) - at qualify AND at hand-off",
                "rules typed on Telegram -> out/rules.json -> the veto",
                "start date = today + notice period: 2 weeks 14, 1 month 30, 3 months 90, immediately 7, none 30 - in the field's format",
                "salary: one home = candidate.md, never learned; 'base salary ..., plus bonus' only where the form has room"], "red"),
            ("Learning loop (memory.sqlite + learnsync)", [
                "stored only when source = human or site-confirmed; a model's value = model:<via>",
                "push every 60 s -> profiles.sqlite on DO; pull -> memory (source server) + rules.json",
                "one junk rule, four doors: widget words, start dates, salaries, ID numbers, questions back"], "blue"),
            ("Search for people (people_graph.py, a second LangGraph)", [
                "remembered -> own_pages -> web -> prove -> (again, 3 rounds) -> classic -> address",
                "own_pages: the posting and the company's site, free; web: one question per person, through jobhw.org",
                "a model is not a proof: the page, the profile in the results or a second vendor must say it",
                "classic: Brave, only with a key; RetryPolicy on every step"], "violet"),
            ("Proof of a submission (confirm.py)", [
                "APPLIED only on the site's own words or an id it minted",
                "postmortem: a saved thank-you page moves the card (pass time-boxed to 20 s)",
                "live tabs re-read every 20 s: he finished it -> APPLIED",
                "green Confirmed only when the employer's mail is filed on jobhw.org"], "green")]
    colD = [("jhw-ap-browser (1536m)", [
                "Google Chrome in Xvfb, CDP 127.0.0.1:9222 (shared netns)",
                "noVNC :9090 on 127.0.0.1 + VPC only",
                "snapshot on stop: URL, values, site cookies (chmod 600)"], "host"),
            ("jhw-ap-stagehand (:8081, 768m)", [
                "PlayJev sidecar: @filed/playjev 0.1.0",
                "Stagehand's agent off by default"], "host"),
            ("Standby slots 1 + 2 (profile pool)", [
                "browser 1024m + worker 512m each; noVNC 9091 / 9092",
                "JHW_SLOT: no Telegram, no home IP, no log upload",
                "kit = the leaseholder's candidate.md; another owner -> the worker exits"], "grey"),
            ("Stop signals the worker obeys", [
                "report -> stop: stopped, handoff:gave_up, handoff:superseded, not_holder",
                "Telegram next / skip / pause -> out/autopilot.control",
                "Pause on the page reaches the engine at its next report"], "orange")]
    cols = [colA, colB, colC, colD]
    hs = [sum(card_h(cw[i], t, l) for t, l, s in c) + 8 * (len(c) - 1) for i, c in enumerate(cols)]
    toph = max(hs)
    bottom = [("Shared volume ./out (the hand-offs, all files)", [
                "asks/*.json (one open question at a time) - rules.json - memory.sqlite - autopilot_graph.sqlite - snapshots (600) - route/chrome_proxy - logs/*.log - ats_accounts.json (600)"], "host"),
              ("Host systemd", [
                "jhw-ap-watchdog every 60 s: hung Chrome -> browser, then worker + stagehand; repairs an interrupted recreate",
                "jhw-ap-pool every 30 s (pool_agent.py): start leased slots, wipe released ones (measured), restart executor - each id once, never the slots, never --remove-orphans",
                "jhw-ap-build: the image build, detached per deploy"], "host")]
    bw = (PW - 24 - gap) / 2
    bh = max(card_h(bw, t, l) for t, l, s in bottom)
    ph = hh + 12 + toph + 10 + bh + 12
    panel(PX, y0, PW, ph, "STAGING TWIN 165.245.244.174 - Electronic's 24/7 runtime", sub)
    y = y0 + hh + 12
    anchors = {}
    for i, c in enumerate(cols):
        _, pos = stack(xs[i], y, cw[i], c)
        for t, cy, ch in pos:
            anchors[t] = (xs[i], cy, cw[i], ch)
    by = y + toph + 10
    for i, (t, l, s) in enumerate(bottom):
        card(x0 + i * (bw + gap), by, bw, bh, t, l, s)
    return y0 + ph, anchors


# ---------------------------------------------------------------- release
def release(y0):
    steps = [("1 TESTS", "on his PC: real people search, every suite, ruff, authz: every non-public route 401"),
             ("2 PREP", "learned answers -> candidate.md; Jev / Tailscale keys"),
             ("3 PULL REQUEST", "ship/ branch -> gate quality-and-secrets -> merge"),
             ("4 BUILD + SIGN", "GitHub builds jhw-web ONCE, SBOM + signature, GHCR"),
             ("5 SCAN", "Trivy: a CRITICAL stops it; the signature is checked"),
             ("6 WEBSITE GATE", "twin lock; 29 checks, REBOOT, 29 again = 61 + the 4-model panel"),
             ("7 ELECTRONIC GATE", "agent/ changed: his PC deploys it to the twin; 16 checks, reboot, again"),
             ("8 THE OWNER'S YES", "environment production; an old yes deploys nothing"),
             ("9 PRODUCTION", "backup, pull the SAME image, check; goes back by itself"),
             ("10 AFTERCARE", "git tag, every page, CVE count, one real people search")]
    w = PW + 60 + RW
    rsub = "the website is never compiled on a server (Electronic's image is built on the twin); production gets the image that passed on the twin, after the owner's yes"
    hh = head_h(w, rsub)
    n = len(steps)
    g = 26
    sw = (w - 24 - g * (n - 1)) / n
    sh = max(card_h(sw, t, [d]) for t, d in steps)
    ph = hh + 12 + sh + 14
    panel(PX, y0, w, ph, "RELEASE - python ship.py (one command)", rsub)
    for i, (t, d) in enumerate(steps):
        x = PX + 12 + i * (sw + g)
        card(x, y0 + hh + 12, sw, sh, t, [d], "green" if "GATE" in t else "host")
        if i:
            arrow([(x - g + 3, y0 + hh + 12 + sh / 2), (x - 3, y0 + hh + 12 + sh / 2)])
    return y0 + ph


def flow_legend(x, y, w):
    items = ["1 He searches and presses Start (or tells the chat / Telegram).",
             "2 The twin's worker claims one job at a time over the Worker API; every decision is made on jobhw.org.",
             "3 Every model call goes through jobhw.org's metered /v1 - the wallet gates it before it is made.",
             "4 After the letters, the engine applies on the EMPLOYER's ATS in a real Chrome; never on a job board.",
             "5 Only a question his file does not answer reaches Telegram (his) or the site chat (everyone).",
             "6 He watches or finishes a job in the live browser (noVNC, VPC only).",
             "7 Sites that block the server see his home IP through Tailscale.",
             "8 Job feeds and the employers' replies (Gmail, readonly) flow in.",
             "9 Companies and people are searched with Exa.ai; the letters leave from the account's own mailbox."]
    lines = []
    for s in items:
        lines.extend(wrap(s, w - 40, 11, False, "    "))
    h = 34 + 15 * len(lines) + 10
    R(x, y, w, h, "#ffffff", "#5d6d7e", 1.5)
    T(x + 12, y + 24, "FLOW", 14, True, "#2b4a6f")
    for i, s in enumerate(lines):
        T(x + 12, y + 46 + 15 * i, s, 11, False, INK if s[:1].isdigit() else BODY)
    return y + h


def build():
    global SVG, TOP
    SVG = []
    TOP = process_band(92) + 24
    lb, la = left_column()
    pb, prow, (x0, colw, cgap) = production()
    rb, ra = right_column()
    ty = max(pb, 0) + 70
    tb, tw_ = twin(ty)
    fb = flow_legend(LX, lb, LW)
    rely = max(tb, rb) + 26
    relb = release(rely)
    H = max(relb, fb) + 70

    # --------------------------------------------- arrows (all in gutters)
    gl1, gl2, gl3 = LX + LW + 14, LX + LW + 30, LX + LW + 46      # left gutter lanes
    gr1, gr2 = PX + PW + 18, PX + PW + 40                          # right gutter lanes
    # 1 browser -> production
    by, bh = la["Browser -> jobhw.org"]
    arrow([(LX + LW, by + 30), (PX, by + 30)])
    badge(gl2, by + 30, 1)
    # 6 live browser -> production (noVNC proxy) ... -> twin browser (vertical drop at the noVNC card column)
    ly, lh = la["Live browser (noVNC)"]
    arrow([(LX + LW, ly + 24), (PX, ly + 24)], dashed=True)
    badge(gl2, ly + 24, 6)
    nvx, nvy, nvw, nvh = prow[2][3]
    bx, byy, bww, bhh = tw_["jhw-ap-browser (1536m)"]
    xv = PX + PW - 140
    arrow([(xv, pb), (xv, ty)], dashed=True)
    badge(xv, (pb + ty) / 2, 6)
    T(xv - 16, (pb + ty) / 2 + 4, "noVNC proxy -> twin VPC 10.114.0.3:9090", 11, True, "#7b241c", "end")
    # 2 worker API: production bottom -> twin top above the worker
    wx, wy, ww, wh = tw_["jhw-ap-worker (autopilot_worker.py, 768m)"]
    xw = wx + 60
    arrow([(xw, ty), (xw, pb)], both=True)
    badge(xw, (pb + ty) / 2, 2)
    T(xw + 18, (pb + ty) / 2 + 4, "Worker API (Bearer token): claim / report / qualify / tailor / email / people-search / learned / ask / kit / skip-by-text", 11, True, "#7b241c")
    # 3 LLM proxy -> DO
    lx_, ly_, lw_, lh_ = prow[0][4]
    do_y, do_h = ra["DIGITALOCEAN SERVERLESS INFERENCE"]
    yy = ly_ + lh_ / 2
    arrow([(lx_ + lw_, yy), (RX, yy)])
    badge(gr2, yy, 3)
    # 9 web search -> Exa
    sx, sy, sw_, sh_ = prow[3][3]
    xy, xh = ra["EXA.AI - WEB SEARCH"]
    y9 = sy + sh_ - 24
    arrow([(sx + sw_ / 2, sy + sh_), (sx + sw_ / 2, sy + sh_ + 5), (gr1 + 10, sy + sh_ + 5), (gr1 + 10, xy + 60), (RX, xy + 60)], dashed=True, both=True)
    badge(gr1 + 10, (sy + xy) / 2, 9)
    # 8 Job Scout / mail <- internet feeds + Gmail
    jx, jy, jw, jh = prow[2][4]
    dy, dh = ra["Job data + Gmail"]
    y8 = jy + jh / 2
    arrow([(RX + 12, dy + dh / 2), (gr1, dy + dh / 2), (gr1, y8), (jx + jw, y8)])
    badge(gr1, (dy + dh / 2 + y8) / 2 if abs(dy + dh / 2 - y8) > 40 else min(dy + dh / 2, y8) - 18, 8)
    # 4 engine -> employer ATS
    ex, ey, ew, eh = tw_["jhw-ap-browser (1536m)"]
    ay, ah_ = ra["Employer ATS (applied ON)"]
    y4 = ey + 30
    arrow([(PX + PW, y4), (gr2, y4), (gr2, ay + ah_ / 2), (RX + 12, ay + ah_ / 2)])
    badge(gr2, (y4 + ay + ah_ / 2) / 2, 4)
    # 5 Telegram <-> bot
    tgy, tgh = la["Talk to Electronic"]
    bx2, by2, bw2, bh2 = tw_["jhw-ap-bot (jhw_bot.py, 256m)"]
    arrow([(LX + LW, tgy + 30), (gl3, tgy + 30), (gl3, by2 + bh2 / 2), (PX + 12, by2 + bh2 / 2)], dashed=True, both=True)
    badge(gl3, tgy + 70, 5)
    # 7 tailscale -> his PC
    tsx, tsy, tsw, tsh = tw_["jhw-ap-tailscale (profile home)"]
    py_, ph_ = la["Tailscale exit node (home bridge)"]
    arrow([(PX + 12, tsy + tsh / 2), (gl1, tsy + tsh / 2), (gl1, py_ + ph_ / 2), (LX + LW, py_ + ph_ / 2)], dashed=True)
    badge(gl1, tsy + tsh / 2 - 26, 7)

    title = "jobhw.org - ELECTRONIC: THE 24/7 JOB-APPLICATION AGENT (code name: autopilot)"
    subt = ("As built, @DATE@ (docs/onboarding/FACTS.md + the code) - website and control plane on the production droplet, "
            "Electronic's browsers on the staging twin, five LLM vendors, Jev and Exa.ai web search through DigitalOcean Serverless Inference")
    rules = ("Rules that hold everywhere: models advise, code decides every side effect | APPLIED only on the site's confirmation; Confirmed needs the employer's email | "
             "salary and self-declarations only from the user's own answer | never apply on a job board | a reply never claims an action that did not run | "
             "secrets never in git, a log or argv - the repo is PUBLIC | one home per value")
    head = ["<svg xmlns='http://www.w3.org/2000/svg' width='%d' height='%d' viewBox='0 0 %d %d' role='img' aria-labelledby='t d'>" % (W, H, W, H),
            "<title id='t'>jobhw.org and Electronic, the 24/7 application agent: architecture</title>",
            "<desc id='d'>Website and control plane on production, agent and browser on the twin, clients, outside systems, and the release road. Every label is text, taken from docs/onboarding/FACTS.md.</desc>",
            "<defs><marker id='ah' markerWidth='10' markerHeight='8' refX='9' refY='4' orient='auto'><path d='M0,0 L10,4 L0,8 z' fill='%s'/></marker>"
            "<marker id='ah_s' markerWidth='10' markerHeight='8' refX='1' refY='4' orient='auto'><path d='M10,0 L0,4 L10,8 z' fill='%s'/></marker>"
            "<pattern id='grid' width='20' height='20' patternUnits='userSpaceOnUse'><path d='M 20 0 L 0 0 0 20' fill='none' stroke='#eef2f6' stroke-width='1'/></pattern></defs>" % (RED, RED),
            "<rect width='%d' height='%d' fill='#ffffff'/><rect width='%d' height='%d' fill='url(#grid)'/>" % (W, H, W, H)]
    tail = []
    global_svg = SVG
    SVG = tail
    T(W / 2, 42, title, 28, True, INK, "middle")
    T(W / 2, 68, subt, 13, False, MUTED, "middle")
    for i, s in enumerate(wrap(rules, W - 80, 12)):
        T(W / 2, H - 38 + 16 * i, s, 12, False, MUTED, "middle")
    return "\n".join(head + tail + global_svg + ["</svg>"])


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "autopilot_architecture.svg")
    svg = build()
    # CHANGED OR NOT, decided by the content without its date: the 3-day check (scheduled) reads this one word
    try:
        old = open(out, encoding="utf-8").read()
    except OSError:
        old = ""
    if re.sub(r"As built, \d{4}-\d\d-\d\d", "As built, @DATE@", old) == svg:
        print("UNCHANGED", out)
        sys.exit(0)
    svg = svg.replace("@DATE@", time.strftime("%Y-%m-%d"))
    print("CHANGED", out)
    open(out, "w", encoding="utf-8", newline="\n").write(svg)
    try:
        import cairosvg
        cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=out[:-4] + ".png")
        print("wrote", out, "and", out[:-4] + ".png")
    except Exception as e:
        print("wrote", out, "(png not rendered: %s)" % type(e).__name__)
