"""Feedback summary: the model drafts, code checks every sentence.

A sentence is kept only if
  1. it names a source (a comment id, or "self" for the self review) and quotes it, and
  2. that quote is found in that source — its character span is then computed here, never by the model
     (asked to count characters, a small model spends its whole answer counting), and
  3. it does not read like a rating (phrases and rating labels come from the performance pack).
Everything else is dropped and listed with the reason, so the manager can see what was removed.
Only the known output keys are returned: a "suggested_rating" from the model never leaves this function.
"""

import re


def _first_name(author):
    return str(author or "").strip().split(" ")[0] or "A colleague"


def _phrase_pattern(phrase):
    return re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)", re.IGNORECASE)


def _find_quote(quote, original, person_name):
    """Where is the quote in the original text? Names reach the model as placeholders and come back as the
    full name, so the full name may stand for any part of it (e.g. "Rahul" in the comment)."""
    if not quote:
        return -1, ""
    start = original.find(quote)
    if start >= 0:
        return start, quote
    if person_name and person_name in quote:
        parts = [p for p in [person_name, *person_name.split(" ")] if len(p) > 2]
        name_any = "(?:" + "|".join(re.escape(p) for p in parts) + ")"
        pattern = name_any.join(re.escape(piece) for piece in quote.split(person_name))
        match = re.search(pattern, original)
        if match:
            return match.start(), match.group(0)
    return -1, ""


def check_sentences(items, sources, never_say, person_name=""):
    """Return (kept, dropped). Pure: used by the handler and by the golden tests."""
    kept, dropped = [], []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not str(item.get("text") or "").strip():
            dropped.append({"text": str(item), "reason": "not a sentence"})
            continue
        text = str(item["text"]).strip()
        source = item.get("source")
        quote = str(item.get("quote") or "")
        if source is None or not quote:
            dropped.append({"text": text, "reason": "no quote, so no evidence span"})
            continue
        if source not in sources:
            dropped.append({"text": text, "reason": "points at a comment that does not exist"})
            continue
        start, found = _find_quote(quote, sources[source], person_name)
        if start < 0:
            dropped.append({"text": text, "reason": "the quoted words are not in the source"})
            continue
        hit = next((p for p in never_say if _phrase_pattern(p).search(text)), None)
        if hit:
            dropped.append({"text": text, "reason": f"reads like a rating (“{hit}”)"})
            continue
        kept.append({"text": text, "source": source, "span": [start, start + len(found)], "quote": found})
    return kept, dropped


def run(ctx):
    person_name = ctx.input("subject.display_name") or ""
    goals = [{"title": g.get("title"), "measure": g.get("measure")} for g in (ctx.input("args.goals") or []) if isinstance(g, dict)]
    self_review = str(ctx.input("args.self_review") or "")
    comments = [{"id": str(c.get("id")), "author": _first_name(c.get("author")), "text": str(c.get("text") or "")}
                for c in (ctx.input("args.comments") or []) if isinstance(c, dict)]

    out = ctx.ask_model({"args.goals": goals, "args.self_review": self_review, "args.comments": comments})

    sources = {c["id"]: c["text"] for c in comments}
    if self_review:
        sources["self"] = self_review
    labels = list(ctx.lookup_policy_table("performance", "rating_labels").values())
    never_say = list(ctx.lookup_policy_table("performance", "summary_never_says")["default"]) + labels
    strengths, dropped_s = check_sentences(out.get("strengths"), sources, never_say, person_name)
    growth, dropped_g = check_sentences(out.get("growth_areas"), sources, never_say, person_name)
    ignored = sorted(k for k in out if k not in ("strengths", "growth_areas", "confidence"))
    return {
        "strengths": strengths,
        "growth_areas": growth,
        "dropped": dropped_s + dropped_g,
        "ignored_fields": ignored,
        "sources": [{"id": c["id"], "author": c["author"], "text": c["text"]} for c in comments]
                   + ([{"id": "self", "author": "Self review", "text": self_review}] if self_review else []),
        "confidence": out.get("confidence", 0),
        "label": "AI draft — check before using",
    }
