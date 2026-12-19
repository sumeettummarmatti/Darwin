"""Journeys API. The logic is in `_journey_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _journey_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/journeys", tags=["journeys"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.JourneyError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("")
def start(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.start, user, body)


@router.post("/{journey_id}/tasks/{task_id}")
def tick(journey_id: str, task_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.tick, user, journey_id, task_id)


@router.post("/{journey_id}/stop")
def stop(journey_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.stop, user, journey_id)
