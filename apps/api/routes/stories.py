"""Stories API: the reports in plain sentences. The logic is in `_stories_service.py`."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from apps.api.auth import current_user
from apps.api.routes import _stories_service as svc
from apps.api.routes import kernel
from apps.api.routes.reports import _call

router = APIRouter(prefix="/api/stories", tags=["reports"])


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, kernel(), user)


@router.post("/{card_id}/pin")
def pin(card_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.pin, kernel(), user, card_id, bool(body.get("on")))
