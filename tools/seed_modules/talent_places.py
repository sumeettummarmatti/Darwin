"""Talent review demo data. SYNTHETIC. Rohan has placed two of his team; the rest are still to do."""
from __future__ import annotations

from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _talent_review_service as svc

    rohan = next(u for u in kernel.users() if u["id"] == "USR-111")
    team = [p["person_id"] for p in svc.page(kernel, rohan)["people"] if p["person_id"] != "EMP-3310"]
    svc.place(kernel, rohan, "EMP-3310", {"results": "above", "growth": "more", "reason": "Ran the on-call change and kept people informed."})
    svc.place(kernel, rohan, team[0], {"results": "meets", "growth": "steady", "reason": "Delivers what was planned, every time."})
    return {"placed": 2}
