"""Stand-ins for approvals. The logic is in `_stand_in_service.py`; people only ever hand over their own."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _stand_in_service as svc
from apps.api.routes import kernel
from apps.api.routes._kernel_record import NotRecorded

router = APIRouter(prefix="/api/stand-in", tags=["approvals"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.StandInError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
    except NotRecorded as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("")
def hand_over(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.hand_over, user, body)


@router.post("/{handover_id}/end")
def take_back(handover_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.take_back, user, handover_id)
