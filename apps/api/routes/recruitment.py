"""Recruitment: requisition → job post → applications → screening → interviews → offer → onboarding.

Routes only read workflow runs and hand a person's choice to the kernel; the logic is in
`_recruitment_service.py` so the seed and the tests use exactly the same code.

Who may call what:
* careers routes (`/careers…`): any signed-in person (an internal applicant, or a demo user acting as a candidate);
* candidate routes (`/status/{id}…`): need the application's access code, and their tasks are addressed to the candidate;
* everything else: the hiring team (STAFF_ROLES); reserved decisions are still checked by role in the kernel.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from apps.api.auth import current_user
from apps.api.routes import _interviews_service as interviews
from apps.api.routes import _referral_service as referrals
from apps.api.routes import _recruitment_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/recruitment", tags=["recruitment"])


def _k() -> Any:
    k = kernel()
    svc.ensure_tables(k)
    return k


def _run(fn, *args: Any) -> Any:
    try:
        return fn(*args)
    except svc.RecruitmentError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


# ── hiring team ─────────────────────────────────────────────────────────────────

@router.get("")
def overview(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    k = _k()
    _run(svc.require_staff, user)
    return svc.overview(k, user)


@router.post("/requisitions")
def raise_requisition(body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return _run(svc.raise_requisition, _k(), user, body)


@router.get("/jobs/{job_id}")
def job_pipeline(job_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    k = _k()
    _run(svc.require_staff, user)
    return _run(svc.pipeline, k, job_id)


@router.get("/applications/{app_id}")
def application(app_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    k = _k()
    _run(svc.require_staff, user)
    return interviews.without_others_feedback(_run(svc.application_detail, k, app_id), user)


@router.get("/interviews")
def my_interviews(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return _run(interviews.mine, _k(), user)


@router.post("/applications/{app_id}/offer-preview")
def offer_preview(app_id: str, body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return _run(interviews.offer_preview, _k(), user, app_id, body)


@router.post("/act/{item_id}")
def act(item_id: str, body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return _run(svc.staff_act, _k(), user, item_id, body)


@router.post("/applications/{app_id}/feedback")
def feedback(app_id: str, body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    k = _k()
    _run(svc.require_staff, user)
    return _run(svc.submit_feedback, k, user, app_id, body)


@router.post("/applications/{app_id}/reschedule")
def reschedule(app_id: str, body: dict[str, Any] = Body(default={}), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return _run(svc.reschedule, _k(), user, app_id, str(body.get("reason") or "requested by the hiring team"))


@router.post("/ask-ai")
def ask_ai(body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """Governance demo: ask the AI to reject or extend an offer. The kernel refuses and logs it."""
    k = _k()
    _run(svc.require_staff, user)
    return _run(svc.ask_ai, k, user, str(body.get("application_id")), str(body.get("action")))


# ── careers (any signed-in person) ──────────────────────────────────────────────

@router.get("/careers")
def careers(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    k = _k()
    return {"jobs": [svc.careers_job(k, j["job_id"]) for j in svc.published_jobs(k)]}


@router.get("/careers/{job_id}")
def careers_job(job_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return _run(svc.careers_job, _k(), job_id)


@router.post("/careers/{job_id}/apply")
def apply(job_id: str, body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    code = body.pop("referral", None)            # kept apart: recruiters and the score never see it
    result = _run(svc.apply, _k(), job_id, body)
    referrals.note_use(_k(), user, job_id, code, result)
    return result


# ── the candidate's own page (access code) ──────────────────────────────────────

@router.get("/status/{app_id}")
def status(app_id: str, code: str = "", user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return _run(svc.status_view, _k(), app_id, code)


@router.post("/status/{app_id}/{task}")
def candidate_act(app_id: str, task: str, body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    if task not in ("screening_chat", "pick_slot", "offer_response"):
        raise HTTPException(404, "unknown task")
    return _run(svc.candidate_act, _k(), app_id, body.get("code"), task, dict(body.get("values") or {}))
