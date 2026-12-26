"""WORKDAY'S SIGN-IN (2026-12-26, wlt, 18 Dec: "auth fields: email=False password=True" twice, 50 seconds each, then given up). The page copied from the live
one: named boxes, a robot trap, a filter over the button. Something lies over the email box. Real browser (JHW_CHROMIUM), else NOT MEASURED."""
import asyncio
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_wdl_")
os.environ.update(JHW_OUT=TMP, JHW_MEMORY=os.path.join(TMP, "m.sqlite"))
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent")]
CHROME = os.getenv("JHW_CHROMIUM", "")
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:400]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


FORM = """<div><label for=input-4>Email Address<span>*</span></label><input id=input-4 type=text autocomplete=email data-automation-id=email style="width:300px;height:30px"></div>
<div><label for=input-5>Password<span>*</span></label><input id=input-5 type=password autocomplete=current-password data-automation-id=password style="width:300px;height:30px"></div>
<label for=bee>Enter website. This input is for robots only, do not enter if you're human.</label><input id=bee name=website data-automation-id=beecatcher style="width:1px;height:0;clip-path:polygon(0 0,0 0,0 0,0 0)">"""
OVER = "<div style='position:fixed;left:0;top:0;width:100%;height:70px;background:#fff8'>Cookies <button data-automation-id=legalNoticeDeclineButton>Decline</button></div>"
if not os.path.exists(CHROME or "-"):
    print("  NOT MEASURED: no browser on this machine (set JHW_CHROMIUM)")
else:
    import workday as W
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            b = await p.chromium.launch(headless=True, executable_path=CHROME, args=["--headless=shell", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"])
            for name, html in (("the plain page", FORM), ("a banner over the email box", FORM + OVER)):
                pg = await b.new_page()
                pg.set_default_timeout(8000)
                await pg.set_content(html)
                t0 = time.time()
                r = await W._fill_auth_fields(pg, "eva@example.org", "Not-a-real-1!")
                got = [await pg.input_value("#input-4"), await pg.input_value("#input-5"), await pg.input_value("#bee")]
                ck(r["email"] and r["password"] and got == ["eva@example.org", "Not-a-real-1!", ""], "%s: both boxes filled, the trap left alone" % name, (r, got))
                ck(time.time() - t0 < 12, "%s: in seconds" % name, round(time.time() - t0, 1))
            await b.close()
    asyncio.run(go())

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
