"""Exit v2 API: exit cases, clearance task cards, the F&F dashboard.

The logic lives in `_exit_v2_service.py`; this file is the HTTP surface. Who is acting is always the signed-in
person (`Depends(current_user)`); a `user_id` in a request is ignored here and refused by the guard if it differs.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response

from apps.api.auth import current_user
from apps.api.routes import _exit_v2_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/exit_v2", tags=["exit_v2"])

SWEEP_EVERY_S = 10      # how often the F&F reminder sweep runs in the server (each run is idempotent per day)
_sweeper: threading.Thread | None = None


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except svc.ExitError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(404, f"not found: {exc}") from exc


def _start_sweeper() -> None:
    """Reminders are automatic: a small background loop, only where the kernel's own worker runs."""
    global _sweeper
    if os.environ.get("SETU_WORKER", "1") != "1" or (_sweeper and _sweeper.is_alive()):
        return

    def loop() -> None:
        while True:
            time.sleep(SWEEP_EVERY_S)
            try:
                svc.sweep(kernel())
            except Exception:  # noqa: BLE001 - a demo reset can close the store mid-sweep; the next loop recovers
                pass

    _sweeper = threading.Thread(target=loop, name="exit-v2-fnf-sweep", daemon=True)
    _sweeper.start()


router.add_event_handler("startup", _start_sweeper)


@router.post("/cases")
def start_exit(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> dict[str, Any]:
    """Start a voluntary exit for someone, or raise an involuntary one (reason + evidence note)."""
    k = kernel()
    return _call(svc.start_case, k, user_id=user["id"], person_id=body["person_id"],
                 exit_type=body.get("exit_type", "voluntary"), reason=body.get("reason") or None,
                 evidence_note=body.get("evidence_note") or "", proposed_last_day=body.get("proposed_last_day") or None,
                 letter_text=body.get("letter_text") or "", requested_last_day=body.get("requested_last_day") or None)


@router.get("/handoffs")
def handoffs(user: dict = Depends(current_user)) -> list[dict[str, Any]]:
    """Improvement plans that ended in exit, waiting for HR to start the involuntary case."""
    return _call(svc.pending_handoffs, kernel())


@router.get("/cases")
def cases(user: dict = Depends(current_user)) -> list[dict[str, Any]]:
    return _call(svc.list_cases, kernel())


@router.get("/cases/{case_id}")
def case(case_id: str, user: dict = Depends(current_user)) -> dict[str, Any]:
    return _call(svc.case_detail, kernel(), case_id)


@router.get("/tasks")
def my_tasks(user: dict = Depends(current_user)) -> dict[str, Any]:
    """Clearance cards for the teams the signed-in person belongs to (IT, Admin, HR Ops, Payroll)."""
    return _call(svc.my_tasks, kernel(), user["id"])


@router.post("/cases/{case_id}/tasks/{task}")
def acknowledge(case_id: str, task: str, body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> dict[str, Any]:
    """Mark a card done, or say it can't be completed and why (a reason from the exit_clearance policy)."""
    return _call(svc.acknowledge, kernel(), user_id=user["id"], case_id=case_id, task=task,
                 outcome=body.get("outcome", "done"), reason=body.get("reason"), reason_text=body.get("reason_text") or "",
                 note=body.get("note") or "", idempotency_key=body.get("idempotency_key"))


@router.post("/cases/{case_id}/letters/send")
def send_letters(case_id: str, user: dict = Depends(current_user)) -> dict[str, Any]:
    return _call(svc.send_letters, kernel(), user_id=user["id"], case_id=case_id)


@router.post("/sweep")
def sweep(user: dict = Depends(current_user)) -> dict[str, int]:
    """Run the F&F reminder sweep now (it also runs on its own every few seconds)."""
    return _call(svc.sweep, kernel())


@router.get("/dashboard")
def dashboard(user: dict = Depends(current_user)) -> dict[str, Any]:
    return _call(svc.dashboard, kernel())


@router.get("/dashboard.csv")
def dashboard_csv(user: dict = Depends(current_user)) -> Response:
    text = _call(svc.dashboard_csv, kernel())
    return Response(text, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="exit-cases.csv"'})
