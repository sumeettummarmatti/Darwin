"""Approval chains API: who approves what, by department, entity, state, grade and amount.

The logic is in `_approvals_service.py` (screen data, check, make live) and `core/approvals.py` (resolution
and the rule that a chain never drops a role the reserved registry requires). Only the roles in the pack's
`editors` table (HR) may use these routes; the signed-in person comes from `Depends(current_user)`.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from apps.api.auth import current_user
from apps.api.routes import _approvals_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


def _editor(user: dict = Depends(current_user)) -> dict:
    k = kernel()
    try:
        allowed = svc.can_edit(k, user)
    except svc.ApprovalsError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    if not allowed:
        raise HTTPException(403, "Approval chains are managed by HR (the editors listed in the approval chains policy).")
    return user


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except svc.ApprovalsError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.get("")
def overview(user: dict = Depends(_editor)) -> dict[str, Any]:
    return _call(svc.overview, kernel())


@router.get("/people")
def people(user: dict = Depends(_editor)) -> list[dict[str, Any]]:
    return svc.people(kernel())


@router.post("/test")
def test_it(body: dict[str, Any] = Body(...), user: dict = Depends(_editor)) -> dict[str, Any]:
    """Pick an employee and an action: the named approvers, step by step, and the rule line that chose them."""
    amount = body.get("amount")
    return _call(svc.test_it, kernel(), body["action"], body["person_id"], body.get("requester") or None,
                 float(amount) if amount not in (None, "") else None)


@router.post("/check")
def check(body: dict[str, Any] = Body(...), user: dict = Depends(_editor)) -> dict[str, Any]:
    """The same checks as `hrx validate`, plus the waiting approvals whose approvers would change."""
    return _call(svc.check, kernel(), body.get("draft") or {})


@router.post("/activate")
def activate(body: dict[str, Any] = Body(...), user: dict = Depends(_editor)) -> dict[str, Any]:
    """Make the edited chains live as a new version. Approvals already waiting keep their approvers."""
    return _call(svc.activate, kernel(), user, body.get("draft") or {})
