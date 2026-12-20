"""Career API: my path and readiness (rules), the AI's explanation, skills, openings, "I'm interested", and the
manager's side (confirm skills, decide a move). The logic lives in `_career_service.py`.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _career_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/career", tags=["career"])


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except svc.CareerError as exc:
        return JSONResponse({"error": str(exc), "why": exc.why}, status_code=exc.status)


@router.get("")
def mine(user: dict = Depends(current_user)) -> Any:
    return _call(svc.my_career, kernel(), user)


@router.post("/skills")
def declare(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.declare_skill, kernel(), user, str(body.get("skill") or ""), body.get("level"), str(body.get("learned") or ""))


@router.post("/interested")
def interested(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    """Send `idempotency_key`: a retry with the same key returns the same request."""
    return _call(svc.interested, kernel(), user, body)


@router.get("/team")
def team(user: dict = Depends(current_user)) -> Any:
    return _call(svc.team, kernel(), user)


@router.post("/team/{person_id}/skills/{skill}/confirm")
def confirm(person_id: str, skill: str, body: dict[str, Any] = Body(default={}), user: dict = Depends(current_user)) -> Any:
    return _call(svc.confirm_skill, kernel(), user, person_id, skill, body.get("level"))


@router.post("/requests/{request_id}/decide")
def decide(request_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.decide, kernel(), user, request_id, str(body.get("decision") or "approve"),
                 str(body.get("context_hash") or ""), str(body.get("note") or ""))


@router.post("/requests/{request_id}/ask-ai-to-approve")
def ask_ai(request_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask_ai_to_approve, kernel(), user, request_id)
