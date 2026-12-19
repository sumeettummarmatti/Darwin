"""Several everyday requests can be decided at once; each keeps its own check, and nothing important can join in."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from apps.api import server


@pytest.fixture
def two_leaves(client, login_as):
    """Rahul asks twice for leave long enough to need his manager, Rohan."""
    k = server.K()
    monday = date.fromisoformat(k.clock.today()) + timedelta(days=35 - date.fromisoformat(k.clock.today()).weekday())
    login_as("USR-3310")
    for n in range(2):
        start = monday + timedelta(weeks=3 * n)
        r = client.post("/api/leave/requests", json={"leave_type": "earned", "start": start.isoformat(), "end": (start + timedelta(days=9)).isoformat(), "part": "full", "note": ""})
        assert r.status_code == 200, r.text
    login_as("USR-111")
    items = [i for i in client.get("/api/queue").json() if i["action"] == "leave.manager_approve" and i["can_decide"]]
    assert len(items) >= 2 and all(i["together"] for i in items), [(i["action"], i["together"]) for i in items]
    return items[:2]


def _send(client, items, decision="approve", **more):
    return client.post("/api/decide-together", json={"decision": decision, "items": [{"id": i["id"], "context_hash": i["context_hash"]} for i in items], **more})


def test_two_are_approved_with_a_receipt_each_and_a_repeat_changes_nothing(client, two_leaves):
    assert _send(client, two_leaves).json()["done"] == 2
    count = lambda: server.K().store.one("SELECT COUNT(*) AS n FROM receipts WHERE queue_id IN (?,?)", tuple(i["id"] for i in two_leaves))["n"]   # noqa: E731
    assert count() == 2
    again = _send(client, two_leaves).json()
    assert again["done"] == 0 and "already" in again["results"][0]["why"] and count() == 2


def test_turning_down_needs_a_reason_and_a_changed_request_is_left(client, two_leaves):
    assert _send(client, two_leaves, "reject").status_code == 422
    two_leaves[1]["context_hash"] = "old"
    r = _send(client, two_leaves).json()
    assert [x["ok"] for x in r["results"]] == [True, False] and "stale" in r["results"][1]["why"]


def test_nothing_is_decided_when_one_of_them_must_be_read_alone(client, login_as, two_leaves):
    other = next(i for i in server.K().queue.list("open") if i["kind"] == "reserved" and i["action"] not in ("leave.manager_approve", "attendance.regularise"))
    assert _send(client, [*two_leaves, other]).status_code in (403, 422)
    assert all(server.K().queue.get(i["id"])["status"] == "open" for i in two_leaves)


def test_someone_else_cannot_decide_them(client, login_as, two_leaves):
    login_as("USR-3310")
    r = _send(client, two_leaves)
    assert r.status_code == 403 or r.json()["done"] == 0
