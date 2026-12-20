"""Automations API. The logic is in `_automation_service.py`; only the roles in policies/automations may use it."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _automation_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/automations", tags=["automations"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.AutomationError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("")
def make(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.make, user, body)


@router.post("/check")
def check(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.check, user, body)


@router.post("/try")
def try_out(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.try_out, user, body)


@router.post("/{automation_id}/switch")
def switch(automation_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.switch, user, automation_id, body.get("on") is True)
