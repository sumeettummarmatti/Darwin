"""Attendance: the rules judge the day, the person's own manager corrects it, and a retry changes nothing."""

from datetime import date, timedelta

import pytest

from apps.api.routes import _attendance_service as svc
from core.queue import QueueError
from core.types import ProposedAction
from tests.conftest import settle


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _broken_day(kernel):
    return next(d for d in svc.month(kernel, _user(kernel, "USR-3310"))["days"] if d["status"] == "incomplete")


def _ask(kernel, **changes):
    body = {"day": _broken_day(kernel)["day"], "time_in": "09:30", "time_out": "18:30", "reason": "forgot", "idempotency_key": "one"}
    return svc.ask(kernel, _user(kernel, "USR-3310"), {**body, **changes})


def _item(kernel):
    return next(i for i in kernel.queue.list("open") if i["action"] == "attendance.regularise")


def test_the_manager_corrects_a_missed_check_out(kernel):
    day = _broken_day(kernel)["day"]
    _ask(kernel)
    settle(kernel)
    assert _broken_day(kernel)["day"] == day                 # nothing changes before a person decides
    item = _item(kernel)
    kernel.decide(item["id"], "USR-111", "approve", context_hash=item["context_hash"])
    settle(kernel)
    after = svc.month(kernel, _user(kernel, "USR-3310"))
    fixed = next(d for d in after["days"] if d["day"] == day)
    assert fixed["status"] == "present" and fixed["corrected"] and after["requests"][0]["state"] == "approved"


def test_another_manager_and_the_ai_are_refused(kernel):
    _ask(kernel)
    settle(kernel)
    item = _item(kernel)
    with pytest.raises(QueueError):
        kernel.decide(item["id"], "USR-3310", "approve", context_hash=item["context_hash"])
    request = svc.month(kernel, _user(kernel, "USR-3310"))["requests"][0]
    assert svc.ask_ai_to_approve(kernel, _user(kernel, "USR-3310"), request["id"])["refused"]


def test_retries_leave_one_check_in_and_one_request(kernel):
    rahul = _user(kernel, "USR-3310")
    for _ in range(4):
        svc.clock(kernel, rahul, "in", "home")
        _ask(kernel)
    today = kernel.clock.today()
    rows = kernel.store.query("SELECT payload FROM lifecycle_events WHERE person_id='EMP-3310' AND event='attendance.in'")
    assert sum(today in r["payload"] for r in rows) == 1
    assert len(svc.month(kernel, rahul)["requests"]) == 1
    assert kernel.store.one("SELECT COUNT(*) AS n FROM workflow_runs WHERE workflow='attendance_request'")["n"] == 1


@pytest.mark.parametrize("change, says", [({"day": "2020-01-01"}, "within 30 days"), ({"day": "2099-01-01"}, "has come"),
                                          ({"reason": "because"}, "listed reasons"), ({"time_out": "25:00"}, "time of day")])
def test_corrections_outside_the_rules_are_refused(kernel, change, says):
    with pytest.raises(svc.AttendanceError, match=says):
        _ask(kernel, **change)


def test_a_manager_sees_only_their_own_team(kernel):
    names = {p["person_id"] for p in svc.team(kernel, _user(kernel, "USR-111"))}
    assert "EMP-3310" in names and "EMP-4821" not in names
    assert svc.team(kernel, _user(kernel, "USR-3310")) == []


def test_booked_leave_is_not_absence(kernel):
    start = (date.fromisoformat(kernel.clock.today()) + timedelta(days=20)).isoformat()
    kernel.orchestrator.start("leave", subject_id="EMP-3310", principal=kernel.principal("USR-3310"),
                              inputs={"person_id": "EMP-3310", "leave_type": "casual", "days": 1, "start_date": start})
    settle(kernel)
    _days, leave = svc._recorded(kernel, "EMP-3310")
    assert len(leave) == 1 and min(leave) >= start


def test_check_in_time_is_the_offices_own_time(kernel):
    utc = kernel.clock.now_iso()[11:16]
    assert (svc.minutes(svc.local_now(kernel, "EMP-3310")) - svc.minutes(utc)) % 1440 == 330      # India is 5h30 ahead


def test_everyone_employed_here_can_check_in_but_gets_no_wider_access(kernel):
    for user_id in ("USR-111", "USR-109", "USR-104"):
        assert svc.clock(kernel, _user(kernel, user_id), "in", "office")["today"]["status"] == "checked_in"
    result = kernel.executor.submit(ProposedAction(action="hr.self.record_event", connector="hr.self", connector_action="record_event",
                                                   subject_id="EMP-1109", idem_key="t:1", workflow="t",
                                                   args={"person_id": "EMP-1109", "event": "pay.changed", "payload": {}}),
                                    kernel.principal("USR-109"), None)
    assert not result.done                                  # the self-service door writes self-service events only
