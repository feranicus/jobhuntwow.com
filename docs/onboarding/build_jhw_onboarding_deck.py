"""build_jhw_onboarding_deck.py - S4biz-format engineering onboarding deck for jobhw.org + Electronic.

WHY THIS EXISTS. A developer joining jobhw.org has to hold five things before touching anything: the two
droplets and what runs on each, what `python ship.py --autopilot` does in which order, how Electronic
(the agent; `autopilot` in code) decides and applies, how its answers are learned, and which models
may do what. Those facts live in code; docs/onboarding/FACTS.md traces every one of them to a file and
symbol. This script renders FACTS.md as one deck. A number on a slide that is not in FACTS.md is a bug.

DESIGN IS INHERITED, NOT RE-CREATED. Same method as the sibling repo's
marketing/build_engineering_onboarding_deck.py: S4biz_Sovereign_Cyber_Cloud_Capability_Brief.pptx is
opened as the template, its gradient background and drawn S4biz mark are copied onto every slide;
palette 22D3EE / 8B5CF6 / 4F46E5 / 14161F / cards 1B1F2C; Arial Black headlines, Arial body, Consolas
labels. Every diagram is PowerPoint autoshapes + block arrows, so a box can be edited (Visio-style).

The .pptx is gitignored (docs/onboarding/*.pptx); THIS FILE is the source of truth. No personal phone
numbers or addresses appear anywhere - the repository is public.

    python docs/onboarding/build_jhw_onboarding_deck.py [out.pptx]
    template: $JHW_DECK_TEMPLATE, else ../marketing/S4biz_Sovereign_Cyber_Cloud_Capability_Brief.pptx
              next to the jobhuntwow-app folder (the sibling repo).
"""
import copy
import io
import os
import sys
import zipfile

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt  # noqa: F401

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
TEMPLATE = os.getenv("JHW_DECK_TEMPLATE") or os.path.join(
    os.path.dirname(REPO), "marketing", "S4biz_Sovereign_Cyber_Cloud_Capability_Brief.pptx")
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    HERE, "S4biz_JobHuntWOW_Electronic_Engineering_Onboarding.pptx")
FOOTER = "S4BIZ ENGINEERING  ·  JOBHW.ORG + ELECTRONIC  ·  INTERNAL"

# ---- palette + type, measured from the Capability Brief -----------------------------------------
CYAN, VIOLET, INDIGO = "22D3EE", "8B5CF6", "4F46E5"
INK, CARD, CARD2 = "14161F", "1B1F2C", "2B3042"
BODY, MUTED, WHITE = "C7CDDA", "8E97A8", "FFFFFF"
RED, AMBER, GOLD = "FF4D6D", "FF9F1C", "FFD23F"
HB, BF, MONO = "Arial Black", "Arial", "Consolas"

W, H = 13.333, 7.5
MARK_IDS = {2, 3, 4, 5}          # 'S4BIZ' + three chevrons, top right of the brief


def rgb(h):
    return RGBColor.from_string(h)


# ---- template harvesting -------------------------------------------------------------------------
def _harvest(path):
    """(background PNG bytes, [deep-copied logo shape elements]) from slide 2 of the brief."""
    with zipfile.ZipFile(path) as z:
        bg = z.read("ppt/media/Slide-2-image-1.png")
    src = Presentation(path).slides[1]
    mark = [copy.deepcopy(sh._element) for sh in src.shapes if sh.shape_id in MARK_IDS]
    return bg, mark


class Deck:
    def __init__(self):
        self.bg, self.mark = _harvest(TEMPLATE)
        self.p = Presentation()
        self.p.slide_width, self.p.slide_height = Inches(W), Inches(H)
        self.n = 0

    # -- primitives --------------------------------------------------------------------------------
    def _text(self, s, x, y, w, h, txt, size, color, font=BF, bold=False, italic=False,
              align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, space=0, wrap=True):
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = wrap
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = anchor
        lines = txt.split("\n") if isinstance(txt, str) else list(txt)
        for i, ln in enumerate(lines):
            par = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            par.alignment = align
            r = par.add_run()
            r.text = ln
            f = r.font
            f.size, f.name, f.bold, f.italic = Pt(size), font, bold, italic
            f.color.rgb = rgb(color)
            if space:
                from pptx.oxml.ns import qn
                r.font._rPr.set("spc", str(int(space * 100)))
        return tb

    def _rect(self, s, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE, lw=1.0):
        sp = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        if fill is None:
            sp.fill.background()
        else:
            sp.fill.solid()
            sp.fill.fore_color.rgb = rgb(fill)
        if line:
            sp.line.color.rgb = rgb(line)
            sp.line.width = Pt(lw)
        else:
            sp.line.fill.background()
        sp.shadow.inherit = False
        if sp.has_text_frame:
            sp.text_frame.word_wrap = True
        return sp

    # -- slide chrome ------------------------------------------------------------------------------
    def slide(self, eyebrow, headline, sub=None, footer=FOOTER):
        self.n += 1
        s = self.p.slides.add_slide(self.p.slide_layouts[6])
        s.shapes.add_picture(io.BytesIO(self.bg), 0, 0, Inches(W), Inches(H))
        for el in self.mark:
            s.shapes._spTree.append(copy.deepcopy(el))
        self._text(s, 0.55, 0.30, 9.5, 0.26, eyebrow.upper(), 9, CYAN, MONO, True, space=2.2)
        self._text(s, 0.55, 0.58, 11.0, 0.62, headline, 30, WHITE, HB)
        y = 1.26
        if sub:
            self._text(s, 0.55, 1.22, 11.6, 0.3, sub, 11.5, MUTED, BF, italic=True)
            y = 1.68
        self._text(s, 0.55, 7.04, 10.5, 0.3, footer, 7.5, MUTED, MONO, space=1.8)
        self._text(s, 11.93, 7.04, 0.85, 0.3, ">> %02d" % self.n, 7.5, MUTED, MONO,
                   align=PP_ALIGN.RIGHT)
        return s, y

    # -- diagram pieces ----------------------------------------------------------------------------
    def card(self, s, x, y, w, h, title, lines=(), accent=CYAN, fill=CARD, tsize=10.5, lsize=8.2):
        self._rect(s, x, y, w, h, fill, accent, lw=1.0)
        self._rect(s, x, y, 0.055, h, accent)
        self._text(s, x + 0.18, y + 0.12, w - 0.3, 0.24, title, tsize, WHITE, BF, True)
        if lines:
            self._text(s, x + 0.18, y + 0.44, w - 0.3, h - 0.56, list(lines), lsize, BODY, BF)

    def node(self, s, x, y, w, h, title, sub="", accent=CYAN, fill=CARD2, tsize=9.5):
        self._rect(s, x, y, w, h, fill, accent, lw=1.25)
        self._text(s, x, y + (0.12 if sub else (h - 0.2) / 2), w, 0.22, title, tsize, WHITE, BF,
                   True, align=PP_ALIGN.CENTER)
        if sub:
            self._text(s, x, y + 0.36, w, h - 0.44, sub, 7.4, MUTED, MONO, align=PP_ALIGN.CENTER)

    def arrow_r(self, s, x, y, w, color=VIOLET, h=0.14):
        self._rect(s, x, y, w, h, color, shape=MSO_SHAPE.RIGHT_ARROW)

    def arrow_d(self, s, x, y, h, color=VIOLET, w=0.14):
        self._rect(s, x, y, w, h, color, shape=MSO_SHAPE.DOWN_ARROW)

    def line(self, s, x, y, w, h, color=INDIGO):
        self._rect(s, x, y, max(w, 0.014), max(h, 0.014), color)

    def tag(self, s, x, y, w, txt, bg, fg=INK, h=0.24, size=7.6):
        self._rect(s, x, y, w, h, bg)
        self._text(s, x, y + 0.04, w, h, txt, size, fg, BF, True, align=PP_ALIGN.CENTER)

    def save(self, path):
        self.p.save(path)
        return path




