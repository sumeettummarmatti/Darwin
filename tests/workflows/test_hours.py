"""Shifts, overtime and timesheets: the manager decides, it is recorded once, and an approved shift changes the day."""
import pytest

from apps.api.routes import _attendance_service as attendance
from apps.api.routes import _hours_service as svc
from tests.conftest import settle

RAHUL, ROHAN = "USR-3310", "USR-111"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _ask(kernel, key="k", **body):
    out = svc.ask(kernel, _user(kernel, RAHUL), {"kind": "shift", "shift": "early", "from": "2026-11-23", "to": "2026-11-27", "reason": "Covering the release", "idempotency_key": key, **body})
    settle(kernel)
    return out


def _item(kernel):
    return next((i for i in kernel.queue.list("open") if i["action"] == "attendance.regularise" and "Rahul" in i["question"] and ("shift" in i["question"] or "extra" in i["question"] or "timesheet" in i["question"])), None)


def _decide(kernel, decision="approve"):
    item = _item(kernel)
    kernel.decide(item["id"], ROHAN, decision, context_hash=item["context_hash"], note="Seen")
    settle(kernel)


def _days(kernel):
    from datetime import date, timedelta
    today = date.fromisoformat(kernel.clock.today())
    return [(today + timedelta(days=n)).isoformat() for n in range(12)]


def test_an_approved_shift_counts_only_on_its_days(kernel):
    d = _days(kernel)
    _ask(kernel, **{"from": d[1], "to": d[3]})
    assert attendance.shift_of(kernel, "EMP-3310", d[2]) == "general"
    _decide(kernel)
    assert [attendance.shift_of(kernel, "EMP-3310", day) for day in (d[0], d[1], d[3], d[4])] == ["general", "early", "early", "general"]
    assert svc.page(kernel, _user(kernel, RAHUL))["requests"][0]["state"] == "approved"


def test_a_refused_request_changes_nothing(kernel):
    d = _days(kernel)
    _ask(kernel, **{"from": d[1], "to": d[3]})
    _decide(kernel, "reject")
    assert attendance.shift_of(kernel, "EMP-3310", d[2]) == "general" and svc.page(kernel, _user(kernel, RAHUL))["requests"][0]["state"] == "turned_down"


def test_sending_twice_is_one_request(kernel):
    d = _days(kernel)
    for _ in range(3):
        _ask(kernel, kind="overtime", hours=2, **{"from": d[1]})
    assert kernel.store.one("SELECT COUNT(*) AS n FROM hours_requests")["n"] == 1
    _decide(kernel)
    assert kernel.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE event='overtime.planned'")["n"] == 1 and _item(kernel) is None


def test_a_request_that_could_not_start_goes_through_on_the_next_try(kernel, monkeypatch):
    d, start = _days(kernel), kernel.orchestrator.start
    monkeypatch.setattr(kernel.orchestrator, "start", lambda *a, **kw: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        _ask(kernel, **{"from": d[1], "to": d[2]})
    monkeypatch.setattr(kernel.orchestrator, "start", start)
    assert len(_ask(kernel, **{"from": d[1], "to": d[2]})["requests"]) == 1 and _item(kernel)


def test_a_timesheet_goes_to_the_manager_and_shows_in_the_rota(kernel):
    today = kernel.clock.today()
    _ask(kernel, kind="timesheet", lines=[{"day": today, "project": "booking", "hours": 6}, {"day": today, "project": "data", "hours": 1.5}], **{"from": today})
    assert "7.5 hours" in _item(kernel)["question"]
    team = svc.page(kernel, _user(kernel, ROHAN))["team"]
    assert "EMP-3310" in [p["person_id"] for p in team] and all(len(p["days"]) == 7 for p in team)
    assert svc.page(kernel, _user(kernel, RAHUL))["team"] == []


@pytest.mark.parametrize("change, says", [({"shift": "general"}, "already on that shift"), ({"reason": ""}, "say why"), ({"reason": "My manager is bullying me"}, "leave out"), ({"kind": "holiday"}, "HR-G1"), ({"from": "soon"}, "date"),
                                          ({"kind": "overtime", "hours": 9}, "three hours"), ({"kind": "timesheet", "lines": []}, "some hours")])
def test_requests_that_are_refused(kernel, change, says):
    d = _days(kernel)
    first = d[0] if change.get("kind") == "timesheet" else d[1]          # on a Sunday, tomorrow is next week's timesheet
    with pytest.raises(svc.HoursError, match=f"(?i){says}"):
        _ask(kernel, **{"from": first, "to": d[2], **change})
