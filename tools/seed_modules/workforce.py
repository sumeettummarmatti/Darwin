"""Workforce planning demo data. SYNTHETIC.

The plan itself lives in policies/workforce.v1.yaml. This seeds one headcount request from the Head of
Engineering, waiting for his own approval and then finance's, so the approval flow can be shown at once.
"""
from __future__ import annotations

from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _workforce_service as svc

    head_of_engineering = next(u for u in kernel.users() if u["id"] == "USR-114")
    request = svc.submit_request(kernel, head_of_engineering, {
        "department": "ENG", "grade": "L4", "headcount": 2, "idempotency_key": "seed:workforce:eng-platform",
        "reason": "Two platform engineers for the new booking search service"})
    return {"pending_request": request["id"]}
