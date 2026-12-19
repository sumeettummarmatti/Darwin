"""Screening questions: the model writes, code keeps only job-related ones.

A question is dropped if it touches a prohibited criterion. The word list comes from the recruitment pack
(`question_never_asks`) plus the fair-hiring pack (each prohibited criterion in plain words, and its proxy
phrases). The model is not trusted to have followed its prompt.
"""

import re


def blocked_terms(never_asks, prohibited, proxy_phrases):
    """Every term a question may not contain, as (term, why)."""
    terms = [(t, "touches a prohibited criterion") for t in never_asks]
    terms += [(c.replace("_", " "), f"prohibited criterion: {c}") for c in prohibited]
    terms += [(p, f"stands in for {why}") for p, why in proxy_phrases.items()]
    return terms


def _pattern(term):
    if term.endswith("*"):
        return re.compile(rf"\b{re.escape(term[:-1])}", re.IGNORECASE)
    return re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE)


def check_questions(questions, terms, max_questions):
    """Return (kept, dropped). Pure: the handler and the tests use it."""
    kept, dropped = [], []
    for q in questions if isinstance(questions, list) else []:
        text = str(q.get("text") if isinstance(q, dict) else q or "").strip()
        if not text:
            continue
        hit = next(((t, why) for t, why in terms if _pattern(t).search(text)), None)
        if hit:
            dropped.append({"text": text, "reason": f"“{hit[0].rstrip('*')}” {hit[1]}"})
        elif len(kept) >= max_questions:
            dropped.append({"text": text, "reason": "more questions than the chat allows"})
        else:
            kept.append(text)
    return kept, dropped


def run(ctx):
    out = ctx.ask_model()
    limits = ctx.lookup_policy_table("recruitment", "screening_chat")
    never_asks = ctx.lookup_policy_table("recruitment", "question_never_asks")["default"]
    fair = ctx.lookup_policy_table("fair_hiring", "prohibited_criteria")
    proxies = ctx.lookup_policy_table("fair_hiring", "proxy_phrases")
    kept, dropped = check_questions(out.get("questions"), blocked_terms(never_asks, fair.keys(), proxies), int(limits["max_questions"]))
    if len(kept) < int(limits["min_questions"]):
        ctx.needs_human(
            f"Only {len(kept)} of the AI's questions were job-related; the chat needs at least {limits['min_questions']}. "
            "Write the missing questions?",
            {"summary": "Screening questions dropped by the fair-hiring check", "draft": {"questions": kept},
             "dropped": dropped, "fields": {"questions": "list"}},
            kind="low_confidence", title="Screening questions need a person")
    return {"questions": kept, "dropped": dropped, "confidence": out.get("confidence", 0)}
