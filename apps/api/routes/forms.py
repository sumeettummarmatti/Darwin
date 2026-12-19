"""Forms API. The logic is in `_forms_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _forms_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/forms", tags=["forms"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.FormError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("")
def make(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.make, user, body)


@router.post("/{form_id}/close")
def close(form_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.close, user, form_id)


@router.post("/{form_id}/send")
def send(form_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.send, user, form_id, body)


@router.post("/answers/{answer_id}/finish")
def finish(answer_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.finish, user, answer_id)
