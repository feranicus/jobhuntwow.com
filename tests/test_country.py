"""WHICH COUNTRY'S PAPERS (28 Dec 2026, his order): his German, Israeli and US papers, his button "Wrong country resume", and scoring that always ends in a verdict. Real functions on a throwaway store; the models are stubs, the people are invented."""
import asyncio
import json
import os
import re
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP, ME = tempfile.mkdtemp(prefix="jhw_country_"), "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"), AUTOPILOT_USERS=ME, JHW_AUTOPILOT="1",
                  SESSION_SECRET="t" * 40, ALERTS_ENABLED="0", ALERT_DELIVERY="0", JHW_EGRESS_LOOKUP="0", JHW_JEVSTEP="0", DO_INFERENCE_KEY="test-value")
sys.path[:0] = [os.path.join(ROOT, "backend"), ROOT]
from app import autopilot as AP, baseline as B, countryfix as CF, electronic as E, llm, main as M, qualify as Q, rebuild as RB, resume_consensus as RC, tracker as T, usjob as US  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (str(d)[:600],)) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


US_NOTE = "I provide my services through my US company, Example LLC, registered in Delaware, on a B2B contract basis."
IL_NOTE = "I returned to Israel after 16 years in Germany and need no work permit on your side."
PROFILE = ("## identity\n- full_name: Eva Example\n\n## contact\n- email: eva@example.org\n- city: Friedberg\n- country: Germany\n\n## us_presence\n- us_company: Example LLC\n- us_address_line: 1 Example Road\n- us_city: Lewes\n"
           "- us_state_code: DE\n- us_postal_code: \"19958\"\n- us_phone: \"+13025550100\"\n- us_cover_letter_note: \"%s\"\n\n## il_presence\n- il_city: Ashdod\n- il_country: Israel\n- il_phone: \"+972520000000\"\n- il_cover_letter_note: \"%s\"\n\n"
           "## work_experience\n- work_1:\n    company: Acme\n" % (US_NOTE, IL_NOTE)) + "experience " * 30
CV = "Eva Example\n%s\n\nPROFESSIONAL EXPERIENCE\nSenior Project Manager | Acme | 2020 - Present\n- Led the %s programme of 40 people.\n" + "She plans, leads and delivers. " * 40
seen = []


