"""Helpdesk tickets API. The logic is in `_ticket_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse, Response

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


@router.get("/{ticket_id}/files/{file_id}")
def file(ticket_id: str, file_id: str, user: dict = Depends(current_user)) -> Any:
    found = _call(svc.file, user, ticket_id, file_id)
    if isinstance(found, JSONResponse):
        return found
    # Always a download with a fixed type: a file somebody sent is never opened as part of this site.
    return Response(found[2], media_type=found[1], headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
                                                            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(found[0])}"})


@router.post("/{ticket_id}")
def move(ticket_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.move, user, ticket_id, body)
