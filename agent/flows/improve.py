"""THE SELF-IMPROVEMENT LEDGER (2026-12-12, his order: "buttons for this CI/CD process of self
improvement - what was improved, how many times, by what LLM or tool, and each job: 1 or 10 cycles").

ONE file, OUT/improve.jsonl, one JSON object per line. Written by the worker at each step of the
SAVE -> LEARN -> CONTINUE loop, and once per engine run with a TALLY of which tool filled what.
The tally is ARITHMETIC over the engine's own log lines (the markers measured in his 2026-12-12
engine.log: '(via profile', '[jev-step] fill i=', '[intents] ... TIER 1', ...) - never a model's
opinion of itself. Two renderings for Job Scout: the chronological ledger and one row per job.

An IMPROVEMENT CYCLE = one SAVE of an unfinished form (then learn, then continue or ask him).
"""
from __future__ import annotations
import collections
import json, os, re, time

OUT = os.getenv("JHW_OUT_DIR", os.getenv("JHW_OUT", "/agent/out"))

# (label, regex, how to count): "n" = one per matching line, "sum" = add the first number captured
TOOLS = [
    ("his Telegram answers", r"\(via human\b", "n"),
    ("learned answers (memory)", r"\(via learned\b", "n"),
    ("candidate.md", r"\(via (?:profile|fact|documents)\b", "n"),
    ("improvement plan / site playbook", r"\(via schema:plan:", "n"),
    ("known answers (his file, no model)", r"\(TIER 0, his file|\[known\] '.*no model\)$|\(via schema:known:", "n"),
    ("NOT asked: known answer at the Telegram door", r"\[known\] NOT asking him", "n"),
    ("answered from his documents (answer book)", r"\[answer-book\] .*<- ", "n"),
    ("page trouble kept off his phone", r"\[ask-door\] not sent to him", "n"),
    ("form agent (Nemotron 3.5 Super VL)", r"step +\d+/\d+ .*form agent plan", "n"),
    ("ATS schema + Jev intents", r"\(via schema:(?!plan:)", "n"),
    ("Jev router tier-1 cache", r"\[intents\] .*TIER 1", "n"),
    ("Jev router (Jev call)", r"\[intents\] .*Jev routed", "n"),
    ("Jev step policy", r"\[jev-step\] (?:fill|click|select|pick|check|upload) i=", "n"),
    ("Jev text helper (deepseek)", r"\[jev-step\] text helper wrote", "n"),
    ("PlayJev", r"\[playjev\] (\d+) field\(s\) placed", "sum"),
    ("LLM driver (model step)", r"step +\d+/\d+ (?:fill|select|pick|click|check) .*why=(?!['\"](?:jev:|form agent))", "n"),
    ("his stored documents", r"attached HIS ", "n"),
    ("asked him on Telegram", r"\[ask_human/", "n"),
    ("Jev abstained", r"\[jev-step\] abstains", "n"),
]
_RX = [(lab, re.compile(rx), how) for lab, rx, how in TOOLS]


def ledger_path(out: str = "") -> str:
    return os.path.join(out or OUT, "improve.jsonl")


def tally(engine_text: str) -> dict:
    """PURE. {tool label: count} for one engine run. Zero counts are left out."""
    got = {}
    for line in str(engine_text or "").splitlines():
        for lab, rx, how in _RX:
            m = rx.search(line)
            if m:
                got[lab] = got.get(lab, 0) + (int(m.group(1)) if how == "sum" else 1)
    return got


def record(item: dict, step: str, out: str = "", **kw) -> None:
    """Append one ledger row. Best-effort: bookkeeping never costs an application (class 39)."""
    row = {"ts": time.time(), "item": (item or {}).get("id", ""),
           "job": ("%s - %s" % ((item or {}).get("title", ""), (item or {}).get("company", ""))).strip(" -"),
           "step": step}
    row.update(kw)
    try:
        p = ledger_path(out)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as e:
        print("[improve] could not write the ledger: %s" % type(e).__name__, flush=True)


def load(out: str = "", limit: int = 20000) -> list:
    try:
        with open(ledger_path(out), encoding="utf-8") as fh:
            lines = collections.deque(fh, maxlen=limit)      # never the whole file in memory
    except OSError:
        return []
    rows = []
    for ln in lines:
        try:
            rows.append(json.loads(ln))
        except ValueError:
            continue
    return rows


def _t(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(float(ts or 0)))


