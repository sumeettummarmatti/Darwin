"""Attendance API. The logic is in `_attendance_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _attendance_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/attendance", tags=["attendance"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.AttendanceError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def month(user: dict = Depends(current_user)) -> Any:
    return _call(svc.month, user)


@router.get("/team")
def team(user: dict = Depends(current_user)) -> Any:
    return _call(svc.team, user)


@router.post("/clock")
def clock(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.clock, user, str(body.get("direction") or ""), str(body.get("place") or ""))


@router.post("/requests")
def ask(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask, user, body)


@router.post("/requests/{request_id}/ask-ai-to-approve")
def ask_ai(request_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask_ai_to_approve, user, request_id)
