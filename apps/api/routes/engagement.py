"""Engagement API. The logic is in `_engagement_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _engagement_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/engagement", tags=["engagement"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.EngagementError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return svc.page(kernel(), user)


@router.post("/plans")
def make_plan(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.make_plan, user, body)


@router.post("/plans/{plan_id}")
def move_plan(plan_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.move_plan, user, plan_id, str(body.get("status") or ""))
