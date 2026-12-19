"""Referrals API. The logic is in `_referral_service.py`; who is acting is always the signed-in person."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from apps.api.auth import current_user
from apps.api.routes import _referral_service as svc
from apps.api.routes import kernel
from apps.api.routes._recruitment_service import RecruitmentError

router = APIRouter(prefix="/api/referrals", tags=["referrals"])


@router.get("")
def mine(user: dict = Depends(current_user)) -> Any:
    return svc.mine(kernel(), user)


@router.post("/{job_id}")
def share(job_id: str, user: dict = Depends(current_user)) -> Any:
    try:
        return svc.share(kernel(), user, job_id)
    except (svc.ReferralError, RecruitmentError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
