"""Chat answers from the newer modules: exit and F&F, tasks, review, pulse, openings, Speak up. No model, own data only."""

from datetime import date, timedelta

import pytest

from apps.api.routes import _exit_v2_service as exits
from apps.api.routes import _pulse_service as pulse
from apps.api.routes import chat_answers  # noqa: F401  (registers the readers, as the route loader does)
from core import intents
from tests.conftest import settle

RAHUL, HRBP, HR_HEAD, FINANCE, MANAGER, LEGAL, IT, ADMIN = (
    "USR-3310", "USR-101", "USR-103", "USR-104", "USR-111", "USR-105", "USR-109", "USR-112")


def ask(kernel, user, text):
    """Ask, and check what every record answer promises: tier 0, no model call, nothing queued or started."""
    count = lambda table: kernel.store.one(f"SELECT COUNT(*) AS n FROM {table}")["n"]   # noqa: E731
    before = [count(t) for t in ("model_calls", "human_queue", "workflow_runs")]
    r = intents.handle(kernel, user, text)
    assert r["tier"] == 0 and r["policy"].startswith("intents@") and r["citations"]
    assert [count(t) for t in ("model_calls", "human_queue", "workflow_runs")] == before
    return r


def _decide(kernel, run_id, step, user, **values):
    item = kernel.queue.open_for_step(run_id, step)
    kernel.decide(item["id"], user, "approve", context_hash=item["context_hash"], values=values)
    settle(kernel)


def _accepted_exit(kernel):
    case = exits.start_case(kernel, user_id=HRBP, person_id="EMP-3310", letter_text="I resign.")
    _decide(kernel, case["run_id"], "accept_resignation", MANAGER)
    last_day = (date.fromisoformat(kernel.clock.today()) + timedelta(days=2)).isoformat()
    _decide(kernel, case["run_id"], "accept_resignation", HRBP, last_working_day=last_day)
    return case


# ── exit and F&F ────────────────────────────────────────────────────────────────

def test_fnf_answer_matches_the_exit_case(kernel):
    case = _accepted_exit(kernel)
    exits.acknowledge(kernel, user_id=ADMIN, case_id=case["id"], task="clearance_admin", outcome="done")
    exits.acknowledge(kernel, user_id=IT, case_id=case["id"], task="clearance_it", outcome="cant_complete",
                      reason="laptop_not_returned", reason_text="internal note")
    view = exits.case_view(kernel, exits._case_row(kernel, case["id"]))
    r = ask(kernel, RAHUL, "Where is my F&F?")
    assert view["stage"] in r["reply"] and view["fnf_due_on"] in r["reply"] and view["last_working_day"] in r["reply"]
    assert "Done: Admin." in r["reply"] and "IT (laptop not returned)" in r["reply"]
    assert "internal note" not in r["reply"]
    assert r["link"] is None          # the exit screen lists everyone's cases; employees cannot open it


def test_late_fnf_is_said_to_be_late(kernel):
    _accepted_exit(kernel)
    kernel.clock.advance(20 * 86400)
    assert "it is late" in ask(kernel, RAHUL, "status of my exit")["reply"]


def test_asking_about_a_chat_resignation_does_not_start_a_second_one(kernel):
    intents.handle(kernel, RAHUL, "I want to resign")
    r = ask(kernel, RAHUL, "What is the status of my resignation?")       # ask() checks no new run was started
    assert r["intent"] == "exit.status" and "waiting to be accepted" in r["reply"]


def test_a_termination_still_being_decided_is_never_revealed(kernel):
    nothing = intents.handle(kernel, RAHUL, "status of my exit")["reply"]
    case = exits.start_case(kernel, user_id=HR_HEAD, person_id="EMP-3310", exit_type="involuntary", reason="misconduct",
                            evidence_note="Two written warnings for falsified expense claims, both acknowledged.",
                            proposed_last_day=kernel.clock.today())
    assert intents.handle(kernel, RAHUL, "status of my exit")["reply"] == nothing
    _decide(kernel, case["run_id"], "terminate", HR_HEAD)
    assert intents.handle(kernel, RAHUL, "status of my exit")["reply"] == nothing      # Legal has not decided yet
    _decide(kernel, case["run_id"], "terminate", LEGAL)
    assert "last working day" in ask(kernel, RAHUL, "status of my exit")["reply"]


# ── tasks ───────────────────────────────────────────────────────────────────────

def test_tasks_by_person_and_by_role(kernel):
    assert "Write your self review" in ask(kernel, RAHUL, "What do I need to do?")["reply"]
    it = ask(kernel, IT, "my tasks")                                       # staff account with no employee record
    assert "Collect laptop" in it["reply"] and it["link"]["route"] == "#/exit-tasks"
    assert "Nothing is waiting" in ask(kernel, "USR-2207", "pending tasks")["reply"]


