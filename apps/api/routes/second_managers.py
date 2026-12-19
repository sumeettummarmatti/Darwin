"""Second managers. The logic is in `_second_manager_service.py`."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _second_manager_service as svc
from apps.api.routes import kernel
from apps.api.routes._kernel_record import NotRecorded

router = APIRouter(prefix="/api/second-managers", tags=["people"])


def _call(change: Any, *args: Any) -> Any:
    try:
        change(kernel(), *args)
    except (svc.SecondManagerError, NotRecorded) as exc:
        return JSONResponse({"error": str(exc)}, status_code=getattr(exc, "status", 422))
    return {"ok": True}


@router.post("/{person_id}")
def add(person_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.add, user, person_id, str(body.get("manager_id") or ""))


@router.post("/{person_id}/{manager_id}/remove")
def remove(person_id: str, manager_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.remove, user, person_id, manager_id)
