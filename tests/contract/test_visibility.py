"""Being signed in is not enough: who may see which process, queue item, receipt and person record, and who may
start what about whom. Rules: policies/rbac.v5.yaml; applied in apps/api/access.py. Signed in as real demo users."""
from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute

from apps.api import server

RAHUL, HR_HEAD, LEGAL, IT, OTHER_EMPLOYEE = "USR-3310", "USR-103", "USR-105", "USR-109", "USR-2207"
TERMINATED = "EMP-5037"                                         # seeded: the HR Head approved, Legal has not
EVIDENCE = "closed with targets missed"                         # from that case's evidence note
NOT_FOUND = {"detail": "No such process, or it isn't one you can see."}


@pytest.fixture
def seeded(client):
    """The seeded matters an ordinary employee must never learn about, read straight from the store."""
    k = server.K()

    def run_of(workflow, where="1=1"):
        return k.store.one(f"SELECT id FROM workflow_runs WHERE workflow=? AND {where} ORDER BY created_at DESC", (workflow,))["id"]

    return {"termination": run_of("exit", f"subject='{TERMINATED}'"), "pip": run_of("pip"),
            "review": run_of("performance_review", "subject NOT IN ('EMP-3310', 'EMP-2207')"), "sourcing": None}


def _rahuls_leave(client, login_as):
    login_as(RAHUL)
    r = client.post("/api/runs", json={"workflow": "leave_balance", "subject_id": "EMP-3310"})
    assert r.status_code == 200, r.text
    return r.json()["run_id"]


def test_an_employee_sees_their_own_leave_and_nobody_elses_matters(client, login_as, seeded):
    own = _rahuls_leave(client, login_as)
    runs = client.get("/api/runs", params={"limit": 1000}).json()
    assert own in {r["id"] for r in runs}
    assert {r["subject"] for r in runs} == {"EMP-3310"}
    assert not {r["workflow"] for r in runs} & {"exit", "performance_review", "pip", "career_move"}
    assert client.get(f"/api/runs/{own}").json()["run"]["id"] == own
    assert [r["id"] for r in client.get("/api/runs", params={"limit": 1}).json()] == [runs[0]["id"]]   # filtered before the limit

    for name in ("termination", "pip", "review"):
        r = client.get(f"/api/runs/{seeded[name]}")
        assert r.status_code == 404 and r.json() == NOT_FOUND, name
    assert client.get("/api/runs/no-such-run").json() == NOT_FOUND          # the same words, so nothing is given away

    for params in ({}, {"user_id": RAHUL}, {"status": ""}, {"status": "decided"}):
        hidden = set(seeded.values())
        assert not [i for i in client.get("/api/queue", params=params).json() if i["run_id"] in hidden], params


def test_a_person_does_not_learn_of_their_own_undecided_exit(client, login_as):
    run = client.post("/api/runs", json={"workflow": "exit", "subject_id": "EMP-2207", "inputs": {
        "exit_type": "involuntary", "reason": "performance", "evidence_note": "Synthetic note for the visibility test."}}).json()
    login_as(OTHER_EMPLOYEE)
    assert client.get(f"/api/runs/{run['run_id']}").status_code == 404
    assert run["run_id"] not in client.get("/api/runs", params={"limit": 1000}).text
    assert not client.get("/api/queue").json() or run["run_id"] not in client.get("/api/queue").text
    profile = client.get("/api/org/people/EMP-2207").json()
    assert "value" in profile["history"] and run["run_id"] not in str(profile) and "exit" not in str(profile["history"]["value"])


def test_it_sees_clearance_cards_and_only_the_progress_of_those_exits(client, login_as, seeded):
    login_as(IT)
    items = client.get("/api/queue").json()
    card = next(i for i in items if i["action"] == "exit.clearance_it")
    assert card["can_decide"] is True
    assert all(i["can_decide"] for i in items)
    detail = client.get(f"/api/runs/{card['run_id']}").json()
    assert [i["id"] for i in detail["queue"]] == [card["id"]]
    assert detail["run"]["inputs"] == {} and detail["run"]["facts"] == {} and detail["model_calls"] == detail["objections"] == []
    assert all("outputs" not in s and "note" not in s for s in detail["steps"])
    assert all(a["actor"] == f"human:{IT}" for a in detail["audit"])
    row = next(r for r in client.get("/api/runs", params={"limit": 1000}).json() if r["id"] == card["run_id"])
    assert row["inputs"] == {} and row["facts"] == {}
    assert client.get(f"/api/runs/{seeded['termination']}").status_code == 404
    assert client.get("/api/performance").json()["reviews"] == []


def test_legal_still_sees_the_pending_termination(client, login_as, seeded):
    login_as(LEGAL)
    item = next(i for i in client.get("/api/queue").json() if i["run_id"] == seeded["termination"])
    assert item["action"] == "discipline.terminate" and item["can_decide"] is True
    assert EVIDENCE in client.get(f"/api/runs/{seeded['termination']}").text
    assert client.get("/api/exit_v2/dashboard").status_code == 200


