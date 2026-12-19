"""Company feed and thanks API. The logic is in `_together_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse, Response

from apps.api.auth import current_user
from apps.api.routes import _together_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/together", tags=["together"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.TogetherError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("")
def post(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.post, user, body)


@router.post("/groups")
def start_group(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.start_group, user, body)


@router.post("/groups/{group_id}")
def join_or_leave(group_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.join_or_leave, user, group_id, bool(body.get("join")))


@router.get("/{post_id}/photo")
def photo(post_id: str, user: dict = Depends(current_user)) -> Any:
    found = _call(svc.photo, user, post_id)
    if isinstance(found, JSONResponse):
        return found
    return Response(found[2], media_type=found[1], headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.post("/{post_id}")
def respond(post_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.respond, user, post_id, body)
