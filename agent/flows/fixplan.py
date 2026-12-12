"""THE FIX PLAN - phase 3 of a run (2026-12-12, his order): 1 search, 2 qualify EVERY job, 3 apply to every
qualified job, 4 only when all of that is finished, go back over the jobs that did not end applied and
close the gap.

Measured on peoplevisor (BambooHR) the same day: the snapshot found 10 empty required fields, Jev knew
ALL 10 values, and the continue run was never given them - it started blind and failed again. So a
round here is: the saved page's empty fields -> a PLAN (label -> value, and where the value came from)
-> the driver runs with that plan seeded into the table its ladder reads FIRST (the ladder's own widget
code types, selects and reads back) -> submit -> confirm.py decides.

ESCALATION, one rung per round (AUTOPILOT_IMPROVE_ROUNDS, default 3):
  round 1  the site's PLAYBOOK (what a confirmed submission on this host used) + HIS answers (Jev)
  round 2  + the 3-vendor PANEL for what is still open - a value counts only when 2 of 3 give the SAME one
  round 3  same, and whatever is still open is asked of HIM once (Telegram follow-up), never guessed
MODELS NEVER ANSWER a salary, a self-declaration (gender, race, veteran, disability...) or a password.
A plan that produced a SITE-CONFIRMED submission becomes that host's playbook - the loop gets better.
"""
from __future__ import annotations
import json, os, re, time

OUT = os.getenv("JHW_OUT_DIR", os.getenv("JHW_OUT", "/agent/out"))
ROUNDS = int(os.getenv("AUTOPILOT_IMPROVE_ROUNDS", "3"))
SENSITIVE = re.compile(
    r"salar|gehalt|compensation|verg(?:ü|ue)tung|\bpay\b|\bwage|\b(?:hourly|day|daily) rate\b|\brate\b|"
    r"gender|geschlecht|\bsex\b|race|ethnic|veteran|disab|behinder|pronoun|sexual|religio|"
    r"passw|kennwort|\bpin\b", re.I)
PANEL = ("jhw-answer", "jhw-answer2", "jhw-answer3")      # three vendors (backend/app/llm.py roles)


