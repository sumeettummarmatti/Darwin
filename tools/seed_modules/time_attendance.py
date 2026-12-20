"""Attendance demo data. SYNTHETIC. Three weeks for Rohan's team, with one day Rahul forgot to check out.

Modules are seeded in name order; this one needs the org chart, so its name sorts after `org`."""
from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

from core import org


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _attendance_service as svc

    rng = random.Random(7)
    today = date.fromisoformat(kernel.clock.today())
    people = org.reports_of(kernel, "EMP-2101")
    days = [d for d in (today - timedelta(days=n) for n in range(21, 0, -1)) if d.weekday() < 5]
    for person_id in people:
        for d in days:
            start = 560 + rng.randint(0, 45)
            end = start + 500 + rng.randint(0, 60)
            forgot = person_id == "EMP-3310" and d == days[-2]
            payload = {"day": d.isoformat(), "time_in": f"{start // 60:02d}:{start % 60:02d}", "place": rng.choice(["office", "office", "home"])}
            if not forgot:
                payload["time_out"] = f"{end // 60:02d}:{end % 60:02d}"
            kernel.sor.event(person_id, "attendance.in", payload, "seed")
    # One Sunday of work for Rahul, so there is a day off to ask for.
    sunday = today - timedelta(days=today.weekday() + 8)
    kernel.sor.event("EMP-3310", "attendance.in", {"day": sunday.isoformat(), "time_in": "10:05", "time_out": "15:40", "place": "home"}, "seed")
    return {"people": len(people), "days": len(days), "policy": svc.pack(kernel).ref}
