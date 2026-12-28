"""One `evt=llm_call` per model call, into the events log promtail already ships.

WHY THIS FILE EXISTS. On 2026-09-01 the DigitalOcean account's Serverless Inference bill jumped
hard, and two model ids accounted for >96% of the tokens. Answering "which project?" was impossible
because ONE model access key (sha256:9327f186) is shared by seven containers across five projects,
so DigitalOcean sees a single caller and its per-key usage page cannot separate them.

The obvious next move was to ask Loki, which holds the past. It could answer for the sibling project
-- cybergod's engine emits `evt=qwen` per call with the model and both token counts -- and it could
not answer for this one, because NOTHING HERE EMITTED A MODEL EVENT AT ALL:

    electronic.py:104   txt, _usage, _fin = await RC.call_model(...)      <- usage discarded
    llm.py::complete    return data["choices"][0]["message"]["content"]   <- usage never read

The API returns `usage` on every response. We were throwing it away and then had no way to prove
what this service had or had not spent. So Loki showed jobhuntwow's HTTP and security events beside
a silence that looked exactly like a quiet project -- and "I cannot see" rendering the same as
"there is nothing" is the defect that let the sibling's log shipper report success for a week while
shipping an empty archive.

TWO CHOKEPOINTS, ONE EMITTER. `llm.complete()` (backend tasks) and `resume_consensus.call_model()`
(the tailor chain) both post to DO_BASE_URL, so a meter on one of them measures half the spend and
would be worse than none: it would produce a confident number that is wrong. One function, called
from both.

IT MUST NEVER RAISE AND NEVER BLOCK. This is observation. A logging fault taking a user's tailoring
run down would be a far worse outcome than an unattributed dollar.

NOT A BUDGET. This file only records. The sibling project enforces a daily cap inside its own
`_call`; the equivalent for this service is a separate decision with its own blast radius, and
bolting enforcement onto an emitter is how a logging bug becomes an outage.
"""
import json
import os
import time

EVENTS_LOG = os.environ.get("EVENTS_LOG", "")
_EVENTS_LOG_FAILED = []      # first failed append prints once; never raises
SERVICE = os.environ.get("SERVICE", "electronic-backend")

# Per-million-token rates, input and output SEPARATELY. A single blended rate is wrong by a factor
# of three on this workload: DeepSeek 3.2 is $0.425 in and $1.36 out, and our calls are output-heavy
# by contract. The sibling project priced both directions the same for weeks and its "lifetime
# cost" could never be reconciled against a bank statement.
RATES = {
    "deepseek-3.2":      (0.425, 1.36),
    "deepseek-4-flash":  (0.112, 0.224),
    "llama-4-maverick":  (0.20, 0.60),
    "mistral-3-14B":     (0.20, 0.20),   # DO invoice Dec 2026: "Ministral 3 14B ... @ $0.0002/thousand" both ways
    "gemma-4-31B-it":    (0.10, 0.30),
    "kimi-k2.5":         (0.30, 1.20),
    "kimi-k2.6":         (0.95, 4.00),   # DO invoice Dec 2026: $0.00095 in / $0.004 out per thousand
    # THE CHAIN HEAD WAS NEVER HERE (19 Dec 2026). Every answer/driver/extract/content/chat call runs on
    # deepseek-v4.1-flash-1214, so every one was written priced=false and the bill check counted
    # jobhw.org's biggest line as "unpriced calls". DO invoice Dec 2026: $0.0003 in / $0.0012 out per
    # thousand. A PREFIX, so a later snapshot suffix prices the same until somebody measures otherwise.
    "deepseek-v4.1-flash": (0.30, 1.20),
    "glm-5.2":           (0.30, 1.20),
    "qwen3-vl-30b":      (0.10, 0.30),
    "nemotron-3-nano-omni": (0.10, 0.30),
    # ADDED 11 Nov 2026 with the chain rebuild. Read from DigitalOcean's own Inference Pricing
    # page, not from a pricing blog. Retired ids stay above ON PURPOSE: a historical cost row must
    # still price correctly, and deleting the rate would silently value those calls at zero.
    "openai-gpt-oss-120b": (0.10, 0.70),
    "nemotron-nano-12b-v2-vl": (0.20, 0.60),
    # ADDED 22 Dec 2026, DigitalOcean Inference Pricing page: the serverless vision role.
    "nemotron-3.5-super-vl": (0.30, 0.65),
    # ADDED 12 Dec 2026: TypeSafe's Jev (a scoring model, not a text model). $0.042 per million input
    # tokens, output FREE - DigitalOcean's "What is Jev" article quoting TypeSafe's own pricing. The key
    # is a PREFIX: every jev-* id (jev-latest, jev-1.14.0) prices the same.
    "jev": (0.042, 0.0),
    "typesafe-jev": (0.042, 0.0),   # DigitalOcean's id for the same model (typesafe-jev-1.13.0)
}
# WHAT DIGITALOCEAN REALLY CHARGES (28 Dec 2026, docs.digitalocean.com Inference Pricing + How to Use Prompt Caching). RATES above is the LIST price for fresh input.
# 1. A beginning of a prompt it has seen before costs a fraction, by itself; the answer says how many tokens that were (`cached_of`). USD per million:
CACHED = {"deepseek-v4.1-flash": 0.006, "mistral-3-14B": 0.04, "kimi-k2.6": 0.19, "nemotron-3.5-super-vl": 0.06}
# 2. A sale: (share of the list price, first day without it). "50% off ... through January 4th, 2027": the 4th is already counted at the full price, so our ledger is never below the bill.
SALE = {"deepseek-v4.1-flash-1214": (0.5, "2027-01-04")}
# AN UNKNOWN MODEL IS PRICED AT THE MOST EXPENSIVE RATE WE KNOW, never an average. An unpriced model
# must not look cheap: the whole point of this file is to notice a caller nobody configured, and
# rounding it down would hide exactly that.
_MAX_IN = max(r[0] for r in RATES.values())
_MAX_OUT = max(r[1] for r in RATES.values())


