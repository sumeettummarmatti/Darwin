"""Company feed demo data. SYNTHETIC."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _together_service as svc

    users = {u["id"]: u for u in kernel.users()}
    soon = (date.fromisoformat(kernel.clock.today()) + timedelta(days=9)).isoformat()
    posts = [("USR-103", {"kind": "news", "text": "The Gurgaon office moves to the fourth floor on Monday. Your access card keeps working."}),
             ("USR-2207", {"kind": "post", "text": "The travel data dictionary is finally in one place. Tell me what is missing."}),
             ("USR-111", {"kind": "poll", "text": "When should the team demo happen?", "choices": ["Thursday afternoon", "Friday morning"]}),
             ("USR-112", {"kind": "event", "text": "Year-end lunch on the terrace. Families are welcome.", "date": soon}),
             ("USR-102", {"kind": "thanks", "to": "EMP-3310", "value": "helped", "text": "Rahul stayed on the call until the booking feed was back."})]
    for n, (user, body) in enumerate(posts):
        svc.post(kernel, users[user], {**body, "idempotency_key": f"seed-{n}"})
    poll = next(p for p in svc.page(kernel, users["USR-111"])["posts"] if p["kind"] == "poll")
    for user, choice in (("USR-3310", 0), ("USR-102", 1), ("USR-109", 0)):
        svc.respond(kernel, users[user], poll["id"], {"what": "vote", "choice": poll["choices"][choice]["label"]})
    svc.start_group(kernel, users["USR-112"], {"name": "Weekend cricket", "about": "Saturday mornings. Beginners welcome."})
    group = svc.start_group(kernel, users["USR-3310"], {"name": "New to Bengaluru", "about": "Flats, food and where the bus really stops."})["groups"][0]
    svc.join_or_leave(kernel, users["USR-111"], group["id"], True)
    svc.post(kernel, users["USR-3310"], {"kind": "post", "group": group["id"], "text": "Who knows a good place for breakfast near the office?", "idempotency_key": "seed-group"})
    return {"posts": len(posts)}
