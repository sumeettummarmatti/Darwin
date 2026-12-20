"""Pay review API. The logic is in `_pay_review_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _pay_review_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/pay-review", tags=["pay review"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.ReviewError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("")
def send(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.send, user, body["raises"] if isinstance(body.get("raises"), list) else [])


@router.post("/move-budget")
def move_budget(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.move_budget, user, body)


@router.post("/ask-ai-to-approve")
def ask_ai(user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask_ai, user)
