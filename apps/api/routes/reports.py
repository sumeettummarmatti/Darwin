"""Reports API: standard reports, drill-down, CSV, saved reports and "ask a question".

The logic lives in `_reports_service.py`; this file is the HTTP surface. The signed-in person comes from
`Depends(current_user)`. A spec arrives as JSON (POST) or as a `spec` query parameter holding JSON (GET,
for CSV links); either way it is checked against the allow-list before anything runs.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse, Response

from apps.api.auth import current_user
from apps.api.routes import _reports_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except svc.ReportError as exc:
        return JSONResponse({"error": str(exc), "why": exc.why}, status_code=exc.status)


def _spec_param(spec: str) -> Any:
    try:
        return json.loads(spec)
    except ValueError:
        return None


@router.get("")
def catalogue(user: dict = Depends(current_user)) -> Any:
    """What this person may report on: the catalogue, the filter values in their view, and their saved reports."""
    k = kernel()

    def build() -> dict[str, Any]:
        access = svc.require_view(k, user)
        return {"allowed": svc.allowed(k, user), "access": access, "saved": svc.saved(k, user), "policy": svc.pack(k).ref,
                "scope": user.get("org_units") or []}

    return _call(build)


@router.post("/run")
def run(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.run, kernel(), user, body.get("spec"))


@router.post("/drill")
def drill(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    group = body.get("group")
    return _call(svc.drill, kernel(), user, body.get("spec"), None if group is None else str(group))


@router.get("/export.csv")
def export_csv(spec: str, user: dict = Depends(current_user)) -> Any:
    result = _call(svc.run, kernel(), user, _spec_param(spec))
    if isinstance(result, JSONResponse):
        return result
    text = svc.to_csv(result["columns"], result["rows"], result.get("total"))
    return Response(text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{result["spec"]["report"]}.csv"'})


@router.get("/drill.csv")
def drill_csv(spec: str, group: str | None = None, user: dict = Depends(current_user)) -> Any:
    result = _call(svc.drill, kernel(), user, _spec_param(spec), group)
    if isinstance(result, JSONResponse):
        return result
    text = svc.to_csv(result["columns"], result["rows"])
    return Response(text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{result["spec"]["report"]}-rows.csv"'})


@router.post("/ask")
def ask(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    """Plain English in, a checked report spec out. Nothing runs until the person presses Run."""
    return _call(svc.ask, kernel(), user, body.get("question", ""))


@router.get("/saved")
def saved(user: dict = Depends(current_user)) -> Any:
    return _call(svc.saved, kernel(), user)


@router.post("/saved")
def save(body: dict[str, Any] = Body(...), user: dict = Depends(current_user)) -> Any:
    return _call(svc.save, kernel(), user, body.get("name", ""), body.get("spec"))


@router.post("/saved/{saved_id}/delete")
def delete_saved(saved_id: str, user: dict = Depends(current_user)) -> Any:
    return _call(svc.delete_saved, kernel(), user, saved_id)