def _describe(r: dict) -> str:
    s = r.get("step")
    if s == "run":
        tools = r.get("tools") or {}
        return "%s run -> %s (%s). Filled by: %s" % (
            "CONTINUE" if r.get("continue") else "FIRST", r.get("state", "?"), str(r.get("why", ""))[:90],
            ", ".join("%s %d" % (k, v) for k, v in sorted(tools.items(), key=lambda x: -x[1])) or "nothing recorded")
    if s == "save":
        return "SAVE: form left unfinished (%s) - %d required field(s) empty: %s" % (
            r.get("state", ""), len(r.get("missing") or []), "; ".join(str(x)[:30] for x in (r.get("missing") or [])[:5]))
    if s == "learn":
        return "LEARN (Jev vs your answers): %d covered, %d need you" % (r.get("covered", 0), r.get("ask", 0))
    if s == "continue":
        return "CONTINUE on the open form with your stored answers"
    if s == "ask":
        return "ASK: one Telegram message with %d question(s) - the job waits, then continues by itself" % r.get("ask", 0)
    if s == "answered":
        return "LEARNED from your reply: %d answer(s) stored for every future form%s" % (
            r.get("stored", 0), (" - not understood: %s" % "; ".join(r.get("left") or [])) if r.get("left") else "")
    if s == "round":
        return "IMPROVE round %s of %s: plan of %d field(s) (%s), %d still open%s" % (
            r.get("round"), r.get("of"), r.get("planned", 0), ", ".join("%s %d" % kv for kv in sorted((r.get("sources") or {}).items())) or "-",
            r.get("open", 0), (" - asking you: %s" % "; ".join(r.get("asked") or [])) if r.get("asked") else "")
    if s == "playbook":
        return "PLAYBOOK for %s learned %d field(s) from a site-confirmed submission" % (r.get("host"), r.get("added", 0))
    if s == "confirmed":
        return "CONFIRMED%s: %s" % (" afterwards" if r.get("afterwards") else "", str(r.get("evidence", ""))[:100])
    if s == "requeued":
        return "RE-QUEUED to continue" + ("" if r.get("ok") else " - FAILED, press Start")
    return s or "?"


def ledger_text(rows: list) -> str:
    out = ["# SELF-IMPROVEMENT LEDGER - every save -> learn -> continue cycle, newest last (times UTC)",
           "# a CYCLE = one unfinished form SAVED, then LEARN (Jev against your answers), then CONTINUE or ASK you",
           "# 'Filled by' counts the engine's own log lines per tool - measured, not a model's claim"]
    cyc = {}
    for r in rows:
        if r.get("step") == "save":
            cyc[r.get("item")] = cyc.get(r.get("item"), 0) + 1
        out.append("%s  %-48s  cycle %-2d %s" % (_t(r.get("ts")), str(r.get("job", ""))[:48], cyc.get(r.get("item"), 0),
                                                  _describe(r)))
    if len(out) == 3:
        out.append("(no improvement cycle yet - every form so far was either finished or rejected before the apply step)")
    return "\n".join(out) + "\n"


def jobs_text(rows: list) -> str:
    """One row per job: how many improvement cycles, runs, what filled its fields, what it learned, result."""
    jobs = {}
    for r in rows:
        j = jobs.setdefault(r.get("item") or "?", {"job": r.get("job", ""), "cycles": 0, "runs": 0, "continues": 0,
                                                    "tools": {}, "learned": 0, "asked": 0, "last": "", "ts": 0,
                                                    "rounds": 0, "playbook": 0})
        j["ts"] = r.get("ts") or j["ts"]
        s = r.get("step")
        if s == "save":
            j["cycles"] += 1
        elif s == "run":
            j["runs"] += 1
            j["continues"] += 1 if r.get("continue") else 0
            for k, v in (r.get("tools") or {}).items():
                j["tools"][k] = j["tools"].get(k, 0) + int(v)
            j["last"] = "%s: %s" % (r.get("state", ""), str(r.get("why", ""))[:60])
        elif s == "answered":
            j["learned"] += int(r.get("stored") or 0)
        elif s == "ask":
            j["asked"] += int(r.get("ask") or 0)
        elif s == "round":
            j["rounds"] = max(j["rounds"], int(r.get("round") or 0))
        elif s == "playbook":
            j["playbook"] += int(r.get("added") or 0)
    out = ["# IMPROVEMENT PER JOB - newest first (times UTC)",
           "# cycles = unfinished forms saved and worked on again | runs = engine runs (first + continues)",
           "# filled by = fields each tool filled, summed over all runs of that job"]
    tot_c = tot_j = 0
    for it, j in sorted(jobs.items(), key=lambda x: -float(x[1]["ts"] or 0)):
        tot_j += 1
        tot_c += j["cycles"]
        out.append("")
        out.append("%s  %s" % (_t(j["ts"]), j["job"] or it))
        out.append("  %d improvement cycle(s), %d run(s) (%d continue), %d phase-3 round(s), asked you %d, "
                   "learned %d answer(s), %d playbook field(s)" % (
                       j["cycles"], j["runs"], j["continues"], j["rounds"], j["asked"], j["learned"], j["playbook"]))
        out.append("  filled by: " + (", ".join("%s %d" % (k, v) for k, v in sorted(j["tools"].items(), key=lambda x: -x[1]))
                                      or "nothing recorded"))
        out.append("  result: " + (j["last"] or "still running"))
    out.insert(3, "# %d job(s), %d improvement cycle(s) in total" % (tot_j, tot_c))
    return "\n".join(out) + "\n"


