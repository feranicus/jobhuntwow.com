"""episodes.py - ONE FAILED RUN, ONE RECORD, WITH ITS KIND DECIDED BY CODE (2026-12-26, from his architecture paper, section 5.2).

Written after every run that did not end in a confirmed application: what kind of failure, where, what the page looked like (as a hash), which models were
slow or silent. No answers, no names, no addresses. The hourly mail carries the counts per kind; the scheduled task works on the biggest kind."""
import hashlib
import json
import os
import re
import time

KEEP = 300
# (kind, is it OURS to repair in the code?, words of the engine). The first that fits decides.
KINDS = [
    ("OUR_NETWORK", False, r"ERR_TUNNEL|ERR_PROXY|chrome-error://|did not come back on CDP|worker api|HTTP Error 50[234]"),
    ("NEEDS_HIS_ANSWER", False, r"sign in to \S+ once"),
    ("NO_EMPLOYER_PAGE", True, r"only listed on|no Apply link that leaves|shows the employer only after a sign-in"),
    ("DOCUMENTS_REFUSED", True, r"documents are not right|could not be checked"),
    ("HUMAN_CHECK", False, r"human check|captcha|Waiting for your tick"),
    ("NEEDS_HIS_ANSWER", False, r"needs his own answer|answer\(s\) from you"),
    ("ACCOUNT_OR_PASSWORD", True, r"stuck on '[^']*(pass ?word|kennwort)|external_auth_required|Passwor[dt]"),
    ("SITE_REFUSED", True, r"REFUSED the submit|submit blocked by validation|errors=\['|REFUSING to submit|required\+empty"),
    ("NOT_CONFIRMED", True, r"did not confirm|NO confirmation found|submit-unconfirmed"),
    ("FIELD_NOT_OPERATED", True, r"GAVE UP: stuck on|did NOT keep|no suggestion matched|no option for"),
    ("PAGE_NOT_UNDERSTOOD", True, r"dead end:|cannot be operated|nothing filled|stopped after \d+ steps|no Submit button"),
    ("TOO_SLOW", True, r"no progress for|no output for|timeout"),
]
OURS = {k for k, mine, _ in KINDS if mine}
_CALL = re.compile(r"model (\S+) failed: (\w+)")


def kind_of(why: str, text: str = "") -> str:
    """PURE. The reason decides; the engine's last lines only when the reason says nothing."""
    for src in (str(why or ""), "\n".join(str(text or "").splitlines()[-60:])):
        for k, _, rx in KINDS:
            if re.search(rx, src, re.I):
                return k
    return "UNKNOWN"


def ats_of(url: str) -> str:
    h = re.sub(r"^https?://([^/:?#]+).*$", r"\1", str(url or "").lower())
    return next((a for a in ("ashbyhq", "greenhouse", "lever", "workable", "smartrecruiters", "myworkday", "personio", "successfactors", "sapsf", "recruitee", "teamtailor", "bamboohr", "breezy",
                             "rippling", "icims", "pinpoint", "paylocity", "join.com", "taleo", "himalayas", "jobsbylevel") if a in h), "own site")


def build(item: dict, state: str, why: str, text: str, form: dict | None = None, now=None) -> dict:
    """PURE. No values: labels, kinds and counts only."""
    form, text = form or {}, str(text or "")
    labels = [str(f.get("q") or "")[:80] for f in form.get("fields") or []]
    steps = [int(x) for x in re.findall(r"\] step +(\d+)/", text)]
    return {"ts": now or time.time(), "trace": "%s-%s" % (item.get("id") or "", item.get("epoch") or 0), "item": item.get("id") or "", "ats": ats_of(form.get("url") or item.get("url")), "state": state,
            "kind": kind_of(why, text), "step": max(steps or [0]), "model_steps": len(steps), "filled_without_model": len(re.findall(r"\[quick\] '|\[schema\] '|\[ladder\] '", text)),
            "slow_models": ["%s %s" % x for x in _CALL.findall(text)][-3:], "abstained": len(re.findall(r"jev-step\] abstains", text)),
            "page": hashlib.sha256("|".join(sorted(labels)).encode()).hexdigest()[:16] if labels else "", "open": [str(f.get("q") or "")[:80] for f in form.get("fields") or [] if not f.get("filled")][:12]}


def write(ep: dict, out: str) -> str:
    """One file per run, never changed afterwards. -> its path, '' when it could not be written."""
    try:
        d = os.path.join(out, "episodes")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "ep_%d_%s.json" % (int(ep["ts"] * 1000), re.sub(r"[^\w-]", "_", ep["trace"])))
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(ep, fh, ensure_ascii=False)
        for f in sorted(os.listdir(d))[:-KEEP]:
            os.remove(os.path.join(d, f))
        return p
    except OSError as e:
        print("[episodes] not written: %s" % type(e).__name__, flush=True)
        return ""


def read(out: str, since: float = 0) -> list:
    res, d = [], os.path.join(out, "episodes")
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        try:
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                e = json.load(fh)
            if e["ts"] >= since:
                res.append(e)
        except (OSError, ValueError, KeyError):
            continue
    return res


def clusters(eps: list) -> list:
    """PURE. [(how many jobs, kind, ats)], the biggest first; one job counts once."""
    by = {}
    for e in eps:
        by.setdefault((e["kind"], e["ats"]), set()).add(e["item"])
    return sorted(((len(v), k, a) for (k, a), v in by.items()), reverse=True)
