"""Every model jobhw.org can call has a rate, and the rates are DigitalOcean's (19 Dec 2026).

THE INCIDENT. The chain head, deepseek-v4.1-flash-1017, replaced deepseek-3.2 on 8 Dec in llm.py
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
    for model, want in {"deepseek-v4.1-flash-1017": (0.30, 1.20),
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


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _mini import run_module
    raise SystemExit(1 if run_module(dict(globals())) else 0)
