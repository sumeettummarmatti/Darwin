"""Referrals: the friend applies for themselves, the colleague learns only numbers, and the hiring team is not told."""

import pytest

from apps.api.routes import _recruitment_service as recruitment
from apps.api.routes import _referral_service as svc
from tests.workflows.test_recruitment import applicant, open_job, user

RAHUL, TANVI = "USR-3310", "USR-2207"


def _share(kernel, job, by=RAHUL):
    link = next(x for x in svc.share(kernel, user(kernel, by), job)["links"] if x["job_id"] == job)
    return link["route"].split(":")[1]


def _counts(kernel, job):
    return next(x for x in svc.mine(kernel, user(kernel, RAHUL))["links"] if x["job_id"] == job)


def test_a_friend_applies_and_only_the_number_is_shown(kernel):
    job = open_job(kernel)
    code = _share(kernel, job)
    assert _share(kernel, job) == code                                       # one link, however often it is asked for
    result = applicant(kernel, job)
    for _ in range(2):
        svc.note_use(kernel, user(kernel, TANVI), job, code, result)
    mine = _counts(kernel, job)
    assert mine["applied"] == 1 and mine["joined"] == 0 and "Diya" not in str(mine) and result["application_id"] not in str(mine)
    detail = str(recruitment.application_detail(kernel, result["application_id"]))
    assert code not in detail and "referr" not in detail.lower()
    assert "referr" not in str(kernel.store.query("SELECT inputs FROM workflow_runs WHERE subject=?", (result["application_id"],))).lower()


def test_own_links_wrong_codes_and_repeat_applications_do_not_count(kernel):
    job = open_job(kernel)
    code, result = _share(kernel, job), applicant(kernel, job)
    svc.note_use(kernel, user(kernel, RAHUL), job, code, result)               # opened their own link
    svc.note_use(kernel, user(kernel, TANVI), job, "nonsense", result)
    svc.note_use(kernel, user(kernel, TANVI), job, code, {**result, "duplicate": True})
    assert _counts(kernel, job)["applied"] == 0


@pytest.mark.parametrize("who", ["USR-102", "USR-110"])                        # the hiring manager, and the recruiter
def test_people_who_decide_cannot_refer(kernel, who):
    with pytest.raises(svc.ReferralError, match="RF-G1"):
        svc.share(kernel, user(kernel, who), open_job(kernel))


def test_a_job_that_is_not_published_cannot_be_shared(kernel):
    with pytest.raises(recruitment.RecruitmentError):
        svc.share(kernel, user(kernel, RAHUL), "JOB-9999")
