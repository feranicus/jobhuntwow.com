"""ONE HOME for every third-party source jobhw.org uses, with the licence and the attribution each
licence asks for. Rendered PUBLICLY at /credits (GET /api/credits is public by design - it is the
attribution the licences require us to show to everyone, it carries no user data and costs nothing)
and linked from the landing page, the sidebar and Job Scout.

Every licence fact here was read from the source itself on 2026-12-10:
  * storesignalhq/ats-job-boards - README: boards.csv CC BY 4.0, fetch_jobs.py MIT
  * Riley-Dorrington/job-board-aggregator - LICENSE: MIT, "Copyright (c) 2026 Riley Dorrington";
    README: the company lists in data/ are CC BY-NC 4.0
  * tensorspace-ai/startup-db - Apache-2.0; NOTICE: "Copyright 2026 JJ Ben-Joseph and contributors"
  * mluggy/techmap - README: ODbL 1.0, "attribute ... Michael Lugassy and providing a link"
  * ever-co/jobs - LICENSE: MIT, "Copyright (c) 2026 Ever Co. LTD"
  * Stapply - www.stapply.ai: "released under CC0 1.0 ... Attribution is appreciated, not required";
    scrapers kalil0321/ats-scrapers MIT
A test (tests/test_credits.py) asserts every module that fetches from a source names it here."""

LICENCES = {
    "CC-BY-4.0": ("Creative Commons Attribution 4.0", "https://creativecommons.org/licenses/by/4.0/"),
    "CC-BY-NC-4.0": ("Creative Commons Attribution-NonCommercial 4.0", "https://creativecommons.org/licenses/by-nc/4.0/"),
    "MIT": ("MIT License", "https://opensource.org/license/mit"),
    "Apache-2.0": ("Apache License 2.0", "https://www.apache.org/licenses/LICENSE-2.0"),
    "ODbL-1.0": ("Open Database License 1.0", "https://opendatacommons.org/licenses/odbl/1-0/"),
    "CC0-1.0": ("Creative Commons Zero 1.0 (public domain)", "https://creativecommons.org/publicdomain/zero/1.0/"),
}

CREDITS = [
    {"id": "storesignal", "name": "ATS job-board directory", "repo": "https://github.com/storesignalhq/ats-job-boards",
     "holder": "storesignalhq", "licence": "CC-BY-4.0", "kind": "data", "module": "boards_sweep.py",
     "use": "boards.csv - 31,647 verified company job boards on 12 ATS. We read each board's public endpoint once a "
            "day and keep only open jobs from the last 30 days (that filtering is our change).",
     "notice": "Job-board directory by storesignalhq (github.com/storesignalhq/ats-job-boards), licensed CC BY 4.0. "
               "Filtered to recent open jobs by jobhw.org."},
    {"id": "storesignal-code", "name": "ATS reader example (fetch_jobs.py)", "repo": "https://github.com/storesignalhq/ats-job-boards",
     "holder": "storesignalhq", "licence": "MIT", "kind": "code", "module": "boards_sweep.py",
     "use": "The 12 public-endpoint readers in boards_sweep.py are adapted from fetch_jobs.py.",
     "notice": "Portions adapted from fetch_jobs.py by storesignalhq, MIT License."},
    {"id": "riley", "name": "job-board-aggregator (daily ATS index)", "repo": "https://github.com/Riley-Dorrington/job-board-aggregator",
     "holder": "Riley Dorrington", "licence": "MIT", "kind": "data+code", "module": "ats_feed.py",
     "use": "Its daily job feed (published in Riley-Dorrington/job-board-data) is downloaded once a day and indexed. "
            "Its company lists are CC BY-NC 4.0: jobhw.org is free and non-commercial.",
     "notice": "Daily job index from job-board-aggregator, Copyright (c) 2026 Riley Dorrington (MIT); "
               "company lists CC BY-NC 4.0, used non-commercially.",
     "also": ["CC-BY-NC-4.0"]},
    {"id": "startupdb", "name": "Startup DB (Israeli companies)", "repo": "https://github.com/tensorspace-ai/startup-db",
     "holder": "JJ Ben-Joseph and contributors (TensorSpace)", "licence": "Apache-2.0", "kind": "data", "module": "startup_db.py",
     "use": "Company names and websites only; we look for each company's job board on its own website.",
     "notice": "Company list from Startup DB, Copyright 2026 JJ Ben-Joseph and contributors, Apache License 2.0."},
    {"id": "techmap", "name": "Israeli Tech Map (jobs/*.csv)", "repo": "https://github.com/mluggy/techmap",
     "holder": "Michael Lugassy", "licence": "ODbL-1.0", "kind": "data", "module": "techmap.py",
     "use": "The daily jobs/*.csv files (Comeet, LinkedIn, Greenhouse, Lever and Breezy jobs of Israeli companies), "
            "searched as they are published; links keep the author's attribution parameters.",
     "notice": "Contains information from Israeli Tech Map by Michael Lugassy (github.com/mluggy/techmap), "
               "which is made available under the Open Database License (ODbL) v1.0."},
    {"id": "stapply", "name": "Stapply job dataset", "repo": "https://github.com/kalil0321/ats-scrapers",
     "holder": "Stapply (stapply.ai)", "licence": "CC0-1.0", "kind": "data", "module": "stapply.py",
     "use": "The daily all.parquet (https://www.stapply.ai), filtered to jobs in the EU, Israel, Switzerland, Norway, "
            "Iceland, Liechtenstein and the UK from the last 30 days. Its scrapers (kalil0321/ats-scrapers) are MIT.",
     "notice": "Job data from Stapply (www.stapply.ai), released under CC0 1.0 - attribution appreciated, not required.",
     "also": ["MIT"]},
    {"id": "everjobs", "name": "Ever Jobs (live search)", "repo": "https://github.com/ever-co/jobs",
     "holder": "Ever Co. LTD", "licence": "MIT", "kind": "code", "module": "ever_jobs.py",
     "use": "Self-hosted beside the site; asked at search time when 'Also search live' is ticked. Nothing is stored.",
     "notice": "Live search powered by Ever Jobs, Copyright (c) 2026 Ever Co. LTD, MIT License."},
]

GENERAL = ("Job postings belong to the employers who published them; every result links to the original posting. "
           "Company names and trademarks belong to their owners. jobhw.org is free and non-commercial.")


def public() -> dict:
    out = []
    for c in CREDITS:
        name, url = LICENCES[c["licence"]]
        row = dict(c, licence_name=name, licence_url=url)
        row["also"] = [{"id": a, "name": LICENCES[a][0], "url": LICENCES[a][1]} for a in c.get("also", [])]
        out.append(row)
    return {"sources": out, "general": GENERAL}
