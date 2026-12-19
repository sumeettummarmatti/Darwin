"""State rules API: leave, PF, gratuity and F&F per state, edited as a new policy version.

The logic is in `_state_rules_service.py`; the numbers in `policies/state_rules.vN.yaml`. Only the roles in
the pack's `editors` table (HR) may use these routes.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from apps.api.auth import current_user
from apps.api.routes import _state_rules_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/state_rules", tags=["state_rules"])


def _editor(user: dict = Depends(current_user)) -> dict:
    if not svc.can_edit(kernel(), user):
        raise HTTPException(403, "State rules are managed by HR (the editors listed in the state rules policy).")
    return user


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except svc.StateRulesError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.get("")
def overview(user: dict = Depends(_editor)) -> dict[str, Any]:
    return _call(svc.overview, kernel())


@router.get("/exit_cases")
def exit_cases(user: dict = Depends(_editor)) -> list[dict[str, Any]]:
    """Open exit cases with the state whose F&F rule they follow, and the version they are pinned to."""
    return svc.exit_cases_by_state(kernel())


@router.post("/check")
def check(body: dict[str, Any] = Body(...), user: dict = Depends(_editor)) -> dict[str, Any]:
    """The statutory limits (the pack's tests) and who the change would affect."""
    return _call(svc.check, kernel(), body.get("edits") or {}, body.get("effective_from") or None)


@router.post("/activate")
def activate(body: dict[str, Any] = Body(...), user: dict = Depends(_editor)) -> dict[str, Any]:
    """Make the edited rules live as a new version from the given day (today or later)."""
    return _call(svc.activate, kernel(), user, body.get("edits") or {}, body.get("effective_from") or None)
