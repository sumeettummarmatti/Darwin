"""Succession API. The logic is in `_succession_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _succession_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/succession", tags=["succession"])


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return svc.page(kernel(), user)


@router.post("/{holder_id}")
def name(holder_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    try:
        return svc.name(kernel(), user, holder_id, body)
    except svc.SuccessionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
