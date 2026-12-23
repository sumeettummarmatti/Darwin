"""New joiners API. The logic is in `_joiner_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse, Response

from apps.api.auth import current_user
from apps.api.routes import _joiner_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/joiners", tags=["new joiners"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.JoinerError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("/start")
def start(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.start, user, body["people"] if isinstance(body.get("people"), list) else [])


@router.post("/{person_id}/finish-undo")
def finish_undo(person_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.finish_undo, user, person_id)


@router.post("/{person_id}/withdraw")
def withdraw(person_id: str, body: dict[str, Any] = Body(default={}), user: dict = Depends(current_user)) -> Any:
    return _call(svc.withdraw, user, person_id, str(body.get("reason", "")))


@router.post("/me/{task_id}")
def answer(task_id: str, body: dict[str, Any] = Body(default={}), user: dict = Depends(current_user)) -> Any:
    return _call(svc.answer, user, task_id, str(body.get("answer") or ""))


@router.post("/me/sections/{section_id}")
def save_section(section_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.save_section, user, section_id, body)


@router.post("/{person_id}/sections/{section_id}")
def check_section(person_id: str, section_id: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.check_section, user, person_id, section_id, body)


@router.post("/{person_id}/remind")
def remind(person_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.remind, user, person_id)


@router.get("/{person_id}/document")
def document(person_id: str, user: dict = Depends(current_user)) -> Any:
    found = _call(svc.document, user, person_id)
    if isinstance(found, JSONResponse):
        return found
    return Response(found[2], media_type=found[1], headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})
