"""names.py - A SITE THAT IS GONE IS NEVER PRINTED (2026-12-25, his words: "cybergod.ai is no longer valid, its now herkos.net").

His CV, his LinkedIn text, old answers and 200 finished letters name it. Every document passes here right before it is written;
the forms have the same table in agent/flows/known.py (the agent ships without the backend; a test compares the two).
The company name "CyberGod LLC" is not a web address and stays."""
import re

RETIRED_SITES = {"cybergod.ai": "herkos.net", "itzen.ai": "herkos.net"}      # both dead, his words of 25 Dec 2026
_FORMER = re.compile(r"(?i)\s*\((formerly|früher|ehemals|previously)\s+(www\.)?(%s)\)" % "|".join(re.escape(k) for k in RETIRED_SITES))      # "herkos.net (formerly cybergod.ai)", his CV of 28 Dec: the bracket goes, or it reads "formerly herkos.net"
_RX = re.compile(r"(?i)\b(www\.)?(%s)\b" % "|".join(re.escape(k) for k in RETIRED_SITES))


def current(x):
    """PURE. The same value with every retired address replaced, inside lists and dicts too. File paths and e-mails are left alone."""
    if isinstance(x, str):
        return _RX.sub(lambda m: RETIRED_SITES[m.group(2).lower()], _FORMER.sub("", x))
    if isinstance(x, dict):
        return {k: current(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return type(x)(current(v) for v in x)
    return x


def stale(x) -> bool:
    return bool(_RX.search(str(x or "")))
