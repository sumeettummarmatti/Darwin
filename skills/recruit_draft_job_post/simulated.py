"""Deterministic stand-in for a tier-1 model. Like a real model it slips in one gender-coded word
("rockstar"), so the screen can show the fair-hiring check flagging it before a person publishes."""


def respond(payload, tier):
    title = payload.get("args.role_title") or "Engineer"
    place = payload.get("args.location_name") or "our office"
    criteria = payload.get("args.criteria") or []
    return {
        "title": title,
        "summary": f"We are looking for a rockstar {title.lower()} to join our team in {place}. "
                   f"{payload.get('args.role_summary') or ''}".strip(),
        "responsibilities": ["Own a part of the platform end to end, from design to production.",
                             "Work with product and operations teams on what to build next.",
                             "Review code and share what you learn with the team.",
                             "Keep the systems you own healthy, measured and documented."],
        "requirements": [str(c.get("describe", "")).capitalize() + "." for c in criteria if isinstance(c, dict)],
        "confidence": 0.86 if tier == 1 else 0.9,
    }
