"""Expense demo data. SYNTHETIC. One paid-for trip, one claim waiting for Rohan, and one over the limit.

Sent through the same service a person uses, so every seeded claim passed the same rules."""
from __future__ import annotations

import base64
from datetime import date, timedelta
from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _expense_service as svc

    users = {u["id"]: u for u in kernel.users()}
    today = date.fromisoformat(kernel.clock.today())
    ago = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731

    def bill(user: dict[str, Any], name: str) -> str:
        raw = b"%PDF-1.4\n% synthetic receipt: " + name.encode() + b"\n%%EOF"
        return svc.add_receipt(kernel, user, {"name": f"{name}.pdf", "kind": "application/pdf", "data": base64.b64encode(raw).decode()})["id"]

    rahul, tanvi = users["USR-3310"], users["USR-2207"]
    svc.save_preferences(kernel, rahul, {"seat": "window", "meal": "vegetarian", "room": "quiet"})
    svc.ask_trip(kernel, rahul, {"title": "Customer workshop", "origin": "Bengaluru", "destination": "Pune", "start": (today + timedelta(days=17)).isoformat(),
                                 "end": (today + timedelta(days=19)).isoformat(), "mode": "flight", "travel_class": "economy", "estimate": 24000,
                                 "advance": 10000, "idempotency_key": "seed-trip"})
    svc.send_claim(kernel, rahul, {"title": "On-call weekend", "idempotency_key": "seed-1", "lines": [
        {"category": "local_travel", "day": ago(6), "amount": 640, "merchant": "City Cabs", "receipt_id": bill(rahul, "cab")},
        {"category": "meals", "day": ago(6), "amount": 380, "merchant": "Office canteen"}]})
    svc.send_claim(kernel, tanvi, {"title": "Design conference in Mumbai", "idempotency_key": "seed-2", "lines": [
        {"category": "hotel", "day": ago(12), "amount": 13800, "quantity": 2, "merchant": "Harbour View", "reason": "Nearest hotel with a room that week", "receipt_id": bill(tanvi, "hotel")},
        {"category": "flight", "day": ago(13), "amount": 9400, "merchant": "Blue Air", "receipt_id": bill(tanvi, "flight")},
        {"category": "day_allowance", "day": ago(11), "quantity": 3}]})
    return {"claims": 2, "trips": 1}
