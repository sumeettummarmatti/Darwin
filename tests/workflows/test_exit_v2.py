"""Exit v2: clearance cards, the payroll lock, involuntary exits, the F&F clock and its reminders, the dashboard."""

from datetime import date, timedelta

import pytest

from apps.api.routes import _exit_v2_service as svc
from core.queue import QueueError
from core.types import Principal, ProposedAction
from tests.conftest import settle

IT, ADMIN, HR_OPS, PAYROLL = "USR-109", "USR-112", "USR-113", "USR-104"
CARD_USER = {"clearance_it": IT, "clearance_admin": ADMIN, "clearance_hr_ops": HR_OPS, "payroll_sign_off": PAYROLL}


def _day(kernel, n: int) -> str:
    return (date.fromisoformat(kernel.clock.today()) + timedelta(days=n)).isoformat()


def _voluntary(kernel, person="EMP-3310", last_day_in=2):
    """Start a resignation and have the manager, then HR, accept it with a last day `last_day_in` days away."""
    case = svc.start_case(kernel, user_id="USR-101", person_id=person, letter_text="I resign.")
    for user, values in (("USR-111", {}), ("USR-101", {"last_working_day": _day(kernel, last_day_in)})):
        item = kernel.queue.open_for_step(case["run_id"], "accept_resignation")
        kernel.decide(item["id"], user, "approve", context_hash=item["context_hash"], values=values)
    settle(kernel)
    return case


def _card(kernel, case_id, task):
    return next(t for t in svc.case_view(kernel, svc._case_row(kernel, case_id))["tasks"] if t["task"] == task)


def _done(kernel, case_id, task):
    return svc.acknowledge(kernel, user_id=CARD_USER[task], case_id=case_id, task=task, outcome="done")


def _mail(kernel, case_id):
    return [m for m in kernel.mocks.records("mail", "message") if f"exit:{case_id}:" in (m.get("reference") or "")]


def test_new_exits_run_on_the_latest_version(kernel):
    case = svc.start_case(kernel, user_id="USR-101", person_id="EMP-3310")
    assert kernel.orchestrator.run(case["run_id"])["version"] == 5


def test_voluntary_happy_path_to_letters_and_close(kernel):
    case = _voluntary(kernel)
    steps = kernel.orchestrator.steps(case["run_id"])
    assert {s: steps[s]["status"] for s in ("clearance_it", "clearance_admin", "clearance_hr_ops")} == \
        dict.fromkeys(("clearance_it", "clearance_admin", "clearance_hr_ops"), "awaiting_human")
    assert {c["task"] for c in svc.my_tasks(kernel, IT)["cards"] if c["case_id"] == case["id"]} == {"clearance_it"}

    for task in ("clearance_it", "clearance_admin", "clearance_hr_ops", "payroll_sign_off"):
        settle(kernel)
        _done(kernel, case["id"], task)
    settle(kernel)
    letters = kernel.orchestrator.steps(case["run_id"])["draft_letters"]
    assert letters["status"] == "done" and "relieved" in letters["outputs"]["relieving_letter"]
    svc.send_letters(kernel, user_id="USR-101", case_id=case["id"])

    kernel.clock.advance(3 * 86400)          # past 23:30 on the last day: the email suspension runs
    settle(kernel)
    run = kernel.orchestrator.run(case["run_id"])
    assert run["status"] == "completed", kernel.orchestrator.steps(case["run_id"])
    assert kernel.mocks.records("directory", "suspension")
    view = svc.case_detail(kernel, case["id"])
    assert view["fnf_done"] and view["letters"]["sent"]
    assert any("marked done: Collect laptop" in e["text"] for e in view["timeline"])


def test_payroll_is_locked_until_it_admin_and_hr_ops_are_done(kernel):
    case = _voluntary(kernel)
    _done(kernel, case["id"], "clearance_it")
    _done(kernel, case["id"], "clearance_admin")
    settle(kernel)
    assert _card(kernel, case["id"], "payroll_sign_off")["state"] == "locked"
    assert kernel.queue.open_for_step(case["run_id"], "payroll_sign_off") is None
    with pytest.raises(svc.ExitError) as exc:
        _done(kernel, case["id"], "payroll_sign_off")
    assert exc.value.status == 409
    _done(kernel, case["id"], "clearance_hr_ops")
    settle(kernel)
    assert _card(kernel, case["id"], "payroll_sign_off")["state"] == "open"


