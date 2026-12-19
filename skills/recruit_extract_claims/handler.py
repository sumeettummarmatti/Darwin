"""Claims with spans. The model reads; code decides which claims are evidence.

A claim is kept only if
  1. its criterion is one of this role's criteria (and never a prohibited criterion),
  2. it carries a quote, and
  3. that quote is found verbatim in the résumé — the span is then computed here, from the original text.
Everything else is discarded with the reason, so the recruiter can see what the model said and why it was dropped.
"""


def check_claims(claims, resume_text, allowed, prohibited):
    """Return (kept, discarded). Pure: the handler and the tests use it."""
    kept, discarded = [], []
    for claim in claims if isinstance(claims, list) else []:
        if not isinstance(claim, dict):
            continue
        criterion = str(claim.get("criterion") or "")
        quote = str(claim.get("quote") or "")
        if criterion in prohibited:
            discarded.append({**claim, "reason": "prohibited criterion — never used"})
            continue
        if criterion not in allowed:
            discarded.append({**claim, "reason": "not a criterion for this job"})
            continue
        start = resume_text.find(quote) if quote else -1
        if start < 0:
            reason = "no quote, so no evidence span" if not quote else "quote not found word for word in the résumé"
            discarded.append({**claim, "reason": reason})
            continue
        value = claim.get("value")
        if isinstance(value, list):
            value = sorted({str(v).strip().lower() for v in value if str(v).strip()})
        kept.append({"criterion": criterion, "value": value, "quote": quote, "span": [start, start + len(quote)]})
    return kept, discarded


def run(ctx):
    resume_text = str(ctx.input("args.resume_text") or "")
    criteria = [c for c in ctx.input("args.criteria") or [] if isinstance(c, dict)]
    out = ctx.ask_model({"args.criteria": [{"name": c["name"], "kind": c.get("kind"), "describe": c.get("describe")}
                                           for c in criteria]})
    # The model saw the résumé with the name replaced by a placeholder; its quotes come back rehydrated,
    # so they are compared with the original text.
    prohibited = set(ctx.lookup_policy_table("fair_hiring", "prohibited_criteria"))
    kept, discarded = check_claims(out.get("claims"), resume_text, {c["name"] for c in criteria}, prohibited)
    return {"claims": kept, "discarded": discarded, "confidence": out.get("confidence", 0)}
