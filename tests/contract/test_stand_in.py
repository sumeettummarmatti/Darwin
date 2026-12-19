"""A stand-in can take everyday approvals while someone is away, in their own name, and nothing more."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from apps.api import server
from apps.api.routes import _stand_in_service as svc

ROHAN, ARJUN, RAHUL = "USR-111", "USR-102", "USR-3310"


def _day(n):
    return (date.fromisoformat(server.K().clock.today()) + timedelta(days=n)).isoformat()


@pytest.fixture
def leave(client, login_as):
    """Rahul's long leave waits for Rohan."""
    login_as(RAHUL)
    monday = date.fromisoformat(_day(0)) + timedelta(days=35 - date.fromisoformat(_day(0)).weekday())
    r = client.post("/api/leave/requests", json={"leave_type": "earned", "start": monday.isoformat(), "end": (monday + timedelta(days=9)).isoformat(), "part": "full", "note": ""})
    assert r.status_code == 200, r.text
    return lambda: server.K().queue.list("open") and next(i for i in server.K().queue.list(None) if i["run_id"] == r.json()["run_id"] and i["action"] == "leave.manager_approve")


def _hand(client, login_as, first=0, last=5, who=ROHAN, to=ARJUN):
    login_as(who)
    return client.post("/api/stand-in", json={"stand_in": to, "first_day": _day(first), "last_day": _day(last)})


def _decide(client, login_as, who, item):
    login_as(who)
    return client.post(f"/api/queue/{item['id']}/decide", json={"decision": "approve", "context_hash": item["context_hash"]})


def test_the_stand_in_decides_in_their_own_name(client, login_as, leave):
    assert _decide(client, login_as, ARJUN, leave()).status_code == 403
    assert _hand(client, login_as).status_code == 200
    assert "Arjun Mehta (for Rohan Das)" in leave()["packet"]["approver_chain"]["steps"][0]["names"]
    assert _decide(client, login_as, ARJUN, leave()).status_code == 200
    assert server.K().store.one("SELECT approver FROM receipts WHERE queue_id=?", (leave()["id"],))["approver"].startswith(f'{{"id": "{ARJUN}"')


def test_it_starts_and_ends_on_its_days_and_repeats_change_nothing(client, login_as, leave):
    _hand(client, login_as, 2, 3)
    users = lambda: leave()["packet"]["approver_chain"]["steps"][0]["users"]   # noqa: E731
    assert users() == [ROHAN]
    server.K().clock.advance(2 * 86400)
    svc.apply(server.K())
    first = leave()["context_hash"]
    svc.apply(server.K())
    assert users() == [ROHAN, ARJUN] and leave()["context_hash"] == first
    server.K().clock.advance(2 * 86400)
    svc.apply(server.K())
    assert users() == [ROHAN]


def test_taking_it_back_removes_the_stand_in(client, login_as, leave):
    made = _hand(client, login_as).json()["mine"][0]["id"]
    login_as(ARJUN)
    assert client.post(f"/api/stand-in/{made}/end").status_code == 404
    login_as(ROHAN)
    assert client.post(f"/api/stand-in/{made}/end").status_code == 200
    assert _decide(client, login_as, ARJUN, leave()).status_code == 403


def test_important_decisions_are_not_handed_over(client, login_as):
    _hand(client, login_as)
    for item in server.K().queue.list("open"):
        if item["action"] not in ("leave.manager_approve", "attendance.regularise", "travel.approve"):
            assert not any(s.get("stand_ins") for s in (item["packet"].get("approver_chain") or {}).get("steps", [])), item["action"]


def test_who_can_stand_in(client, login_as):
    assert _hand(client, login_as, to=ROHAN).status_code == 422
    assert _hand(client, login_as, to=RAHUL).status_code == 422            # not an approver
    assert _hand(client, login_as, last=60).status_code == 422
    assert _hand(client, login_as).status_code == 200
    assert _hand(client, login_as).status_code == 422                      # one at a time
    assert _hand(client, login_as, who=ARJUN, to=ROHAN).status_code == 422  # not in a circle


def test_a_stand_in_never_decides_about_themselves():
    step = {"role": "reporting_manager", "users": [ROHAN], "names": ["Rohan Das"]}
    users = {ROHAN: {"name": "Rohan Das", "roles": ["reporting_manager"]}, ARJUN: {"name": "Arjun Mehta", "roles": ["reporting_manager"]}}
    assert not svc._set_step(step, {ROHAN: ARJUN}, users, [ARJUN]) and step["users"] == [ROHAN]
