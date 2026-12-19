"""New joiners API. The logic is in `_joiner_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _joiner_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/joiners", tags=["new joiners"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.JoinerError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("/start")
def start(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.start, user, body["people"] if isinstance(body.get("people"), list) else [])


@router.post("/me/{task_id}")
def answer(task_id: str, body: dict[str, Any] = Body(default={}), user: dict = Depends(current_user)) -> Any:
    return _call(svc.answer, user, task_id, str(body.get("answer") or ""))
