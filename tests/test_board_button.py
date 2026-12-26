"""HIMALAYAS, AS HE PRESSES IT (2026-12-26): Apply now -> "I'm ready to apply" in a pop-up -> the employer's own form. Signed out, the same button only leads to
a sign-up page: that is said to him, once and in words he can act on. A real browser on copies of the pages (JHW_CHROMIUM), else NOT MEASURED."""
import os
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_board_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), ROOT]
CHROME = os.getenv("JHW_CHROMIUM", "")
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:400]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


import autopilot_worker as w  # noqa: E402
w.log = lambda *a: None
B = "https://himalayas.app/companies/acme-it/jobs/project-manager"
IT = {"id": "i", "url": B, "title": "Project Manager", "company": "Acme IT"}
FORM = "https://job-boards.greenhouse.io/acmeit/jobs/2"
print("[1] what he is told")
u, why = w.board_exit(IT, open_=lambda b, h: ("https://himalayas.app/signup/talent?redirect=x", "Sign up"))
ck(u == "" and "sign in" in why and "himalayas.app" in why and "live browser" in why, "signed out: he is told what to do", why)
ck(w.board_exit(IT, open_=lambda b, h: (FORM, "Project Manager at Acme IT"))[0] == FORM, "signed in: the employer's form")
import episodes as EP  # noqa: E402
ck(EP.kind_of("Not sent: only listed on himalayas.app - " + why) == "NEEDS_HIS_ANSWER", "a missing sign-in is his to do, not a fault of the form code", EP.kind_of(why))

mailed = []
w.employer_posting, w.by_email = (lambda it, **k: ("", why)), (lambda *a, **k: mailed.append(a) or ("emailed", "x"))
w.report, w.control = (lambda *a, **k: {"ok": True}), (lambda: "")
got = w.n_apply({"item": dict(IT), "apply_url": "", "apply_tries": 0})
ck(got["outcome"] == "board_only" and "Waiting for you" in got["outcome_why"] and not mailed, "the form is one sign-in away: nobody gets a mail instead", got)

print("[2] the pages")
AD = "<div><a href='https://ads.example.net/x' rel=sponsored target=_blank>APPLY NOW</a></div>"
IN = "<h1>Project Manager</h1><p>Acme IT</p>" + AD + """<button onclick="document.getElementById('m').hidden=false">Apply now</button>
<div id=m role=dialog hidden><button>Generate cover letter with AI</button><button>Generate resume with AI</button><button>Apply now with AI</button><a href='https://himalayas.app/go/token' target=_blank>I'm ready to apply</a><button>Don't show this again</button></div>"""
PAGES = {B: IN, "https://himalayas.app/go/token": "<script>location.href='%s'</script>" % FORM, FORM: "<h1>Project Manager</h1><p>Acme IT is hiring.</p><form>First Name<input></form>" + "x " * 400,
         B + "-out": "<h1>Project Manager</h1><a href='https://himalayas.app/signup/talent?redirect=x'>Apply now</a>", "https://himalayas.app/signup/talent?redirect=x": "<h1>Sign up</h1>",
         B + "-direct": "<h1>Project Manager</h1><a href='%s' target=_blank>Apply on company site</a>" % FORM, "https://ads.example.net/x": "ad",
         B + "-stuck": "<h1>Project Manager</h1><button>Apply now</button>"}
if not os.path.exists(CHROME or "-"):
    print("  NOT MEASURED: no browser on this machine (set JHW_CHROMIUM)")
else:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, executable_path=CHROME, args=["--headless=shell", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"])
        ctx = b.new_context()
        ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=PAGES[r.request.url]) if r.request.url in PAGES else r.abort())
        mine = ctx.new_page()
        ck(w.press_through(ctx, B, presses=1)[0] != FORM, "one press is not enough: this is how it failed")
        url, text = w.press_through(ctx, B)
        ck(url == FORM and w.confirms(text, "Project Manager", "Acme IT"), "Apply now, then 'I'm ready to apply', then the employer's form", url)
        ck(len(ctx.pages) == 1 and ctx.pages[0] is mine, "every tab it opened is closed, his own stays", [x.url for x in ctx.pages])
        ck(w.press_through(ctx, B + "-direct")[0] == FORM, "a board without the pop-up works as before")
        ck(w.SIGN_IN.search(w.press_through(ctx, B + "-out", keep_sign_in=True)[0]) and len(ctx.pages) == 2, "signed out: the sign-in page stays open for him")
        url, _ = w.press_through(ctx, B + "-stuck")
        ck(w.is_board(url) or not url, "a button that does nothing ends", url)
        b.close()

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