def norm(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", str(s or ""))
    s = re.sub(r"[*:?✱]+|\((?:required|erforderlich)\)", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()[:60]


def latest_snapshot(item_id: str, out: str = "") -> dict:
    """The newest saved form.json for this job (snapshot.py writes snapshots/<item>/<stamp>/), or {}."""
    root = os.path.join(out or OUT, "snapshots", re.sub(r"[^\w.-]", "_", str(item_id)))
    try:
        stamps = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
    except OSError:
        return {}
    for st in reversed(stamps):
        try:
            with open(os.path.join(root, st, "form.json"), encoding="utf-8") as fh:
                d = json.load(fh) or {}
            d["dir"] = os.path.join(root, st)
            return d
        except (OSError, ValueError):
            continue
    return {}


def open_labels(facts: dict) -> list:
    """What the saved page said is still needed: the empty required fields and the fields the site's own
    error messages name. De-duplicated by normalised label, order kept."""
    seen, out = set(), []
    for m in list(facts.get("missing") or []) + list(facts.get("errors") or []):
        lab = (m.get("label") if isinstance(m, dict) else "") or ""
        k = norm(lab)
        if k and k not in seen and len(k) > 1:
            seen.add(k)
            out.append({"label": lab.strip(), "type": (m.get("type") if isinstance(m, dict) else "") or "text",
                        "options": (m.get("options") if isinstance(m, dict) else None) or []})
    return out


def host_of(url: str) -> str:
    m = re.match(r"https?://([^/?#]+)", str(url or ""))
    return (m.group(1).lower() if m else "")[:120]


def playbook_path(host: str, out: str = "") -> str:
    return os.path.join(out or OUT, "playbooks", re.sub(r"[^\w.-]", "_", host or "unknown") + ".json")


def load_playbook(host: str, out: str = "") -> dict:
    try:
        with open(playbook_path(host, out), encoding="utf-8") as fh:
            d = json.load(fh) or {}
        return d.get("fields") or {}
    except (OSError, ValueError):
        return {}


def learn_playbook(host: str, plan: dict, out: str = "") -> int:
    """A plan whose run the SITE confirmed -> this host's playbook (label -> value). Sensitive values are
    never kept here - they stay in candidate.md / his answers, where the region decides them. -> rows added."""
    if not host:
        return 0
    rows = load_playbook(host, out)
    n = 0
    for f in plan.get("fields") or []:
        k = norm(f.get("label"))
        if k and f.get("value") and not SENSITIVE.search(f.get("label", "")):
            if rows.get(k, {}).get("value") != f["value"]:
                n += 1
            rows[k] = {"label": f["label"], "value": f["value"], "source": f.get("source", ""), "ts": int(time.time())}
    p = playbook_path(host, out)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".part", "w", encoding="utf-8") as fh:
        json.dump({"host": host, "fields": rows}, fh, ensure_ascii=False, indent=1)
    os.replace(p + ".part", p)
    return n


def panel_values(labels: list, facts_text: str, ask) -> dict:
    """The 3-vendor panel. `ask(model, prompt) -> text`. A label gets a value only when 2 of 3 models give
    the SAME value (case and spacing ignored); null/empty is an abstention. Sensitive labels are never sent."""
    labels = [l for l in labels if not SENSITIVE.search(l)]
    if not labels or ask is None:
        return {}
    prompt = ("You fill a job application for the candidate below. For EACH form label return the value to "
              "type, using ONLY the candidate's facts. If the facts do not answer it, return null. "
              "Answer with ONE JSON object {label: value-or-null} and nothing else.\n\nCANDIDATE FACTS:\n%s\n\n"
              "LABELS:\n%s" % (str(facts_text or "")[:6000], json.dumps(labels, ensure_ascii=False)))
    votes = {}
    for m in PANEL:
        try:
            txt = ask(m, prompt) or ""
            got = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
        except Exception as e:
            print("[fixplan] panel %s abstains: %s" % (m, type(e).__name__), flush=True)
            continue
        for lab in labels:
            v = got.get(lab) if isinstance(got, dict) else None
            if v is None or not str(v).strip():
                continue
            votes.setdefault(lab, []).append(str(v).strip())
    out = {}
    for lab, vs in votes.items():
        keys = [" ".join(v.lower().split()) for v in vs]
        best = max(set(keys), key=keys.count)
        if keys.count(best) >= 2:
            out[lab] = vs[keys.index(best)]
    return out


def build(facts: dict, round_no: int, route=None, ask=None, facts_text: str = "", out: str = "") -> dict:
    """-> {'round', 'url', 'fields': [{label, value, source}], 'unresolved': [label], 'sensitive': [label]}.
    `route(fields) -> {label: (value, why)}` is Jev over HIS answers; `ask` the panel transport."""
    need = open_labels(facts)
    host = host_of(facts.get("url", ""))
    pb = load_playbook(host, out)
    fields, left = [], []
    for f in need:
        row = pb.get(norm(f["label"]))
        if row and row.get("value") and not SENSITIVE.search(f["label"]):
            fields.append({"label": f["label"], "value": row["value"], "source": "playbook:" + host})
        else:
            left.append(f)
    if left and route is not None:
        try:
            got = route([{"label": f["label"], "type": f["type"], "options": f["options"]} for f in left]) or {}
        except Exception as e:
            print("[fixplan] routing failed: %s" % type(e).__name__, flush=True)
            got = {}
        for f in list(left):
            hit = got.get(f["label"])
            v = hit[0] if isinstance(hit, (tuple, list)) else hit
            if v:
                fields.append({"label": f["label"], "value": str(v), "source": "his answers (Jev)"})
                left.remove(f)
    if left and round_no >= 2:
        pv = panel_values([f["label"] for f in left], facts_text, ask)
        for f in list(left):
            if f["label"] in pv:
                fields.append({"label": f["label"], "value": pv[f["label"]], "source": "panel 2 of 3"})
                left.remove(f)
    return {"round": round_no, "url": facts.get("url", ""), "host": host, "fields": fields,
            "unresolved": [f["label"] for f in left],
            "sensitive": [f["label"] for f in left if SENSITIVE.search(f["label"])], "ts": int(time.time())}


def save(plan: dict, item_id: str, out: str = "") -> str:
    p = os.path.join(out or OUT, "plans", re.sub(r"[^\w.-]", "_", str(item_id)) + ".json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".part", "w", encoding="utf-8") as fh:
        json.dump(plan, fh, ensure_ascii=False, indent=1)
    os.replace(p + ".part", p)
    return p


def load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh) or {}
    except (OSError, ValueError):
        return {}


def seed(plan: dict, playbook: dict) -> dict:
    """PURE. The table the driver's ladder reads FIRST: norm(label) -> (value, 'plan:<source>').
    The plan wins over the playbook; a sensitive label from a playbook is never seeded."""
    table = {}
    for k, row in (playbook or {}).items():
        if row.get("value") and not SENSITIVE.search(row.get("label", "")):
            table[k] = (row["value"], "plan:playbook")
    for f in (plan or {}).get("fields") or []:
        if f.get("value"):
            table[norm(f["label"])] = (f["value"], "plan:" + str(f.get("source", "")))
    return table


def _selftest() -> int:
    import tempfile
    fails = []

    def ck(n, c, x=""):
        print(("  ok   " if c else "  FAIL ") + n + ("   " + str(x) if x and not c else ""))
        if not c:
            fails.append(n)

    o = tempfile.mkdtemp()
    # his real peoplevisor snapshot (2026-12-12): 10 required fields empty
    facts = {"url": "https://peoplevisor.bamboohr.com/careers/31",
             "missing": [{"label": l, "type": "text"} for l in ("Last Name *", "Email *", "Phone *", "Address *", "City *",
                                                                "State *", "ZIP *", "Desired Pay *", "LinkedIn Profile URL",
                                                                "How did you hear about Peoplevisor? *")],
             "errors": [{"label": "Email *", "msg": "Please fill in this field."}]}
    ck("the saved page's open fields are read, de-duplicated", len(open_labels(facts)) == 10)
    mine = {"Last Name *": ("Vainshtein", "x"), "Email *": ("feranicus@s4biz.io", "x"), "Phone *": ("3025157794", "x"),
            "Address *": ("16192 Coastal Highway", "x"), "City *": ("Lewes", "x"), "State *": ("Delaware", "x"),
            "ZIP *": ("19958", "x"), "How did you hear about Peoplevisor? *": ("LinkedIn", "x")}
    p1 = build(facts, 1, route=lambda fs: {f["label"]: mine[f["label"]] for f in fs if f["label"] in mine}, out=o)
    ck("ROUND 1: his answers become the plan (8 of 10) - the values Jev knew are no longer thrown away",
       len(p1["fields"]) == 8 and set(p1["unresolved"]) == {"Desired Pay *", "LinkedIn Profile URL"}, p1)
    ck("...and the salary is named as SENSITIVE: only he answers it", p1["sensitive"] == ["Desired Pay *"])
    calls = []

    def ask(model, prompt):
        calls.append((model, prompt))
        return {"jhw-answer": '{"LinkedIn Profile URL": "https://www.linkedin.com/in/feranicus/"}',
                "jhw-answer2": '{"LinkedIn Profile URL": "https://www.linkedin.com/in/feranicus/ "}',
                "jhw-answer3": '{"LinkedIn Profile URL": null}'}[model]
    ck("round 1 never calls the panel", not build(facts, 1, route=lambda fs: {}, ask=ask, out=o)["fields"] and not calls)
    p2 = build(facts, 2, route=lambda fs: {f["label"]: mine[f["label"]] for f in fs if f["label"] in mine}, ask=ask,
               facts_text="LinkedIn: https://www.linkedin.com/in/feranicus/", out=o)
    ck("ROUND 2: the panel fills what 2 of 3 vendors agree on", any(f["source"] == "panel 2 of 3" for f in p2["fields"]), p2)
    ck("...and the salary was never in a model's prompt", calls and all("Desired Pay" not in pr for _, pr in calls))
    ck("2 models disagreeing is NO value", panel_values(["Notice period"], "", lambda m, p: '{"Notice period": "%s"}' % m) == {})
    ck("a model that answers garbage abstains, it does not crash", panel_values(["X"], "", lambda m, p: "no json") == {})
    sp = save(p2, "it-pv", o)
    ck("the plan is saved and read back", load(sp)["round"] == 2)
    t = seed(load(sp), {})
    ck("the plan seeds the ladder's table with its source", t.get(norm("Email *")) == ("feranicus@s4biz.io", "plan:his answers (Jev)"))
    n = learn_playbook("peoplevisor.bamboohr.com", p2, o)
    pb = load_playbook("peoplevisor.bamboohr.com", o)
    ck("a CONFIRMED plan becomes the host's playbook", n >= 8 and pb.get(norm("City *"), {}).get("value") == "Lewes")
    ck("...without any sensitive value", not any(SENSITIVE.search(r["label"]) for r in pb.values()))
    p3 = build(facts, 1, route=lambda fs: {}, out=o)
    ck("the NEXT BambooHR form starts from the playbook - no Jev call needed",
       sum(1 for f in p3["fields"] if f["source"].startswith("playbook:")) >= 8, p3)
    bad = learn_playbook("x.com", {"fields": [{"label": "Expected salary", "value": "130000"}]}, o)
    ck("a salary never enters a playbook", bad == 0 and not load_playbook("x.com", o))
    ck("'Desired Pay' is a salary; 'Corporate email' is not", bool(SENSITIVE.search("Desired Pay *")) and not SENSITIVE.search("Corporate email"))
    ck("the newest snapshot is found", not latest_snapshot("none", o))
    print("fixplan selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
