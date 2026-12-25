"""DOES IT HELP? (2026-12-25) Every application leaves one line in OUT/runs.jsonl; a canary turns the kept sessions on for the
next N jobs and compares them with the N jobs before it.

    python ship.py --canary 30       start            (docker exec jhw-ap-worker python3 /agent/flows/canary.py start 30)
    python ship.py --canary report   the comparison so far
    python ship.py --canary off      back to how it was, from the next job on

It ends by itself after N jobs and goes back to the old way until he decides. JHW_PERSISTENT_PROFILE=1 / 0 in agent/.env means
always / never and beats the canary. CONFIRMED = the site's own confirmation (confirm.py), nothing else.
A human check is counted here and ticked by HIM; there is no solver and no switch for one."""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time

OUT = os.getenv("JHW_OUT", os.getenv("JHW_OUT_DIR", "/agent/out"))
NOT_A_TRY = ("paused", "skipped", "lost", "infra", "not_eligible")       # says nothing about the browser
ATS = ("ashby", "greenhouse", "workable", "smartrecruiters", "lever", "myworkday", "personio", "icims", "successfactors", "bamboohr", "rippling", "recruitee")
STEP = re.compile(r"\bstep +(\d+)/\d+")
CHECK = re.compile(r"captcha|human check|waiting for your tick", re.I)


def _p(out, name):
    return os.path.join(out or OUT, name)


def _json(p) -> dict:
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def ats_of(url: str) -> str:
    host = re.sub(r"^https?://([^/:?#]+).*$", r"\1", str(url or "").lower())
    return next((a for a in ATS if a in host), "other")


def rows(out="") -> list:
    res = []
    try:
        with open(_p(out, "runs.jsonl"), encoding="utf-8") as fh:
            for ln in fh:
                try:
                    res.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    return res


