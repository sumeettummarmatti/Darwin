"""Interviewers see only their rounds and write before they read; the offer preview is the message that gets sent."""
import pytest

from apps.api.routes._recruitment_service import offer_words as hiring_words
from apps.api.routes import _interviews_service as interviews
from apps.api.routes import _recruitment_service as svc
from core.db import loads
from tests.workflows.test_recruitment import FEEDBACK, PANELS, _competencies, open_job, run_of, to_interviews, to_offer_extended, user

ROUNDS = list(PANELS["backend_engineer"].items())


@pytest.fixture
def k(kernel):
    svc.ensure_tables(kernel)
    return kernel


def _write(k, app_id, round_id, who):
    svc.submit_feedback(k, user(k, who), app_id, {"round": round_id, "comments": FEEDBACK[round_id], "competencies": {c: 3 for c in _competencies(k, round_id)}})


def _mine(k, who, app_id):
    return {i["round"]: i for i in interviews.mine(k, user(k, who))["interviews"] if i["application_id"] == app_id}


def test_the_list_holds_only_your_own_rounds(k):
    app_id = to_interviews(k, open_job(k))["application_id"]
    for round_id, people in ROUNDS:
        assert set(_mine(k, people[0], app_id)) == {r for r, p in ROUNDS if people[0] in p}
    assert interviews.mine(k, user(k, "USR-3310"))["interviews"] == []
    one = _mine(k, ROUNDS[0][1][0], app_id)[ROUNDS[0][0]]
    assert one["state"] == "next" and "score" not in one
    k.clock.advance(30 * 86400)
    assert _mine(k, ROUNDS[0][1][0], app_id)[ROUNDS[0][0]]["state"] == "due"


def test_nobody_reads_others_feedback_before_writing_their_own(k):
    app_id = to_interviews(k, open_job(k))["application_id"]
    (first, a), (second, b) = next(((x, y) for x in ROUNDS for y in ROUNDS if x[1][0] not in y[1]))
    _write(k, app_id, first, a[0])
    seen = lambda who: str(interviews.without_others_feedback(svc.application_detail(k, app_id), user(k, who))["feedback"])   # noqa: E731
    assert FEEDBACK[first] not in seen(b[0]) and FEEDBACK[first] in seen("USR-110")
    for round_id, people in ROUNDS:
        if b[0] in people and round_id != first:
            _write(k, app_id, round_id, b[0])
    assert FEEDBACK[first] in seen(b[0])


def test_the_preview_is_the_message_that_is_sent(k):
    app_id = to_offer_extended(k, open_job(k))["application_id"]
    shown = interviews.offer_preview(k, user(k, "USR-110"), app_id, {"offer_ctc_inr": 1800000, "start_date": "2027-01-18"})
    sent = k.store.query("SELECT payload FROM outbox WHERE run_id=? AND step_id='send_offer'", (run_of(k, app_id),))
    assert len(sent) == 1 and shown["body"] == loads(sent[0]["payload"], {})["body"] and not shown["outside_band"]


def test_the_preview_sends_nothing_and_is_not_for_interviewers(k):
    app_id = to_interviews(k, open_job(k))["application_id"]
    before = k.store.one("SELECT COUNT(*) AS n FROM outbox")["n"]
    assert interviews.offer_preview(k, user(k, "USR-110"), app_id, {"offer_ctc_inr": 99000000, "start_date": "2027-01-18"})["outside_band"]
    assert k.store.one("SELECT COUNT(*) AS n FROM outbox")["n"] == before and not item_for_offer(k, app_id)
    with pytest.raises(svc.RecruitmentError, match="prepared by"):
        interviews.offer_preview(k, user(k, "USR-111"), app_id, {"offer_ctc_inr": 1, "start_date": "2027-01-18"})
    with pytest.raises(svc.RecruitmentError, match="start date"):
        interviews.offer_preview(k, user(k, "USR-110"), app_id, {"offer_ctc_inr": 1800000})


def item_for_offer(k, app_id):
    return [i for i in k.queue.list("open") if i["run_id"] == run_of(k, app_id) and (i["packet"] or {}).get("task") == "draft_offer"]


def test_the_offer_reads_like_a_person_wrote_it():
    assert hiring_words(1800000, "2027-01-18") == {"pay_text": "18,00,000", "start_text": "18 January 2027"}
    assert [hiring_words(n, "2027-01-18")["pay_text"] for n in (950, 45000, 12345678)] == ["950", "45,000", "1,23,45,678"]
