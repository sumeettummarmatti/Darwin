"""Payroll demo data. SYNTHETIC. Last month prepared by HR operations and signed off by Finance, so payslips exist.

Goes through the same service and the same sign-off a person uses. Sorts after the org chart and attendance."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _payroll_service as svc

    users = {u["id"]: u for u in kernel.users()}
    month = (date.fromisoformat(kernel.clock.today()).replace(day=1) - timedelta(days=1)).isoformat()[:7]
    svc.prepare(kernel, users["USR-113"], month)
    kernel.orchestrator.tick()
    run = svc.runs(kernel)[0]
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == run["run_id"])
    kernel.decide(item["id"], "USR-104", "approve", context_hash=item["context_hash"], note="demo: last month")
    for _ in range(5):
        kernel.orchestrator.tick()
    return {"month": month, "people": len(run["lines"])}
