"""One-to-ones and development goals API. The logic is in `_one_to_one_service.py`; the signed-in person acts."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _one_to_one_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/one-to-ones", tags=["one-to-ones"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.MeetingError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("")
def plan(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.plan, user, body)


@router.post("/goals")
def add_goal(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.add_goal, user, body)


@router.post("/goals/{goal_id}")
def change_goal(goal_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.change_goal, user, goal_id, body)


@router.post("/{meeting_id}")
def change(meeting_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.change, user, meeting_id, body)
