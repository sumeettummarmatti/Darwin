"""Speak up API: anonymous feedback, the private route-only doors, receipt codes, and HR's feedback insights.

The logic lives in `_grievance_service.py`; this file is the HTTP surface. Every route sits behind sign-in, but the
signed-in person is used only to find their coarse group (entity, large department) or, for a sensitive matter, to
tell the right person who raised it, exactly as chat does. A receipt code travels in a POST body, never in a URL,
so it does not land in access logs.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _grievance_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/grievance", tags=["grievance"])


class _KeepOutOfAccessLog(logging.Filter):
    """The access log records IP address and time, which could point back to an anonymous sender.
    Nothing that Speak up's employee side does is written there."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not any(f"/api/grievance/{path}" in str(record.args) for path in ("submit", "status"))


logging.getLogger("uvicorn.access").addFilter(_KeepOutOfAccessLog())


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except svc.GrievanceError as exc:
        return JSONResponse({"error": str(exc), "why": exc.why}, status_code=exc.status)


@router.get("")
def overview(user: dict = Depends(current_user)) -> Any:
    k = kernel()
    return {**svc.overview(k), "may_view_insights": svc.may_view(k, user)}


@router.post("/submit")
def submit(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    """Send `idempotency_key` (a long random string): a retry with the same key returns the same receipt code."""
    return _call(svc.submit, kernel(), user, body)


@router.post("/status")
def status(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.status, kernel(), str(body.get("receipt") or ""))


@router.get("/insights")
def insights(months: int = 6, department: str | None = None, entity: str | None = None, user: dict = Depends(current_user)) -> Any:
    return _call(svc.insights, kernel(), user, months, department or None, entity or None)


@router.post("/replies/{entry_id}")
def reply(entry_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.reply, kernel(), user, entry_id, str(body.get("reply") or ""))


@router.post("/actions")
def post_action(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.post_action, kernel(), user, body)