def test_involuntary_always_needs_hr_head_then_legal(kernel):
    with pytest.raises(svc.ExitError, match="reason from the list"):
        svc.start_case(kernel, user_id="USR-103", person_id="EMP-5020", exit_type="involuntary", reason="attitude",
                       evidence_note="Long enough evidence note for the rule to pass.")
    with pytest.raises(svc.ExitError, match="evidence note"):
        svc.start_case(kernel, user_id="USR-103", person_id="EMP-5020", exit_type="involuntary", reason="misconduct")

    case = svc.start_case(kernel, user_id="USR-103", person_id="EMP-5020", exit_type="involuntary", reason="misconduct",
                          evidence_note="Two written warnings for falsified expense claims, both acknowledged.",
                          proposed_last_day=_day(kernel, 1))
    item = kernel.queue.open_for_step(case["run_id"], "terminate")
    assert item["action"] == "discipline.terminate" and item["approver_roles"] == ["hr_head", "legal"]
    with pytest.raises(QueueError, match="hr_head"):
        kernel.decide(item["id"], "USR-105", "approve", context_hash=item["context_hash"])       # Legal cannot go first
    kernel.decide(item["id"], "USR-103", "approve", context_hash=item["context_hash"])
    settle(kernel)
    steps = kernel.orchestrator.steps(case["run_id"])
    assert steps["terminate"]["status"] == "awaiting_human" and steps["clearance_it"]["status"] == "pending"
    assert svc.case_view(kernel, svc._case_row(kernel, case["id"]))["waiting_on"] == ["Legal"]
    item = kernel.queue.open_for_step(case["run_id"], "terminate")
    kernel.decide(item["id"], "USR-105", "approve", context_hash=item["context_hash"])
    settle(kernel)
    assert kernel.orchestrator.steps(case["run_id"])["clearance_it"]["status"] == "awaiting_human"
    # No policy switch can make Legal optional: the pack has no such field and the registry says both, in order.
    assert "legal" not in str(kernel.registry.pack("exit_clearance").tables).lower()
    entry = kernel.registry.reserved.entries["discipline.terminate"]
    assert entry.approver_role == ["hr_head", "legal"] and entry.mode == "sequential"


def test_improvement_plan_handoff_becomes_an_involuntary_case_still_decided_by_hr_head_and_legal(kernel):
    kernel.sor.event("EMP-5021", svc.HANDOFF_EVENT, {"source": "improvement_plan", "pip_run": "run_x"}, "agent:pip@v1")
    pending = [h for h in svc.pending_handoffs(kernel) if h["person_id"] == "EMP-5021"]
    assert len(pending) == 1 and pending[0]["reason"] == "performance"
    h = pending[0]
    case = svc.start_case(kernel, user_id="USR-103", person_id=h["person_id"], exit_type=h["exit_type"], reason=h["reason"],
                          evidence_note=h["evidence_note"])
    again = svc.start_case(kernel, user_id="USR-103", person_id=h["person_id"], exit_type=h["exit_type"], reason=h["reason"],
                           evidence_note=h["evidence_note"])
    assert again["already_open"] and again["id"] == case["id"]           # a double click starts one case
    assert not [x for x in svc.pending_handoffs(kernel) if x["person_id"] == "EMP-5021"]
    item = kernel.queue.open_for_step(case["run_id"], "terminate")
    assert item["approver_roles"] == ["hr_head", "legal"]


def test_cant_complete_needs_a_reason_from_policy_and_shows_on_the_card(kernel):
    case = _voluntary(kernel)
    with pytest.raises(svc.ExitError, match="from the list"):
        svc.acknowledge(kernel, user_id=IT, case_id=case["id"], task="clearance_it", outcome="cant_complete", reason="forgot")
    with pytest.raises(svc.ExitError, match="a few words"):
        svc.acknowledge(kernel, user_id=IT, case_id=case["id"], task="clearance_it", outcome="cant_complete", reason="other")
    with pytest.raises(svc.ExitError) as exc:      # Admin cannot update IT's card
        svc.acknowledge(kernel, user_id=ADMIN, case_id=case["id"], task="clearance_it", outcome="cant_complete",
                        reason="laptop_not_returned")
    assert exc.value.status == 403
    svc.acknowledge(kernel, user_id=IT, case_id=case["id"], task="clearance_it", outcome="cant_complete", reason="laptop_not_returned")
    card = _card(kernel, case["id"], "clearance_it")
    assert card["state"] == "blocked" and card["reason_label"] == "Laptop not returned"
    # The run itself is untouched: the card is still open for IT to mark done later.
    assert kernel.orchestrator.steps(case["run_id"])["clearance_it"]["status"] == "awaiting_human"
    _done(kernel, case["id"], "clearance_it")
    assert _card(kernel, case["id"], "clearance_it")["state"] == "done"


