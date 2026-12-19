"""ever_jobs - the LIVE half of Job Scout: the Ever Jobs sidecar (github.com/ever-co/jobs, MIT).

One POST to http://ever-jobs:3001/api/jobs/search fans out to 160+ sources - LinkedIn, Indeed,
Glassdoor, Google Jobs and the other search boards, the company career APIs, and (when a company
is named) the 39 ATS boards via `companySlug`. This module turns that answer into the same job
shape Job Scout already renders from ats_feed, under the same rules:

  * nothing older than ats_feed.MAX_AGE_DAYS, and a job with no date is dropped - "within a month"
    cannot be shown for it (the operator's rule, 9 Dec 2026);
  * only http(s) URLs reach the page - the sources are third-party text;
  * the sidecar being down, unconfigured or slow is REPORTED, never rendered as "no jobs";
  * tests reach no network: post() is the one injected seam.
"""
import datetime as _dt
import json
import os
import time
import urllib.error
import urllib.request

try:
    from . import ats_feed, engagement
except ImportError:                       # `python backend/app/ever_jobs.py` (ship.py runs it so)
    import sys as _sys
    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ats_feed                       # noqa: E402
    import engagement                     # noqa: E402

TIMEOUT_S = int(os.getenv("EVER_JOBS_TIMEOUT_S", "90"))      # the sidecar's own fan-out stops at 60 s
# Per SOURCE, not per search (README: default 15, clamped to EVER_JOBS_MAX_RESULTS_WANTED=1000).
# 25 was our own choice and it was the ceiling on every board - 100 is still 1/10 of the clamp.
PER_SOURCE = int(os.getenv("EVER_JOBS_RESULTS_PER_SOURCE", "100"))
# WHAT EVER JOBS CAN SEARCH, copied from its README `siteType` table at the PINNED commit
# (deploy_direct.EVER_JOBS_SHA). It has no endpoint that lists them, so this is a copy - and it is
# labelled as one on the Sources panel. Search boards run on every live search; ATS boards only when
# a company is named (Ever Jobs skips them without companySlug); company career sites run on every search.
SITES_SEARCH = ['linkedin', 'indeed', 'zip_recruiter', 'glassdoor', 'google', 'bayt', 'naukri', 'bdjobs', 'internshala', 'exa', 'upwork', 'remoteok', 'remotive', 'jobicy', 'himalayas', 'arbeitnow', 'weworkremotely', 'usajobs', 'adzuna', 'reed', 'jooble', 'careerjet', 'dice', 'simplyhired', 'wellfound', 'stepstone', 'monster', 'careerbuilder', 'builtin', 'snagajob', 'dribbble', 'themuse', 'workingnomads', 'fourdayweek', 'startupjobs', 'nodesk', 'web3career', 'echojobs', 'jobstreet', 'careeronestop', 'arbeitsagentur', 'hackernews', 'landingjobs', 'findwork', 'jobdataapi', 'authenticjobs', 'cryptojobslist', 'jobspresso', 'higheredjobs', 'fossjobs', 'larajobs', 'pythonjobs', 'drupaljobs', 'realworkfromanywhere', 'golangjobs', 'wordpressjobs', 'talroo', 'infojobs', 'jobtechdev', 'francetravail', 'navjobs', 'jobsacuk', 'jobindex', 'getonboard', 'freelancercom', 'joinrise', 'canadajobbank', 'reliefweb', 'undpjobs', 'devitjobs', 'pyjobs', 'vuejobs', 'conservationjobs', 'coroflot', 'berlinstartupjobs', 'railsjobs', 'elixirjobs', 'crunchboard', 'cryptocurrencyjobs', 'hasjob', 'icrunchdata', 'swissdevjobs', 'germantechjobs', 'virtualvocations', 'nofluffjobs', 'greenjobsboard', 'eurojobs', 'opensourcedesignjobs', 'academiccareers', 'remotefirstjobs', 'djinni', 'headhunter', 'habrcareer', 'mycareersfuture', 'jobsinjapan', 'duunitori', 'jobsch', 'guardianjobs', 'androidjobs', 'iosdevjobs', 'devopsjobs', 'functionalworks', 'powertofly', 'clojurejobs', 'ecojobs', 'jobsbylevel', 'simplifyjobs']
SITES_ATS = ['ashby', 'greenhouse', 'lever', 'workable', 'smartrecruiters', 'rippling', 'workday', 'recruitee', 'teamtailor', 'bamboohr', 'personio', 'jazzhr', 'icims', 'taleo', 'successfactors', 'jobvite', 'adp', 'ukg', 'breezyhr', 'comeet', 'pinpoint', 'manatal', 'paylocity', 'freshteam', 'bullhorn', 'trakstar', 'hiringthing', 'loxo', 'fountain', 'deel', 'phenom', 'jobylon', 'homerun', 'jobscore', 'talentlyft', 'crelate', 'ismartrecruit', 'recruiterflow', 'inhire']
SITES_COMPANY = ['amazon', 'apple', 'microsoft', 'nvidia', 'tiktok', 'uber', 'cursor', 'google_careers', 'meta', 'netflix', 'stripe', 'openai', 'ibm', 'boeing', 'zoom']


