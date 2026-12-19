"""A dotted line shows days away and helps choose feedback givers. It never gives a say in decisions or a look at pay."""
import pytest

from apps.api.routes import _feedback_service as feedback
from apps.api.routes import _leave_service as leave
from apps.api.routes import _second_manager_service as svc
from apps.api.routes.org import Viewer
from core import approvals

RAHUL, ARJUN, ROHAN = "EMP-3310", "EMP-1102", "EMP-2101"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def test_a_second_manager_sees_days_away_and_nothing_else(kernel):
    assert svc.managers(kernel, RAHUL) == [ARJUN]
    row = next(p for p in leave.team(kernel, ARJUN)["people"] if p["person_id"] == RAHUL)
    assert row["second"] and set(row) == {"person_id", "name", "second", "days"}
    viewer = Viewer(kernel, _user(kernel, "USR-102"))
    assert viewer.relation(RAHUL) != "manager" and viewer.level(RAHUL, "basic_monthly", viewer.relation(RAHUL))["visibility"] != "full"
    chain = approvals.approvers_for(kernel, "leave.manager_approve", RAHUL, amount=7)
    assert all("USR-102" not in s["users"] for s in chain["steps"])


def test_they_are_offered_first_for_feedback(kernel):
    assert feedback._people(kernel, RAHUL, set())[0]["id"] == ARJUN


@pytest.mark.parametrize("by, person, manager, says", [
    ("USR-111", RAHUL, "EMP-1114", "Only HR"), ("USR-103", RAHUL, RAHUL, "their own"), ("USR-103", RAHUL, ROHAN, "already their manager"),
    ("USR-103", ROHAN, RAHUL, "circle"), ("USR-103", RAHUL, ARJUN, "already a second"), ("USR-103", RAHUL, "EMP-0000", "works here")])
def test_refused(kernel, by, person, manager, says):
    with pytest.raises(svc.SecondManagerError, match=says):
        svc.add(kernel, _user(kernel, by), person, manager)


def test_two_at_most_and_removing_works(kernel):
    hr = _user(kernel, "USR-103")
    svc.add(kernel, hr, RAHUL, "EMP-1114")
    with pytest.raises(svc.SecondManagerError, match="two"):
        svc.add(kernel, hr, RAHUL, "EMP-1109")
    svc.remove(kernel, hr, RAHUL, ARJUN)
    svc.remove(kernel, hr, RAHUL, ARJUN)
    assert svc.managers(kernel, RAHUL) == ["EMP-1114"] and RAHUL not in {p["person_id"] for p in leave.team(kernel, ARJUN)["people"]}
