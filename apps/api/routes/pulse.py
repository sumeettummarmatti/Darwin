"""Pulse surveys API. The logic lives in `_pulse_service.py`; this file is the HTTP surface.

The signed-in person (`Depends(current_user)`) is used to check they belong to the survey's group and to set the
one-way "has answered" mark; their answers are stored with no link to them.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _pulse_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/pulse", tags=["pulse"])


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except svc.PulseError as exc:
        return JSONResponse({"error": str(exc), "why": exc.why}, status_code=exc.status)


@router.get("")
def overview(user: dict = Depends(current_user)) -> Any:
    return _call(svc.overview, kernel(), user)


@router.post("/surveys")
def create(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    """Send `idempotency_key`: a retry with the same key returns the same survey."""
    return _call(svc.create, kernel(), user, body)


@router.post("/surveys/{survey_id}/answer")
def answer(survey_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.answer, kernel(), user, survey_id, body)


@router.get("/surveys/{survey_id}/results")
def results(survey_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.results, kernel(), user, survey_id)


@router.post("/surveys/{survey_id}/remind")
def remind(survey_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.remind, kernel(), user, survey_id)


@router.post("/surveys/{survey_id}/stop")
def stop(survey_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.stop, kernel(), user, survey_id)