# EVERY category Ever Jobs has (README "Choosing sources by category"), named explicitly so the
# fan-out never depends on an image default like DEFAULT_SITE_NAMES. "ats" selects the 39 ATS
# boards only when a company is named (companySlug); without one Ever Jobs skips them by design.
ALL_CATEGORIES = ["job-board", "niche", "regional", "remote", "government", "freelance", "company", "ats"]

# Ever Jobs careerLevel.level -> the four levels the Scout filter speaks.
_LEVEL = {"internship": "intern", "new_grad": "entry", "entry": "entry", "mid": "mid"}


def _log(**k):
    try:
        print(json.dumps(k), flush=True)
    except Exception as e:                # an event line must never cost the search
        print("ever_jobs log failed: %s" % type(e).__name__, flush=True)


def _health(timeout=3):
    """Is the sidecar up AT ALL? -> True / False / None (could not ask). Read-only, 3 s."""
    try:
        with urllib.request.urlopen(_url() + "/health", timeout=timeout) as r:
            return 200 <= r.status < 300
    except urllib.error.HTTPError:
        return True                       # it answered, so it is alive
    except Exception:
        return False


def _why_dropped(e, secs, alive):
    """NAME WHAT WE SAW. 'RemoteDisconnected' alone cannot tell a dead sidecar from a cut search."""
    base = "live sources unreachable: %s after %ds" % (type(e).__name__, secs)
    if alive is False:
        return base + " - the Ever Jobs service is not answering /health either (down or restarting; a search that kills it reads exactly like this)"
    if alive is True:
        return base + " - the Ever Jobs service is up, so it was THIS search that was cut off, not the service"
    return base


def _url():
    return os.getenv("EVER_JOBS_URL", "http://ever-jobs:3001").rstrip("/")


def _key():
    return os.getenv("EVER_JOBS_API_KEY", "").strip()


