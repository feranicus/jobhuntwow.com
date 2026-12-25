"""failures.py - THE FAILED APPLICATIONS IN ONE FILE (2026-12-25, his order: every hour somebody reads them and finds the fix).

After each run that did not end in a confirmed application the worker adds one entry: the job, the reason, the recording of the form
(question, kind, options, filled or empty - never his answers) and the last lines of the engine. The newest entry per job, KEEP jobs."""
import json
import os
import re
import time

KEEP = 40
_HIDE = re.compile(r"('[^']{1,120}'\s*=\s*).*|[\w.+-]+@[\w.-]+\.\w+|(?<![\w-])\+?\d[\d ()-]{8,}\d(?![\w-])")
NOISE = re.compile(r"^\s*$|^\[creds\]|\[evt\]|^\{")


def lines(text: str, n: int = 30) -> list:
    """PURE. The last telling lines, without what was typed."""
    keep = [_HIDE.sub(lambda m: (m.group(1) + "...") if m.group(1) else "***", ln)[:240] for ln in str(text or "").splitlines() if not NOISE.search(ln)]
    return keep[-n:]


def form_of(item: str, out: str, since: float = 0) -> dict:
    """The recording of this run; else the saved page's own lists. {} when neither is of this run."""
    p = os.path.join(out, "recordings", re.sub(r"[^\w.-]", "_", item) + ".json")
    try:
        if os.path.getmtime(p) >= since:
            with open(p, encoding="utf-8") as fh:
                return json.load(fh)
    except (OSError, ValueError):
        pass
    try:
        import fixplan as FP
        s = FP.latest_snapshot(item, out) or {}
        if s.get("ts", 0) >= since:
            row = lambda f, done: {"q": str(f.get("label") or "")[:200], "kind": f.get("type") or "", "options": (f.get("options") or [])[:12], "required": True, "filled": done}  # noqa: E731
            return {"url": s.get("url", ""), "note": "; ".join(map(str, s.get("errors") or []))[:300],
                    "fields": [row(f, True) for f in s.get("filled") or []] + [row(f, False) for f in s.get("missing") or []]}
    except Exception as e:
        print("[failures] saved page not read: %s" % type(e).__name__, flush=True)
    return {}


def add(item: dict, state: str, why: str, text: str, out: str, logs: str, since: float = 0, now=None) -> int:
    """-> how many jobs the file holds. A job that was sent leaves it. Never raises."""
    try:
        store = os.path.join(out, "failures.json")
        try:
            with open(store, encoding="utf-8") as fh:
                db = json.load(fh)
        except (OSError, ValueError):
            db = {}
        i = str(item.get("id") or "")
        old = db.pop(i, {})
        if state not in ("applied", "skipped", "paused", "lost"):
            form = form_of(i, out, since)
            db[i] = {"ts": now or time.time(), "times": int(old.get("times") or 0) + 1, "title": item.get("title", ""), "company": item.get("company", ""),
                     "url": item.get("url", ""), "state": state, "why": lines(why, 1)[0] if lines(why, 1) else "", "form": form, "lines": lines(text)}
        db = dict(sorted(db.items(), key=lambda kv: -kv[1]["ts"])[:KEEP])
        for path, body in ((store, json.dumps(db, ensure_ascii=False)), (os.path.join(logs, "failures.log"), render(db))):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".part", "w", encoding="utf-8") as fh:
                fh.write(body)
            os.replace(path + ".part", path)
        return len(db)
    except Exception as e:
        print("[failures] not written: %s: %s" % (type(e).__name__, str(e)[:100]), flush=True)
        return -1


def render(db: dict) -> str:
    """PURE. One block per job, the newest first."""
    L = []
    for i, e in db.items():
        form = e.get("form") or {}
        L += ["##### %s | %s | %s - %s | run %d" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e["ts"])), i, e["title"], e["company"], e["times"]),
              "link: " + e["url"], "ended: %s - %s" % (e["state"], e["why"])]
        if form.get("note"):
            L.append("the page said: " + lines(form["note"], 1)[0] if lines(form["note"], 1) else "")
        for f in form.get("fields") or []:
            L.append("  [%s] %s (%s%s)%s" % ("x" if f["filled"] else " ", f["q"], f["kind"], "" if f["required"] else ", optional",
                                               " options: " + " | ".join(str(o)[:60] for o in f["options"][:12]) if f["options"] else ""))
        if not form.get("fields"):
            L.append("  (no form was reached in this run)")
        if form.get("script"):
            L += ["recording:"] + ["  " + s for s in form["script"].splitlines()]
        L += ["engine:"] + ["  " + s for s in e["lines"]] + [""]
    return "\n".join(L) or "no failed application is waiting\n"
