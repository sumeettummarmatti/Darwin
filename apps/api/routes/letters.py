"""HR letters API. The logic is in `_letter_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _letter_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/letters", tags=["letters"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.LetterError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.get("/check/{code}")
def check(code: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.check, code)


@router.post("/{letter}")
def make(letter: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.make, user, letter)
