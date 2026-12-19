"""Work that happens without anyone opening a page: sending dashboards that are due, starting automations, and naming stand-ins.

The kernel's own worker moves workflows on. This runs beside it, in the API layer, and calls each job again and again.
A job must be safe to call twice. One that fails is written to the history and does not stop the others.
"""
from __future__ import annotations

import threading
from typing import Any

from core.audit import AuditEntry


def tick(k: Any) -> None:
    from apps.api.routes import _automation_service, _dashboard_service, _stand_in_service

    for job in (_dashboard_service.send_due, _automation_service.start_due, _stand_in_service.apply):
        try:
            job(k)
        except Exception as exc:  # noqa: BLE001 - the next job and the next round must still run
            k.audit.append(AuditEntry(actor="system", action=f"background.{job.__name__}", kind="system", outcome="failed", detail={"error": type(exc).__name__}))


def start(k: Any, every_s: float = 3.0) -> threading.Event:
    """Run the jobs until the returned event is set."""
    stop = threading.Event()

    def loop() -> None:
        while not stop.wait(every_s):
            tick(k)

    threading.Thread(target=loop, name="background-jobs", daemon=True).start()
    return stop
