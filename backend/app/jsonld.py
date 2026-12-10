"""Jobs straight from a company's own careers page - no ATS, no browser, no model.

Google for Jobs only lists a posting that carries schema.org `JobPosting` structured data
(<script type="application/ld+json">), so most server-rendered career sites publish exactly the
fields we need: title, url, datePosted, jobLocation, jobLocationType. This module reads THAT and
nothing else - a page without JobPosting data yields no jobs, never a guessed title from an <h1>.

Same discipline as the Oxford dictionary scraper: plain HTTP, one page at a time, a polite pause,
a hard cap on pages per site. A careers page that builds its list in JavaScript shows us no
JobPosting and no job links - it is COUNTED as "needs a browser", not guessed at."""
from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

_LD = re.compile(r"""<script[^>]+type\s*=\s*["']application/ld\+json["'][^>]*>(.*?)</script>""", re.I | re.S)
_HREF = re.compile(r"""href\s*=\s*["']([^"'#\s]{1,600})["']""", re.I)
# a link that looks like ONE job's page (path or query), never the list itself
_JOBLINK = re.compile(r"(/jobs?/[^/?#]+|/positions?/[^/?#]+|/careers?/[^/?#]+/|/vacanc(?:y|ies)/[^/?#]+|/openings?/[^/?#]+"
                      r"|[?&](?:gh_jid|jid|job_id|jobid|position_id)=)", re.I)
MAX_JOB_PAGES = 25


def _nodes(obj):
    """Every dict in a JSON-LD document: lists, @graph, ItemList.itemListElement[].item."""
    if isinstance(obj, list):
        for x in obj:
            yield from _nodes(x)
    elif isinstance(obj, dict):
        yield obj
        for k in ("@graph", "itemListElement", "item", "mainEntity"):
            if k in obj:
                yield from _nodes(obj[k])


def _is_job(d) -> bool:
    t = d.get("@type")
    return (t == "JobPosting") or (isinstance(t, list) and "JobPosting" in t)


def _place(d) -> str:
    locs = d.get("jobLocation")
    out = []
    for loc in (locs if isinstance(locs, list) else [locs]):
        if not isinstance(loc, dict):
            continue
        a = loc.get("address") or {}
        if isinstance(a, str):
            out.append(a)
            continue
        if not isinstance(a, dict):
            continue
        c = a.get("addressCountry")
        if isinstance(c, dict):
            c = c.get("name")
        p = ", ".join(str(x) for x in (a.get("addressLocality"), a.get("addressRegion"), c) if x)
        if p and p not in out:
            out.append(p)
    return "; ".join(out)[:300]


def extract_jobs(page: str, page_url: str) -> list:
    """-> [(title, location, url, posted_raw, remote)] - the boards_sweep reader shape. PURE."""
    out = []
    for raw in _LD.findall(page or ""):
        try:
            doc = json.loads(_html.unescape(raw.strip()))
        except ValueError:
            continue
        for d in _nodes(doc):
            if not _is_job(d):
                continue
            title = _html.unescape(str(d.get("title") or d.get("name") or "")).strip()
            if not title:
                continue
            url = d.get("url") or page_url
            url = urllib.parse.urljoin(page_url, str(url))
            place = _place(d)
            remote = str(d.get("jobLocationType") or "").upper() == "TELECOMMUTE" or "remote" in place.lower()
            out.append((title[:300], place or None, url, d.get("datePosted"), remote))
    return out


def job_links(page: str, base: str, limit: int = MAX_JOB_PAGES) -> list:
    """Links that look like single-job pages on the SAME site as `base`."""
    host = urllib.parse.urlsplit(base).netloc.lower()
    out = []
    for h in _HREF.findall(page or ""):
        u = urllib.parse.urljoin(base, _html.unescape(h))
        sp = urllib.parse.urlsplit(u)
        if sp.scheme not in ("http", "https") or sp.netloc.lower() != host:
            continue
        if not _JOBLINK.search(sp.path + ("?" + sp.query if sp.query else "")):
            continue
        u = urllib.parse.urlunsplit((sp.scheme, sp.netloc, sp.path, sp.query, ""))
        if u not in out and u.rstrip("/") != base.rstrip("/"):
            out.append(u)
        if len(out) >= limit:
            break
    return out
