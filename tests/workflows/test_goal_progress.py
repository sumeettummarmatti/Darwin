"""Goal progress: people report their own, managers hand work only to their team, and small groups are never shown."""
import pytest

from apps.api.routes import _goal_progress_service as svc

RAHUL, ROHAN, DEEPA, KABIR = "USR-3310", "USR-111", "USR-103", "USR-109"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _page(kernel, user_id):
    return svc.page(kernel, _user(kernel, user_id))


def _goal(kernel, user_id=RAHUL, n=1):
    return _page(kernel, user_id)["mine"]["goals"][n]


def _update(kernel, by=RAHUL, key="k", **body):
    return svc.update(kernel, _user(kernel, by), {"goal_id": _goal(kernel)["id"], "percent": 40, "state": "on_track", "idempotency_key": key, **body})


def test_progress_is_weighted_and_a_retry_counts_once(kernel):
    before = _page(kernel, RAHUL)["mine"]
    for _ in range(3):
        after = _update(kernel)["mine"]
    assert len(after["goals"][1]["updates"]) == len(before["goals"][1]["updates"]) + 1
    points = sum(g["percent"] * g["weight"] for g in after["goals"])
    assert after["achievement"] == round(points / 100)


@pytest.mark.parametrize("body, says", [({"percent": 130}, "between 0 and 100"), ({"percent": 100}, "only at 100"), ({"state": "at_risk"}, "in the way"),
                                        ({"state": "great"}, "how it is going"), ({"percent": "many"}, "whole number"), ({"note": "My manager keeps harassing me"}, "Speak up")])
def test_bad_updates_are_refused(kernel, body, says):
    with pytest.raises(svc.GoalError, match=says):
        _update(kernel, **body)


def test_only_the_owner_reports_progress(kernel):
    with pytest.raises(svc.GoalError, match="not one of your"):
        _update(kernel, by=ROHAN)
    rahul = next(t for t in _page(kernel, ROHAN)["team"] if t["person_id"] == "EMP-3310")
    assert rahul["goals"] and _page(kernel, KABIR)["mine"]["goals"] == []
    assert all(t["person_id"] != "EMP-3310" for t in _page(kernel, KABIR)["team"])


def test_work_handed_down_reaches_the_person_and_comes_back_as_progress(kernel):
    goal = _goal(kernel, ROHAN)
    body = {"goal_id": goal["id"], "title": "Fix the noisiest alert", "people": [{"person_id": "EMP-3310", "target": "none in a week"}], "idempotency_key": "h"}
    for _ in range(2):
        svc.hand_down(kernel, _user(kernel, ROHAN), body)
    given = [a for a in _page(kernel, RAHUL)["from_manager"] if a["title"] == "Fix the noisiest alert"]
    assert len(given) == 1 and given[0]["from"] == _user(kernel, ROHAN)["name"]
    svc.move_activity(kernel, _user(kernel, RAHUL), given[0]["id"], {"percent": 60, "goal_id": _goal(kernel)["id"]})
    assert _goal(kernel, ROHAN)["handed"][0]["percent"] == 60
    assert any(a["id"] == given[0]["id"] for a in _goal(kernel)["activities"])
    with pytest.raises(svc.GoalError, match="not one of your"):
        svc.move_activity(kernel, _user(kernel, ROHAN), given[0]["id"], {"percent": 100})


def test_work_cannot_be_handed_to_somebody_elses_team(kernel):
    with pytest.raises(svc.GoalError, match="report to you"):
        svc.hand_down(kernel, _user(kernel, ROHAN), {"goal_id": _goal(kernel, ROHAN)["id"], "title": "Do my work for me", "people": [{"person_id": "EMP-1109", "target": ""}], "idempotency_key": "h"})


def test_small_departments_show_no_average(kernel):
    rows = _page(kernel, DEEPA)["departments"]
    assert rows and all((d["average"] is None) == (d["people"] < 3) for d in rows)
    assert _page(kernel, RAHUL)["departments"] is None
