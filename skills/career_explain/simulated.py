"""Deterministic stand-in for the tier-1 model: fills a friendly template from the facts it was given."""

TIPS = {
    "Mentoring others": "offer to pair with a newer teammate for a sprint and ask your manager to watch one session",
    "System design": "write up the design of one feature you own and walk your team through it",
    "Code review": "take on two reviews a week and ask a senior engineer for feedback on your comments",
    "Cloud basics": "finish the internal cloud fundamentals course and deploy a small service end to end",
    "Delivery planning": "plan the next sprint for your team with your manager's help",
    "Working with stakeholders": "run the next demo for the product team yourself",
    "GDS booking": "shadow a senior executive on complex GDS bookings for a week",
    "Handling customer escalations": "take the next three escalations with your team lead on the call",
    "Team rostering": "draft next month's roster and review it with your team lead",
}


def respond(payload, tier):
    target = payload.get("args.target_title") or "the next role"
    readiness = payload.get("args.readiness")
    missing = payload.get("args.missing_skills") or []
    months = payload.get("args.months_short") or 0
    if readiness == "ready":
        explanation = f"You meet the time and skill steps for {target}. Your manager is the one who decides on a move."
    elif missing and not months:
        explanation = (f"You have enough time in your role and {len(missing)} skill{'s' if len(missing) != 1 else ''} "
                       f"left to confirm for {target}: {', '.join(missing)}.")
    elif months:
        explanation = f"You need about {months} more month{'s' if months != 1 else ''} in your current role before {target}."
        if missing:
            explanation += f" Skills still to confirm: {', '.join(missing)}."
    else:
        explanation = f"You are building towards {target}."
    first = missing[0] if missing else None
    tip = TIPS.get(first) if first else None
    suggestion = (f"To build {first.lower()}: {tip}." if tip else
                  f"Work with your manager on {first.lower()} and ask them to confirm it when you are ready." if first else
                  "Note two or three examples of your recent work to talk through with your manager.")
    return {"explanation": explanation, "learning_suggestion": suggestion[0].upper() + suggestion[1:], "confidence": 0.85}