# =================================================================================================
def build():
    if not os.path.isfile(TEMPLATE):
        print("[X] the S4biz template is missing: set JHW_DECK_TEMPLATE to "
              "S4biz_Sovereign_Cyber_Cloud_Capability_Brief.pptx (looked at %s)." % TEMPLATE)
        return 2
    d = Deck()

    # -- 01 cover ---------------------------------------------------------------------------------
    s = d.p.slides.add_slide(d.p.slide_layouts[6])
    d.n = 1
    s.shapes.add_picture(io.BytesIO(d.bg), 0, 0, Inches(W), Inches(H))
    for el in d.mark:
        s.shapes._spTree.append(copy.deepcopy(el))
    d._text(s, 0.55, 0.30, 9.5, 0.26, "S4BIZ  ·  JOBHW.ORG  ·  ENGINEERING ONBOARDING", 9, CYAN, MONO,
            True, space=2.2)
    d._text(s, 0.55, 2.05, 8.6, 0.6, "> whoami  --role engineer  --agent electronic", 11, VIOLET, MONO)
    d._text(s, 0.55, 2.45, 11.8, 1.9, ["ELECTRONIC,", "END TO END."], 54, WHITE, HB)
    d._text(s, 0.55, 4.35, 12.0, 0.3,
            "Two droplets · 102 routes · 59 + 15 release checks · 77 test files · four vendors and Jev that never decide.",
            13, BODY, BF)
    for i, (t, sub, c) in enumerate([
            ("A", "Estate\nproduction + the twin", CYAN),
            ("B", "Release\nship.py --autopilot", VIOLET),
            ("C", "Electronic\nscreen, tailor, apply, learn", INDIGO),
            ("D", "Models\nJev + 4 vendors, a wallet", CYAN)]):
        x = 0.55 + i * 3.02
        d._rect(s, x, 5.05, 2.82, 1.0, CARD, c, lw=1.25)
        d._rect(s, x, 5.05, 2.82, 0.05, c)
        d._text(s, x + 0.2, 5.2, 0.5, 0.3, t, 15, c, HB)
        d._text(s, x + 0.2, 5.56, 2.5, 0.42, sub, 8.4, BODY, BF)
    d._text(s, 0.55, 7.04, 10.5, 0.3,
            "STARS4BUSINESS OU  ·  JOBHW.ORG  ·  INTERNAL  ·  NOT FOR EXTERNAL DISTRIBUTION",
            7.5, MUTED, MONO, space=1.8)
    d._text(s, 11.93, 7.04, 0.85, 0.3, ">> 01", 7.5, MUTED, MONO, align=PP_ALIGN.RIGHT)

    # -- 02 the estate ----------------------------------------------------------------------------
    s, y = d.slide("A · THE ESTATE", "Two droplets, two different jobs.",
                   "The twin is the same size, image and region as production (estate.py). It runs Electronic AND rehearses every website release.")
    d.node(s, 0.55, 1.75, 5.6, 0.72, "PRODUCTION  ·  64.225.108.200",
           "FRA1 · estate.PRODUCTION · serves jobhw.org", CYAN, INDIGO, 11)
    d.node(s, 7.18, 1.75, 5.6, 0.72, "STAGING TWIN  ·  165.245.244.174",
           "FRA1 · estate.STAGING · project jhw-autopilot", VIOLET, CARD2, 11)
    d.card(s, 0.55, 2.72, 5.6, 1.78, "Runs the website", [
        "jhw-web · FastAPI + React, image built ON the droplet",
        "1g / 1 cpu · cap_drop ALL · uid 10001 · no published port",
        "ever-jobs sidecar · ever-co/jobs pinned 6782fc66, read-only",
        "Caddy (shared, videodead-caddy-1) owns :443",
        "jobhw.org adds ONE marker-scoped vhost block"], CYAN)
    d.card(s, 7.18, 2.72, 5.6, 1.78, "Runs Electronic + the release gate", [
        "9 compose services: browser, stagehand, worker, bot,",
        "tailscale (profile home), 2 slots x browser+worker (pool)",
        "Systemd: watchdog every 60 s, pool agent every 30 s",
        "Every ship deploys the website here first, then REBOOTS it",
        "and checks everything again. Production is never rebooted."], VIOLET)
    d.card(s, 0.55, 4.7, 5.6, 1.5, "What lives on the volume  jhw_data:/data", [
        "autopilot.sqlite · profiles.sqlite · tracker DB",
        "llm_meter (the wallet) · artifacts (resumes, covers, run logs)",
        "Must survive a recreate: gate check data_persists"], GOLD)
    d.card(s, 7.18, 4.7, 5.6, 1.5, "What never leaves the twin's VPC", [
        "noVNC on 127.0.0.1 + the VPC address only (eth1)",
        "jobhw.org /novnc/* proxies to 10.114.0.3:9090 (slot N: 9090+N)",
        "Gate check ap_novnc_not_public: never 0.0.0.0"], RED)
    d._text(s, 0.55, 6.38, 12.2, 0.5,
            "Two products, two commands: the WEBSITE ships with python ship.py (no Docker on the PC); the local apply "
            "sandbox is python jhw.py (needs Docker Desktop). Name the product before the command.",
            9, MUTED, BF, italic=True)

    # -- 03 production topology ---------------------------------------------------------------------
    s, y = d.slide("A · PRODUCTION TOPOLOGY", "What answers on jobhw.org.",
                   "Boxes are containers, arrows are requests. Everything on this slide is an editable shape.")
    d._text(s, 0.55, 1.72, 2.4, 0.22, "INTERNET", 8, CYAN, MONO, True, space=1.6)
    d.node(s, 0.55, 1.98, 2.1, 0.66, "browsers", "jobhw.org :443", CYAN, CARD)
    d.arrow_r(s, 2.72, 2.24, 0.45)
    d.node(s, 3.25, 1.90, 2.55, 0.82, "videodead-caddy-1", "shared reverse proxy\nmarker-scoped vhost", RED)
    d.arrow_r(s, 5.88, 2.24, 0.45)
    d.node(s, 6.41, 1.90, 2.75, 0.82, "jhw-web", "FastAPI + React SPA\n:8000 on appnet only", CYAN)
    d.arrow_r(s, 9.24, 2.24, 0.45)
    d.node(s, 9.77, 1.90, 3.0, 0.82, "ever-jobs", "LIVE job search sidecar\n107 boards · 39 ATS · 15 other", VIOLET)
    d.line(s, 7.78, 2.74, 0, 0.5, INDIGO)
    d._rect(s, 0.55, 3.26, 8.61, 0.6, CARD2, GOLD, lw=1.25)
    d._text(s, 0.75, 3.42, 8.3, 0.3, "VOLUME  jhw_data:/data   ·   every SQLite store and every artifact",
            9.5, GOLD, BF, True)
    d.line(s, 7.78, 3.86, 0, 0.42, INDIGO)
    d._rect(s, 0.55, 4.28, 8.61, 0.6, CARD2, INDIGO, lw=1.25)
    d._text(s, 0.75, 4.44, 8.3, 0.3, "VOLUME  colt_events:/var/log/colt   ·   events.log -> promtail -> Loki",
            9.5, BODY, BF, True)
    d.node(s, 9.77, 3.12, 3.0, 0.86, "DO Serverless Inference", "4 vendors + Jev (/v1/systemone)\nmetered BEFORE each call", INDIGO)
    d.node(s, 9.77, 4.15, 3.0, 0.82, "Gmail API (readonly)", "two mailboxes, polled\nmail proof for 'Confirmed'", GOLD)
    d.card(s, 0.55, 5.1, 6.05, 1.78, "Inbound from the twin (token-authenticated)", [
        "/api/autopilot/worker/*  claim · report · qualify · tailor · learned",
        "/v1/chat/completions + /v1/systemone  the agent's only model door",
        "/api/electronic-chat/worker/*  the web ask relay",
        "/api/autopilot/pool/*  desired · wiped · restarted (his token only)"], VIOLET, CARD, 10, 8.2)
    d.card(s, 6.73, 5.1, 6.05, 1.78, "Outbound to the twin", [
        "/novnc/*  -> 10.114.0.3:9090 (his) or :9091 / :9092 (a slot)",
        "Nothing else: jobhw.org never ssh-es the twin.",
        "The control plane only ANSWERS; the worker pulls its work.",
        "102 routes; 7 public by design; every other one 401s anonymous."], CYAN, CARD, 10, 8.2)

    # -- 04 the twin / Electronic stack -----------------------------------------------------------------
    s, y = d.slide("A · THE TWIN", "Electronic's runtime on the twin.",
                   "Project jhw-autopilot, nine services. The worker and Stagehand live INSIDE the browser's network namespace, so they reach CDP on 127.0.0.1:9222.")
    d._rect(s, 0.55, 1.75, 7.25, 2.5, CARD, CYAN, lw=1.0)
    d._text(s, 0.72, 1.83, 6.9, 0.22, "NETNS  service:jhw-browser", 8, CYAN, MONO, True, space=1.4)
    d.node(s, 0.75, 2.15, 2.25, 0.9, "jhw-ap-browser", "Chrome + Xvfb + noVNC\nCDP :9222 · 1536m", CYAN)
    d.node(s, 3.15, 2.15, 2.25, 0.9, "jhw-ap-worker", "LangGraph loop\n768m · init: true", VIOLET)
    d.node(s, 5.55, 2.15, 2.1, 0.9, "jhw-ap-stagehand", "Jev/PlayJev :8081\n768m", INDIGO)
    d._text(s, 0.75, 3.2, 6.9, 0.95, [
        "The worker's code is BIND-MOUNTED read-only per file, so its image rarely changes:",
        "every deploy force-recreates it (BUILD_SH), and a test asserts every module it imports",
        "is both shipped and mounted (tests/test_autopilot.py §39)."], 8.2, BODY, BF)
    d.node(s, 8.0, 1.75, 2.3, 0.9, "jhw-ap-bot", "Telegram, his chat only\n256m", GOLD)
    d.node(s, 10.48, 1.75, 2.3, 0.9, "jhw-ap-tailscale", "home bridge · profile home\n192m", AMBER)
    d.card(s, 8.0, 2.82, 4.78, 1.43, "Volumes", [
        "ap_browser_profile · ap_tailscale_state",
        "slot1_profile · slot2_profile (wiped on release)",
        "./out  hand-offs: asks/, route/, logs/, memory.sqlite"], GOLD, CARD, 10, 8.2)
    d._text(s, 0.55, 4.42, 7.0, 0.22, "STANDBY POOL  ·  compose profile pool  ·  asleep until leased", 8, VIOLET, MONO, True, space=1.4)
    for i, sl in enumerate(("slot1", "slot2")):
        x = 0.55 + i * 3.7
        d._rect(s, x, 4.72, 3.5, 1.0, CARD, VIOLET, lw=1.0)
        d.node(s, x + 0.15, 4.85, 1.55, 0.72, "%s-browser" % sl, "1024m · :909%d" % (i + 1), VIOLET, CARD2, 8.5)
        d.node(s, x + 1.82, 4.85, 1.55, 0.72, "%s-worker" % sl, "512m", VIOLET, CARD2, 8.5)
    d.card(s, 8.0, 4.42, 4.78, 1.3, "Systemd on the host", [
        "jhw-ap-watchdog.timer  every 60 s: hung Chrome restarted",
        "jhw-ap-pool.timer  every 30 s: start, wipe, restart",
        "jhw-ap-build  detached build per deploy (systemd-run)"], RED, CARD, 10, 8.2)
    d._text(s, 0.55, 5.95, 12.2, 0.9, [
        "Every worker, the bot, Stagehand and Tailscale run cap_drop ALL. noVNC binds 127.0.0.1 + the VPC address only.",
        "The home bridge exists only when autopilot.env carries TS_AUTHKEY (COMPOSE_PROFILES=home written to .env)."],
        9, MUTED, BF, italic=True)

    # -- 05 the pipeline ----------------------------------------------------------------------------
    s, y = d.slide("B · THE RELEASE  ·  1 OF 3", "One command. python ship.py --autopilot.",
                   "Website + Electronic in one run. Flags narrow it, they never split it. Read in order, top row then bottom row.")
    row1 = [("1/6", "TESTS", "77 files, ruff, authz:\nevery route 401s anon", CYAN),
            ("pre", "LEARNED + KEYS", "learned answers -> candidate.md\nJev / Tailscale keys asked", CYAN),
            ("2a/6", "TWIN LOCK", "one release at a time\nmay reboot the twin", RED),
            ("2/6", "COMMIT + PUSH", "GitHub keeps the code;\nnot in the deploy path", INDIGO),
            ("snap", "TWIN SNAPSHOT", "the twin as it was,\nbefore anything touches it", INDIGO)]
    row2 = [("3/6", "STAGING GATE", "website on the twin\n28 + reboot + 28 + panel", VIOLET),
            ("3b/6", "ELECTRONIC GATE", "agent stack, detached build\n15 checks, reboot, again", VIOLET),
            ("4/6", "DEPLOY WEB", "ONE ssh session, image\nbuilt ON the droplet", CYAN),
            ("5/6", "VERIFY", "public site + code inside;\nthe worker reaches jobhw.org", CYAN),
            ("6/6", "SAFE POINT", "tag written only\nafter verification", GOLD)]
    for r, row in enumerate((row1, row2)):
        for i, (num, name, sub, c) in enumerate(row):
            x, yy = 0.55 + i * 2.48, 1.82 + r * 1.62
            d._rect(s, x, yy, 2.25, 1.3, CARD, c, lw=1.25)
            d._rect(s, x, yy, 2.25, 0.05, c)
            d._text(s, x + 0.14, yy + 0.13, 1.0, 0.24, num, 10, c, MONO, True)
            d._text(s, x + 0.14, yy + 0.4, 2.0, 0.26, name, 10.5, WHITE, BF, True)
            d._text(s, x + 0.14, yy + 0.72, 2.05, 0.52, sub, 7.8, MUTED, BF)
            if i < 4:
                d.arrow_r(s, x + 2.27, yy + 0.58, 0.19, c)
    cx_end, cx_start = 0.55 + 4 * 2.48 + 1.1, 0.55 + 1.1          # snapshot centre -> staging-gate centre
    d.line(s, cx_end - 0.025, 3.12, 0.05, 0.16, INDIGO)
    d.line(s, cx_start - 0.025, 3.23, cx_end - cx_start + 0.05, 0.05, INDIGO)
    d.arrow_d(s, cx_start - 0.07, 3.26, 0.17, INDIGO)
    d.card(s, 0.55, 5.18, 6.05, 1.7, "NO-GO anywhere stops it", [
        "A red website gate or a red Electronic gate exits 2 BEFORE",
        "production is touched: nothing deployed, verified or tagged.",
        "A source byte changing mid-flight also stops it: staging validated",
        "one artifact, production would receive another."], RED, CARD, 10, 8.2)
    d.card(s, 6.73, 5.18, 6.05, 1.7, "The flags (ship.py argparse)", [
        "--test  stop after the tests          -m \"msg\"  commit message",
        "--no-stage  skip the twin (refused with --autopilot)",
        "--no-reboot  gate without the reboot test",
        "--override-panel  promote a GREEN gate the panel halted",
        "--rollback [TAG]  last-known-good    --fix-ci-key  CI key everywhere"], CYAN, CARD, 10, 8.2)

    # -- 06 the gates ---------------------------------------------------------------------------------
    s, y = d.slide("B · THE RELEASE  ·  2 OF 3", "Two gates on the twin, then a panel.",
                   "Checks decide. Four models read the same evidence and may only HALT a green gate - never rescue a red one.")
    flow = [("Deploy the website commit to the twin", CYAN),
            ("28 deterministic checks  (gate.EXPECTED)", CYAN),
            ("REBOOT  ·  wait for a NEW boot_id", RED),
            ("The same 28 again as post_reboot_*", VIOLET),
            ("evidence_complete x2  ·  59 expected", VIOLET),
            ("Panel: 2 soldiers + 2 auditors (advisory)", INDIGO)]
    for i, (txt, c) in enumerate(flow):
        yy = 1.8 + i * 0.66
        d._rect(s, 0.55, yy, 5.6, 0.48, CARD, c, lw=1.1)
        d._rect(s, 0.55, yy, 0.05, 0.48, c)
        d._text(s, 0.78, yy + 0.14, 5.3, 0.24, txt, 9.5, WHITE, BF, True)
        if i < len(flow) - 1:
            d.arrow_d(s, 3.28, yy + 0.49, 0.16, c)
    d._text(s, 0.55, 5.85, 5.6, 1.0, [
        "Panel HALTS only when >= 2 dissent incl. >= 1 NO-GO.",
        "A 429 or a timeout is a non-answer, not dissent.",
        "python ship.py --override-panel promotes anyway (informed)."], 8.6, MUTED, BF, italic=True)
    d.card(s, 6.5, 1.8, 6.28, 2.5, "The 28 website checks (deploy/stagegate/gate.py)", [
        "container_running · container_healthy · restart_count · no_published_ports",
        "runs_as_nonroot · secret_not_baked_into_image · api_health · api_auth",
        "app_served · spa_shell · spa_assets_served · html_nocache · api_404_is_json",
        "datadir_writable · data_persists · chat_stream_delivers · job_session_minted",
        "job_completes · job_artifacts_rendered (TEXT read back, name + job terms)",
        "auditor_not_author · engine_fresh · image_is_current · frontend_fresh",
        "events_written (a nonce) · probe_paths_are_refused · security_alert_fires",
        "disk · memory"], CYAN, CARD, 10, 8)
    d.card(s, 6.5, 4.45, 6.28, 2.43, "The 15 Electronic checks (autopilot_deploy.GATE_NAMES)", [
        "ap_browser_healthy · ap_stagehand_healthy · ap_worker_running",
        "ap_bot_running · ap_no_restarts · ap_cdp_answers · ap_stagehand_health",
        "ap_novnc_local · ap_novnc_vpc · ap_novnc_not_public · ap_worker_has_token",
        "ap_worker_graph_builds · ap_engine_imports · ap_tailscale_up · ap_pool_ready",
        "",
        "Twin lock: teamlock.TWIN_LOCK /opt/jobhuntwow/.staging.lock, on the TWIN,",
        "90 min staleness, waits up to 3600 s, fails OPEN if the twin is unreachable."], VIOLET, CARD, 10, 8)

    # -- 07 CI ------------------------------------------------------------------------------------------
    s, y = d.slide("B · THE RELEASE  ·  3 OF 3", "What GitHub runs.",
                   "Three workflows in .github/workflows. CI runs the operator's own phase, never a YAML copy of it.")
    wf = [("ci.yml", "THE GATE OF RECORD", "quality-and-secrets\npython ship.py --test in Dockerfile.ci\nno secrets · --network none · read-only checkout", VIOLET),
          ("pipeline.yml", "THE AUTOMATIC PATH", "gate -> build -> scan -> staging\n-> production (approval env + teamlock)\nCRITICAL scan finding stops promotion", CYAN),
          ("web-deploy.yml", "MANUAL ONLY", "workflow_dispatch: build, deploy\none commit must never\ndeploy twice", INDIGO)]
    for i, (fn, name, sub, c) in enumerate(wf):
        x = 0.55 + i * 4.13
        d._rect(s, x, 1.82, 3.9, 1.9, CARD, c, lw=1.25)
        d._rect(s, x, 1.82, 3.9, 0.05, c)
        d._text(s, x + 0.16, 1.96, 3.6, 0.22, fn, 9, c, MONO, True)
        d._text(s, x + 0.16, 2.26, 3.6, 0.26, name, 11, WHITE, BF, True)
        d._text(s, x + 0.16, 2.62, 3.6, 1.0, sub, 8.4, BODY, BF)
    d.card(s, 0.55, 3.95, 6.05, 1.55, "Secrets stay out of git, by test", [
        "gitleaks allowlist: 9 of at most 9 paths (test_secret_scan.MAX)",
        "every allowlisted line declares itself or is a placeholder",
        "no raw Playwright recording is ever tracked (it held a password)",
        "keys live only in .env / agent/.env / autopilot.env (chmod 600)"], RED, CARD, 10, 8.2)
    d.card(s, 6.73, 3.95, 6.05, 1.55, "The laptop is not the runner", [
        "Tests run offline and WITHOUT Playwright: the ship Python",
        "(C:\\Python313) has no playwright package, and nor does the gate",
        "image. snapshot.restore takes an injected browser; test_profiles",
        "stubs the import its functions never use."], AMBER, CARD, 10, 8.2)
    d.card(s, 0.55, 5.7, 12.23, 1.18, "CLAUDE.md is re-injected on every turn, so it has a budget", [
        "39,951 of 40,000 bytes (tests/test_claude_md_size.py). New incidents go to docs/decisions/<YYYY-MM>.md in full and earn",
        "at most one line in CLAUDE.md. Every `python jhw.py <verb>` and `python <script>.py` the docs name is checked to exist."],
        GOLD, CARD, 10, 8.2)

    # -- 08 the control plane: four phases ----------------------------------------------------------------
    s, y = d.slide("C · ELECTRONIC  ·  THE ORDER", "Screen all. Tailor the fit. Then send.",
                   "His process, 2026-12-14. autopilot.phase_for() + claim() decide every next job; the worker only asks.")
    ph = [("1", "SCREEN", "every queued job of every\nactive run is qualified.\nNothing is tailored or sent\nwhile ANY job is unscored.", CYAN),
          ("2", "TAILOR", "every QUALIFIED job gets its\nPipeline card + resume +\ncover letter. Rejected jobs\nget no card, no documents.", VIOLET),
          ("3", "APPLY", "the tailored ones, best\nscore first. The stored\ndocuments are reused,\nnever tailored twice.", INDIGO),
          ("4", "IMPROVE", "up to 3 rounds on an\nunfinished job (fixplan.py);\nnever one he moved on\nhis Pipeline himself.", GOLD)]
    for i, (n, name, sub, c) in enumerate(ph):
        x = 0.55 + i * 3.1
        d._rect(s, x, 1.82, 2.82, 2.2, CARD, c, lw=1.25)
        d._rect(s, x, 1.82, 2.82, 0.05, c)
        d._text(s, x + 0.18, 1.98, 0.5, 0.4, n, 20, c, HB)
        d._text(s, x + 0.7, 2.06, 2.0, 0.3, name, 13, WHITE, HB)
        d._text(s, x + 0.18, 2.6, 2.55, 1.35, sub, 8.6, BODY, BF)
        if i < 3:
            d.arrow_r(s, x + 2.85, 2.82, 0.22, c)
    d.card(s, 0.55, 4.25, 6.05, 2.62, "Before the phases, claim() hands out", [
        "1  hand-offs he asked for (even in a paused search)",
        "2  abandoned work: an expired 30-min lease is the checkpoint,",
        "    a new worker resumes at the same stage",
        "",
        "States: queued, working, qualified, applied, rejected, hold,",
        "needs_human, failed. Final: applied, rejected, failed.",
        "Stages: fetching, qualifying, tailoring, applying. 3 attempts."], CYAN, CARD, 10, 8.2)
    d.card(s, 6.73, 4.25, 6.05, 2.62, "What the page shows (result_of)", [
        "Confirmed  ·  Site only (amber)  ·  Not confirmed  ·  Captcha",
        "Your answer  ·  Board only  ·  Site blocked  ·  Gave up  ·  Stuck",
        "Models down  ·  Not eligible  ·  You skipped  ·  Paused",
        "",
        "Re-score re-queues rejections by an OLDER qualifier version;",
        "his Skip and a current-rules rejection stay where they are.",
        "Route switch (his only): auto / home / server."], VIOLET, CARD, 10, 8.2)

    # -- 09 the worker graph ------------------------------------------------------------------------
    s, y = d.slide("C · ELECTRONIC  ·  THE WORKER", "One job at a time, as a LangGraph.",
                   "agent/autopilot_worker.py. SqliteSaver checkpoint out/autopilot_graph.sqlite; RetryPolicy on the network nodes.")
    nodes = [("fetch", "posting text\nWAF page -> bridge", CYAN), ("qualify", "jobhw.org decides\nmodels advise", CYAN),
             ("tailor", "his documents\n+ US paragraph", VIOLET), ("browser_ok", "CDP answers?", VIOLET),
             ("apply", "engine under\nwatchdogs", AMBER), ("finish", "report, proof,\nTelegram if APPLIED", INDIGO)]
    for i, (n, sub, c) in enumerate(nodes):
        x = 0.55 + i * 2.07
        d.node(s, x, 1.85, 1.82, 0.9, n, sub, c)
        if i < 5:
            d.arrow_r(s, x + 1.84, 2.23, 0.2, c)
    d.node(s, 7.0, 3.05, 2.4, 0.6, "reset_browser", "stalled -> retry once", RED)
    d.line(s, 8.2, 2.75, 0, 0.3, RED)
    d.card(s, 0.55, 3.95, 6.05, 2.92, "Every loop pass, in this order", [
        "learn_sync(): push + pull learned answers (slots too)",
        "the route switch from the claim (idle claims carry it too)",
        "claim -> graph -> report; postmortem reads saved pages (20 s box)",
        "live tabs read for a thank-you page every 20 s",
        "",
        "A loop silent for 600 s dumps every thread and exits for",
        "docker to restart it; the worker runs under init: true."], CYAN, CARD, 10, 8.2)
    d.card(s, 6.73, 3.95, 6.05, 2.92, "Watchdogs (code defaults)", [
        "idle poll 10 s · outage back-off capped at 60 s",
        "engine timeout 1800 s · silence kill 420 s",
        "no progress 240 s -> Stuck, the next job",
        "human check held 300 s, then parked (never ticked by us)",
        "hand-off wait capped at 15 min; ends on stop, skip,",
        "  'Stop waiting' or another hand-off",
        "browser recycled every 10 jobs · logs uploaded every 60 s"], AMBER, CARD, 10, 8.2)

    # -- 10 the qualifier ---------------------------------------------------------------------------
    s, y = d.slide("C · ELECTRONIC  ·  SCREEN", "Free checks first, models last.",
                   "backend/app/qualify.py::decide. The cheapest true answer wins; one model never decides alone.")
    steps = [("TITLE VETO", "creative, construction, junior / intern / Werkstudent ... rejected for free, with his reason", CYAN),
             ("LANGUAGE VETO", "standing.py: requires French, written in French, or a French title (F/H, H/F, Chef de projet, Confirmé)", RED),
             ("KEYWORD GATE", "a READ posting with no technology in it is rejected; an unreadable one goes to the models on its title", CYAN),
             ("VOTES", "deepseek first, then mistral, kimi only on a split; Jev votes too when it is confident (>= 0.6)", VIOLET),
             ("QUORUM", "2 yes qualify, 2 no reject · bar AUTOPILOT_MIN_SCORE 6, 5 for a technical title · outages = HOLD", INDIGO)]
    for i, (t, b, c) in enumerate(steps):
        yy = 1.8 + i * 0.72
        d._rect(s, 0.55, yy, 12.23, 0.6, CARD, c, lw=1.0)
        d._rect(s, 0.55, yy, 0.05, 0.6, c)
        d._text(s, 0.8, yy + 0.18, 2.3, 0.26, t, 10.5, c, BF, True, space=1.0)
        d._text(s, 3.2, yy + 0.19, 9.4, 0.26, b, 9, BODY, BF)
        if i < 4:
            d.arrow_d(s, 1.6, yy + 0.6, 0.12, c)
    d.card(s, 0.55, 5.5, 12.23, 1.38, "The why is two words, the evidence is one click away", [
        "Job Scout's table is Job | Fit | Result: 'Banking payments', 'Construction site PM, not tech'. Clicking the label opens the job's own",
        "screen: every model's vote and reason, the rule that decided, and the job's log. Scores never reach the table; the verdict and reason are",
        "stored INSIDE the score so nothing later can overwrite why a job qualified."], GOLD, CARD, 10, 8.2)

    # -- 11 apply engine routing ---------------------------------------------------------------------
    s, y = d.slide("C · ELECTRONIC  ·  APPLY", "Which driver fills which form.",
                   "agent/agent.py routes each job to the most specific driver it has; the generic one is the last resort.")
    routes = [("1", "a continuation on the open form", "llm_driver (JHW_RESUME_TAB=1)", CYAN),
              ("2", "LinkedIn Easy Apply", "flows/easyapply.py", CYAN),
              ("3", "GE Vernova Workday", "flows/workday_gevernova.py", VIOLET),
              ("4", "Greenhouse", "flows/greenhouse.py (from two real recordings)", VIOLET),
              ("5", "Ashby", "flows/ashby.py", VIOLET),
              ("6", "iCIMS", "flows/icims.py", VIOLET),
              ("7", "Workday", "flows/workday_wd.py", INDIGO),
              ("8", "schema-first: Greenhouse, Ashby, Rippling, Lever", "llm_driver + formschema (no Stagehand)", INDIGO),
              ("9", "anything else", "llm_driver (Stagehand only if JHW_STAGEHAND=1)", GOLD)]
    for i, (n, what, drv, c) in enumerate(routes):
        yy = 1.78 + i * 0.47
        d._rect(s, 0.55, yy, 7.6, 0.4, CARD, c, lw=0.9)
        d._text(s, 0.7, yy + 0.1, 0.35, 0.24, n, 10, c, HB)
        d._text(s, 1.1, yy + 0.11, 3.9, 0.24, what, 8.6, WHITE, BF, True)
        d._text(s, 4.95, yy + 0.12, 3.15, 0.24, drv, 7.4, MUTED, MONO)
    d.card(s, 8.4, 1.78, 4.38, 2.4, "Never on a job board", [
        "A job listed on Jobicy, Himalayas, WTTJ,",
        "Indeed... is resolved to the employer's OWN",
        "posting (resolve.py index, then a DuckDuckGo",
        "X-ray that needs the company AND every word",
        "of the title). board_redirect(): landing on a",
        "board's sign-in stops the run as Board only."], RED, CARD, 10, 8.2)
    d.card(s, 8.4, 4.35, 4.38, 2.52, "Submit is the site's decision", [
        "Only a recognised submit button is pressed",
        "(confirm.py: 'Bewerbung senden', 'Submit",
        "application' ...). The SITE's words decide.",
        "A captcha after Submit is held and re-read.",
        "APPLIED only on the site's confirmation;",
        "green Confirmed also needs the employer's mail."], CYAN, CARD, 10, 8.2)

    # -- 12 inside llm_driver: the ladder ------------------------------------------------------------
    s, y = d.slide("C · ELECTRONIC  ·  THE ANSWER LADDER", "Models are the last thing asked.",
                   "flows/llm_driver.run(), per page, in this order. Each step only takes what the previous ones left empty.")
    lad = [("SCHEMA PREFILL", "formschema.py: the ATS's own published form; facts answered, the rest in ONE batched call", CYAN),
           ("INTENTS  (Jev)", "intents.py: Jev routes a required question to one of HIS stored answers; code types it", VIOLET),
           ("PLAYJEV  (Jev)", "@filed/playjev 0.1.0 in the stagehand sidecar: Jev places values, Playwright fills + reads back", VIOLET),
           ("THE LADDER", "per field: US presence -> place -> salary -> languages -> recorded -> learned -> start date -> facts -> profile", INDIGO),
           ("CLOSED LISTS", "rule -> 3-model panel, 2 of 3 vendors (choose.py) -> the human; free text written from his documents", INDIGO),
           ("JEV-STEP", "jevstep.py: Jev picks the next action; the text model runs only when Jev abstains", VIOLET),
           ("TEXT MODEL", "DRIVER_LADDER jhw-driver -> jhw-driver2 -> jhw-driver3, through jobhw.org/v1 (metered)", GOLD),
           ("THE HUMAN", "Telegram or the in-site chat; his answer is learned for every future form", RED)]
    for i, (t, b, c) in enumerate(lad):
        yy = 1.76 + i * 0.6
        d._rect(s, 0.55, yy, 12.23, 0.5, CARD, c, lw=1.0)
        d._rect(s, 0.55, yy, 0.05, 0.5, c)
        d._text(s, 0.8, yy + 0.14, 2.4, 0.26, t, 9.5, c, BF, True, space=0.8)
        d._text(s, 3.25, yy + 0.15, 9.45, 0.26, b, 8.6, BODY, BF)
    d._text(s, 0.55, 6.6, 12.2, 0.3,
            "_model_may_answer() is False for salary, gender, race, veteran, disability, visa, clearance: those come from his own answer or nobody.",
            9, MUTED, BF, italic=True)

    # -- 13 Jev --------------------------------------------------------------------------------------------
    s, y = d.slide("D · JEV", "A scorer, not a writer.",
                   "TypeSafe's System One on DigitalOcean (backend/app/jev.py). It answers typed questions with calibrated confidence and cannot return text.")
    d.node(s, 0.55, 1.85, 2.6, 0.9, "engine / qualifier", "on the twin or jobhw.org", CYAN, CARD)
    d.arrow_r(s, 3.22, 2.23, 0.5, VIOLET)
    d.node(s, 3.8, 1.85, 3.2, 0.9, "jobhw.org /v1/systemone", "token required · metered\nproxy.py::systemone", VIOLET)
    d.arrow_r(s, 7.07, 2.23, 0.5, VIOLET)
    d.node(s, 7.65, 1.85, 5.13, 0.9, "inference.do-ai.run/v1/systemone", "model typesafe-jev-1.13.0 (JEV_MODEL)", INDIGO)
    facts = [("KEY", "JEV_API_KEY, his own, asked once by keyprompt.py at ship time. No key = OFF, said once. The general DO key is never reused.", CYAN),
             ("VOTE", "A verdict is a VOTE. Confidence below JEV_MIN_CONFIDENCE 0.6 is an abstention. Timeout 8 s.", VIOLET),
             ("BREAKER", "A 401 / 402 / 403 / 404 pauses Jev for JEV_BREAK_S 3600 s, evt=jev_refused. It abstains, it never blocks a run.", RED),
             ("PRICE", "$0.042 per million input tokens, output free (llm_events.py). Gated and recorded in the wallet like any model.", GOLD)]
    for i, (t, b, c) in enumerate(facts):
        yy = 3.0 + i * 0.6
        d._rect(s, 0.55, yy, 7.4, 0.5, CARD, c, lw=1.0)
        d._text(s, 0.75, yy + 0.14, 1.2, 0.26, t, 9.5, c, BF, True, space=0.8)
        d._text(s, 1.95, yy + 0.08, 5.9, 0.4, b, 8.2, BODY, BF)
    d.card(s, 8.15, 3.0, 4.63, 2.3, "Four uses", [
        "qualify.py  one vote among the vendors",
        "intents.py  route a question to HIS answer",
        "PlayJev  place values on the page",
        "jevstep.py  choose the next driver action",
        "  (from browser-use/jev-ultrafast, MIT)"], VIOLET, CARD, 10, 8.4)
    d._text(s, 0.55, 5.55, 12.2, 1.2, [
        "Jev's NO is one vote: two vendors saying yes overrule it. Jev + deepseek agreeing qualify a job with ONE text-model call.",
        "Where Jev abstains, the next rung of the ladder simply runs. Nothing depends on Jev being up."], 9.5, MUTED, BF, italic=True)

    # -- 14 people in the loop ----------------------------------------------------------------------
    s, y = d.slide("C · ELECTRONIC  ·  PEOPLE IN THE LOOP", "Ask once, by whichever channel he has.",
                   "One question is open at a time. The first answer - Telegram or the site - wins, and it is learned.")
    d.node(s, 0.55, 1.85, 2.4, 0.86, "engine asks", "ask.py -> out/asks/*.json\nJHW_ASK_CHANNEL=bridge", AMBER)
    d.arrow_r(s, 3.02, 2.05, 0.45, AMBER)
    d.node(s, 3.55, 1.72, 2.85, 0.6, "jhw-ap-bot  ·  Telegram", "", GOLD)
    d.arrow_r(s, 3.02, 2.5, 0.45, CYAN)
    d.node(s, 3.55, 2.42, 2.85, 0.6, "web_ask.py  ·  every 5 s", "", CYAN)
    d.arrow_r(s, 6.47, 2.5, 0.45, CYAN)
    d.node(s, 7.0, 2.3, 2.75, 0.85, "Electronic chat", "/api/electronic-chat/*\nhistory + Questions tab", CYAN)
    d.node(s, 10.0, 1.85, 2.78, 0.86, "his answer", "written back into the\nsame ask file", VIOLET)
    d.line(s, 6.4, 2.0, 3.55, 0.03, GOLD)
    d.arrow_r(s, 9.77, 2.5, 0.2, CYAN)
    d.card(s, 0.55, 3.45, 6.05, 3.42, "The Electronic chat (the robot button)", [
        "History stored per user on the server (500 messages),",
        "so his PC and his phone show ONE conversation.",
        "",
        "Deterministic actions run BEFORE any model:",
        "  'skip / reject / don't apply <job>', pause, resume, stop",
        "  one match -> really skipped; several -> buttons; none -> said",
        "",
        "A model reply that CLAIMS an action when none ran is",
        "rewritten (CLAIM_RX). It once said 'marked as skipped'",
        "and nothing had been skipped."], CYAN, CARD, 10, 8.2)
    d.card(s, 6.73, 3.45, 6.05, 3.42, "Telegram (his) and Finish it myself", [
        "Plain-words questions (a model may rephrase, never answer),",
        "files as answers, next / skip / stop / pause, /password,",
        "standing rules, 'reject <job>' -> worker/skip-by-text.",
        "",
        "Finish it myself: snapshot.py saved the URL, the values",
        "(passwords as ***) and that site's cookies; restore() reopens",
        "it in the live browser via /novnc/live and waits up to 15 min.",
        "",
        "One hand-off at a time; 'Stop waiting', stopping the search,",
        "a skip or another hand-off ends the wait."], GOLD, CARD, 10, 8.2)

    # -- 15 the learning loop ---------------------------------------------------------------------------
    s, y = d.slide("C · ELECTRONIC  ·  THE LEARNING LOOP", "Asked once. Kept on DO. Used everywhere.",
                   "Every answer a person gives lands in ONE per-user store on jobhw.org and flows back to every place that fills a form.")
    d.node(s, 0.55, 1.85, 2.5, 0.85, "answer", "Telegram · form · web", AMBER)
    d.arrow_r(s, 3.12, 2.2, 0.4)
    d.node(s, 3.6, 1.85, 2.8, 0.85, "memory.sqlite (twin)", "human or site-confirmed only", VIOLET)
    d.arrow_r(s, 6.47, 2.2, 0.4)
    d.node(s, 6.95, 1.85, 2.6, 0.85, "learnsync.push", "every 60 s\nPOST worker/learned", VIOLET)
    d.arrow_r(s, 9.62, 2.2, 0.4)
    d.node(s, 10.1, 1.85, 2.68, 0.85, "profiles.sqlite (DO)", "per user, on jhw_data", CYAN)
    d.arrow_d(s, 11.37, 2.75, 0.4, CYAN)
    outs = [("learnsync.pull -> memory.sqlite (source 'server') + out/rules.json", 0.55),
            ("render_candidate_md -> the slot kit: a new slot starts knowing everything", 4.65),
            ("learned_sync.py at ship time -> his candidate.md ## learned_answers (add-only)", 8.75)]
    for t, x in outs:
        d._rect(s, x, 3.25, 4.03, 0.78, CARD2, CYAN, lw=1.0)
        d._text(s, x + 0.15, 3.38, 3.75, 0.6, t, 8.4, WHITE, BF, True)
    d.card(s, 0.55, 4.25, 6.05, 2.62, "What is NEVER learned (learned.is_junk, four doors)", [
        "widget words ('textbox', 'Select')",
        "start dates: computed, today + the notice period",
        "salaries: candidate.md is the ONE home, so an old",
        "  figure can never outrank a new one",
        "ID / passport numbers · a question back",
        "a MODEL's form value: stored as model:<via>, never synced"], RED, CARD, 10, 8.2)
    d.card(s, 6.73, 4.25, 6.05, 2.62, "New users: onboarding with Electronic", [
        "38 questions (profiles.BANK), 22 required, 10 sensitive,",
        "8 groups: Contact 10, Work authorization 6, Self-",
        "declaration 6, Experience 5, Compensation 4,",
        "Preferences 3, Availability 2, Languages 2.",
        "Salary and self-declarations ARE asked, each with",
        "'Prefer not to say'. No Start before it is complete (409);",
        "his account is exempt - his candidate.md is his profile."], CYAN, CARD, 10, 8.2)

    # -- 16 standing rules + truth -----------------------------------------------------------------------
    s, y = d.slide("C · ELECTRONIC  ·  STANDING RULES", "Said once, obeyed forever.",
                   "agent/flows/standing.py is the ONE home. A rule typed on Telegram is stored in out/rules.json and feeds the veto.")
    rules = [("FRENCH VETO", "a posting that requires French, is written in French, or has a French title is rejected before any model, tailor or apply - and again at hand-off", RED),
             ("START DATE", "today + the user's notice_period: 2 weeks 14 d, 1 month 30 d, 3 months 90 d, immediately 7 d; none written 30 d; dd.mm.yyyy on German forms", CYAN),
             ("SALARY", "by region from candidate.md (EU / Israel / US); 'base salary ..., plus bonus' only where the form names a bonus, variable pay, OTE or the package", GOLD),
             ("SELF-DECLARATION", "gender, race, veteran, disability: the user's own written answer, or nobody. Never a model, never a list's first row", VIOLET),
             ("APPLIED", "only on the SITE's own confirmation; 'Confirmed' (green) also needs the employer's mail FILED against that application", INDIGO),
             ("SITE ONLY", "a thank-you page without the mail is amber, not green; a mailbox that is not being read says so", AMBER)]
    for i, (t, b, c) in enumerate(rules):
        yy = 1.8 + i * 0.84
        d._rect(s, 0.55, yy, 12.23, 0.72, CARD, c, lw=1.0)
        d._rect(s, 0.55, yy, 0.05, 0.72, c)
        d._text(s, 0.8, yy + 0.13, 11.9, 0.26, t, 10.5, c, BF, True, space=1.2)
        d._text(s, 0.8, yy + 0.42, 11.9, 0.24, b, 8.6, BODY, BF)

    # -- 17 pool + bridge + restart -------------------------------------------------------------------
    s, y = d.slide("C · ELECTRONIC  ·  OTHER USERS", "Two sleeping stacks, wiped after use.",
                   "backend/app/pool.py leases a slot; agent/pool_agent.py (systemd, every 30 s) starts it, wipes it and runs restarts.")
    flow = [("lease", "Start by a signed-in user;\nhis account -> his own stack", CYAN),
            ("start", "slot.env with DERIVED\ntokens only", CYAN),
            ("run", "kit = HER candidate.md;\nher budget is charged", VIOLET),
            ("release", "logout · pause · stop ·\n600 s idle · 2 h if waited", AMBER),
            ("wipe", "containers, volume, folders;\nleftovers MEASURED first", RED)]
    for i, (n, sub, c) in enumerate(flow):
        x = 0.55 + i * 2.48
        d.node(s, x, 1.85, 2.2, 0.95, n, sub, c)
        if i < 4:
            d.arrow_r(s, x + 2.23, 2.26, 0.2, c)
    d.card(s, 0.55, 3.05, 6.05, 1.95, "Isolation, asserted by tests/test_pool.py", [
        "Slot token = HMAC(AUTOPILOT_TOKEN, 'worker:slotN')[:48];",
        "proxy token = HMAC(AGENT_PROXY_TOKEN, 'proxy:slotN')[:48].",
        "A slot never gets his tokens, Telegram, Tailscale,",
        "candidate.md, templates, ATS password or logs.",
        "A dirty slot is wiped before a new lease starts."], VIOLET, CARD, 10, 8.2)
    d.card(s, 6.73, 3.05, 6.05, 1.95, "Restart buttons (his account only)", [
        "POST /api/autopilot/restart {what: worker | browser | all}",
        "-> pool/desired carries restart {id, what} -> the host agent",
        "runs it ONCE -> pool/restarted {id, ok, out}. 'all' recreates",
        "the main stack, never the slots, never --remove-orphans."], RED, CARD, 10, 8.2)
    d.card(s, 0.55, 5.2, 12.23, 1.67, "Which address the sites see (his stack only)", [
        "jhw-ap-tailscale joins his tailnet and exits through his PC. Route switch on Job Scout: auto = his home IP only for a site that",
        "blocks the server (CloudFront 403) · home = every site · server = never. With home, apply_chrome_route() writes out/route/chrome_proxy",
        "and Chrome is relaunched once with --proxy-server. Every application records the address the site saw. Slots never get the bridge."],
        CYAN, CARD, 10, 8.2)

    # -- 18 models + wallet ------------------------------------------------------------------------------
    s, y = d.slide("D · THE MODELS", "Four vendors, so no shared failure domain.",
                   "All on DigitalOcean Serverless Inference. resume_consensus.CHAIN is the ONE home; llm.py routes roles to it.")
    vend = [("deepseek-v4.1-flash-1017", "DeepSeek", "head of the chain; answer, driver,\nextract, content, chat", CYAN),
            ("mistral-3-14B", "Mistral", "cheapest screen; fast, fallbacks,\nauditor of a deepseek author", VIOLET),
            ("openai-gpt-oss-120b", "OpenAI", "author in the chain;\ngate auditor", INDIGO),
            ("kimi-k2.6", "Moonshot", "speaks (Telegram humanizer);\ngate auditor; temperature 0.6", GOLD)]
    for i, (m, v, sub, c) in enumerate(vend):
        x = 0.55 + i * 3.1
        d._rect(s, x, 1.82, 2.88, 1.45, CARD, c, lw=1.25)
        d._rect(s, x, 1.82, 2.88, 0.05, c)
        d._text(s, x + 0.15, 1.96, 2.6, 0.22, v.upper(), 8.4, c, MONO, True, space=1.2)
        d._text(s, x + 0.15, 2.22, 2.65, 0.26, m, 9.5, WHITE, BF, True)
        d._text(s, x + 0.15, 2.55, 2.65, 0.66, sub, 7.9, MUTED, BF)
    d.card(s, 0.55, 3.48, 6.05, 1.55, "Where they sit, and what they may not do", [
        "Tailor: an author drafts, an auditor of a DIFFERENT vendor reviews",
        "Qualifier and choose panel: 2 of 3 vendors decide",
        "Release panel: 2 soldiers + 2 auditors, advisory only",
        "vision: nemotron-nano-12b-v2-vl · retired as DATA: 3 models"], VIOLET, CARD, 10, 8.2)
    d.card(s, 6.73, 3.48, 6.05, 1.55, "The wallet (llm_meter.py), code defaults", [
        "$10.00 / day global · $0.75 / day per user · 120 calls / h per user",
        "his account + the twin's proxy: 1500 / h and the whole $10",
        "unknown tokens charged $0.01, marked estimated",
        "fails OPEN on a storage fault, CLOSED on the budget (429)"], GOLD, CARD, 10, 8.2)
    d.card(s, 0.55, 5.22, 12.23, 1.65, "Gated BEFORE the call, recorded after, at four chokepoints", [
        "llm.chat · llm.complete · qwen.chat_stream · proxy.chat_completions (tests/test_security_console.py asserts gate before spend, and record).",
        "The twin reaches models ONLY through jobhw.org/v1 with its proxy token; a slot's calls are charged to its leaseholder.",
        "spend_watch.py: our ledger says WHO, DigitalOcean's balance says WHETHER; a model seen for the first time today is itself a finding."],
        CYAN, CARD, 10, 8.2)

    # -- 19 job sources --------------------------------------------------------------------------------
    s, y = d.slide("E · JOB SCOUT", "Where the jobs come from.",
                   "Seven credited sources (GET /api/credits is public because the licences require attribution). Last 30 days only.")
    src = [("boards_sweep.py", "31,647 company boards on 12 ATS, swept daily", "CC BY 4.0", CYAN),
           ("ats_feed.py", "daily ATS feed, checked every 6 h", "riley", CYAN),
           ("stapply.py", "EU + IL + CH/NO/IS/LI/GB dataset, DuckDB, 2 days", "CC0 1.0", VIOLET),
           ("techmap.py", "Israeli Tech Map, 2 days", "ODbL 1.0", VIOLET),
           ("startup_db.py", "Israeli startups -> their own boards, 7 days", "Apache-2.0", INDIGO),
           ("jsonld.py", "company careers pages, inside the sweep", "-", INDIGO),
           ("ever_jobs.py", "LIVE: 107 job boards, 39 ATS, 15 other, 100 per board", "MIT", GOLD)]
    for i, (m, what, lic, c) in enumerate(src):
        yy = 1.78 + i * 0.5
        d._rect(s, 0.55, yy, 8.0, 0.42, CARD, c, lw=0.9)
        d._text(s, 0.72, yy + 0.12, 1.9, 0.24, m, 8.4, c, MONO, True)
        d._text(s, 2.65, yy + 0.12, 4.6, 0.24, what, 8.6, WHITE, BF)
        d._text(s, 7.25, yy + 0.12, 1.2, 0.24, lic, 7.8, MUTED, MONO)
    d.card(s, 8.8, 1.78, 3.98, 3.42, "A search is a RUN", [
        "scout_run.py: 122 boards, or 161",
        "with a company (the 39 ATS added).",
        "Chunked, so Stop keeps what",
        "was found; Continue resumes.",
        "",
        "Aged by the OLDEST date seen:",
        "an edit does not make a posting new.",
        "'project manager' is searched in",
        "32 forms across languages (titles.py,",
        "a fixed list, never a model)."], CYAN, CARD, 10, 8.2)
    d.card(s, 0.55, 5.45, 12.23, 1.42, "Then 'Start Qualifying & Applying' turns the results into a campaign", [
        "Each job with an http(s) link becomes an item; a job already in a campaign is never queued twice. From here the control plane's",
        "order applies: screen all, tailor the qualified, then send. A board-listed job is resolved to the employer's own posting or skipped."],
        VIOLET, CARD, 10, 8.2)

    # -- 20 tailor + pipeline --------------------------------------------------------------------------
    s, y = d.slide("E · TAILOR + PIPELINE", "Documents that cannot lie.",
                   "electronic.py + resume_consensus.py write; tracker.py keeps one row per application.")
    d.card(s, 0.55, 1.8, 6.05, 3.0, "The Tailor", [
        "Author drafts; auditor = different model AND vendor",
        "(refused rather than faked when none is left).",
        "Depth floors: resume 900, cover 700, top-5 cover 500",
        "characters of prose; a thin draft -> the next model.",
        "A revision that drops an employer, loses > 20 % of the",
        "prose or empties a section is refused; > 60 % of bullets",
        "condemned refuses the whole audit round.",
        "Top-5 cover: exactly five reasons, each with proof."], CYAN, CARD, 10, 8.2)
    d.card(s, 6.73, 1.8, 6.05, 3.0, "The Pipeline (CRM board)", [
        "Stages: tailored, applied, hr_screen, tech, task, manager,",
        "final, offer, negotiation, signed, rejected.",
        "Drag-and-drop is optimistic and REVERTS on refusal.",
        "Notes are his testimony; mails are evidence: separate.",
        "Mail: gmail.readonly, two boxes, mailmatch floor 5;",
        "a tie leaves it unfiled with why_not.",
        "A label never moves a card. He drags his own cards."], VIOLET, CARD, 10, 8.2)
    d.card(s, 0.55, 5.0, 12.23, 1.87, "Read the delivered artifact", [
        "Names: resume_<employer>_<role>[_N].pdf, numbered from disk (docnames.py). Portfolio projects are selected by arithmetic and",
        "labelled 'matched'; nothing is padded in. The run log streams to the page and is written beside the documents.",
        "The release gate reads the TEXT back out of every DOCX and PDF it generated: the candidate's name and the job's terms must be there."],
        GOLD, CARD, 10, 8.2)

    # -- 21 test scope ----------------------------------------------------------------------------------
    s, y = d.slide("F · TEST SCOPE", "77 files in the battery. All offline.",
                   "Counted from do_tests() in ship.py; 988 ck( assertion sites across tests/ and backend/tests/ - a lower bound, not the run count.")
    groups = [("Electronic", "test_autopilot · test_pool · test_profiles · test_electronic_chat\ntest_electronic_actions · test_onboarding_ui", CYAN),
              ("Release", "test_gate_governance · test_gate_integrity · test_pipeline_architecture\ntest_twin_lock · test_model_chain · test_claude_md_size", VIOLET),
              ("Security", "test_secret_scan · test_chat_open_wallet · test_security_headers\ntest_security_console · test_alert_chain · authz (102 routes)", RED),
              ("Website", "test_pipeline_dnd · test_mobile_layout · test_frontend_symbols\ntest_resume_consensus · test_portfolio_and_top5 · tracker", INDIGO),
              ("Sources", "test_scout_run · test_boards_sweep · test_stapply · test_techmap\ntest_startup_db · test_careers_pages · test_credits", GOLD)]
    for i, (t, b, c) in enumerate(groups):
        yy = 1.8 + i * 0.7
        d._rect(s, 0.55, yy, 7.6, 0.6, CARD, c, lw=1.0)
        d._rect(s, 0.55, yy, 0.05, 0.6, c)
        d._text(s, 0.75, yy + 0.18, 1.4, 0.26, t, 9.5, c, BF, True)
        d._text(s, 2.1, yy + 0.07, 6.0, 0.5, b, 7.4, BODY, MONO)
    d.card(s, 8.4, 1.8, 4.38, 3.4, "How a check earns its place", [
        "It must be able to FAIL: break the",
        "thing it guards on a /tmp copy and",
        "watch it go red (a mutation).",
        "",
        "It runs like GitHub runs it:",
        "SHIP_GATES_OFFLINE=1, no network,",
        "read-only checkout, no Playwright.",
        "",
        "No test ssh-es the twin or touches",
        "his real memory or pipeline."], CYAN, CARD, 10, 8.2)
    d.card(s, 0.55, 5.45, 12.23, 1.42, "Before any autopilot ship: the autopilot-release-ready checklist", [
        "RUN the changed worker path (idle and None branches too) · will the deploy REPLACE what runs (bind-mounted code is force-recreated;",
        "a new module must be under agent/flows/, shipped AND mounted) · does every gate check measure THIS release · read the twin snapshot."],
        VIOLET, CARD, 10, 8.2)

    # -- 22 day one -------------------------------------------------------------------------------------
    s, y = d.slide("ONBOARDING", "Day one.", "In this order. Nothing here touches a droplet.")
    steps = [
        ("01", "Read CLAUDE.md, then docs/onboarding/FACTS.md", "The standing rules and the defect classes, then every fact with the file it was read from.", CYAN),
        ("02", "python ship.py --test", "The whole battery, offline. Changes nothing. Ends with 'tests only (--test). Nothing was deployed.'", CYAN),
        ("03", "Open jobhw.org as a NEW user", "Sign up, talk to the robot, answer the 38 onboarding questions, download your candidate.md.", VIOLET),
        ("04", "Read a job's screen on Job Scout", "Fit, Result, every model's vote, the job's own log. That is what the operator reads first.", VIOLET),
        ("05", "python jhw.py doctor", "The LOCAL apply sandbox (needs Docker Desktop). A different product from the website.", INDIGO),
        ("06", "grep docs/decisions/ for a rule's phrase", "Every rule has an incident behind it. Read the story before you question the rule.", INDIGO),
    ]
    for i, (num, cmd, why, c) in enumerate(steps):
        yy = 1.78 + i * 0.84
        d._rect(s, 0.55, yy, 12.23, 0.72, CARD, c, lw=1.0)
        d._rect(s, 0.55, yy, 0.05, 0.72, c)
        d._text(s, 0.78, yy + 0.24, 0.5, 0.26, num, 12, c, HB)
        d._text(s, 1.42, yy + 0.13, 10.9, 0.26, cmd, 11, WHITE, MONO, True)
        d._text(s, 1.42, yy + 0.42, 10.9, 0.24, why, 8.6, BODY, BF)

    # -- 23 the rules ------------------------------------------------------------------------------------
    s, y = d.slide("ONBOARDING", "Six rules you will be held to.",
                   "Each one is the shape of a defect that already happened on this project.")
    rules = [
        ("MODELS ADVISE, CODE DECIDES", "What is stored, applied, sent, skipped or restarted is decided by deterministic code. A reply never claims an action that did not run.", CYAN),
        ("APPLIED MEANS THE SITE SAID SO", "A click that throws no error is not a submission. Green 'Confirmed' needs the employer's mail filed against the application.", VIOLET),
        ("ONE HOME PER VALUE", "Salary, start date, the model chain, the twin address: each has one home, and a test derives the others.", INDIGO),
        ("ONE COMMAND PER PRODUCT", "python ship.py (+ --autopilot) for the website and Electronic; python jhw.py for the local sandbox. Never hand over a list of commands.", GOLD),
        ("VERIFY, THEN SPEAK", "py_compile, NUL count, the last line, a mutation that goes red. 'Should work' is not evidence; the output on screen is.", AMBER),
        ("SECRETS NEVER IN GIT, LOGS OR ARGV", "The repository is PUBLIC. Keys live in chmod-600 env files; passwords are *** in every log line.", RED),
    ]
    for i, (title, body, c) in enumerate(rules):
        yy = 1.78 + i * 0.84
        d._rect(s, 0.55, yy, 12.23, 0.72, CARD, c, lw=1.0)
        d._rect(s, 0.55, yy, 0.05, 0.72, c)
        d._text(s, 0.8, yy + 0.13, 11.9, 0.26, title, 10.5, c, BF, True, space=1.2)
        d._text(s, 0.8, yy + 0.42, 11.9, 0.24, body, 8.8, BODY, BF)

    p = d.save(OUT)
    print("wrote %s (%d slides)" % (p, len(Presentation(p).slides._sldIdLst)))
    return 0


if __name__ == "__main__":
    sys.exit(build())
