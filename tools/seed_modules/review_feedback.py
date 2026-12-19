"""Feedback for reviews demo data. SYNTHETIC. Sorts after the performance cycle it adds to."""
from __future__ import annotations

from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _feedback_service as svc

    users = {u["id"]: u for u in kernel.users()}
    rahul, rohan, tanvi = users["USR-3310"], users["USR-111"], users["USR-2207"]
    svc.name(kernel, rahul, {"giver": "EMP-2207"})
    svc.name(kernel, rahul, {"giver": "EMP-1109"})
    first = svc.page(kernel, rahul)["mine"]["asks"][0]["id"]
    svc.answer(kernel, rohan, first, {"what": "agree"})
    svc.answer(kernel, tanvi, first, {"what": "give", "text": "Rahul wrote down how the booking feed works before handing it to us. We stopped guessing and fixed two bugs that week."})
    return {"asked": 2}
