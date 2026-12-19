"""Company policies API. The logic is in `_handbook_service.py`; the signed-in person signs for themselves."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _handbook_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/handbook", tags=["handbook"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.HandbookError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("")
def publish(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.publish, user, body)


@router.post("/{policy_id}/sign")
def sign(policy_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.sign, user, policy_id, body)