def test_retry_storm_gives_one_decision_and_one_note(kernel):
    case = _voluntary(kernel)
    for _ in range(5):
        svc.acknowledge(kernel, user_id=ADMIN, case_id=case["id"], task="clearance_admin", outcome="cant_complete",
                        reason="employee_unreachable")
    notes = kernel.store.query("SELECT * FROM exit_v2_task_notes WHERE case_id=? AND task='clearance_admin'", (case["id"],))
    assert len(notes) == 1
    results = [_done(kernel, case["id"], "clearance_admin") for _ in range(5)]
    assert sum(1 for r in results if r.get("already_done")) == 4
    receipts = kernel.store.query("SELECT * FROM receipts WHERE action='exit.clearance_admin' AND subject='EMP-3310'")
    assert len(receipts) == 1


def test_clock_advance_gives_amber_then_breach(kernel):
    case = _voluntary(kernel, last_day_in=0)
    status = lambda: svc.case_view(kernel, svc._case_row(kernel, case["id"]))["fnf_status"]   # noqa: E731
    assert status() == "not_started"
    kernel.clock.advance(86400)                         # dues are owed within two days, so the day after is already amber
    assert status() == "amber"
    kernel.clock.advance(86400)
    assert status() == "amber"
    kernel.clock.advance(2 * 86400)
    assert status() == "breached"
    row = next(r for r in svc.dashboard(kernel)["rows"] if r["id"] == case["id"])
    assert row["why"].startswith("Waiting") and "on IT" in row["why"]


def test_one_reminder_per_task_per_day_even_under_retries(kernel):
    case = _voluntary(kernel, last_day_in=0)
    _done(kernel, case["id"], "clearance_it")
    kernel.clock.advance(2 * 86400)                     # amber: Admin and HR Ops still open
    kernel.mocks.set_chaos("mail", "error_500", 1)      # the first send fails; it is retried with the same key
    for _ in range(5):
        svc.sweep(kernel)
    mails = _mail(kernel, case["id"])
    assert sorted(m["reference"].split(":")[2] for m in mails) == ["clearance_admin", "clearance_hr_ops"]
    assert all(":reminder:" in m["reference"] for m in mails)
    assert {m["data"]["to"] for m in mails} == {"admin_ops@tbo-synthetic.example", "hr_ops@tbo-synthetic.example"}

    kernel.clock.advance(2 * 86400)                     # breach: escalate, once more per task for the new day
    for _ in range(3):
        svc.sweep(kernel)
    escalations = [m for m in _mail(kernel, case["id"]) if ":escalation:" in m["reference"]]
    assert len(escalations) == 2 and all("hr_head@" in m["data"]["to"] for m in escalations)
    timeline = svc.case_detail(kernel, case["id"])["timeline"]
    assert sum("Escalated" in e["text"] for e in timeline) == 2


def test_the_ai_is_refused_every_exit_decision(kernel):
    case = _voluntary(kernel)
    agent = Principal(id="agent:exit@v2", kind="agent", on_behalf_of=kernel.principal("USR-103"))
    for action in ("exit.clearance_it", "exit.clearance_admin", "exit.clearance_hr_ops", "payroll.sign_off", "discipline.terminate"):
        result = kernel.executor.submit(ProposedAction(action=action, args={}, idem_key=f"t:{action}"), agent, None)
        assert result.outcome == "refused" and result.status == 403, action
    item = kernel.queue.open_for_step(case["run_id"], "clearance_it")
    with pytest.raises(QueueError) as exc:
        kernel.queue.decide(item["id"], agent, "approve", context_hash_seen=item["context_hash"])
    assert exc.value.status == 403