def test_a_step_by_step_approval_is_listed_only_for_whoever_is_next(kernel):
    case = exits.start_case(kernel, user_id=HR_HEAD, person_id="EMP-3310", exit_type="involuntary", reason="misconduct",
                            evidence_note="Two written warnings for falsified expense claims, both acknowledged.",
                            proposed_last_day=kernel.clock.today())
    title = kernel.queue.open_for_step(case["run_id"], "terminate")["title"]
    legal_before = ask(kernel, LEGAL, "my tasks")["reply"]
    _decide(kernel, case["run_id"], "terminate", HR_HEAD)
    legal_after = ask(kernel, LEGAL, "my tasks")["reply"]
    assert title in legal_after and legal_after != legal_before


# ── performance ─────────────────────────────────────────────────────────────────

def test_review_stage_and_next_step(kernel):
    r = ask(kernel, RAHUL, "What's my review status?")
    assert "Self review" in r["reply"] and "Write your self review" in r["reply"]
    assert r["link"]["route"] == "#/performance" and "run_id" not in r      # the process page shows the unpublished rating


@pytest.mark.parametrize("stage, shown", [("In calibration", False), ("Ready to publish", False),
                                          ("Published, not yet read", True)])
def test_a_rating_is_shown_only_once_published(kernel, stage, shown):
    from apps.api.routes import performance
    labels = performance._policy_view(kernel)["rating_labels"]
    rows = [performance._review_row(kernel, run, labels) for run in performance._latest_runs(kernel, performance.REVIEW).values()]
    row = next(r for r in rows if r["stage"] == stage)
    assert row["manager_rating"]
    reply = chat_answers.review_status(kernel, {"id": "USR-X", "person_id": row["person_id"], "roles": ["employee"]}, "")["reply"]
    assert (labels[int(row["proposed_rating"])] in reply) is shown
    assert ("once it is published" in reply) is not shown


# ── pulse, jobs, Speak up ───────────────────────────────────────────────────────

def test_open_pulse_disappears_once_answered(kernel):
    r = ask(kernel, RAHUL, "Any surveys for me?")
    assert "Engineering December pulse" in r["reply"] and r["link"]["route"] == "#/pulse"
    user = next(u for u in kernel.users() if u["id"] == RAHUL)
    survey = pulse.overview(kernel, user)["for_me"][0]
    pulse.answer(kernel, user, survey["id"], {"answers": [4] * len(survey["questions"])})
    assert "no surveys waiting" in ask(kernel, RAHUL, "pulse")["reply"]


def test_openings_and_career_line(kernel):
    r = ask(kernel, RAHUL, "Any open jobs?")
    assert "Backend Engineer" in r["reply"] and "Senior Engineer" in r["reply"] and r["link"]["route"] == "#/career"
    assert "private status page" in ask(kernel, RAHUL, "When is my interview?")["reply"]


def test_speak_up_is_explained_and_linked(kernel):
    r = ask(kernel, RAHUL, "I want to raise a complaint anonymously")
    assert "Speak up" in r["reply"] and r["link"]["route"] == "#/grievance"


@pytest.mark.parametrize("text, role", [
    ("I want to report harassment anonymously", "posh_committee"),
    ("POSH complaint", "posh_committee"),
    ("Where is my F&F? My manager has been bullying me", None),
    ("I want to complain anonymously about a bribe", None)])
def test_sensitive_wording_is_still_only_routed(kernel, text, role):
    r = intents.handle(kernel, RAHUL, text, anonymous=False)
    assert r["intent"] == "route_only" and "link" not in r
    item = kernel.queue.get(r["queue_id"])
    assert item["kind"] == "route_only" and item["packet"]["matter_text"] == text
    assert role is None or item["approver_roles"] == [role]


def test_the_words_people_type_are_not_written_to_the_history_log(kernel):
    for text in ("I want to raise a complaint anonymously about zebrafish", "I was harassed near the zebrafish"):
        intents.handle(kernel, RAHUL, text)
    assert kernel.store.one("SELECT COUNT(*) AS n FROM audit WHERE inputs LIKE '%zebrafish%' OR detail LIKE '%zebrafish%'")["n"] == 0


def test_teams_gives_the_same_answer_with_the_right_link(kernel):
    from apps.api.routes import _teams_service as teams
    link = teams.link_for(RAHUL)
    activity = {"type": "message", "id": "a1", "text": "Any surveys for me?", "conversation": {"id": "c1"},
                "from": {"id": link["teams_id"], "aadObjectId": link.get("aad_object_id")}}
    answer = teams._answer(kernel, activity)
    assert answer["text"] == ask(kernel, RAHUL, "Any surveys for me?")["reply"]
    assert "/#/pulse" in str(answer["card"])
