"""THE RECORDING OF A FAILED FORM (2026-12-26, agent/flows/recorder.py). Pure parts always; the whole thing against a local page when this machine
has a browser (JHW_CHROMIUM), else it says NOT MEASURED. No internet, an invented person, and nothing may ever be sent."""
import http.server
import json
import os
import sys
import tempfile
import threading
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent")]
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:400]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


try:
    import playwright.async_api  # noqa: F401
    HAVE = os.path.exists(os.getenv("JHW_CHROMIUM", "") or "-")
except Exception:
    HAVE = False
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
import recorder as RC  # noqa: E402
import recordings as RE  # noqa: E402

print("[1] the script")
steps = [{"act": "open", "q": "Apply", "value": "https://acme.example.org/form", "ok": True}, {"act": "fill", "q": "Name", "css": "#n", "value": 'Eva "E" Example', "ok": True},
         {"act": "list", "q": "Country", "css": "", "value": "Germany", "ok": False, "why": "saw\n[]"}, {"act": "select", "q": "Source", "css": "#s", "value": "LinkedIn", "ok": True},
         {"act": "check", "q": "Visa?", "value": "No", "ok": True}]
src = RC.script("https://jobs.example.org/1", steps)
compile(src, "x.play.py", "exec")
ck(src.rstrip().endswith("page.pause()") and ".submit" not in src and "Submit\"" not in src, "it ends with a pause, never with a submit")
ck("# OUR ENGINE FAILED HERE: saw []" in src and src.count("OUR ENGINE FAILED") == 1, "the field our engine could not operate is marked")
d = tempfile.mkdtemp(prefix="jhw_rec_")
fake = 'def test_example(page: Page) -> None:\n    page.goto("https://job-boards.greenhouse.io/acme/jobs/1")\n    page.get_by_role("textbox", name="City").fill("Berlin")\n'
open(os.path.join(d, "a.py"), "w").write(src)
open(os.path.join(d, "b.py"), "w").write('"""%s"""\n' % RC.MARK + fake)
ck(not RE.compile_dir(d, os.path.join(d, "kb"), log=lambda *_: None).get("greenhouse"), "invented answers never become knowledge")
open(os.path.join(d, "c.py"), "w").write(fake)
ck(RE._is_codegen(fake), "...a person's own recording still does")

print("[2] what it presses")
for t in ("Apply", "Apply now", "Jetzt bewerben", "I'm interested"):
    ck(bool(RC.APPLY.search(t)), "opens the form: %s" % t)
for t in ("Submit application", "Submit", "Apply with LinkedIn", "Send application", "Bewerbung absenden"):
    ck(not RC.APPLY.search(t), "never pressed: %s" % t)
ck(all("example.org" in RC.value_for(q) for q in ("Email", "Website")) and RC.value_for("Tell us about yourself") == "Example answer", "the person is invented")

print("[3] a real browser on a local form")
if not HAVE:
    print("  NOT MEASURED: no browser on this machine (set JHW_CHROMIUM)")
else:
    POSTS = []
    PAGES = {"/job": '<h1>Project Manager</h1><a href="/form" target="_blank">Apply now</a>',
             "/form": """<h1>Project Manager</h1><form action="/sent" method="post"><label for=f>First Name*</label><input id=f required>
<label for=s>Source*</label><select id=s required><option value="">Select...</option><option value=1>LinkedIn</option></select>
<div><label for=b>Department*</label><input id=b role=combobox aria-autocomplete=list required></div>
<fieldset><legend>Visa?*</legend><label><input type=radio name=v required>Yes</label><label><input type=radio name=v>No</label></fieldset>
<fieldset aria-required=true><legend>Office?*</legend><label><input type=checkbox name=l required>Berlin</label><label><input type=checkbox name=l required>Paris</label></fieldset>
<button>Submit application</button></form><script>setTimeout(()=>document.forms[0].submit(),2500);setTimeout(()=>document.querySelector('button').click(),3000)</script>"""}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.end_headers()
            self.wfile.write(PAGES.get(self.path, "").encode())

        def do_POST(self):
            POSTS.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    import asyncio
    r = asyncio.run(RC.record("http://127.0.0.1:%d/job" % s.server_port, "Project Manager", d, log=lambda *_: None))
    ok = {f["q"]: f["ok"] for f in r["fields"]}
    ck(ok == {"First Name": True, "Source": True, "Department": False, "Visa?*": True, "Office?*": True}, "every question is recorded; the broken list is named", (ok, r["stopped"]))
    ck(r["missing"] == ["Department"], "one tick answers a group", r["missing"])
    ck(POSTS == [], "the page tried to send itself twice and nothing left", POSTS)
    ck([os.path.splitext(f)[1] for f in r["files"]] == [".json", ".py", ".zip", ".png"], "recording, script, trace and picture", r["files"])
    compile(open(r["files"][1], encoding="utf-8").read(), "x", "exec")
    ck("eva" not in json.dumps(r["fields"]).lower(), "the question list carries no answers")

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
