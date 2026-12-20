"""Succession demo data. SYNTHETIC. One name for Rohan's role, given by the HR Head."""
from __future__ import annotations

from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _succession_service as svc

    deepa = next(u for u in kernel.users() if u["id"] == "USR-103")
    svc.name(kernel, deepa, "EMP-2101", {"person_id": "EMP-3310", "ready": "year", "reason": "Ran the on-call change without being asked and kept people informed."})
    svc.name(kernel, deepa, "EMP-2101", {"person_id": "EMP-2207", "ready": "later", "reason": "Brings two teams to one plan; has not led people yet."})
    return {"named": 2}
