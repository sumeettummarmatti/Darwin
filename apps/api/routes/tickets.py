"""Helpdesk tickets API. The logic is in `_ticket_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _ticket_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.TicketError as exc:
        return JSONResponse({"error": str(exc), "private": exc.private}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("")
def open_ticket(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.open_ticket, user, body)


@router.post("/{ticket_id}")
def move(ticket_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.move, user, ticket_id, body)
