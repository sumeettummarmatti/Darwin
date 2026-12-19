"""The generic Approvals queue: which decisions it may record per reserved action (policies/decision_options),
and who it offers Decide to. The decide route enforces both; the browser is not the security boundary."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from apps.api import server
from core.reserved import load_registry_file

ROOT = Path(__file__).resolve().parents[2]


def _items(client, user_id):
    return client.get("/api/queue", params={"user_id": user_id}).json()


def _open_item(client, user_id, action):
    return next(i for i in _items(client, user_id) if i.get("action") == action)


def _move_item():
    """The waiting career move, read from the kernel: someone with no part in it cannot get it from the API."""
    return next(i for i in server.K().queue.list("open") if i["action"] == "career.approve_move")


def _decide(client, item, decision):
    return client.post(f"/api/queue/{item['id']}/decide", json={"decision": decision, "context_hash": item["context_hash"]})


@pytest.fixture
def ask_for_move(client, login_as):
    """Rahul says "I'm interested": one career move waits for his manager, then his HR partner."""
    def ask():
        login_as("USR-3310")
        request = client.post("/api/career/interested", json={"idempotency_key": "t-decision-options"}).json()
        assert request["state"] == "waiting", request
    return ask


def test_it_cannot_reject_a_clearance_card_and_the_exit_stays_open(client, login_as):
    login_as("USR-109")
    item = _open_item(client, "USR-109", "exit.clearance_it")
    assert item["can_decide"] is True
    assert item["decision_options"]["options"] == ["approve"] and item["decision_options"]["screen"] == "Exit tasks"
    before = client.get(f"/api/runs/{item['run_id']}").json()["run"]["status"]

    r = _decide(client, item, "reject")
    assert r.status_code == 409
    assert r.json()["error"] == "Clearance can't be rejected — use Exit tasks and choose 'Can't complete' with a reason"

    after = client.get(f"/api/runs/{item['run_id']}").json()
    assert after["run"]["status"] == before
    assert next(i for i in after["queue"] if i["id"] == item["id"])["status"] == "open"
    refusal = [a for a in after["audit"] if a["action"] == "queue.decide.exit.clearance_it" and a["outcome"] == "refused"]
    assert refusal and "decision_options@v1" in str(refusal[-1]["policy_versions"])

    assert _decide(client, item, "approve").status_code == 200          # approving still works


def test_career_move_goes_to_the_own_manager_then_the_hr_partner(client, login_as, ask_for_move):
    ask_for_move()
    login_as("USR-102")                                                # a reporting manager, but not Rahul's
    item = _move_item()
    assert item["id"] not in {i["id"] for i in _items(client, "USR-102")}
    assert _decide(client, item, "approve").status_code == 403

    login_as("USR-111")                                                # his manager
    item = _open_item(client, "USR-111", "career.approve_move")
    assert item["can_decide"] is True
    r = _decide(client, item, "approve")
    assert r.status_code == 200 and r.json()["status"] == "open"
    assert _open_item(client, "USR-111", "career.approve_move")["can_decide"] is False      # his step is done

    login_as("USR-108")                                                # an HR partner, but not Rahul's
    item = _open_item(client, "USR-108", "career.approve_move")
    assert item["can_decide"] is False
    assert _decide(client, item, "approve").status_code == 403

    login_as("USR-101")                                                # Rahul's HR partner, from Approvals
    item = _open_item(client, "USR-101", "career.approve_move")
    assert item["can_decide"] is True and item["decision_options"]["options"] == ["approve", "reject"]
    r = _decide(client, item, "approve")
    assert r.status_code == 200 and r.json()["status"] == "decided"


def test_any_manager_is_not_enough_when_the_chain_names_nobody(client, login_as, ask_for_move, monkeypatch):
    """With nobody named, the kernel takes any holder of the role. The pack narrows that to the own manager."""
    from core import approvals
    monkeypatch.setattr(approvals, "approvers_for", lambda *a, **kw: None)
    ask_for_move()
    login_as("USR-102")
    item = _move_item()
    assert not item["packet"].get("approver_chain")
    assert item["id"] not in {i["id"] for i in _items(client, "USR-102")}
    r = _decide(client, item, "approve")
    assert r.status_code == 403 and "own reporting manager" in r.json()["error"]

    login_as("USR-111")
    assert _open_item(client, "USR-111", "career.approve_move")["can_decide"] is True


def test_every_action_in_the_pack_is_a_reserved_action():
    pack = yaml.safe_load((ROOT / "policies" / "decision_options.v1.yaml").read_text())
    registry = load_registry_file(ROOT / "policies" / "reserved_decisions.v5.yaml")
    actions = {action for table in pack["tables"].values() for action in table} - {"default"}
    assert actions and actions <= set(registry.entries)
