"""SIGN IN WITH GOOGLE (2026-12-26): his own session in the live browser, no password typed, back to e-mail when Google asks for one. Pages are copies served by
interception under the real host names. Real browser (JHW_CHROMIUM), else NOT MEASURED. The addresses are invented."""
import asyncio
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.update(JHW_OUT=tempfile.mkdtemp(prefix="jhw_goo_"))
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent")]
CHROME = os.getenv("JHW_CHROMIUM", "")
import google_in as G  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:400]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


print("[1] which button")
for t, want in (("Sign in with Google", 1), ("Continue with Google", 1), ("Mit Google anmelden", 1), ("Apply with Google", 0), ("Autofill with Google", 0), ("Google Maps", 0)):
    ck(bool(G.BUTTON.search(t) and "oogle" in t) == bool(want), "%r is %s sign-in" % (t, "a" if want else "no"))
print("[2] the pages")
S, A = "https://careers.acme.example.net", "https://accounts.google.com/"
LOGIN = "<h1>Sign in</h1><input type=text><input type=password><button onclick=\"%s\">Sign in with Google</button>"
TILE = "<h1>Choose an account</h1><div role=link data-identifier='Someone@example.net' onclick=\"location.href='" + S + "/wrong'\">Someone</div><div role=link data-identifier='Eva@example.org' onclick=\"%s\">Eva</div>"
OUT = "opener.location.href='" + S + "/form';window.close()"
PAGES = {
    S + "/login": LOGIN % ("location.href='" + A + "choose'"), A + "choose": TILE % ("location.href='" + A + "consent'"),
    A + "consent": "<h1>Acme wants to know your name, email address and profile picture</h1><button onclick=\"location.href='" + S + "/form'\">Continue</button>",
    S + "/login?pop": LOGIN % ("window.open('" + A + "pop','g','width=400,height=400')"), A + "pop": TILE % OUT,
    S + "/login?pw": LOGIN % ("location.href='" + A + "pw'"), A + "pw": "<h1>Sign in</h1><input type=email>",
    S + "/login?more": LOGIN % ("location.href='" + A + "more'"), A + "more": "<h1>Acme wants access</h1><p>Read your Gmail messages</p><button onclick=\"location.href='" + S + "/form'\">Continue</button>",
    S + "/login?other": LOGIN % ("location.href='" + A + "other'"), A + "other": "<div data-identifier='someone@example.net'>Someone</div>",
    S + "/form": "<h1>Application</h1><input><input><input><input>", S + "/wrong": "wrong person",
    S + "/open": "<h1>Apply</h1>" + "<input>" * 6 + "<button>Continue with Google</button>", S + "/register": "<input><input type=password><input type=password><button>Sign up with Google</button>"}
if not os.path.exists(CHROME or "-"):
    print("  NOT MEASURED: no browser on this machine (set JHW_CHROMIUM)")
else:
    from playwright.async_api import async_playwright

    async def go():
        async with async_playwright() as p:
            b = await p.chromium.launch(headless=True, executable_path=CHROME, args=["--headless=shell", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"])
            for path, ok, end, words, what in (("/login", True, "/form", "in", "signed in: account, name and e-mail, in"), ("/login?pop", True, "/form", "in", "the same in a pop-up window"),
                                               ("/login?pw", False, "/login?pw", "live browser", "not signed in: nothing typed, back on the site, and he is told what to do"),
                                               ("/login?more", False, "/login?more", "more than his name", "a site that wants his mail gets nothing"),
                                               ("/login?other", False, "/login?other", "", "somebody else's Google account is never chosen")):
                ctx = await b.new_context()
                typed = []

                async def serve(r):
                    u = r.request.url
                    await (r.fulfill(status=200, content_type="text/html", body=PAGES[u]) if u in PAGES else r.abort())
                await ctx.route("**/*", serve)
                pg = await ctx.new_page()
                pg.set_default_timeout(8000)
                await pg.goto(S + path)
                got = await G.enter(pg, ["eva@example.org"], log=typed.append)
                ck(got[0] is ok and words in got[1] and pg.url == S + end and len(ctx.pages) == 1, what, (got, pg.url, len(ctx.pages)))
                await ctx.close()
            ctx = await b.new_context()
            await ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=PAGES.get(r.request.url, "")))
            pg = await ctx.new_page()
            for path, want in (("/login", True), ("/open", False), ("/register", False), ("/form", False)):
                await pg.goto(S + path)
                ck(await G.offered(pg) is want, "%s %s a sign-in page with Google" % (path, "is" if want else "is not"))
            os.environ["JHW_ATS_ALLOW_SSO"] = "0"
            await pg.goto(S + "/login")
            ck((await G.enter(pg, ["eva@example.org"]))[0] is False and pg.url.endswith("/login"), "switched off means off")
            os.environ.pop("JHW_ATS_ALLOW_SSO")
            await b.close()
    asyncio.run(go())
src = open(os.path.join(ROOT, "agent", "flows", "google_in.py"), encoding="utf-8").read()
ck(".fill(" not in src and ".type(" not in src and "press_sequentially" not in src, "this file cannot type anything")

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
