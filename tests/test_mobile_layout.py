"""The cabinet's GUI contracts of 2026-12-14 (his screenshots):
  1. the Pipeline board scrolls inside ITSELF - its horizontal scrollbar was at the very bottom of the
     page, so stages past 'Hiring manager' were out of reach;
  2. on a phone the cabinet is an app: top bar + drawer + bottom tabs, no sideways page scroll;
  3. the Dashboard shows MEASURED connections - WhatsApp said 'connected' (we never had it), Telegram
     said 'not set' while his bot answered him daily, Qwen was advertised and no longer used;
  4. the agent is called Electronic in the interface, never 'Autopilot' (a Microsoft product)."""
import os, re, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TMP = tempfile.mkdtemp()
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "ALERTS_ENABLED": "0", "AUTOPILOT_USERS": "him@example.org",
                   "DO_INFERENCE_KEY": "test-placeholder-not-a-key"})
os.environ.setdefault("SESSION_SECRET", "test-secret-not-used-in-prod")
sys.path.insert(0, os.path.join(ROOT, "backend"))

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   " + str(d)[:160]) if d != "" else ""))
    if not c:
        FAILS.append(m)


def src(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


def strip_comments(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    s = re.sub(r"\{/\*.*?\*/\}", "", s, flags=re.S)
    return "\n".join(l for l in s.splitlines() if not l.strip().startswith("//"))


css = strip_comments(src("frontend", "src", "styles.css"))
pipe = strip_comments(src("frontend", "src", "pages", "Pipeline.jsx"))
app_jsx = strip_comments(src("frontend", "src", "App.jsx"))
side = strip_comments(src("frontend", "src", "components", "Sidebar.jsx"))


def desktop_only(text):
    """The stylesheet with every @media block removed - what a desktop browser applies."""
    out, i = [], 0
    while True:
        j = text.find("@media", i)
        if j < 0:
            out.append(text[i:]); return "".join(out)
        out.append(text[i:j])
        k = text.index("{", j); depth = 1; k += 1
        while depth:
            depth += {"{": 1, "}": -1}.get(text[k], 0); k += 1
        i = k


DESK = desktop_only(css)


def rule(sel, text=None):
    """Every declaration block whose selector list contains SEL (a selector may have several rules)."""
    text = css if text is None else text
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        sels = [x.strip() for x in m.group(1).split(",")]
        if sel in sels:
            out.append(m.group(2))
    return " ".join(out)


print("[1] the Pipeline board is its own scroll area")
kan = rule(".kan", DESK)
ck("overflow-x:auto" in kan.replace(" ", "") and "height:calc(100dvh" in kan.replace(" ", ""),
   "the board has a viewport-bound height and its OWN horizontal scroll - the scrollbar is on screen", kan[:120])
kcol = rule(".kcol", DESK)
w = re.search(r"flex:0 0 (\d+)px", kcol.replace("  ", " "))
ck(w is not None and 220 <= int(w.group(1)) <= 270,
   "columns are a fixed narrow width (220-270px), not 1fr of the page", w.group(1) if w else kcol[:80])
kbody = rule(".kbody", DESK)
ck("overflow-y:auto" in kbody.replace(" ", "") and "min-height:0" in kbody.replace(" ", ""),
   "each column scrolls INSIDE itself (min-height:0 is what lets a flex child scroll)", kbody)
ck(re.search(r'<div className="kbody">.*?\{cards\.map', pipe, re.S) is not None,
   "the cards render inside the column's scroll body")
ck(".main:has(.kan){max-width:none}" in css.replace(" ", ""),
   "the board may use the full width (the cabinet's 1150px cap does not apply to it)")

print("[2] on a phone the cabinet is an app")
mob = re.search(r"@media\(max-width:768px\)\{(.*)\n\}", css, re.S)
mcss = mob.group(1) if mob else ""
ck(bool(mcss), "a <=768px layout exists")
ck("translateX(-105%)" in rule(".side", mcss) and "transform:none" in rule(".side.open", mcss).replace(" ", ""),
   "the sidebar is a slide-in drawer on a phone, opened by .open")
ck("position:fixed" in rule(".mtabs", mcss).replace(" ", "") and "bottom:0" in rule(".mtabs", mcss).replace(" ", ""),
   "a bottom tab bar is fixed to the bottom of the screen")
ck("safe-area-inset-bottom" in mcss and "safe-area-inset-top" in mcss,
   "the notch and the home indicator are respected")
ck("overflow-x:hidden" in rule("html", mcss).replace(" ", "") or "overflow-x:hidden" in rule("body", mcss).replace(" ", ""),
   "nothing scrolls the page sideways on a phone")
ck("font-size:16px" in rule(".input", mcss).replace(" ", ""),
   "inputs are 16px on a phone (iOS zooms the page on a smaller one)")
ck("min-height:44px" in rule(".btn", mcss).replace(" ", ""), "buttons are thumb-sized (>=44px)")
ck("display:none" in rule(".mtop", DESK).replace(" ", "") and "display:none" in rule(".mtabs", DESK).replace(" ", ""),
   "the phone chrome is hidden on desktop")
ck('className="mtop"' in app_jsx and 'className="mtabs"' in app_jsx and "setMenu(true)" in app_jsx
   and "open={menu}" in app_jsx and "setMenu(false); }, [loc.pathname]" in app_jsx,
   "App renders the top bar, the drawer toggle and the tabs - and the drawer closes on navigation")
ck('"side" + (open ? " open" : "")' in side and "onClick={onClose}" in side,
   "the Sidebar becomes the drawer and can be closed")
ck('name="viewport"' in src("frontend", "index.html") and "width=device-width" in src("frontend", "index.html"),
   "the page declares a device-width viewport")

print("[3] the Dashboard shows MEASURED connections")
dash = strip_comments(src("frontend", "src", "pages", "Dashboard.jsx"))
conn = strip_comments(src("frontend", "src", "pages", "Connections.jsx"))
for name, s in (("Dashboard", dash), ("Connections", conn)):
    ck(not re.search(r"whatsapp|qwen", s, re.I), "%s mentions neither WhatsApp nor Qwen" % name)
from app import main as M, store  # noqa: E402
from fastapi import HTTPException  # noqa: E402
store.update("whatsapp", {"connected": True, "phone": "+49"})      # the stale flag that lied
store.update("telegram", {"connected": False})
him, other = "him@example.org", "other@example.org"
c = M.connections(him)
ck("whatsapp" not in c and "qwen" not in c, "the API no longer reports WhatsApp or Qwen, even with a stale stored flag", sorted(c))
ck(c["telegram"]["state"] == "unknown" and c["telegram"]["connected"] is None,
   "no Telegram evidence yet = UNKNOWN, never 'disconnected'", c["telegram"])
from app import autopilot as AP  # noqa: E402
tg = os.path.join(AP.logs_dir(), "telegram.log")
open(tg, "w", encoding="utf-8").write("[bot] candidate agent up\nBOT: Which start date?\nYOU: 1 month\n")
c = M.connections(him)
ck(c["telegram"]["state"] == "connected", "a fresh conversation log from his twin bot = CONNECTED", c["telegram"])
old = time.time() - M.TG_FRESH_S - 120
os.utime(tg, (old, old))
c = M.connections(him)
ck(c["telegram"]["state"] == "unknown" and "min" in c["telegram"]["detail"],
   "a log that stopped arriving = unknown, with how long", c["telegram"])
c = M.connections(other)
ck(c["telegram"]["state"] == "off" and "chat on this site" in c["telegram"]["detail"],
   "another account has no Telegram and is pointed to the site's own chat", c["telegram"])
ck(c["electronic"]["state"] == "connected" and c["electronic"]["models"],
   "Electronic's card names the models the site really routes to", c["electronic"].get("models"))
for sec in ("whatsapp", "qwen", "telegram", "hermes"):
    try:
        M.set_connection(M.ConnReq(section=sec, patch={"connected": True}), him)
        ck(False, "setting %s by hand is refused" % sec)
    except HTTPException as e:
        ck(e.status_code == 400, "setting %s by hand is refused" % sec, e.status_code)
r = M.set_connection(M.ConnReq(section="linkedin", patch={"cookies": "[li_at-SECRET-VALUE]"}), him)
ck(r["linkedin"]["connected"] is True and "li_at-SECRET-VALUE" not in str(r), "LinkedIn cookies still connect, never echoed back")
_routes = {(getattr(r, "path", ""), m) for r in M.app.routes for m in (getattr(r, "methods", None) or [])}
ck(("/api/connections", "GET") in _routes and ("/api/connections", "POST") in _routes,
   "both routes are mounted")

print("[4] the agent is Electronic in the interface")
bad = []
for dp, _, fs in os.walk(os.path.join(ROOT, "frontend", "src")):
    for f in fs:
        if f.endswith(".jsx"):
            body = strip_comments(open(os.path.join(dp, f), encoding="utf-8").read())
            body = re.sub(r"/api/autopilot[^\s`\"']*", "", body)          # the API route is a contract
            body = re.sub(r"\bAutopilotPanel\b", "", body)                 # an identifier, never shown
            for m in re.finditer(r"[^\n]*\bauto-?pilot\b[^\n]*", body, re.I):
                bad.append("%s: %s" % (f, m.group(0).strip()[:90]))
ck(not bad, "no visible 'Autopilot' left in the interface", bad[:4])

print("-" * 70)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
