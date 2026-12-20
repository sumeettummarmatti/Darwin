"""Expenses and trips API. The logic is in `_expense_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse, Response

from apps.api.auth import current_user
from apps.api.routes import _expense_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/expenses", tags=["expenses"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.ExpenseError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("")
def page(user: dict = Depends(current_user)) -> Any:
    return _call(svc.page, user)


@router.post("/lines/check")
def check_line(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.check_line, user, body, body.get("others") if isinstance(body.get("others"), list) else [])


@router.post("/preferences")
def save_preferences(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.save_preferences, user, body)


@router.post("/claims")
def send_claim(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.send_claim, user, body)


@router.post("/claims/{claim_id}/ask-ai-to-approve")
def ask_ai(claim_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask_ai_to_approve, user, claim_id)


@router.post("/trips")
def ask_trip(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask_trip, user, body)


@router.post("/receipts")
def add_receipt(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.add_receipt, user, body)


@router.post("/receipts/extract")
def extract_receipt(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.extract_receipt, user, body)


@router.post("/receipts/ai-extract")
def ai_extract_receipt(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.ai_extract_receipt, user, body)


@router.get("/receipts/{receipt_id}")
def receipt(receipt_id: str, user: dict = Depends(current_user)) -> Any:
    found = _call(svc.receipt, user, receipt_id)
    if isinstance(found, JSONResponse):
        return found
    name, kind, body = found
    return Response(body, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Content-Type-Options": "nosniff"})
