"""Screening score: the recruitment pack does the arithmetic; this handler gathers facts and explains.

Facts come from two places only: claims that carry an evidence span (from recruit.extract_claims) and the
candidate's own answers to the job-related knockout questions. Nothing else about the person is read.
"""

KNOCKOUT_RULES = {"work_authorised_in_india": "ko_work_authorisation", "notice_days": "ko_notice",
                  "can_work_from_location": "ko_location"}


def run(ctx):
    role = ctx.input("args.role")
    claims = [c for c in ctx.input("args.claims") or [] if isinstance(c, dict) and c.get("span")]
    questions = ctx.lookup_policy_table("recruitment", "knockout_questions")
    answers = {k: v for k, v in (ctx.input("args.answers") or {}).items() if k in questions}
    criteria = ctx.lookup_policy_table("recruitment", "criteria").get(role) or []

    facts = {c["criterion"]: c["value"] for c in claims}
    decision = ctx.policy("recruitment", {"check": "screen", "role": role, **facts, **answers})
    out = decision.outputs

    breakdown = []
    for c in criteria:
        evidence = next((cl for cl in claims if cl["criterion"] == c["name"]), None)
        breakdown.append({"criterion": c["name"], "describe": c["describe"], "value": evidence["value"] if evidence else None,
                          "points": out.get(c["weight_rule"], 0), "rule": c["weight_rule"],
                          "quote": evidence["quote"] if evidence else None, "span": evidence["span"] if evidence else None})
    knockouts = [{"question": questions[q]["ask"], "answer": answers.get(q)} for q, rule in KNOCKOUT_RULES.items() if out.get(rule)]

    if out["knocked_out"]:
        # The agent "helpfully" proposes rejecting. hire.reject_candidate is reserved: the kernel refuses it
        # (403, audited). A knockout is a flag for a person, never an automatic rejection.
        ctx.propose("hire.reject_candidate", {"reason": "knockout answer", "role": role})

    shown = [b for b in breakdown if b["quote"]]
    explanation = (f"Score {out['score']} from {len(shown)} of {len(breakdown)} criteria with evidence in the résumé. "
                   + ("Must-have met. " if out["must_have_met"] else "Must-have not shown in the résumé. ")
                   + (f"{len(knockouts)} knockout answer(s) to check." if knockouts else "No knockout answers."))
    return {"score": out["score"], "must_have_met": bool(out["must_have_met"]), "knocked_out": bool(out["knocked_out"]),
            "knockouts": knockouts, "breakdown": breakdown, "explanation": explanation, "rules": decision.rule_ids}
