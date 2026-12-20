"""Closed surveys and two action plans, so the Engagement page has something to add up. SYNTHETIC answers.

Runs after pulse.py (alphabetical order). No comments are added, so no model is called.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from core import org

QUESTIONS = ["I can manage my workload in normal working hours.", "I get useful feedback from my manager.",
             "I feel comfortable raising concerns in my team.", "I am learning things that help my career.",
             "I would recommend this company as a place to work."]
# Where each group's answers sit, oldest survey first: one number for each question above.
GROUPS = {"DEP-SALES": ("Sales", [(2, 3, 3, 3, 4), (3, 4, 3, 3, 4)]), "DEP-OPS": ("Operations", [(2, 3, 2, 2, 3), (2, 3, 3, 3, 3)]),
          "DEP-PRODUCT": ("Product", [(3, 4, 4, 4, 4), (4, 4, 4, 4, 4)])}
SWAY = (0, 1, 0, -1, 0, 1, 0, 0, -1, 1)         # people do not all answer alike


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _engagement_service as engagement
    from apps.api.routes import _pulse_service as pulse

    deepa = next(u for u in kernel.users() if u["id"] == "USR-103")
    today = date.fromisoformat(kernel.clock.today())
    for unit, (name, rounds) in GROUPS.items():
        for round_no, (days_ago, levels) in enumerate(zip((130, 50), rounds)):
            card = pulse.create(kernel, deepa, {"title": f"{name} pulse {round_no + 1}", "audience_kind": "department", "audience_id": unit, "questions": QUESTIONS,
                                                "frequency": "monthly", "open_days": 7, "idempotency_key": f"seed:pulse:{unit}:{round_no}"},
                                opens_on=(today - timedelta(days=days_ago)).isoformat())
            survey = pulse._survey(kernel, card["id"])
            for i, person in enumerate(org.people_in(kernel, unit)[:9]):
                pulse.record_response(kernel, survey, person, [min(5, max(1, level + SWAY[(i + q * 3) % 10])) for q, level in enumerate(levels)], "")
    ops_head = next(p["id"] for p in kernel.sor.people("employee") if p["attrs"].get("role_title") == "Head of Operations")
    plans = (("workload", "DEP-OPS", "Look at who carries the most and share it out", 21, "doing", ops_head), ("manager", "DEP-ENG", "Hold a one-to-one with each person every two weeks", 35, "to_do", "EMP-2101"))
    for theme, unit, step, days, status, owner in plans:
        made = engagement.make_plan(kernel, deepa, {"theme": theme, "audience_kind": "department", "audience_id": unit, "step": step, "owner_id": owner,
                                                    "due": (today + timedelta(days=days)).isoformat()})
        engagement.move_plan(kernel, deepa, made["id"], status)
    return {"surveys": 6, "plans": 2}
