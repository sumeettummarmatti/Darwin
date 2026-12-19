"""Awards API. The logic is in `_awards_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _awards_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/awards", tags=["awards"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.AwardError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("/nominate")
def nominate(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.nominate, user, body)


@router.post("/choose")
def choose(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.choose, user, str(body.get("id") or ""))


@router.post("/gift")
def gift(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask_for_gift, user, body)


@router.post("/handed-over")
def handed_over(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.handed_over, user, str(body.get("id") or ""))
