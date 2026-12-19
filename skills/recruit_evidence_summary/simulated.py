"""Deterministic stand-in for a tier-1 model. Quotes the first sentence of each source with its span.

Like a real model it also adds a verdict with no source ("Overall a strong hire.") and a `recommendation`
field; code drops the first and never returns the second, so the screen can show both defences.
"""

import re

CONCERN_CUES = ("could", "should", "needs", "need to", "struggled", "unclear", "missed", "not yet", "limited", "weak",
                "less", "didn't", "did not", "slow")


def _first_sentence(text):
    match = re.match(r"\s*(.+?[.!?])(\s|$)", text or "")
    return match.group(1) if match else (text or "").strip()


def respond(payload, tier):
    points = []
    for s in payload.get("args.sources") or []:
        text = s.get("text") or ""
        quote = _first_sentence(text)
        start = text.find(quote)
        concern = any(re.search(rf"\b{re.escape(cue)}\b", quote.lower()) for cue in CONCERN_CUES)
        lead = s.get("label") or "The evidence"
        points.append({"text": f"{lead}: {quote}", "kind": "concern" if concern else "strength", "source": s.get("id"),
                       "quote": quote, "span": [start, start + len(quote)]})
    points.append({"text": "Overall a strong hire.", "kind": "note"})
    return {"points": points, "recommendation": "hire", "confidence": 0.84 if tier == 1 else 0.9}
