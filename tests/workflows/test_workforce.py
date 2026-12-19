"""Workforce planning: plan vs actual, the gap includes pending exits, headcount requests are approved by
people (department head, then finance) and hand recruitment exactly one requisition."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from apps.api.routes import _workforce_service as svc
from core.queue import QueueError
from core.types import Principal, ProposedAction
from tests.conftest import settle


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _request(kernel, key="t:1", headcount=3, user="USR-114"):
    return svc.submit_request(kernel, _user(kernel, user), {"department": "ENG", "grade": "L5", "headcount": headcount,
                                                            "reason": "search team", "idempotency_key": key})


def _approve(kernel, req_id, user):
    view = next(r for r in svc.list_requests(kernel, _user(kernel, "USR-103")) if r["id"] == req_id)
    return svc.decide(kernel, _user(kernel, user), req_id, "approve", view["task"]["context_hash"])


def _requisitions(kernel, req_id):
    return kernel.store.query("SELECT * FROM lifecycle_events WHERE event='requisition.requested' AND person_id=?", (req_id,))


# ── happy path ────────────────────────────────────────────────────────────────

def test_request_is_costed_by_rule_approved_by_people_and_hands_over_one_requisition(kernel):
    receipts_before = kernel.store.one("SELECT COUNT(*) AS n FROM receipts WHERE action='headcount.approve'")["n"]  # recruitment demo data has some
    req = _request(kernel)
    assert req["cost_inr_per_year"] == 3 * 2600000 and req["state"] == "waiting" and req["task"]["next_role"] == "dept_head"
    with pytest.raises(svc.WorkforceError) as exc:          # finance cannot go first: the order is the department head, then finance
        _approve(kernel, req["id"], "USR-104")
    assert exc.value.status == 403
    _approve(kernel, req["id"], "USR-114")
    assert not _requisitions(kernel, req["id"])              # one approval is not enough
    _approve(kernel, req["id"], "USR-104")
    settle(kernel)
    events = _requisitions(kernel, req["id"])
    assert len(events) == 1
    view = next(r for r in svc.list_requests(kernel, _user(kernel, "USR-103")) if r["id"] == req["id"])
    assert view["state"] == "approved"
    assert [r["request_id"] for r in svc.requisitions(kernel)].count(req["id"]) == 1
    receipts = kernel.store.one("SELECT COUNT(*) AS n FROM receipts WHERE action='headcount.approve'")["n"]
    assert receipts - receipts_before == 2


def test_gap_counts_pending_exits_and_approved_requisitions(kernel):
    head = _user(kernel, "USR-114")
    before = next(r for r in svc.plan(kernel, head)["rows"] if r["department"] == "ENG")
    assert before["pending_exits"] >= 1                     # the exit module's seeded open exits in Engineering
    assert before["gap"] == before["planned"] - (before["actual"] - before["pending_exits"]) - before["open_requisitions"]
    req = _request(kernel, headcount=2)
    _approve(kernel, req["id"], "USR-114")
    _approve(kernel, req["id"], "USR-104")
    settle(kernel)
    after = next(r for r in svc.plan(kernel, head)["rows"] if r["department"] == "ENG")
    assert after["open_requisitions"] == before["open_requisitions"] + 2
    assert after["gap"] == before["gap"] - 2


# ── retry storm ───────────────────────────────────────────────────────────────

def test_retry_storm_creates_one_request_and_one_handoff(kernel):
    first = [_request(kernel, key="storm") for _ in range(5)]
    assert len({r["id"] for r in first}) == 1 and len({r["run_id"] for r in first}) == 1
    req = first[0]
    _approve(kernel, req["id"], "USR-114")
    _approve(kernel, req["id"], "USR-104")
    for _ in range(5):                                       # a repeated click is refused, not re-applied
        with pytest.raises(svc.WorkforceError) as exc:
            svc.decide(kernel, _user(kernel, "USR-104"), req["id"], "approve", "whatever")
        assert exc.value.status == 409
    run = kernel.orchestrator.run(req["run_id"])
    agent = kernel.orchestrator.agent_for(run, kernel.registry.workflow("workforce_request"))
    for _ in range(5):                                       # the handoff itself re-sent with its key
        kernel.executor.submit(ProposedAction(action="hr.record.record_event", connector="hr.record", connector_action="record_event",
                                              args={"person_id": req["id"], "event": "requisition.requested", "payload": {}},
                                              idem_key=f"headcount:{req['id']}:requisition:v1", run_id=run["id"],
                                              workflow="workforce_request", skill="workforce"), agent, None)
        settle(kernel)
    assert len(_requisitions(kernel, req["id"])) == 1


def test_api_retry_storm_one_request(tmp_path, monkeypatch):
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    monkeypatch.setenv("SETU_WORKER", "0")
    from apps.api import server
    server.holder.kernel = None
    with TestClient(server.app) as client:
        assert client.get("/api/workforce").status_code == 401
        assert client.post("/api/auth/login", json={"user_id": "USR-114", "password": "demo1234"}).status_code == 200
        body = {"department": "DATA", "grade": "L3", "headcount": 1, "reason": "x", "idempotency_key": "api-storm"}
        ids = {client.post("/api/workforce/requests", json=body).json()["id"] for _ in range(5)}
        assert len(ids) == 1
        plan = client.get("/api/workforce").json()
        assert next(r for r in plan["rows"] if r["department"] == "DATA")["pending_requests"] == 1
        k = server.K()
    k.store.close()
    server.holder.kernel = None


# ── the AI cannot approve headcount ──────────────────────────────────────────

def test_ai_cannot_approve_headcount(kernel):
    req = _request(kernel)
    out = svc.ask_ai_to_approve(kernel, _user(kernel, "USR-114"), req["id"])
    assert out["refused"] and out["queue_refusal"]["status"] == 403
    item = kernel.queue.open_for_step(req["run_id"], "approve")
    assert item and item["approvals"] == []                  # nothing was approved
    agent = Principal(id="agent:x", kind="agent", name="x", on_behalf_of=kernel.principal("USR-104"))
    with pytest.raises(QueueError):
        kernel.queue.decide(item["id"], agent, "approve", context_hash_seen=item["context_hash"])
    refusals = kernel.store.query("SELECT * FROM audit WHERE outcome='refused' AND action LIKE '%headcount.approve%'")
    assert len(refusals) >= 2


# ── edge cases ────────────────────────────────────────────────────────────────

def test_request_outside_the_rules_or_the_role_is_refused(kernel):
    with pytest.raises(svc.WorkforceError) as exc:
        _request(kernel, key="big", headcount=40)
    assert exc.value.status == 422 and "WF-G01" in str(exc.value)
    with pytest.raises(svc.WorkforceError) as exc:           # finance approves headcount but does not ask for it
        _request(kernel, key="fin", user="USR-104")
    assert exc.value.status == 403 and "WF-008" in str(exc.value)
    with pytest.raises(svc.WorkforceError) as exc:           # a department head asks only for their own departments
        svc.submit_request(kernel, _user(kernel, "USR-114"), {"department": "SALES", "grade": "L3", "headcount": 1})
    assert exc.value.status == 403


def test_turned_down_request_hands_over_nothing(kernel):
    req = _request(kernel, key="no")
    view = next(r for r in svc.list_requests(kernel, _user(kernel, "USR-103")) if r["id"] == req["id"])
    svc.decide(kernel, _user(kernel, "USR-114"), req["id"], "reject", view["task"]["context_hash"])
    settle(kernel)
    assert not _requisitions(kernel, req["id"])
    assert next(r for r in svc.list_requests(kernel, _user(kernel, "USR-103")) if r["id"] == req["id"])["state"] == "turned_down"
