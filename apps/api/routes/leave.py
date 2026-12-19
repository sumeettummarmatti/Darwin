"""Leave API. The logic is in `_leave_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _leave_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/leave", tags=["leave"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.LeaveError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("/check")
def check(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.check, user, body)


@router.post("/requests")
def ask(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask, user, body)


@router.post("/requests/{run_id}/cancel")
def cancel(run_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.cancel, user, run_id)


@router.post("/holidays")
def choose_holiday(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.choose_holiday, user, str(body.get("day") or ""))
