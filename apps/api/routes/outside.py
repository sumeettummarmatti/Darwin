"""Keys for other systems, and the one address those systems read from. The logic is in `_outside_service.py`."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Header
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _outside_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/outside", tags=["outside access"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.OutsideError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("/keys")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("/keys")
def make(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.make, user, body)


@router.post("/keys/{key_id}/off")
def switch_off(key_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.switch_off, user, key_id)


@router.get("/read/{what}")
def read(what: str, x_api_key: str | None = Header(default=None)) -> Any:
    """No sign-in: the key is the proof. It is a header so that it never lands in an address or a log."""
    return _call(svc.read, x_api_key, what)