def rate_for(model):
    """(input, output) USD per million tokens, and whether the model was actually known."""
    m = str(model or "")
    if m in RATES:
        return RATES[m][0], RATES[m][1], True
    for k, v in RATES.items():          # tolerate a snapshot suffix like "-0813"
        if m.startswith(k):
            return v[0], v[1], True
    return _MAX_IN, _MAX_OUT, False


def cached_of(usage):
    """How many of the input tokens came from DigitalOcean's cache. Not reported = 0 = the full price."""
    u = usage if isinstance(usage, dict) else {}
    n = u.get("cache_read_input_tokens")
    for k in ("prompt_tokens_details", "input_tokens_details"):
        if not n and isinstance(u.get(k), dict):
            n = u[k].get("cached_tokens")
    try:
        return max(0, min(int(n or 0), int(u.get("prompt_tokens") or u.get("input_tokens") or 0)))
    except (TypeError, ValueError):
        return 0


def cost_of(model, tokens_in, tokens_out, cached=0, day=""):
    """What the call costs. `cached` = the input tokens read from the cache. `day` = YYYY-MM-DD (UTC), today when empty."""
    ri, ro, _known = rate_for(model)
    m = str(model or "")
    rc = next((v for k, v in CACHED.items() if m.startswith(k)), ri)       # no cached price known = the full one
    share, end = SALE.get(m, (1.0, ""))
    if not end or (day or time.strftime("%Y-%m-%d", time.gmtime())) >= end:
        share = 1.0
    ti = int(tokens_in or 0)
    tc = max(0, min(int(cached or 0), ti))
    return round(share * ((ti - tc) * ri + tc * rc + int(tokens_out or 0) * ro) / 1e6, 6)


def _write(payload):
    line = json.dumps(payload)
    try:
        print(line, flush=True)
    except Exception:
        pass
    # STDOUT IS NOT ENOUGH. promtail tails the FILE; it does not read this container's stdout. The
    # sibling project lost every live assessment from Grafana to exactly this assumption -- it had
    # worked only by accident, because a different container's stdout happened to be scraped.
    if EVENTS_LOG:
        try:
            with open(EVENTS_LOG, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception as e:
            # Same PermissionError class as telemetry.emit (UID 10001 vs a root-owned file). Say so
            # once on stdout; a metered call that silently never reaches the file is unmetered.
            if not _EVENTS_LOG_FAILED:
                _EVENTS_LOG_FAILED.append(1)
                print(json.dumps({"evt": "events_log_unwritable", "caller": "llm_events",
                                  "path": EVENTS_LOG, "err": repr(e)[:160]}), flush=True)


def record(model, usage, *, caller="", ms=0, status="ok", role="", user=""):
    """Emit one llm_call event. `usage` is the API's own dict; anything else is treated as absent.

    Returns the event dict (handy in tests); never raises.
    """
    try:
        u = usage if isinstance(usage, dict) else {}
        ti = int(u.get("prompt_tokens") or u.get("input_tokens") or 0)
        to = int(u.get("completion_tokens") or u.get("output_tokens") or 0)
        # ZERO IS A MEASUREMENT; UNKNOWN IS NOT. A streamed response carries no `usage` block
        # unless the request asked for it, so recording 0 there would make a busy client look free
        # and would poison any sum built from these lines. The two must stay distinguishable --
        # the same rule as llm_meter.spent_today() returning None rather than 0.0, and the same one
        # logship broke when "I could not look" rendered identically to "there was nothing".
        known_tokens = bool(u)
        _ri, _ro, known = rate_for(model)
        ev = {"evt": "llm_call", "service": SERVICE, "ts": int(time.time()),
              "model": str(model or "")[:60], "caller": str(caller or "")[:40],
              "role": str(role or "")[:24], "tokens_in": ti, "tokens_out": to, "tokens_cached": cached_of(u),
              "cost_usd": cost_of(model, ti, to, cached_of(u)) if known_tokens else 0.0,
              "tokens_known": known_tokens, "priced": bool(known),
              "ms": int(ms or 0), "status": str(status or "")[:24]}
        if user:
            ev["user"] = str(user)[:120]
        if not known:
            # A model we have no rate for is the shape of the 2026-09-01 incident: two ids that
            # appear in no configuration anywhere. Say so on the line itself, so a Loki query can
            # find it without knowing in advance what to look for.
            ev["unknown_model"] = True
        _write(ev)
        return ev
    except Exception:
        return None
