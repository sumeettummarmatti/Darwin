"""One dotted line: Arjun guides Rahul on a shared project, next to Rahul's own manager, Rohan."""
from __future__ import annotations

from typing import Any

from apps.api.routes import _second_manager_service as svc


def seed(kernel: Any) -> None:
    hr = next(u for u in kernel.users() if u["id"] == "USR-103")
    if not svc.managers(kernel, "EMP-3310"):
        svc.add(kernel, hr, "EMP-3310", "EMP-1102")
