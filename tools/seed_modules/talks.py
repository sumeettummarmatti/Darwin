"""One-to-one demo data. SYNTHETIC. Rohan and Rahul met last week and have a meeting planned."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _one_to_one_service as svc

    users, today = {u["id"]: u for u in kernel.users()}, date.fromisoformat(kernel.clock.today())
    rohan, rahul = users["USR-111"], users["USR-3310"]
    first = svc.plan(kernel, rohan, {"person_id": "EMP-3310", "day": today.isoformat(), "time": "11:00"})["planned"][0]["id"]
    svc.change(kernel, rahul, first, {"what": "point", "text": "On-call weekends are landing on the same three people"})
    svc.change(kernel, rohan, first, {"what": "action", "text": "Rohan to share a fairer on-call list"})
    svc.change(kernel, rohan, first, {"what": "held"})
    with kernel.store.tx() as conn:                    # it took place last week
        conn.execute("UPDATE one_to_ones SET day=? WHERE id=?", ((today - timedelta(days=8)).isoformat(), first))
    nxt = svc.plan(kernel, rahul, {"day": (today + timedelta(days=5)).isoformat(), "time": "15:30"})["planned"][0]["id"]
    svc.change(kernel, rahul, nxt, {"what": "point", "text": "What the new role should look like by March"})
    svc.add_goal(kernel, rahul, {"title": "Lead a service design from start to finish", "why": "I want to move towards architecture.",
                                 "steps": ["Shadow one design review", "Write a design for the fare cache", "Present it to the team"]})
    return {"meetings": 2, "goals": 1}
