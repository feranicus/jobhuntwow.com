"""stagegate.py - the name ci_key.py looks for when it asks "where is the twin?".

ci_key.py is cybergod.ai's file, copied here one-to-one. Its `deploy_hosts()` derives the staging
host by importing `stagegate` and reading `STAGING` - that is the sibling's one home for the twin's
address, and the sibling's own test asserts ci_key.py never names an address itself.

This repo's one home is `estate.py`, so this module is the ADAPTER between the two names and holds
no address of its own. Keeping ci_key.py byte-identical to the sibling's is worth more than saving
this file: the delta that has to be reviewed on every future sync is then one line, not a diff.

CONSTANTS AND DEFS ONLY, deliberately: ci_key.py imports it inside a try/except at call time, and
anything with a side effect at import would run during a credential repair.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _staging() -> str:
    """The twin's address, from estate.py - never typed here."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import estate
        return (estate.staging_host() or "").strip()
    except Exception:          # noqa: BLE001 - ci_key reports the empty answer itself
        return ""


STAGING = _staging()
