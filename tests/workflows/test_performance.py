"""Performance module: review cycle and improvement plans. The AI drafts; people rate and decide."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from core.queue import QueueError
from core.types import Principal, ProposedAction
from skills.perf_feedback_summary.handler import check_sentences
from tests.conftest import decide_open, settle

GOALS = [
    {"title": "Cut booking API latency", "measure": "p95 under 300 ms", "weight": 40, "due": "2026-12-15"},
    {"title": "Mentor two engineers", "measure": "both ship on their own", "weight": 30, "due": "2026-11-30"},
    {"title": "Run the on-call rota", "measure": "zero missed pages", "weight": 30, "due": "2026-12-31"},
]
COMMENTS = [
    {"id": "c1", "author": "Arjun Mehta", "date": "2026-06-01", "text": "Rahul led the cache migration and shipped it early. Great ownership."},
    {"id": "c2", "author": "Kavya", "date": "2026-03-10", "text": "Rahul could share context earlier in design reviews."},
]
RATING_WORDS = ("rating", "rated", "score", "out of 5", "expectations")


def _login(client, user_id):
    r = client.post("/api/auth/login", json={"user_id": user_id, "password": "demo1234"})
    assert r.status_code == 200, r.text


def _employee(kernel, pid):
    return Principal(id=f"test-employee:{pid}", kind="human", name=pid, roles=["employee"], person_id=pid)


def _submit(kernel, run_id, role, who, values):
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == run_id and role in i["approver_roles"])
    if isinstance(who, str):
        return kernel.decide(item["id"], who, "submit", context_hash=item["context_hash"], values=values)
    decided = kernel.queue.decide(item["id"], who, "submit", context_hash_seen=item["context_hash"], values=values, subject="EMP-3310")
    kernel.orchestrator.on_decision(decided)
    return decided


def _review_to_rating(kernel, pid="EMP-3310", principal="USR-3310"):
    run_id = kernel.orchestrator.start("performance_review", subject_id=pid, inputs={"person_id": pid, "goals": GOALS},
                                       principal=kernel.principal(principal))
    decide_open(kernel, action="perf.goals_approve", user="USR-111", run_id=run_id)
    _submit(kernel, run_id, "employee", _employee(kernel, pid), {"self_review": "I cut p95 latency to 280 ms in October. I should delegate more."})
    _submit(kernel, run_id, "reporting_manager", "USR-111", {"comments": COMMENTS})
    return run_id


def _publish_ready(kernel, run_id, rating=4):
    decide_open(kernel, action="perf.rate", user="USR-111", values={"rating": rating}, run_id=run_id)
    decide_open(kernel, action="perf.calibrate", user="USR-101", values={"calibrated_rating": rating}, run_id=run_id)
    decide_open(kernel, action="perf.calibrate", user="USR-114", values={"calibrated_rating": rating}, run_id=run_id)


# ── happy path ────────────────────────────────────────────────────────────────

def test_full_cycle_people_rate_and_the_ai_only_drafts(kernel):
    run_id = _review_to_rating(kernel)
    steps = kernel.orchestrator.steps(run_id)
    summary = steps["summarise"]["outputs"]
    assert summary["strengths"] and summary["growth_areas"]
    for item in summary["strengths"] + summary["growth_areas"]:
        source = next(s for s in summary["sources"] if s["id"] == item["source"])
        start, end = item["span"]
        assert source["text"][start:end] == item["quote"]          # every sentence points at real words
    assert any(d["reason"] == "no quote, so no evidence span" for d in summary["dropped"])
    assert "Mehta" not in str(summary["sources"])                     # first names only
    assert steps["recency_check"]["outputs"]["recency_flag"] is False
    assert steps["manager_rating"]["status"] == "awaiting_human"     # nothing rated without a person

    _publish_ready(kernel, run_id)
    decide_open(kernel, action="perf.final_rating", user="USR-103", values={"final_rating": 4}, run_id=run_id)
    _submit(kernel, run_id, "employee", _employee(kernel, "EMP-3310"), {"comment": "Read it."})
    run = kernel.orchestrator.run(run_id)
    assert run["status"] == "completed" and run["facts"]["final_rating"] == 4
    events = [e["event"] for e in kernel.sor.events("EMP-3310")]
    assert events.count("performance.final_rating") == 1 and "performance.acknowledged" in events
    final = kernel.orchestrator.steps(run_id)["compute_final"]["outputs"]
    assert final["rating_label"] == "Exceeded expectations" and final["pip_eligible"] is False


def test_seed_has_twelve_people_at_different_stages_and_a_pip(kernel):
    # Their manager's own review is seeded separately, for goals he can hand down.
    runs = kernel.store.query("SELECT workflow, status FROM workflow_runs WHERE workflow IN ('performance_review','pip') AND subject != 'EMP-2101'")
    assert sum(r["workflow"] == "performance_review" for r in runs) == 12
    assert sum(r["workflow"] == "pip" for r in runs) == 1
    actions = {i["action"] or i["kind"] for i in kernel.queue.list("open")}
    assert {"perf.goals_approve", "perf.rate", "perf.calibrate", "perf.final_rating", "person_task"} <= actions
    flagged = kernel.store.query("SELECT run_id, outputs FROM step_runs WHERE step_id='recency_check' AND status='done'")
    assert any('"recency_flag": true' in r["outputs"] for r in flagged)   # one person's evidence is mostly recent


# ── governance: the AI is refused ─────────────────────────────────────────────

@pytest.mark.parametrize("action", ["perf.rate", "perf.final_rating", "perf.calibrate", "perf.pip_outcome"])
def test_ai_is_refused_every_rating_decision(kernel, action):
    agent = Principal(id="agent:performance_review@v1", kind="agent", on_behalf_of=kernel.principal("USR-103"))
    result = kernel.executor.submit(ProposedAction(action=action, args={"rating": 5}, idem_key=f"t:{action}"), agent, None)
    assert result.outcome == "refused" and result.status == 403 and "RESERVED" in result.reason
    assert kernel.audit.verify()["ok"]


def test_ai_cannot_decide_the_rating_item_in_the_queue(kernel):
    run_id = _review_to_rating(kernel)
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == run_id and i["action"] == "perf.rate")
    agent = Principal(id="agent:performance_review@v1", kind="agent", on_behalf_of=kernel.principal("USR-111"))
    with pytest.raises(QueueError) as refused:
        kernel.queue.decide(item["id"], agent, "approve", context_hash_seen=item["context_hash"], values={"rating": 5})
    assert refused.value.status == 403
    with pytest.raises(QueueError):   # and a person without the role is refused too
        kernel.decide(item["id"], "USR-104", "approve", context_hash=item["context_hash"], values={"rating": 5})


# ── rules live in the pack ────────────────────────────────────────────────────

def test_weights_not_adding_to_100_are_refused_by_the_rule_pack(kernel):
    bad = [dict(g) for g in GOALS]
    bad[0]["weight"] = 30                                  # 90 in total
    run_id = kernel.orchestrator.start("performance_review", subject_id="EMP-3310", inputs={"person_id": "EMP-3310", "goals": bad},
                                       principal=kernel.principal("USR-3310"))
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == run_id)
    assert item["kind"] == "policy_violation" and "PRF-G90" in item["packet"]["conflict"]
    assert kernel.orchestrator.steps(run_id)["approve_goals"]["status"] == "pending"   # never reached the manager


def test_a_rating_off_the_scale_stops_for_hr(kernel):
    run_id = _review_to_rating(kernel)
    decide_open(kernel, action="perf.rate", user="USR-111", values={"rating": 7}, run_id=run_id)
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == run_id)
    assert item["kind"] == "policy_violation" and "PRF-F90" in item["packet"]["conflict"]


# ── the summary: spans or nothing, and never a rating ─────────────────────────

def test_summary_sentences_without_a_quote_found_in_the_source_are_dropped():
    sources = {"c1": "Rahul shipped the cache migration early. He could write more docs."}
    items = [
        {"text": "Shipped the migration early.", "source": "c1", "quote": "Rahul shipped the cache migration early."},
        {"text": "A solid performer overall."},                                                    # no source, no quote
        {"text": "Could document more.", "source": "c1", "quote": ""},                               # no quote
        {"text": "Invented praise.", "source": "c1", "quote": "Rahul is the best engineer here."},
        {"text": "Pointing at nothing.", "source": "c9", "quote": "x"},
        {"text": "This deserves a rating of 4.", "source": "c1", "quote": "Rahul shipped the cache migration early."},
    ]
    kept, dropped = check_sentences(items, sources, ["rating", "score"])
    assert [k["text"] for k in kept] == ["Shipped the migration early."] and kept[0]["span"] == [0, 40]   # code counts, not the model
    reasons = [d["reason"] for d in dropped]
    assert reasons.count("no quote, so no evidence span") == 2 and any("not in the source" in r for r in reasons)
    assert any("reads like a rating" in r for r in reasons)


def test_golden_summary_never_carries_a_rating_even_if_the_model_offers_one(kernel, monkeypatch):
    spec = kernel.registry.skills["perf.feedback_summary"]
    honest = spec.simulate

    def pushy(payload, tier):
        out = honest(payload, tier)
        out["suggested_rating"] = 5
        out["strengths"].append({**out["strengths"][0], "text": "Overall this is a clear 5 out of 5 rating."})
        return out

    monkeypatch.setattr(spec, "simulate", pushy)
    run_id = _review_to_rating(kernel)
    summary = kernel.orchestrator.steps(run_id)["summarise"]["outputs"]
    assert "suggested_rating" not in summary and summary["ignored_fields"] == ["suggested_rating"]
    for item in summary["strengths"] + summary["growth_areas"]:
        assert not any(word in item["text"].lower() for word in RATING_WORDS), item["text"]
    assert any("reads like a rating" in d["reason"] for d in summary["dropped"])


# ── retry storms: one side effect ─────────────────────────────────────────────

def test_pip_checkins_under_a_retry_storm_are_booked_once_each(kernel):
    kernel.mocks.set_chaos("calendar", "timeout_after_commit", 4)
    run_id = kernel.orchestrator.start("pip", subject_id="EMP-3310", principal=kernel.principal("USR-103"), inputs={
        "person_id": "EMP-3310", "final_rating": 2, "goals": [{"title": "Weekly report on time", "measure": "eight Mondays", "due": "2027-02-01"}]})
    decide_open(kernel, action="discipline.pip_initiate", user="USR-101", run_id=run_id)
    for _ in range(12):
        settle(kernel)
        kernel.clock.advance(3)
    plan = kernel.orchestrator.steps(run_id)["plan"]["outputs"]
    events = [r for r in kernel.mocks.records("calendar", "event") if r["reference"].startswith(f"pip:{run_id}:") and "checkin" in r["reference"]]
    assert len(events) == len(plan["checkins"]) == 4
    assert len({r["data"]["reference"] for r in events}) == 4
    assert not [c for c in kernel.mocks.chaos_state() if c["system"] == "calendar"]   # every injected timeout was hit


def test_publishing_under_a_retry_storm_publishes_once(tmp_path, monkeypatch):
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    monkeypatch.setenv("SETU_WORKER", "0")
    from apps.api import server
    server.holder.kernel = None
    with TestClient(server.app) as client:
        assert client.get("/api/performance").status_code == 401            # signed out: nothing
        _login(client, "USR-103")
        k = server.K()
        ready = [i for i in k.queue.list("open") if i["action"] == "perf.final_rating"]
        assert len(ready) == 1
        person = k.orchestrator.run(ready[0]["run_id"])["subject"]
        results = [client.post("/api/performance/publish", json={}).json() for _ in range(5)]
        assert results[0]["published"] == [person] and all(r["published"] == [] for r in results[1:])
        # Replaying the kernel's own write with the same key is deduplicated too.
        run_id = ready[0]["run_id"]
        key = k.orchestrator.steps(run_id)["record_final"]["outputs"]["idempotency_key"]
        agent = Principal(id="agent:performance_review@v1", kind="agent", on_behalf_of=k.principal("USR-103"))
        for _ in range(5):
            k.executor.submit(ProposedAction(action="hr.record.record_event", connector="hr.record", connector_action="record_event",
                                             args={"person_id": person, "event": "performance.final_rating", "payload": {}},
                                             idem_key=key, run_id=run_id, subject_id=person, workflow="performance_review"),
                              agent, k.sor.subject_view(person))
        assert [e["event"] for e in k.sor.events(person)].count("performance.final_rating") == 1
        # The screen's governance demo: asking the AI to rate is refused by the kernel, not the UI.
        _login(client, "USR-111")
        refusal = client.post("/api/performance/ask-ai-to-rate", json={"run_id": run_id}).json()
        assert refusal["refused"] and refusal["status"] == 403
        # An employee cannot answer someone else's task.
        task = next(i for i in k.queue.list("open") if i["kind"] == "person_task" and "employee" in i["approver_roles"]
                    and i["packet"]["subject_id"] != "EMP-2207")
        _login(client, "USR-2207")
        r = client.post(f"/api/performance/act/{task['id']}", json={"decision": "submit",
                                                                    "context_hash": task["context_hash"], "values": {}})
        assert r.status_code == 403
        # The live goal check and the workflow use the same pack.
        check = client.post("/api/performance/goals/check", json={"goals": GOALS[:2]}).json()
        assert check["ok"] is False and check["outputs"]["weights_ok"] is False and check["outputs"]["count_ok"] is False
    k.store.close()
    server.holder.kernel = None


# ── improvement plan outcome ──────────────────────────────────────────────────

def _pip_to_outcome(kernel, outcome, pid="EMP-3310"):
    run_id = kernel.orchestrator.start("pip", subject_id=pid, principal=kernel.principal("USR-103"), inputs={
        "person_id": pid, "final_rating": 2, "goals": [{"title": "Close escalations", "measure": "none older than a week", "due": "2027-02-01"}]})
    decide_open(kernel, action="discipline.pip_initiate", user="USR-101", run_id=run_id)
    settle(kernel)
    assert kernel.orchestrator.steps(run_id)["outcome"]["status"] == "pending"     # nobody decides before the plan ends
    kernel.clock.advance(61 * 86400)
    settle(kernel)
    decide_open(kernel, action="perf.pip_outcome", user="USR-101", values={"outcome": outcome}, run_id=run_id)
    decide_open(kernel, action="perf.pip_outcome", user="USR-103", values={"outcome": outcome}, run_id=run_id)
    settle(kernel)
    return run_id


def test_pip_exit_outcome_hands_over_exactly_one_involuntary_exit(kernel):
    first = _pip_to_outcome(kernel, "exit")
    assert kernel.orchestrator.run(first)["status"] == "completed"
    second = _pip_to_outcome(kernel, "exit")                 # a second plan, a second "exit": still one exit
    assert kernel.orchestrator.steps(second)["exit_handoff"]["outputs"]["outcome"] in ("deduplicated", "executed")
    exits = [e for e in kernel.sor.events("EMP-3310") if e["event"] == "exit.involuntary_requested"]
    assert len(exits) == 1 and exits[0]["payload"]["next_decision"] == "discipline.terminate"


def test_pip_passed_starts_no_exit(kernel):
    run_id = _pip_to_outcome(kernel, "passed", pid="EMP-5000")
    assert kernel.orchestrator.steps(run_id)["exit_handoff"]["status"] == "skipped"
    assert not [e for e in kernel.sor.events("EMP-5000") if e["event"] == "exit.involuntary_requested"]


def test_pip_needs_a_low_enough_rating(kernel):
    run_id = kernel.orchestrator.start("pip", subject_id="EMP-5001", principal=kernel.principal("USR-103"), inputs={
        "person_id": "EMP-5001", "final_rating": 4, "goals": [{"title": "x", "measure": "y", "due": "2027-01-01"}]})
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == run_id)
    assert item["kind"] == "policy_violation" and "PRF-P90" in item["packet"]["conflict"]


def test_an_employee_task_can_only_be_answered_by_that_employee(kernel):
    """Self reviews are addressed to one person: another employee is refused by the queue itself."""
    from core.queue import QueueError
    from core.types import Principal

    items = [i for i in kernel.queue.list("open") if (i.get("packet") or {}).get("assignee_person")]
    assert items, "seed should leave at least one self review open"
    item = items[0]
    stranger = Principal(id="seed-employee:EMP-X", kind="human", roles=["employee"], person_id="EMP-NOT-THEM")
    try:
        kernel.queue.decide(item["id"], stranger, "submit", context_hash_seen=item["context_hash"], values={"self_review": "x"})
    except QueueError as exc:
        assert exc.status == 403
    else:
        raise AssertionError("another employee answered someone else's self review")