def record(item: dict, state: str, why: str, text: str, secs: float, arm: str, out="", tick_s=None, now=None, **kw) -> None:
    """Best effort: a line in a log never costs an application."""
    steps = [int(x) for x in STEP.findall(text or "")]
    r = {"ts": now or time.time(), "item": str(item.get("id") or ""), "url": str(item.get("url") or "")[:300], "ats": ats_of(item.get("url")), "arm": arm,
         "state": state, "why": str(why or "")[:160], "secs": round(secs), "steps": max(steps) if steps else 0,
         "check": state == "captcha" or tick_s is not None or bool(kw.pop("check", False)), "tick_s": tick_s}
    r.update(kw)
    try:
        with open(_p(out, "runs.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(r) + "\n")
    except OSError as e:
        print("[canary] run not noted: %s" % type(e).__name__, flush=True)


def from_engine_log(text: str) -> list:
    """The jobs before runs.jsonl existed. engine.log has no start time, so their duration stays unknown."""
    res = []
    for m in re.finditer(r"(?ms)^===== (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)  (.*?)\n===== (\S+)\n(.*?)^===== exit (\S+?)(?:  STOPPED: ([^\n]*))?$", text or ""):
        body, stop = m.group(4), m.group(6) or ""
        steps = [int(x) for x in STEP.findall(body)]
        ok = "Application SUBMITTED" in body or "APPLICATION SUBMITTED" in body
        state = "applied" if ok and not stop else "captcha" if CHECK.search(stop) else "infra" if re.search(r"ERR_TUNNEL|ERR_PROXY|BROWSER_DOWN", body) \
            else "skipped" if stop.startswith("Skipped") else "paused" if stop.startswith("Paused") else "failed"
        res.append({"ts": time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")), "item": m.group(3), "url": m.group(3), "ats": ats_of(m.group(3)), "arm": "baseline",
                    "state": state, "why": stop, "secs": None, "steps": max(steps) if steps else 0, "check": state == "captcha", "tick_s": None})
    return res


def jobs(rs: list) -> list:
    """One row per job: its tries added up. Confirmed once = confirmed."""
    by = {}
    for r in sorted(rs, key=lambda r: r["ts"]):
        j = by.setdefault(r["item"] or r["url"], {"ts": r["ts"], "ats": r["ats"], "tries": 0, "applied": False, "check": False, "infra": 0, "steps": 0, "secs": 0, "ticks": []})
        if r["state"] == "infra":
            j["infra"] += 1
        if r["state"] in NOT_A_TRY:
            continue
        j["tries"] += 1
        j["ts"] = r["ts"]
        j["applied"] = j["applied"] or r["state"] == "applied"
        j["check"] = j["check"] or bool(r.get("check"))
        j["steps"] += r.get("steps") or 0
        j["secs"] = None if j["secs"] is None or r.get("secs") is None else j["secs"] + r["secs"]
        if r.get("tick_s"):
            j["ticks"].append(r["tick_s"])
    return list(by.values())


def config(out="") -> dict:
    return _json(_p(out, "canary.json"))


def progress(out="") -> int:
    c = config(out)
    return len([j for j in jobs([r for r in rows(out) if r["arm"] == "canary" and r["ts"] >= float(c.get("start") or 0)]) if j["tries"]]) if c else 0


def on(out="") -> bool:
    """Are the kept sessions used for the next job?"""
    f = os.getenv("JHW_PERSISTENT_PROFILE", "").strip()
    if f in ("0", "1"):
        return f == "1"
    c = config(out)
    return bool(c.get("n")) and not c.get("ended") and progress(out) < int(c["n"])


def _put(out, c):
    p = _p(out, "canary.json")
    with open(p + ".part", "w", encoding="utf-8") as fh:
        json.dump(c, fh)
    os.replace(p + ".part", p)


def finish(out="") -> str:
    """Called between jobs. The report, once, when the last canary job is done; else ''."""
    c = config(out)
    if not c.get("n") or c.get("ended") or progress(out) < int(c["n"]):
        return ""
    _put(out, dict(c, ended=int(time.time())))
    return report(out)


def chance(a: int, n: int, b: int, m: int) -> float:
    """Fisher's exact test, two-sided: how often would pure luck give a difference at least this big?"""
    if not n or not m:
        return 1.0
    k, tot = a + b, n + m
    p = lambda x: math.comb(n, x) * math.comb(m, k - x) / math.comb(tot, k)  # noqa: E731
    p0 = p(a)
    return min(1.0, sum(p(x) for x in range(max(0, k - m), min(k, n) + 1) if p(x) <= p0 * (1 + 1e-9)))


def compare(base: list, can: list) -> dict:
    """PURE."""
    def side(js):
        t = [j for j in js if j["tries"]]
        secs, ticks = [j["secs"] for j in t if j["secs"] is not None], sorted(x for j in t for x in j["ticks"])
        return {"jobs": len(t), "applied": sum(j["applied"] for j in t), "check": sum(j["check"] for j in t), "infra": sum(j["infra"] for j in js),
                "steps": sum(j["steps"] for j in t) / len(t) if t else None, "secs": sum(secs) / len(secs) if secs else None, "ticks": len(ticks),
                "tick": ticks[len(ticks) // 2] if ticks else None, "ats": {a: (sum(j["applied"] for j in t if j["ats"] == a), sum(j["ats"] == a for j in t)) for a in sorted({j["ats"] for j in t})}}
    b, c = side(base), side(can)
    p = {k: chance(c[k], c["jobs"], b[k], b["jobs"]) for k in ("applied", "check")}
    rate = lambda s, k: s[k] / s["jobs"] if s["jobs"] else 0  # noqa: E731
    if c["jobs"] < 20 or b["jobs"] < 20:
        verdict = "NOT ENOUGH JOBS YET: 20 on each side are the minimum"
    elif p["applied"] < 0.05:
        verdict = "BETTER: more applications confirmed than luck explains. Switch it on: JHW_PERSISTENT_PROFILE=1 in agent/.env" if rate(c, "applied") > rate(b, "applied") \
            else "WORSE: fewer applications confirmed than before. Leave it off"
    else:
        verdict = "NOT PROVEN: a difference this size also happens by luck. Leave it off, or run a longer canary"
    return {"base": b, "canary": c, "p": p, "verdict": verdict}


def report(out="") -> str:
    c, rs = config(out), rows(out)
    start = float(c.get("start") or time.time())
    n = int(c.get("n") or 30)
    base = [r for r in rs if r["arm"] == "baseline" and r["ts"] < start]
    first = min([r["ts"] for r in rs] or [start])
    try:
        with open(_p(out, os.path.join("logs", "engine.log")), encoding="utf-8", errors="replace") as fh:
            base += [r for r in from_engine_log(fh.read()) if r["ts"] < min(first, start)]
    except OSError:
        pass
    d = compare(sorted([j for j in jobs(base) if j["tries"] or j["infra"]], key=lambda j: j["ts"])[-n:],
                jobs([r for r in rs if r["arm"] == "canary" and r["ts"] >= start]))
    b, k = d["base"], d["canary"]
    pc = lambda s, f: "%d of %d (%d%%)" % (s[f], s["jobs"], round(100 * s[f] / s["jobs"])) if s["jobs"] else "-"  # noqa: E731
    num = lambda x, f: "not measured" if x is None else f % x  # noqa: E731
    L = ["CANARY: kept browser sessions, %d of %d jobs%s" % (k["jobs"], n, "" if c else " (none was started)"), "",
         "%-26s %-18s %s" % ("", "before", "canary"),
         "%-26s %-18s %s" % ("confirmed by the site", pc(b, "applied"), pc(k, "applied")),
         "%-26s %-18s %s" % ("met a human check", pc(b, "check"), pc(k, "check")),
         "%-26s %-18s %s" % ("your tick took (median)", num(b["tick"], "%d s"), num(k["tick"], "%d s")),
         "%-26s %-18s %s" % ("steps per job", num(b["steps"], "%.1f"), num(k["steps"], "%.1f")),
         "%-26s %-18s %s" % ("time per job", num(b["secs"], "%d s"), num(k["secs"], "%d s")),
         "%-26s %-18s %s" % ("our own faults", b["infra"], k["infra"])]
    for a in sorted(set(b["ats"]) | set(k["ats"])):
        L.append("%-26s %-18s %s" % ("  confirmed, " + a, "%d of %d" % b["ats"].get(a, (0, 0)), "%d of %d" % k["ats"].get(a, (0, 0))))
    return "\n".join(L + ["", d["verdict"], "Chance alone: confirmed %d%%, human check %d%%. Compare the sites too: another mix of sites also moves these numbers." % (
        round(100 * d["p"]["applied"]), round(100 * d["p"]["check"]))])


def main(argv, out="") -> int:
    a = (argv or ["report"])[0]
    if a == "start":
        n = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 30
        if not 1 <= n <= 200:
            print("[X] between 1 and 200 jobs")
            return 2
        _put(out, {"n": n, "start": int(time.time())})
        print("canary started: the next %d jobs keep their browser sessions, then it stops by itself and reports on Telegram" % n)
        if os.getenv("JHW_PERSISTENT_PROFILE", "").strip() in ("0", "1"):
            print("[!] JHW_PERSISTENT_PROFILE is set in agent/.env and beats the canary - remove it first")
            return 2
        return 0
    if a == "off":
        c = config(out)
        if c:
            _put(out, dict(c, ended=c.get("ended") or int(time.time())))
        print("canary off: from the next job on the browser works as before. Kept sessions stay on the disk, unused")
        return 0
    print(report(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
