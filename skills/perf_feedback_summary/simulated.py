"""Deterministic stand-in for a tier-1 model. Receives the tokenised payload only.

It quotes the first sentence of each comment (and of the self review) with its span, sorting it into a
strength or a growth area by a few cue words. Like a real model it also adds one general impression
with no source, so the screen can show the code dropping it.
"""

import re

GROWTH_CUES = ("could", "should", "needs", "need to", "would benefit", "improve", "missed", "late", "slow", "struggle",
               "next year", "more often")


def _first_sentence(text):
    match = re.match(r"\s*(.+?[.!?])(\s|$)", text or "")
    return match.group(1) if match else (text or "").strip()


def _item(source, author, text):
    quote = _first_sentence(text)
    start = (text or "").find(quote)
    growth = any(re.search(rf"\b{cue}\b", quote.lower()) for cue in GROWTH_CUES)
    lead = "Their self review says" if source == "self" else f"{author} notes"
    return growth, {"text": f"{lead}: {quote}", "source": source, "quote": quote, "span": [start, start + len(quote)]}


def respond(payload, tier):
    strengths, growth_areas = [], []
    for comment in payload.get("args.comments") or []:
        is_growth, item = _item(comment.get("id"), comment.get("author") or "A colleague", comment.get("text") or "")
        (growth_areas if is_growth else strengths).append(item)
    self_review = payload.get("args.self_review") or ""
    if self_review:
        is_growth, item = _item("self", "Self review", self_review)
        (growth_areas if is_growth else strengths).append(item)
    strengths.append({"text": "Overall, a dependable member of the team."})   # no source: code drops it
    return {"strengths": strengths, "growth_areas": growth_areas, "confidence": 0.84 if tier == 1 else 0.9}
