"""Talent review API. The logic is in `_talent_review_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _talent_review_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/talent-review", tags=["talent-review"])


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return svc.page(kernel(), user)


@router.post("/{person_id}")
def place(person_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    try:
        return svc.place(kernel(), user, person_id, body)
    except svc.TalentReviewError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
