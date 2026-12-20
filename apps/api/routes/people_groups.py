"""Groups of people API. The logic is in `_people_groups_service.py`."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _people_groups_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/people-groups", tags=["people groups"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.GroupError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("/count")
def count(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.count, user, body)


@router.post("")
def make(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.make, user, body)
