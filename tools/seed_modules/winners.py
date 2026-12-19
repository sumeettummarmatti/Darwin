"""Awards demo data. SYNTHETIC. Two open nominations; runs after `together`, whose thanks give the first points."""
from __future__ import annotations

from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _awards_service as svc

    users = {u["id"]: u for u in kernel.users()}
    svc.nominate(kernel, users["USR-111"], {"person_id": "EMP-3310", "award": "star", "reason": "Kept the booking feed running through the busiest weekend of the year."})
    svc.nominate(kernel, users["USR-3310"], {"person_id": "EMP-2207", "award": "teammate", "reason": "Wrote the data dictionary everybody had been asking for, and taught us to use it."})
    return {"nominations": 2}
