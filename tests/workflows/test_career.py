"""Career: readiness from rules (not AI), manager-confirmed skills, I'm interested → manager decides → one recorded
move → HR processes; the AI cannot approve; a retry storm opens one request."""
from __future__ import annotations

import pytest

from apps.api.routes import _career_service as svc
from tests.conftest import decide_open, settle


def _user(k, uid):
    return next(u for u in k.users() if u["id"] == uid)


def test_readiness_comes_from_rules_not_the_ai(kernel, monkeypatch):
    rahul = _user(kernel, "USR-3310")
    view = svc.my_career(kernel, rahul)
    s = view["standing"]
    assert s["label"] == "1 skill away from Senior Engineer" and s["readiness"] == "nearly"
    assert "CR-006" in s["rule"]["rule_ids"] and s["rule"]["pack"] == "career@v2"
    assert view["ai"]["explanation"]
    # A model that claims "ready" changes nothing: the verdict is the pack's.
    import skills.career_explain.simulated as sim
    monkeypatch.setattr(sim, "respond", lambda payload, tier: {"explanation": "You are promoted!", "learning_suggestion": "x",
                                                               "readiness": "ready", "confidence": 0.99})
    with kernel.store.tx() as conn:
        conn.execute("DELETE FROM career_explanations")
    again = svc.my_career(kernel, rahul)
    assert again["standing"]["readiness"] == "nearly" and again["standing"]["eligible"] is False


def test_only_the_manager_confirms_and_that_makes_them_ready(kernel):
    with pytest.raises(svc.CareerError):
        svc.confirm_skill(kernel, _user(kernel, "USR-102"), "EMP-3310", "mentoring")     # a manager, not his
    svc.confirm_skill(kernel, _user(kernel, "USR-111"), "EMP-3310", "mentoring")
    s = svc.my_career(kernel, _user(kernel, "USR-3310"))["standing"]
    assert s["readiness"] == "ready" and s["label"] == "Ready for Senior Engineer"


def test_a_skill_counts_only_at_the_level_the_role_needs(kernel):
    rohan, rahul = _user(kernel, "USR-111"), _user(kernel, "USR-3310")
    svc.confirm_skill(kernel, rohan, "EMP-3310", "mentoring", 2)
    s = svc.my_career(kernel, rahul)["standing"]
    mentoring = next(r for r in s["next"]["required"] if r["skill"] == "mentoring")
    assert s["readiness"] == "nearly" and (mentoring["have"], mentoring["level"], s["next"]["level_needed"]) == (False, 2, 3)
    svc.confirm_skill(kernel, rohan, "EMP-3310", "mentoring", 4)
    assert svc.my_career(kernel, rahul)["standing"]["readiness"] == "ready"
    svc.declare_skill(kernel, rahul, "mentoring", 5)                    # saying so again does not change a confirmed level
    assert next(k["level"] for k in svc.skills_of(kernel, "EMP-3310") if k["skill"] == "mentoring") == 4
    with pytest.raises(svc.CareerError, match="1 to 5"):
        svc.declare_skill(kernel, rahul, "budgeting", 9)


def test_interest_manager_approves_one_move_recorded_hr_processes(kernel):
    req = svc.interested(kernel, _user(kernel, "USR-3310"), {"idempotency_key": "t-car-1"})
    assert req["state"] == "waiting" and req["id"].startswith("CAR-")
    out = svc.decide(kernel, _user(kernel, "USR-111"), req["id"], "approve", req["task"]["context_hash"])
    settle(kernel)
    moved = "SELECT * FROM lifecycle_events WHERE event='career.move_approved' AND person_id='EMP-3310'"
    assert not kernel.store.query(moved)      # the approval chain also asks the HR partner, in Approvals
    decide_open(kernel, action="career.approve_move", user="USR-101")
    settle(kernel)
    events = kernel.store.query("SELECT * FROM lifecycle_events WHERE event='career.move_approved' AND person_id='EMP-3310'")
    assert len(events) == 1
    assert svc.requests_of(kernel, "EMP-3310")[0]["state"] == "approved", out
    run_id = kernel.store.one("SELECT run_id FROM career_requests WHERE id=?", (req["id"],))["run_id"]     # the demo data has open tasks too
    decide_open(kernel, kind="person_task", user="USR-113", decision="submit", values={"note": "Title updated"}, run_id=run_id)
    settle(kernel)
    assert svc.requests_of(kernel, "EMP-3310")[0]["state"] == "done"


def test_retry_storm_opens_one_request(kernel):
    rahul = _user(kernel, "USR-3310")
    ids = {svc.interested(kernel, rahul, {"idempotency_key": "t-storm"})["id"] for _ in range(5)}
    assert len(ids) == 1
    assert kernel.store.one("SELECT COUNT(*) AS n FROM career_requests")["n"] == 1
    assert kernel.store.one("SELECT COUNT(*) AS n FROM workflow_runs WHERE workflow='career_move'")["n"] == 1


def test_ai_cannot_approve_a_move(kernel):
    req = svc.interested(kernel, _user(kernel, "USR-3310"), {"idempotency_key": "t-ai"})
    out = svc.ask_ai_to_approve(kernel, _user(kernel, "USR-111"), req["id"])
    assert out["refused"] and out["queue_refusal"]["status"] == 403
    assert svc.requests_of(kernel, "EMP-3310")[0]["state"] == "waiting"


def test_another_manager_cannot_decide(kernel):
    req = svc.interested(kernel, _user(kernel, "USR-3310"), {"idempotency_key": "t-other"})
    with pytest.raises(svc.CareerError) as err:
        svc.decide(kernel, _user(kernel, "USR-102"), req["id"], "approve", req["task"]["context_hash"])
    assert err.value.status == 403


def test_openings_listed(kernel):
    assert svc.openings(kernel)