def test_dashboard_numbers_match_the_seed(kernel):
    dash = svc.dashboard(kernel)
    # 7 open: the exit_v2 seed's 6, plus the Haryana resignation seeded by tools/seed_modules/state_rules.py.
    assert dash["cards"] == {"open_exits": 7, "fnf_signed": 3, "fnf_on_time_pct": 67, "avg_days_to_fnf": 2.7,
                             "breached": 2, "amber": 2}
    reasons = {r["reason"]: r["count"] for r in dash["delay_reasons"]}
    assert reasons == {"laptop_not_returned": 1, "absconding": 1, "employee_unreachable": 1, "pending_dues": 0, "other": 0}
    rows = {r["id"]: r for r in dash["rows"]}
    assert rows["EXC-1005"]["fnf_status"] == "breached" and "on IT: laptop not returned" in rows["EXC-1005"]["why"]
    assert rows["EXC-1006"]["fnf_status"] == "breached" and "on IT: employee absconding" in rows["EXC-1006"]["why"]
    assert rows["EXC-1004"]["fnf_status"] == "amber" and "on HR Ops" in rows["EXC-1004"]["why"]
    assert rows["EXC-1007"]["why"] == "Waiting on Legal"
    csv_text = svc.dashboard_csv(kernel)
    assert len(csv_text.strip().splitlines()) == 1 + len(rows)
    # Today's reminders went out during the seed; running the sweep again sends nothing new.
    assert svc.sweep(kernel)["sent"] == 0


def test_api_routes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    monkeypatch.setenv("SETU_WORKER", "0")
    from apps.api import server
    server.holder.kernel = None
    with TestClient(server.app) as client:
        def login(user_id):
            assert client.post("/api/auth/login", json={"user_id": user_id, "password": "demo1234"}).status_code == 200

        assert client.get("/api/exit_v2/dashboard").status_code == 401
        login("USR-103")
        dash = client.get("/api/exit_v2/dashboard").json()
        assert dash["cards"]["open_exits"] == 7      # includes the state_rules demo case
        assert client.get("/api/exit_v2/dashboard.csv").headers["content-type"].startswith("text/csv")
        login(IT)
        cards = client.get("/api/exit_v2/tasks").json()["cards"]
        blocked = next(c for c in cards if c["case_id"] == "EXC-1005")
        assert blocked["state"] == "blocked"
        # A user_id that is not the signed-in person is refused by the guard.
        assert client.post("/api/exit_v2/cases/EXC-1005/tasks/clearance_it", json={"user_id": ADMIN, "outcome": "done"}).status_code == 403
        login(ADMIN)
        r = client.post("/api/exit_v2/cases/EXC-1005/tasks/clearance_it", json={"outcome": "done"})
        assert r.status_code == 403                    # Admin cannot clear IT's card
        login(IT)
        r = client.post("/api/exit_v2/cases/EXC-1005/tasks/clearance_it", json={"outcome": "done"})
        assert r.status_code == 200
        assert client.get("/api/exit_v2/cases/EXC-1005").status_code == 403      # the case file is not IT's
        login(HR_OPS)
        assert client.get("/api/exit_v2/cases/EXC-1005").json()["tasks"][0]["state"] == "done"
        r = client.post("/api/exit_v2/cases", json={"person_id": "EMP-5045"})
        assert r.status_code == 403                    # HR Ops can clear, not start an exit
    server.holder.kernel.store.close()
    server.holder.kernel = None


def test_a_time_in_a_workflow_is_office_time(kernel):
    """Email stops at 23:30 in India on the last day. It used to be read as UTC: 5 in the morning a day later."""
    case = _voluntary(kernel)
    for task in ("clearance_it", "clearance_admin", "clearance_hr_ops", "payroll_sign_off"):
        _done(kernel, case["id"], task)
        settle(kernel)
    assert kernel.orchestrator.steps(case["run_id"])["suspend_email"]["scheduled_for"] == f"{_day(kernel, 2)}T18:00:00+00:00"


def test_a_resignation_sent_in_chat_becomes_one_tracked_case(kernel):
    from core.intents import handle

    out = handle(kernel, "USR-3310", "I want to resign")
    mine = [c for c in svc.list_cases(kernel) if c["run_id"] == out["run_id"]]
    assert len(mine) == 1 and mine[0]["exit_type"] == "voluntary" and mine[0]["open"]
    assert len([c for c in svc.list_cases(kernel) if c["run_id"] == out["run_id"]]) == 1
    again = svc.start_case(kernel, user_id="USR-101", person_id="EMP-3310", letter_text="I resign.")
    assert again["already_open"] and again["run_id"] == out["run_id"]              # HR cannot start a second one