def _selftest() -> int:
    import tempfile
    fails = []

    def ck(n, c, x=""):
        print(("  ok   " if c else "  FAIL ") + n + ("   " + str(x) if x and not c else ""))
        if not c:
            fails.append(n)

    # lines VERBATIM from his 2026-12-12 engine.log
    eng = "\n".join([
        "[llm_driver] [ladder] 'First name' = 'Evgeny'   (via schema:intent:first_name p=1.00, NO model call)",
        "[llm_driver] [ladder] 'City *' = 'Lewes'   (via schema:plan:playbook, NO model call)",
        "[llm_driver] [ladder] 'Email address' = 'admin@example.org'   (via profile, NO model call)",
        "[llm_driver] [ladder] 'Secure Password' = '***'   (via human, NO model call)",
        "[llm_driver] [jev-step] fill i=5 (0.40s, jev: TYPE_TEXT p=0.60/0.87, NO text model)",
        "[llm_driver] step  5/45 fill   i=5 'Vorname' = 'Evgeny'  why='jev: TYPE_TEXT p=0.60/0.87'",
        "[llm_driver] step  4/45 fill   i=32 'text' = 'admin@example.org'  why='Confirm email field is empty'",
        "[llm_driver] [jev-step] abstains: target p=0.45",
        "[llm_driver] [playjev] 7 field(s) placed by Jev, filled by Playwright",
        "[ask_human/bridge] The 'Arbeitszeugnis' upload is required",
        "[llm_driver] attached HIS reference document AWS.pdf to 'Arbeitszeugnis'",
    ])
    t = tally(eng)
    ck("every tool is counted from his real log lines", t == {
        "ATS schema + Jev intents": 1, "improvement plan / site playbook": 1, "candidate.md": 1, "his Telegram answers": 1, "Jev step policy": 1,
        "LLM driver (model step)": 1, "Jev abstained": 1, "PlayJev": 7, "asked him on Telegram": 1,
        "his stored documents": 1}, t)
    ck("a step Jev chose is NOT counted as a model step (why='jev: ...')", t.get("LLM driver (model step)") == 1)
    o = tempfile.mkdtemp()
    job = {"id": "it-1", "title": "Technical Project & Delivery Manager", "company": "DIGIT4U"}
    record(job, "run", o, state="needs_human", why="filled to Review", tools=t)
    record(job, "save", o, state="needs_human", missing=["Arbeitszeugnis"])
    record(job, "learn", o, covered=1, ask=0)
    record(job, "continue", o)
    record(job, "run", o, state="applied", why="the site confirmed", tools={"his stored documents": 1}, **{"continue": True})
    rows = load(o)
    ck("the ledger round-trips", [r["step"] for r in rows] == ["run", "save", "learn", "continue", "run"])
    lt = ledger_text(rows)
    ck("the ledger names the cycle and the tool", "cycle 1" in lt and "PlayJev 7" in lt and "CONTINUE run -> applied" in lt, lt)
    jt = jobs_text(rows)
    ck("per job: 1 cycle, 2 runs, 1 continue, the result", "1 improvement cycle(s), 2 run(s) (1 continue), 0 phase-3 round(s)" in jt
       and "result: applied" in jt and "his stored documents 2" in jt, jt)
    ck("an empty ledger says so, never a blank file", "no improvement cycle yet" in ledger_text([]))
    record(job, "save", "/proc/nope/x")  # unwritable -> printed, never raised
    print("improve selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