def test_hr_sees_what_it_saw_before(client, seeded):
    k = server.K()
    everything = {r["id"] for r in k.store.query("SELECT id FROM workflow_runs")}
    assert {r["id"] for r in client.get("/api/runs", params={"limit": 10_000}).json()} == everything
    assert {i["id"] for i in client.get("/api/queue").json()} == {i["id"] for i in k.queue.list("open", 10_000)}
    assert EVIDENCE in client.get(f"/api/runs/{seeded['termination']}").text
    reviewed = k.store.one("SELECT COUNT(DISTINCT subject) AS n FROM workflow_runs WHERE workflow='performance_review'")["n"]
    assert len(client.get("/api/performance").json()["reviews"]) == reviewed


def test_who_may_start_what_about_whom(client, login_as):
    def start(**body):
        return client.post("/api/runs", json=body).status_code

    login_as(RAHUL)
    assert start(workflow="exit", subject_id="EMP-2207") == 403
    assert start(workflow="exit", subject_id="EMP-3310") == 403               # resigning goes through chat, not this route
    assert start(workflow="exit", inputs={"person_id": "EMP-2207"}) == 403
    assert start(workflow="leave_balance", subject_id="EMP-2207") == 403
    assert start(workflow="leave_balance", inputs={"person_id": "EMP-2207"}) == 403
    assert start(workflow="leave_balance", subject_id="EMP-3310", inputs={"person_id": "EMP-2207"}) == 422
    assert start(workflow="sourcing") == 403
    assert start(workflow="leave_balance", inputs={"person_id": "EMP-3310"}) == 200
    login_as("USR-110")
    assert start(workflow="sourcing", subject_id=None) == 200                 # the Talent page
    assert client.get("/api/runs", params={"workflow": "sourcing"}).json()[0]["inputs"] is not None
    login_as("USR-101")
    assert start(workflow="onboarding", subject_id="EMP-4821") == 200         # the Story page


def test_a_decision_outside_performance_cannot_go_through_the_performance_route(client, login_as):
    login_as(IT)
    item = next(i for i in client.get("/api/queue").json() if i["action"] == "exit.clearance_it")
    r = client.post(f"/api/performance/act/{item['id']}", json={"decision": "reject", "context_hash": item["context_hash"]})
    assert r.status_code == 404
    assert server.K().queue.get(item["id"])["status"] == "open"


def test_receipts_and_people_records(client, login_as):
    assert {r["approver"]["id"] for r in client.get("/api/receipts").json()} > {HR_HEAD}
    assert "basic_monthly" in client.get("/api/people", params={"kind": "employee"}).text
    login_as(IT)
    receipts = client.get("/api/receipts").json()
    assert receipts and {r["approver"]["id"] for r in receipts} == {IT}
    login_as(RAHUL)
    assert client.get("/api/receipts").json() == []
    people = client.get("/api/people").json()
    assert people and {p["kind"] for p in people} == {"employee"} and "basic_monthly" not in str(people)
    assert client.get(f"/api/people/{TERMINATED}").status_code == 403


def _get_routes(routes):
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from _get_routes(inner.routes)
        elif isinstance(route, APIRoute) and "GET" in route.methods and route.path.startswith("/api/"):
            yield route.path


def test_no_get_route_tells_an_employee_about_a_pending_termination(client, login_as, seeded):
    """Every GET route, existing and future, with real ids in its path: none may carry the seeded matters."""
    k = server.K()
    case = k.store.one("SELECT id FROM exit_v2_cases WHERE person_id=?", (TERMINATED,))["id"]
    real = {"run_id": seeded["termination"], "case_id": case, "person_id": TERMINATED, "user_id": HR_HEAD, "name": "exit",
            "receipt_id": k.store.one("SELECT id FROM receipts WHERE context_snapshot LIKE ?", (f"%{EVIDENCE}%",))["id"]}
    markers = [EVIDENCE, seeded["termination"], case, seeded["pip"], seeded["review"]]
    paths = sorted(set(_get_routes(server.app.routes)))
    assert len(paths) > 40

    def leaks():
        found = {}
        for path in paths:
            url = re.sub(r"\{(\w+)\}", lambda m: real.get(m[1], "x"), path)
            params = {"tile": "automation"} if path == "/api/metrics/drill" else {"spec": "{}"} if path.endswith(".csv") else {}
            text = client.get(url, params=params).text
            hit = [m for m in markers if m in text]
            if hit:
                found[path] = hit
        return found

    assert "/api/runs/{run_id}" in leaks()            # as HR Head the markers are there, so the check can fail
    for user in (RAHUL, OTHER_EMPLOYEE):
        login_as(user)
        assert leaks() == {}, user


def test_mock_systems_are_not_open_without_sign_in(client, monkeypatch):
    monkeypatch.delenv("SETU_HTTP_MOCKS", raising=False)
    assert client.post("/mocks/mail/send", json={}).status_code == 404
