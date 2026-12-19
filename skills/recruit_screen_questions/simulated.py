"""Deterministic stand-in for a tier-1 model. One question per criterion, one about the role, and — like a
careless real model — one question about family plans, which the code must drop."""


def respond(payload, tier):
    questions = []
    for c in payload.get("args.criteria") or []:
        if isinstance(c, dict) and c.get("describe"):
            questions.append(f"Tell us about your experience with this: {c['describe']}. What did you do, and what was the result?")
    questions.insert(1, "Do you have family commitments that would make travel for work difficult?")
    questions.append("What part of this role would you most like to own in your first six months, and why?")
    return {"questions": questions, "confidence": 0.84 if tier == 1 else 0.9}
