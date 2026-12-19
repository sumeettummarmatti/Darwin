"""Goal progress API. The logic is in `_goal_progress_service.py`; the signed-in person acts for themselves."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _goal_progress_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/goals", tags=["goals"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.GoalError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("/updates")
def update(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.update, user, body)


@router.post("/activities")
def add_activity(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.add_activity, user, body)


@router.post("/activities/{activity_id}")
def move_activity(activity_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.move_activity, user, activity_id, body)


@router.post("/hand-down")
def hand_down(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.hand_down, user, body)
