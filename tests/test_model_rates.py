"""Every model jobhw.org can call has a rate, and the rates are DigitalOcean's (19 Dec 2026).

THE INCIDENT. The chain head, deepseek-v4.1-flash-1214, replaced deepseek-3.2 on 8 Dec in llm.py
and never reached llm_events.RATES. So every answer/driver/extract/content/chat call was written
`priced: false`, the estate bill check (cost_report.py --reconcile in the sibling repo) counted
jobhw.org's biggest invoice line as "unpriced calls", and the December bill read UNEXPLAINED.
A model id is added in one file and priced in another; this test is the join.

The set is DERIVED from llm.py (every role, every ladder rung), never retyped (class 35).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend"))

from app import llm, llm_events  # noqa: E402


def _callable_models():
    out = set(llm.DEFAULT_MODELS.values())
    for ladder in llm.FALLBACK_LADDER.values():
        out.update(ladder)
    out.update(llm._DEFAULT_LADDER)
    return sorted(out)


def test_every_model_jobhw_can_call_is_priced():
    unpriced = [m for m in _callable_models() if not llm_events.rate_for(m)[2]]
    assert not unpriced, ("no rate in llm_events.RATES for %s - every call to it is written "
                          "priced=false and the bill check cannot count it" % unpriced)


def test_the_rates_are_the_invoice_not_a_blog():
    """Read off the December 2026 DigitalOcean invoice line items, per million tokens."""
    for model, want in {"deepseek-v4.1-flash-1214": (0.30, 1.20),
                        "kimi-k2.6": (0.95, 4.00),
                        "mistral-3-14B": (0.20, 0.20),
                        "typesafe-jev-1.13.0": (0.042, 0.0)}.items():
        ri, ro, known = llm_events.rate_for(model)
        assert known and (ri, ro) == want, (model, ri, ro)


def test_an_unknown_model_is_still_priced_dear_and_flagged():
    ri, ro, known = llm_events.rate_for("mystery-9000")
    assert not known
    assert (ri, ro) == (max(r[0] for r in llm_events.RATES.values()),
                        max(r[1] for r in llm_events.RATES.values()))


def test_what_digitalocean_really_charges():
    """28 Dec 2026: the ledger counted the list price for every token, his 48 hours of $11.49 were $8.21 with the sale alone. Sale and cache, from the pricing page."""
    E, D = llm_events, "deepseek-v4.1-flash-1214"
    assert E.cost_of(D, 1_000_000, 1_000_000, day="2026-12-28") == 0.75
    assert E.cost_of(D, 1_000_000, 1_000_000, day="2027-01-04") == 1.5, "the sale ends by itself, never below the bill"
    assert E.cost_of(D, 1_000_000, 0, 1_000_000, day="2026-12-28") == 0.003
    assert E.cost_of("deepseek-v4.1-flash", 1_000_000, 0, day="2026-12-28") == 0.30, "the sale is for the 1214 only"
    assert E.cost_of("mistral-3-14B", 1000, 0, 1000) == 0.00004 and E.cost_of("mistral-3-14B", 1000, 0, 99999) == 0.00004
    assert E.cost_of("mystery-9000", 1_000_000, 0, 1_000_000) == max(r[0] for r in E.RATES.values()), "an unknown model has no cached price"
    assert E.cached_of({"prompt_tokens": 214, "prompt_tokens_details": {"cached_tokens": 128}}) == 128
    assert E.cached_of({"input_tokens": 50, "input_tokens_details": {"cached_tokens": 999}}) == 50
    assert [E.cached_of(x) for x in (None, {}, {"prompt_tokens": 9}, {"prompt_tokens": 9, "cache_read_input_tokens": "x"}, {"prompt_tokens": 9, "prompt_tokens_details": None})] == [0] * 5


def test_an_old_ledger_learns_the_cache_and_charges_it():
    import sqlite3
    import tempfile
    from app import autopilot, llm_meter as M
    keep = M.DB_PATH
    M.DB_PATH = os.path.join(tempfile.mkdtemp(), "m.sqlite")
    try:
        c = sqlite3.connect(M.DB_PATH)
        c.executescript(M._SCHEMA.replace(",\n    cached    INTEGER NOT NULL DEFAULT 0", ""))
        assert "cached" not in [r[1] for r in c.execute("PRAGMA table_info(calls)")], "fixture: the table of yesterday"
        c.close()
        M.record("t", "mistral-3-14B", {"prompt_tokens": 10000, "completion_tokens": 0, "prompt_tokens_details": {"cached_tokens": 8000}}, user="cost@example.org")
        assert abs(M.usage("cost@example.org")[1] - (2000 * 0.2 + 8000 * 0.04) / 1e6) < 1e-9, M.usage("cost@example.org")
        assert "80% of the input from the cache" in autopilot.llm_usage_text(users=["cost@example.org"])
    finally:
        M.DB_PATH = keep


def test_the_beginning_of_a_scoring_prompt_is_the_same_for_every_job():
    import asyncio
    from app import qualify as Q
    got = []

    async def ask(role, msgs):
        got.append([m["content"] for m in msgs])
        return '{"score": 8, "why": "x"}'
    prof = "PROFILE " + "facts and projects. " * 300
    for title, jd, loc in (("IT Project Manager", "Cloud software. " * 9, "Berlin"), ("IT Project Manager", "Contract role, 6 months, day rate. Cloud software. " * 5, "Remote"), ("Cloud Project Manager", "Remote cloud software. " * 9, "Austin, TX, United States")):
        asyncio.run(Q.qualify(title, "Acme", jd, prof, ask=ask, location=loc))
    first = got[::2]
    assert len(first) == 3 and any("THIS IS A US JOB" in g[1] for g in first) and any("contract desk" in g[1] for g in first), "fixture: a contract and a US job"
    assert len({g[0] for g in first}) == 1 and all(g[1].startswith(first[0][1][:len(prof)]) for g in first)
    assert all(g[1].index("JOB DESCRIPTION") > g[1].index("THIS IS A") for g in first if "THIS IS A" in g[1])


def test_the_dearest_model_is_asked_last():
    from app import qualify as Q
    price = [llm_events.cost_of(llm.model_for(r), 1500, 80, 3500, day="2027-02-01") for r in Q.ROLES]
    assert price[-1] == max(price) and len(set(llm.model_for(r) for r in Q.ROLES)) == 4, price


def test_another_profession_costs_nothing():
    import asyncio
    from app import qualify as Q
    no = ("Content & Communications Manager (Contract)", "Fully Remote - Family Services Representative", "FP&A Decision Support Business Partner", "Remote - Client Onboarding Specialist", "Customer Service Executive 1",
          "Account Manager Special Care (m/w/d)", "Work From Home Benefits Intake Specialist", "Remote Body Radiologist")
    yes = ("Projekt Manager Operations (m/w/d) - Mieterstrom", "Project Controller", "IT Controller", "Head of Customer Support", "Director Communications", "Cloud Security Auditor", "Customer Project Manager", "Presales Manager", "Program Manager, Insurance Sales",
           "Senior Business Development Manager", "Account Executive", "Customer Success Manager", "Innovation Manager")
    assert [t for t in no if not Q.other_job(t)] == [] and [t for t in yes if Q.other_job(t)] == []

    async def ask(role, msgs):
        raise AssertionError("a paid model was asked")
    assert asyncio.run(Q.qualify(no[1], "x", "text", "cv", ask=ask, owner_rules=True))["verdict"] == "rejected"
    asked = []

    async def ask2(role, msgs):
        asked.append(role)
        return '{"score": 8, "why": "x"}'
    asyncio.run(Q.qualify(no[1], "x", "text", "cv", ask=ask2))
    assert asked, "somebody else's profession is not judged by his field"


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _mini import run_module
    raise SystemExit(1 if run_module(dict(globals())) else 0)
