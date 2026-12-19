"""Dashboards API. The logic is in `_dashboard_service.py`; every chart is worked out for the signed-in reader."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from apps.api.auth import current_user
from apps.api.routes import _dashboard_service as svc
from apps.api.routes import kernel
from apps.api.routes.reports import _call

router = APIRouter(prefix="/api/dashboards", tags=["reports"])


@router.get("")
def page(open: str | None = None, user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, kernel(), user, open)


@router.post("")
def make(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.make, kernel(), user, str(body.get("name") or ""))


@router.post("/{dashboard_id}")
def change(dashboard_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.change, kernel(), user, dashboard_id, body)
