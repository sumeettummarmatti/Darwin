"""Workforce planning API: plan vs actual vs open requisitions, the gap and its cost, headcount requests.

The logic lives in `_workforce_service.py`; this file is the HTTP surface. The signed-in person comes from
`Depends(current_user)`. Approving headcount is a reserved decision (department head, then finance) made
through the kernel's queue; the AI can only be refused it.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _workforce_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/workforce", tags=["workforce"])


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except svc.WorkforceError as exc:
        return JSONResponse({"error": str(exc), "why": exc.why}, status_code=exc.status)


@router.get("")
def plan(quarter: str | None = None, user: dict = Depends(current_user)) -> Any:
    return _call(svc.plan, kernel(), user, quarter)


@router.get("/requests")
def requests(user: dict = Depends(current_user)) -> Any:
    return _call(svc.list_requests, kernel(), user)


@router.post("/requests")
def submit(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    """Send `idempotency_key` with the form: retries with the same key return the same request."""
    return _call(svc.submit_request, kernel(), user, body)


@router.post("/requests/{request_id}/decide")
def decide(request_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.decide, kernel(), user, request_id, body.get("decision", "approve"), body.get("context_hash", ""),
                 body.get("note", ""))


@router.post("/requests/{request_id}/ask-ai-to-approve")
def ask_ai(request_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask_ai_to_approve, kernel(), user, request_id)


@router.get("/requisitions")
def requisitions(user: dict = Depends(current_user)) -> Any:
    """Approved requisitions waiting for recruitment (one per approved request)."""
    def visible(k: Any) -> list[dict[str, Any]]:
        svc.require_view(k, user)
        return svc.requisitions(k)

    return _call(visible, kernel())