async def fake(ptxt, jd, **kw):
    seen.append({"profile": ptxt, "lang": kw.get("language") or kw.get("lang"), "kw": kw})
    return {"resume": {"headline": "H", "summary": "s" * 400, "highlights": ["h"], "skills": ["a"], "experience": [{"title": "PM", "company": "Acme", "bullets": ["b" * 200]}], "earlier": [], "all_employers": ["Acme"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "o", "reasons": [{"headline": "Reason %d." % i, "why": "w" * 80} for i in range(1, 6)], "close": "THE CLOSE LINE.", "closing": "Kind regards,"}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0, "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}


E.RC.tailor = fake
TXT = "We are hiring a remote project manager to own the delivery of our cloud platform and to lead the team. " * 4


def write(location, company="Acme Works", **kw):
    m = asyncio.run(E.generate(E.GenerateReq(jd={"title": "Project Manager", "company": company, "location": location, "text": kw.pop("text", TXT)}, profile=PROFILE, **kw), _user=ME))
    d = E.job_dir(ME, m["job_id"])
    out = {}
    for f in m["files"]:
        if f.endswith(".docx"):
            with zipfile.ZipFile(os.path.join(d, f)) as z:
                out["cover" if f.startswith("cover") else "resume"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", z.read("word/document.xml").decode("utf-8")))
    return m, out


print("[1] the baseline of each country")
B.save(ME, "de.pdf", CV % ("Friedberg, Germany", "MAINBASE"))
B.save(ME, "il.pdf", CV % ("Ashdod, Israel", "ILBASE"), "IL")
ck(B.get(ME)["name"] == "de.pdf" and B.get(ME, "IL")["name"] == "il.pdf" and B.get(ME, "US")["name"] == "de.pdf", "Israel has its own; the US uses the German one")
try:
    B.save(ME, "x.pdf", CV % ("x", "x"), "FR")
    ck(False, "an unknown country is refused")
except ValueError:
    ck(B.get(ME)["name"] == "de.pdf", "an unknown country is refused, and the main one is untouched")
m, d = write("Tel Aviv, Israel")
ck("ILBASE" in seen[-1]["profile"] and "MAINBASE" not in seen[-1]["profile"], "a job in Israel is written from his Israeli resume")
ck(m["country"] == "IL" and IL_NOTE in d["cover"] and "Ashdod, Israel" in d["cover"] and "+972 52 000 0000" in d["resume"] and "Friedberg" not in d["resume"].split("Acme")[0] and US_NOTE not in d["cover"], "his Israeli address, phone and paragraph", d["resume"][:200])
m, d = write("Berlin, Germany")
ck("MAINBASE" in seen[-1]["profile"] and m["country"] == "" and "Friedberg" in d["resume"] and IL_NOTE not in d["cover"] and US_NOTE not in d["cover"], "Germany: the German one, no paragraph of another country")
m, d = write("Austin, TX")
ck("MAINBASE" in seen[-1]["profile"] and m["country"] == "US" and "1 Example Road" in d["resume"] and "+13025550100" in d["resume"] and US_NOTE in d["cover"], "US: the German resume with the US address, US phone and the paragraph about his US company")

print("[2] his button Wrong country resume")


def job(i, company, location, jid="", state="hold"):
    now = int(time.time())
    with AP._lock, AP._con() as c:
        c.execute("INSERT OR REPLACE INTO items(id, campaign, owner, url, title, company, location, state, why, job_id, created, updated) VALUES (?, 'c1', ?, ?, 'Project Manager', ?, ?, ?, '', ?, ?, ?)", (i, ME, "https://jobs.%s.test" % i, company, location, state, jid, now, now))
    return AP.item_owner(i)


with AP._lock, AP._con() as c:
    c.execute("INSERT INTO campaigns(id, owner, state, params) VALUES ('c1', ?, 'active', '{}')", (ME,))
m, d = write("Remote", "Bluebird Inc")
JID = m["job_id"]
ck(m["country"] == "" and US.place_unknown("Remote"), "a posting that names no country is read as Germany / EU")
it = job("i1", "Bluebird Inc", "Remote", JID)
ck(not CF.save(ME, it, "FR")["ok"], "only the countries on the list")
r = CF.save(ME, it, "US")
ck(r["ok"] and AP.item_owner("i1")["location"] == "United States" and T.get(JID)["location"] == "United States", "the job and its card carry his country from now on", r)
st = {}


async def press(user, iid, country):
    out = await M.autopilot_item_country(iid, M.CountryReq(country=country), user=user)
    await asyncio.sleep(0)
    return out


from fastapi import HTTPException  # noqa: E402
called, keep = [], RB.redo
RB.redo = lambda o, j, generate=None: bool(called.append((o, j))) or True
out = asyncio.run(press(ME, "i1", "US"))
ck(out["ok"] and out["redo"] and called == [(ME, JID)] and "USA" in out["note"], "the button writes both documents again", out)
for who, iid in (("other@example.org", "i1"), (ME, "nope")):
    try:
        asyncio.run(press(who, iid, "US"))
        ck(False, "only his own jobs")
    except HTTPException as e:
        ck(e.status_code == 404 and len(called) == 1, "only his own jobs (%s)" % iid)
job("i2", "Greyfox", "Remote")
out = asyncio.run(press(ME, "i2", "DE"))
ck(out["ok"] and not out["redo"] and len(called) == 1 and "no documents yet" in out["note"], "a job without documents keeps the correction for later", out)
job("i3", "Redowl", "Remote", JID, "working")
ck("right now" in asyncio.run(press(ME, "i3", "CA"))["note"] and len(called) == 1, "never under the hands of the worker")
with AP._lock, AP._con() as c:
    c.execute("DELETE FROM country_fix WHERE item='i3'")
    c.execute("DELETE FROM items WHERE id='i3'")
CF.save(ME, AP.item_owner("i1"), "US")
RB.redo = keep
m, d = write("Remote", "Bluebird Inc", job_id=JID)
ck(m["country"] == "US" and m["country_by"] == "him" and US_NOTE in d["cover"] and "1 Example Road" in d["resume"], "written again: the US address and paragraph, although the posting says only Remote", (m["country"], m.get("country_by")))
s = CF.shown(ME, AP.item_owner("i1"))
ck(s["label"] == "USA" and s["by"] == "you" and s["papers"].startswith("USA"), "the job's window says so", s)
m, d = write("Remote", "Greyfox", item="i2")
ck(m["language"] == "de" and m["country"] == "" and US_NOTE not in d["cover"], "Germany: completely in German, also for an English posting", m["language"])
m, d = write("Remote", "Bluebird")
ck(m["country"] == "US", "learned: the next job of that company that names no country is a US job", m["country"])
m, d = write("Munich, Germany", "Bluebird")
ck(m["country"] == "", "...but a place in the posting always wins over what was learned")
CF.save(ME, job("i4", "Bluebird LLC", "Remote"), "CA")
ck(CF.learned(ME, "Bluebird") == {} and CF.learned("other@example.org", "Bluebird") == {}, "two different answers teach nothing, and nobody else's jobs are touched")
ck("Bluebird Inc" in CF.log_text(ME) and "you said USA" in CF.log_text(ME) and "WRONG COUNTRY" in AP.read_log("whyno").decode(), "the log What it learned lists it", CF.log_text(ME))

print("[3] old papers are noticed per country")
card = T.get(JID)
ck(RB._sha(ME, dict(card, location="Haifa, Israel")) == B.get(ME, "IL")["sha"] and RB._sha(ME, dict(card, location="Berlin")) == B.get(ME)["sha"], "a new Israeli resume makes only Israeli papers old")

print("[4] every scoring ends in a verdict")
ck(Q.settle([("a", 8, ""), ("b", 3, "")], bar=5)["verdict"] == "qualified" and Q.settle([("a", 6, ""), ("b", 2, "")], bar=5)["verdict"] == "rejected" and Q.settle([("a", 8, ""), ("b", None, "")], bar=5) == {}, "one against one: the average decides; one single answer decides nothing")
sent = []


class Resp:
    def __init__(self, code):
        self.status_code, self.text = code, "x"

    def json(self):
        return {"choices": [{"message": {"content": "{\"score\": 7}"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 5}}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class Client:
    codes = [200]

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, **kw):
        sent.append(dict(kw["json"]))
        return Resp(Client.codes[min(len(sent), len(Client.codes)) - 1])


hx = llm.httpx.AsyncClient
llm.httpx.AsyncClient = Client
try:
    asyncio.run(llm.complete("answer3", [{"role": "user", "content": "q"}], max_tokens=700, quiet=True))
    ck(len(sent) == 1 and sent[0].get("reasoning_effort") == "none" and sent[0]["max_tokens"] == 700, "a scoring call does not think its answer away", sent)
    sent.clear()
    Client.codes = [400, 200]
    asyncio.run(llm.complete("answer3", [{"role": "user", "content": "q"}], max_tokens=700, quiet=True))
    ck(len(sent) == 2 and "reasoning_effort" not in sent[1] and sent[1]["max_tokens"] >= 2500, "a model that refuses the setting is asked again with room to think", sent)
    sent.clear()
    Client.codes = [200]
    asyncio.run(llm.complete("answer3", [{"role": "user", "content": "q"}], max_tokens=700))
    ck("reasoning_effort" not in sent[0], "every other call stays as it was")
finally:
    llm.httpx.AsyncClient = hx

print("[5] on the page")
sc = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck(all(x in sc for x in (">Send alt emails</button>", ">Wrong country resume</button>", "onClick={() => rightCountry(k)}", "onClick={altEmails}", "Number(camp.found.done)")), "both buttons and the count of found jobs")
ck(set(re.findall(r'\["([A-Z]{2})", "', sc)) == set(CF.COUNTRIES), "the page offers exactly the countries the server knows", re.findall(r'\["([A-Z]{2})", "', sc))
print("test_country: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
