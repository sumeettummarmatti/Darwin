"""Payroll API. The logic is in `_payroll_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse, Response

from apps.api.auth import current_user
from apps.api.routes import _pay_extras_service as extras
from apps.api.routes import _payroll_checklist_service as checklist
from apps.api.routes import _payroll_service as svc
from apps.api.routes import _tax_proofs_service as proofs
from apps.api.routes import kernel

router = APIRouter(prefix="/api/payroll", tags=["payroll"])


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(kernel(), *args)
    except svc.PayrollError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


@router.get("/mine")
def mine(user: dict = Depends(current_user)) -> Any:
    return _call(svc.mine, user)


@router.post("/declaration")
def declare(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.declare, user, body)


@router.get("/run")
def office(month: str | None = None, user: dict = Depends(current_user)) -> Any:
    return _call(svc.office, user, month)


@router.post("/run")
def prepare(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.prepare, user, str(body.get("month") or ""))


@router.get("/run/{month}/checklist")
def read_checklist(month: str, user: dict = Depends(current_user)) -> Any:
    return _call(checklist.page, user, month)


@router.post("/run/{month}/checklist")
def tick(month: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(checklist.tick, user, month, str(body.get("item") or ""), body.get("done") is True)


@router.post("/run/{month}/ask-ai-to-sign")
def ask_ai(month: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.ask_ai_to_sign, user, month)


@router.get("/extras")
def pay_extras(user: dict = Depends(current_user)) -> Any:
    return _call(extras.page, user)


@router.post("/extras")
def ask_for_extra(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(extras.ask, user, body)


@router.get("/proofs")
def tax_proofs(user: dict = Depends(current_user)) -> Any:
    return _call(proofs.page, user)


@router.post("/proofs")
def send_proof(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(proofs.send, user, body)


@router.get("/proofs/{proof_id}/file")
def proof_file(proof_id: str, user: dict = Depends(current_user)) -> Any:
    found = _call(proofs.file, user, proof_id)
    if isinstance(found, JSONResponse):
        return found
    name, kind, body = found
    return Response(body, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Content-Type-Options": "nosniff"})
