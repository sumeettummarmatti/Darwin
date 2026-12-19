"""One-to-ones: two people share the agenda, each keeps private notes, and nobody else can open any of it."""

from datetime import date, timedelta

import pytest

from apps.api.routes import _one_to_one_service as svc

ROHAN, RAHUL, TANVI, DEEPA = "USR-111", "USR-3310", "USR-2207", "USR-103"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _plan(kernel, by=RAHUL, days=2, **body):
    day = (date.fromisoformat(kernel.clock.today()) + timedelta(days=days)).isoformat()
    page = svc.plan(kernel, _user(kernel, by), {"day": day, "time": "10:00", **body})
    return next(m["id"] for m in page["planned"] if m["day"] == day)


def test_private_notes_are_only_for_their_author(kernel):
    meeting = _plan(kernel)
    svc.change(kernel, _user(kernel, RAHUL), meeting, {"what": "note", "text": "ask about moving teams"})
    svc.change(kernel, _user(kernel, RAHUL), meeting, {"what": "point", "text": "the release plan"})
    assert "moving teams" in str(svc.page(kernel, _user(kernel, RAHUL)))
    theirs = str(svc.page(kernel, _user(kernel, ROHAN)))
    assert "moving teams" not in theirs and "the release plan" in theirs
    for other in (TANVI, DEEPA):                                     # a colleague, and the HR Head
        assert "the release plan" not in str(svc.page(kernel, _user(kernel, other)))
        with pytest.raises(svc.MeetingError) as caught:
            svc.change(kernel, _user(kernel, other), meeting, {"what": "point", "text": "hi"})
        assert caught.value.status == 404
    assert not kernel.store.one("SELECT 1 AS x FROM audit WHERE inputs LIKE '%moving teams%' OR inputs LIKE '%release plan%'")


def test_the_same_day_is_the_same_meeting_from_either_side(kernel):
    assert _plan(kernel) == _plan(kernel, ROHAN, person_id="EMP-3310")
    assert kernel.store.one("SELECT COUNT(*) AS n FROM one_to_ones WHERE state='planned' AND person_id='EMP-3310'")["n"] == 2   # this and the demo one


@pytest.mark.parametrize("by, body, says", [(RAHUL, {"days": -1}, "OO-G1"), (RAHUL, {"days": 200}, "OO-G1"), (RAHUL, {"person_id": "EMP-2207"}, "reports to you"), (RAHUL, {"time": "99:10"}, "day and a time")])
def test_meetings_that_are_refused(kernel, by, body, says):
    with pytest.raises(svc.MeetingError, match=says):
        _plan(kernel, by, **body)


def test_a_complaint_is_not_shown_to_the_other_person(kernel):
    meeting = _plan(kernel)
    with pytest.raises(svc.MeetingError, match="Speak up"):
        svc.change(kernel, _user(kernel, RAHUL), meeting, {"what": "point", "text": "You have been bullying me"})
    with pytest.raises(svc.MeetingError, match="not come yet"):
        svc.change(kernel, _user(kernel, RAHUL), meeting, {"what": "held"})


def test_a_goal_belongs_to_the_person_and_the_manager_agrees(kernel):
    page = svc.add_goal(kernel, _user(kernel, RAHUL), {"title": "Learn Go", "steps": ["Read", "Build"]})
    goal = page["goals"][0]["id"]
    with pytest.raises(svc.MeetingError, match="not you"):
        svc.change_goal(kernel, _user(kernel, RAHUL), goal, {"what": "agree"})
    with pytest.raises(svc.MeetingError, match="Only they"):
        svc.change_goal(kernel, _user(kernel, ROHAN), goal, {"what": "step", "step": 0})
    with pytest.raises(svc.MeetingError, match="no goal"):
        svc.change_goal(kernel, _user(kernel, TANVI), goal, {"what": "agree"})
    svc.change_goal(kernel, _user(kernel, ROHAN), goal, {"what": "agree"})
    for n in (0, 1):
        page = svc.change_goal(kernel, _user(kernel, RAHUL), goal, {"what": "step", "step": n})
    done = next(g for g in page["goals"] if g["id"] == goal)
    assert done["state"] == "done" and done["agreed_by"] == "Rohan Das"


def test_three_goals_at_a_time(kernel):
    for n in range(2):
        svc.add_goal(kernel, _user(kernel, RAHUL), {"title": f"Goal {n}", "steps": ["one"]})
    with pytest.raises(svc.MeetingError, match="OO-G3"):
        svc.add_goal(kernel, _user(kernel, RAHUL), {"title": "One more", "steps": ["one"]})
