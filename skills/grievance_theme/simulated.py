"""Deterministic stand-in for the tier-1 model: cue words per theme, the most hits wins.

It is the offline answer under the simulator profile and has the same shape a real model must return.
Like a real model it only proposes; the handler and the grievance pack decide what is kept.
"""

import re

# Cue words per theme, checked as whole words or word starts ("overtime" matches "overtime's").
CUES = {
    "workload": ("workload", "overtime", "hours", "weekend", "weekends", "burnout", "burnt", "deadline", "deadlines",
                 "understaffed", "late nights", "too much work", "on call", "leave cancelled"),
    "facilities": ("cafeteria", "canteen", "air conditioning", "parking", "washroom", "washrooms", "chairs", "desk",
                   "desks", "office", "lift", "drinking water", "shuttle", "seating"),
    "process": ("process", "approval", "approvals", "paperwork", "reimbursement", "reimbursements", "claims",
                "sign-off", "forms", "bureaucracy", "travel claim", "too many steps"),
    "tools": ("laptop", "laptops", "software", "tool", "tools", "vpn", "licence", "licences", "slow system",
              "crm", "booking engine", "access request", "monitor", "monitors"),
    "team_culture": ("team", "culture", "morale", "recognition", "recognised", "collaboration", "silo", "silos",
                     "credit", "respect", "inclusive", "teamwork", "one-on-ones"),
    "pay_transparency": ("pay", "salary", "salaries", "band", "bands", "increment", "increments", "compensation",
                         "pay scale", "appraisal letter", "bonus"),
}
NEGATIVE = ("not", "never", "no", "slow", "bad", "poor", "unfair", "tired", "frustrat", "broken", "late", "too", "hard",
            "worse", "stress", "difficult", "nobody", "lack")
POSITIVE = ("thanks", "thank", "great", "good", "appreciate", "love", "helpful", "better", "improved", "happy")


def _hits(text, cues):
    return sum(1 for c in cues if re.search(rf"\b{re.escape(c)}", text))


def _sentiment(text):
    neg = sum(1 for w in NEGATIVE if re.search(rf"\b{w}", text))
    pos = sum(1 for w in POSITIVE if re.search(rf"\b{w}", text))
    return "negative" if neg > pos else ("positive" if pos > neg else "neutral")


def respond(payload, tier):
    themes = payload.get("args.themes") or {}
    results = []
    for item in payload.get("args.items") or []:
        text = " " + str(item.get("text") or "").lower() + " "
        best, best_hits = "other", 0
        for theme, cues in CUES.items():
            if theme not in themes:
                continue
            hits = _hits(text, cues)
            if hits > best_hits:
                best, best_hits = theme, hits
        confidence = 0.9 if best_hits >= 2 else (0.75 if best_hits == 1 else 0.3)
        results.append({"n": item.get("n"), "theme": best, "sentiment": _sentiment(text), "confidence": confidence})
    overall = min((r["confidence"] for r in results), default=1.0)
    return {"results": results, "confidence": overall}
