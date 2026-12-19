"""Dashboard demo data. SYNTHETIC. Sorts after the reports it is made from."""
from __future__ import annotations

from typing import Any

CHARTS = [{"report": "headcount", "group_by": "department"}, {"report": "attrition", "group_by": "department"}, {"report": "open_approvals"}, {"report": "leave_usage", "group_by": "department"}]


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _dashboard_service as svc

    deepa = next(u for u in kernel.users() if u["id"] == "USR-103")
    made = svc.make(kernel, deepa, "Monday people review")["open"]["id"]
    for spec in CHARTS:
        svc.change(kernel, deepa, made, {"what": "add", "spec": spec})
    svc.change(kernel, deepa, made, {"what": "share", "on": True})
    svc.change(kernel, deepa, made, {"what": "send", "every": "week", "day": 1, "people": ["USR-103", "USR-101", "USR-114"]})
    return {"dashboards": 1}
