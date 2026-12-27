"""people_text.py - the JSON object of a model's answer, with or without words around it. PURE."""
import json
import re


def loose(text: str) -> dict:
    t = re.sub(r"(?is)<think>.*?</think>", " ", str(text or ""))
    for m in re.finditer(r"\{", t):
        try:
            d, _ = json.JSONDecoder().raw_decode(t[m.start():])
            if isinstance(d, dict):
                return d
        except ValueError:
            continue
    return {}