def _post(url, body, headers, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _loc(v):
    if isinstance(v, dict):
        return ", ".join(str(v.get(k)) for k in ("city", "state", "country") if v.get(k))
    return str(v or "")


def _level(j):
    cl = j.get("careerLevel")
    lv = (cl.get("level") if isinstance(cl, dict) else cl) or ""
    return _LEVEL.get(str(lv), "senior" if lv else "")


def to_job(j: dict, cutoff: str):
    """One Ever Jobs job -> the Scout shape, or (None, why) when it must not be shown."""
    url = ats_feed._safe_url(j.get("jobUrlDirect") or j.get("applyUrl") or j.get("jobUrl"))
    title = str(j.get("title") or "").strip()
    if not url or not title:
        return None, "no_url_or_title"
    d = ats_feed._date(j.get("datePosted"))
    if not d:
        return None, "undated"
    if d.isoformat() < cutoff:
        return None, "too_old"
    import hashlib
    # THE ENGAGEMENT IS READ HERE, where the whole listing is still in hand (2026-12-18): the board's own
    # jobType, the ATS employmentType, a daily/hourly compensation and the description's words.
    eng = engagement.small(engagement.classify(title, str(j.get("description") or ""), j.get("jobType"),
                                               str(j.get("employmentType") or ""), j.get("compensation"),
                                               str(j.get("site") or "")))
    return {"id": "ej-" + hashlib.sha1(url.encode()).hexdigest()[:14],
            "ats": str(j.get("atsType") or j.get("site") or "")[:40],
            "company": str(j.get("companyName") or "")[:200], "role": title[:300],
            "location": _loc(j.get("location"))[:300], "remote": bool(j.get("isRemote")),
            "url": url[:1000], "posted": d.isoformat(), "level": _level(j), "recruiter": False,
            "source": "live", "engagement": eng}, ""


# THE SAME RULES AS THE DAILY INDEX, applied to what the live sources send back. Live boards match
# loosely ("project manager" returned Sales & Telemarketing in Bangladesh, 2026-12-09), so the
# title and the place are judged HERE, by code, never by the source's own relevance.
_PLACE_ALIASES = {"germany": ["germany", "deutschland"], "austria": ["austria", "österreich"],
                  "switzerland": ["switzerland", "schweiz", "suisse"],
                  "netherlands": ["netherlands", "nederland"], "spain": ["spain", "españa"],
                  "italy": ["italy", "italia"], "poland": ["poland", "polska"]}
# A remote job with no place, or one open to a whole region, is still open to you; a remote job
# pinned to another country ("Dhaka, Bangladesh") is not.
_ANYWHERE = ("worldwide", "anywhere", "global", "europe", "emea", "remote")


def title_matches(query, title, translate=True):
    """The index's own rule (titles.py): a known role matches in any listed language, plus every
    other word typed; an unknown query needs every word (case-insensitive)."""
    try:
        from . import titles as _titles
    except ImportError:                   # standalone selftest
        import titles as _titles
    exp = _titles.expand(query, translate)
    exp["alternatives"] = [[w for w in a if len(w) >= 2] for a in exp["alternatives"]]
    return bool(_titles.matches(exp, title))


def place_matches(location, job_loc, remote):
    want = str(location or "").strip().lower()
    if not want:
        return True
    have = str(job_loc or "").lower()
    if any(a in have for a in _PLACE_ALIASES.get(want, [want])):
        return True
    return bool(remote) and (not have.strip() or any(a in have for a in _ANYWHERE))


def _keep(job, include, exclude, levels, location, query=""):
    """-> '' to keep, or the REASON it was dropped (so the note can say how many and why)."""
    if not title_matches(query, job["role"]):
        return "title"
    if not place_matches(location, job["location"], job["remote"]):
        return "place"
    t = job["role"].lower()
    inc = [w.lower() for w in ats_feed._kw(include)]
    if inc and not any(w in t for w in inc):
        return "include"
    if any(w.lower() in t for w in ats_feed._kw(exclude)):
        return "exclude"
    lv = [x for x in (levels or []) if x in ats_feed.LEVELS]
    if lv and job["level"] not in lv:
        return "level"
    return ""


def search(query="", location="", remote_only=False, company="", include="", exclude="", levels=None,
           days=None, limit=50, post=None, health=None) -> dict:
    """Never raises. Returns {"jobs": [...], "note": "...", "ok": bool, "dropped": {...}}."""
    if not _key():
        return {"jobs": [], "ok": False, "dropped": {},
                "note": "live sources are not configured on this server (no EVER_JOBS_API_KEY)"}
    max_days = ats_feed.MAX_AGE_DAYS if days is None else max(1, min(int(days), ats_feed.MAX_AGE_DAYS))
    body = {"searchTerm": str(query or "").strip() or None, "resultsWanted": PER_SOURCE,
            "hoursOld": max_days * 24, "descriptionFormat": "plain", "siteCategories": ALL_CATEGORIES}
    if str(location or "").strip():
        body["location"] = location.strip()
    if remote_only:
        body["isRemote"] = True
    if str(company or "").strip():
        body["companySlug"] = company.strip().lower().replace(" ", "")
    ex = ats_feed._kw(exclude)
    if ex:
        body["excludeTitleTerms"] = ex
    t0 = time.monotonic()
    try:
        data = (post or _post)(_url() + "/api/jobs/search", body,
                               {"Content-Type": "application/json", "x-api-key": _key()}, TIMEOUT_S)
    except urllib.error.HTTPError as e:
        return {"jobs": [], "ok": False, "dropped": {},
                "note": "live sources answered HTTP %d (%s)" % (e.code, "key refused" if e.code in (401, 403) else "error")}
    except Exception as e:
        secs = int(time.monotonic() - t0)
        alive = (health or _health)()
        _log(evt="ever_jobs_error", err="%s: %s" % (type(e).__name__, str(e)[:200]), s=secs,
             sidecar_alive=alive, query=str(query or "")[:80])
        return {"jobs": [], "ok": False, "dropped": {}, "note": _why_dropped(e, secs, alive)}
    cutoff = (_dt.datetime.now(_dt.timezone.utc).date() - _dt.timedelta(days=max_days)).isoformat()
    jobs, dropped = [], {}
    for j in (data.get("jobs") or []) if isinstance(data, dict) else []:
        if not isinstance(j, dict):
            continue
        job, why = to_job(j, cutoff)
        if job is None:
            dropped[why] = dropped.get(why, 0) + 1
            continue
        if remote_only and not job["remote"]:
            dropped["not_remote"] = dropped.get("not_remote", 0) + 1
            continue
        why = _keep(job, include, exclude, levels, location, query)
        if why:
            dropped[why] = dropped.get(why, 0) + 1
            continue
        jobs.append(job)
    jobs.sort(key=lambda x: x["posted"], reverse=True)
    sources = sorted({j["ats"] for j in jobs if j["ats"]})
    note = "%d live match(es) from %d source(s)" % (len(jobs), len(sources))
    probs = [p for p in ((data.get("problemSources") if isinstance(data, dict) else None) or []) if isinstance(p, dict)]
    if probs:
        note += "; %d source(s) had problems (%s)" % (len(probs), ", ".join(
            "%s: %s" % (p.get("site"), p.get("reason")) for p in probs[:6]))
    # WAS THE CRAWL COMPLETE? (README "Was the crawl complete?") The fan-out stops STARTING sources
    # at EVER_JOBS_FANOUT_DEADLINE_MS; a skipped source contributed nothing, which is not "no jobs".
    if isinstance(data, dict) and data.get("complete") is False:
        sk = data.get("sourcesSkipped")
        note += "; crawl INCOMPLETE (%s): %s source(s) never ran" % (
            data.get("stopReason") or "?", sk if sk is not None else "some")
    if dropped.get("title") or dropped.get("place"):
        note += "; dropped %d whose title lacks '%s' and %d outside %s" % (
            dropped.get("title", 0), str(query or "").strip(), dropped.get("place", 0),
            str(location or "").strip() or "the location")
    if dropped.get("too_old") or dropped.get("undated"):
        note += "; dropped %d older than %d days and %d without a date" % (
            dropped.get("too_old", 0), max_days, dropped.get("undated", 0))
    return {"jobs": jobs[:max(1, min(int(limit or 50), 1000))], "ok": True, "dropped": dropped, "note": note,
            "sources": sources, "partial": isinstance(data, dict) and data.get("complete") is False}


# ------------------------------------------------------------------------------- contracts
def _selftest() -> int:
    fails = []

    def ck(c, m, d=""):
        print(("  ok   " if c else "  FAIL ") + m + (" - %s" % d if d else ""))
        if not c:
            fails.append(m)

    today = _dt.datetime.now(_dt.timezone.utc).date()
    ago = lambda n: (today - _dt.timedelta(days=n)).isoformat()                       # noqa: E731
    answer = {"count": 6, "jobs": [
        {"site": "linkedin", "title": "Senior Project Manager", "companyName": "Siemens",
         "jobUrl": "https://www.linkedin.com/jobs/view/1", "location": {"city": "Berlin", "country": "Germany"},
         "datePosted": ago(3), "isRemote": False, "careerLevel": {"level": "senior"}},
        {"site": "indeed", "title": "Project Manager", "companyName": "SAP",
         "jobUrl": "https://de.indeed.com/viewjob?jk=2", "location": {"city": "Walldorf", "country": "Germany"},
         "datePosted": ago(10), "isRemote": True, "careerLevel": {"level": "mid"}},
        {"site": "glassdoor", "title": "Project Manager", "companyName": "Old GmbH",
         "jobUrl": "https://www.glassdoor.de/job/3", "location": {"country": "Germany"}, "datePosted": ago(50)},
        {"site": "google", "title": "Project Manager", "companyName": "NoDate",
         "jobUrl": "https://example.org/4", "location": {"country": "Germany"}},
        {"site": "remoteok", "title": "Project Manager", "companyName": "Evil",
         "jobUrl": "javascript:alert(1)", "datePosted": ago(1)},
        {"site": "workday", "atsType": "workday", "title": "Project Manager Intern", "companyName": "BMW",
         "jobUrl": "https://bmw.wd3.myworkdayjobs.com/x/1", "location": {"city": "Munich", "country": "Germany"},
         "datePosted": ago(2), "careerLevel": {"level": "internship"}}]}
    sent = {}

    def fake(url, body, headers, timeout):
        sent.update(url=url, body=body, headers=headers, timeout=timeout)
        return answer

    os.environ.pop("EVER_JOBS_API_KEY", None)
    r = search("project manager", post=fake)
    ck(not r["ok"] and "not configured" in r["note"] and not sent, "no key: says so, and sends nothing")
    os.environ["EVER_JOBS_API_KEY"] = "k-test"
    r = search("project manager", "Germany", post=fake)
    ck(sent.get("url", "").endswith("/api/jobs/search") and sent["headers"].get("x-api-key") == "k-test",
       "the request goes to the sidecar with the key in the header", sent.get("url"))
    ck(sent["body"]["hoursOld"] == 30 * 24, "the sidecar is asked for the last 30 days only", sent["body"])
    ck("siteType" not in sent["body"] and sent["body"].get("siteCategories") == ALL_CATEGORIES,
       "every category is asked for by name - LinkedIn, Indeed, Glassdoor and the rest, not an image default")
    roles = [(j["company"], j["ats"]) for j in r["jobs"]]
    ck(roles == [("BMW", "workday"), ("Siemens", "linkedin"), ("SAP", "indeed")],
       "mapped, newest first, dated within 30 days", roles)
    ck(r["dropped"].get("too_old") == 1 and r["dropped"].get("undated") == 1 and r["dropped"].get("no_url_or_title") == 1,
       "a 50-day-old job, an undated job and a javascript: URL are all dropped", r["dropped"])
    ck(all(j["url"].startswith("https://") for j in r["jobs"]), "only http(s) URLs reach the page")
    ck([j["level"] for j in r["jobs"]] == ["intern", "senior", "mid"], "career levels map to Scout's four")
    ck(len(search("project manager", exclude="intern", post=fake)["jobs"]) == 2, "exclude keywords also filter live results")
    ck(sent["body"].get("excludeTitleTerms") == ["intern"], "...and are passed to the sidecar too")
    ck([j["company"] for j in search("project manager", remote_only=True, post=fake)["jobs"]] == ["SAP"],
       "remote-only keeps only remote live jobs")
    search("", company="Deutsche Bank", post=fake)
    ck(sent["body"].get("companySlug") == "deutschebank", "a company name becomes companySlug - the 39 ATS boards switch on")
    ck(sent["body"]["searchTerm"] is None, "an empty query is list mode, as Ever Jobs defines it")
    search("x", days=3, post=fake)
    ck(sent["body"]["hoursOld"] == 72, "date posted 3 days -> hoursOld 72")
    search("x", days=999, post=fake)
    ck(sent["body"]["hoursOld"] == 30 * 24, "asking for more than a month is capped at a month")

    # THE SCREENSHOT, as a fixture: what the live sources really sent for project manager / Germany / remote.
    loose = {"jobs": [
        {"site": "bdjobs", "title": "Sales & Telemarketing Executive", "companyName": "Brook",
         "jobUrl": "https://x.example/1", "location": {"city": "Gulshan 1", "country": "Bangladesh"},
         "datePosted": ago(0), "isRemote": True},
        {"site": "bdjobs", "title": "Project Manager", "companyName": "Dhaka Co",
         "jobUrl": "https://x.example/2", "location": {"city": "Dhaka", "country": "Bangladesh"},
         "datePosted": ago(0), "isRemote": True},
        {"site": "himalayas", "title": "Senior Project Manager", "companyName": "Auto1",
         "jobUrl": "https://x.example/3", "location": {"country": "Deutschland"}, "datePosted": ago(0), "isRemote": True},
        {"site": "himalayas", "title": "Project Manager (EMEA)", "companyName": "Remote Co",
         "jobUrl": "https://x.example/4", "location": {"country": "EMEA"}, "datePosted": ago(0), "isRemote": True},
        {"site": "habr", "title": "Product manager", "companyName": "Miles",
         "jobUrl": "https://x.example/5", "location": {"city": "Berlin", "country": "Germany"}, "datePosted": ago(0), "isRemote": True}]}
    r = search("project manager", "Germany", remote_only=True, post=lambda *a: loose)
    got = sorted(j["company"] for j in r["jobs"])
    ck(got == ["Auto1", "Remote Co"], "a live result must carry EVERY word of the title, and be in the place or open to it", got)
    ck(r["dropped"].get("title") == 2 and r["dropped"].get("place") == 1,
       "and the note counts what was dropped and why", r["note"])
    ck(place_matches("Germany", "Deutschland", False), "Deutschland is Germany")
    ck(not place_matches("Germany", "Dhaka, Bangladesh", True), "a remote job pinned to another country is not yours")
    ck(place_matches("Germany", "", True), "a remote job with no place at all is kept")
    ck(not title_matches("project manager", "Product manager"), "Product is not Project")

    def down(*a):
        raise OSError("connection refused")
    r = search("x", post=down, health=lambda: False)
    ck(not r["ok"] and "unreachable" in r["note"] and r["jobs"] == [], "sidecar down: reported, never 'no jobs'", r["note"])
    ck("not answering /health" in r["note"], "a dead sidecar is NAMED as down, not just 'unreachable'", r["note"])
    r = search("x", post=down, health=lambda: True)
    ck("service is up" in r["note"] and "cut off" in r["note"],
       "a live sidecar that dropped the search is named as such - the two need opposite repairs", r["note"])
    r = search("x", post=down, health=lambda: None)
    ck(r["note"].startswith("live sources unreachable: OSError after"), "could not ask = no claim either way", r["note"])

    def refused(*a):
        raise urllib.error.HTTPError("u", 401, "no", {}, None)
    ck("key refused" in search("x", post=refused)["note"], "a 401 is named as a refused key")
    answer["problemSources"] = [{"site": "linkedin", "reason": "blocked"}]
    inc = dict(answer, complete=False, stopReason="deadline", sourcesSkipped=611)
    ck("crawl INCOMPLETE (deadline): 611 source(s) never ran" in search("project manager", post=lambda *a: inc)["note"],
       "an INCOMPLETE fan-out is named - boards that never ran are not boards with no jobs")
    ck(PER_SOURCE >= 100 and len(SITES_SEARCH) >= 100 and len(SITES_ATS) == 39,
       "100 results per board, and the board lists from the pinned README are present",
       str((PER_SOURCE, len(SITES_SEARCH), len(SITES_ATS), len(SITES_COMPANY))))
    ck("linkedin: blocked" in search("project manager", post=fake)["note"],
       "a source that failed is NAMED in the note - a blocked LinkedIn is not 'LinkedIn has no jobs'")
    print("ever_jobs selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
