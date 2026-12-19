"""Journey demo data. SYNTHETIC. Rahul is part way into a new role; Tanvi has a private journey that managers cannot see."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _journey_service as svc

    users, today = {u["id"]: u for u in kernel.users()}, date.fromisoformat(kernel.clock.today())
    svc.start(kernel, users["USR-111"], {"person_id": "EMP-3310", "template": "new_role", "start": (today - timedelta(days=12)).isoformat()})
    mine = svc.page(kernel, users["USR-3310"])["mine"][0]["id"]
    svc.tick(kernel, users["USR-3310"], mine, "handover")
    svc.start(kernel, users["USR-2207"], {"person_id": "EMP-2207", "template": "coming_back", "start": today.isoformat()})
    return {"journeys": 2}
