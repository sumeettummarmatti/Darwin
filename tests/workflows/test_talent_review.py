"""Talent review: managers place their own team, with a reason, and the details stay off the history log."""
import pytest

from apps.api.routes import _talent_review_service as svc
from apps.api.routes._own_records import everything_about
from core import org

GOOD = {"results": "meets", "growth": "more", "reason": "Led the fares rewrite"}


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def test_a_manager_sees_and_places_only_their_own_team(kernel):
    rohan = _user(kernel, "USR-111")
    page = svc.page(kernel, rohan)
    shown = {p["person_id"] for p in page["people"]}
    assert "EMP-3310" in shown and shown <= set(org.reports_of(kernel, "EMP-2101"))
    with pytest.raises(svc.TalentReviewError):
        svc.place(kernel, rohan, "EMP-1103", GOOD)
    assert svc.page(kernel, _user(kernel, "USR-3310"))["people"] == []


def test_the_person_placed_is_not_shown_it_but_can_ask_for_it(kernel):
    svc.place(kernel, _user(kernel, "USR-111"), "EMP-3310", GOOD)
    assert everything_about(kernel, "EMP-3310")["records"]["talent_places"][0]["reason"] == GOOD["reason"]


@pytest.mark.parametrize("change", [{"results": ""}, {"growth": "star"}, {"reason": " "}, {"reason": "They said they were harassed by a colleague"}])
def test_incomplete_or_private_answers_are_refused(kernel, change):
    with pytest.raises(svc.TalentReviewError) as refused:
        svc.place(kernel, _user(kernel, "USR-111"), "EMP-3310", {**GOOD, **change})
    assert "TR-G" in str(refused.value)


def test_nobody_places_themselves(kernel):
    with pytest.raises(svc.TalentReviewError):
        svc.place(kernel, _user(kernel, "USR-103"), "EMP-1103", GOOD)


def test_the_log_does_not_say_who_or_why(kernel):
    seq = kernel.store.one("SELECT MAX(seq) AS n FROM audit")["n"]
    svc.place(kernel, _user(kernel, "USR-111"), "EMP-3310", GOOD)
    log = str(kernel.store.query("SELECT * FROM audit WHERE seq > ?", (seq,)))
    assert "talent.placed" in log and "fares rewrite" not in log and "EMP-3310" not in log
