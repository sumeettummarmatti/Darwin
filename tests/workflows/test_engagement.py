"""Engagement: scores come only from closed surveys with enough answers, and plans have an owner who can move them."""
import pytest

from apps.api.routes import _engagement_service as svc
from apps.api.routes import _pulse_service as pulse
from core import org
from tools.seed_modules import pulse as pulse_seed

WORKLOAD = "I can manage my workload in normal working hours."


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _survey(kernel, unit, answers, opened="2026-01-05", questions=(WORKLOAD,)):
    card = pulse.create(kernel, _user(kernel, "USR-103"), {"title": f"{unit} {opened}", "audience_kind": "department", "audience_id": unit, "questions": list(questions)}, opens_on=opened)
    survey = pulse._survey(kernel, card["id"])
    for person, scores in zip(org.people_in(kernel, unit), answers):
        pulse.record_response(kernel, survey, person, scores, "")
    return survey


@pytest.fixture
def opened(kernel):
    """A day comfortably in the past, whatever today is."""
    from datetime import date, timedelta
    return lambda days: (date.fromisoformat(kernel.clock.today()) - timedelta(days=days)).isoformat()


@pytest.fixture
def clean(kernel):
    pulse._ensure(kernel)
    with kernel.store.tx() as conn:
        for table in ("pulse_surveys", "pulse_responses", "pulse_taken"):
            conn.execute(f"DELETE FROM {table}")
    return kernel


def _plan(kernel, opened, **change):
    return {"theme": "workload", "audience_kind": "department", "audience_id": "DEP-OPS", "step": "Share out the weekend work", "owner_id": "EMP-2101", "due": opened(-30), **change}


def test_the_index_is_the_average_of_the_themes(clean, opened):
    tools = "I have the tools I need to do my job well."
    _survey(clean, "DEP-SALES", [[2, 5], [2, 5], [4, 5], [4, 5], [3, 5]], opened(40), (WORKLOAD, tools))
    got = svc.page(clean, _user(clean, "USR-103"))
    assert got["index"] == 4.0 and [t["id"] for t in got["themes"]] == ["workload", "tools"]
    assert got["themes"][0]["split"] == {"favourable": 2, "neutral": 1, "unfavourable": 2}


def test_too_few_answers_an_open_survey_and_an_own_question_do_not_count(clean, opened):
    _survey(clean, "DEP-SALES", [[1]] * 4, opened(40))
    _survey(clean, "DEP-OPS", [[1]] * 6, opened(1))
    _survey(clean, "DEP-PRODUCT", [[1]] * 6, opened(40), ("Is the coffee good?",))
    assert svc.page(clean, _user(clean, "USR-103"))["index"] is None


def test_only_the_latest_survey_of_a_group_counts_now_and_both_are_in_the_trend(clean, opened):
    _survey(clean, "DEP-SALES", [[2]] * 5, opened(100))
    _survey(clean, "DEP-SALES", [[4]] * 5, opened(40))
    got = svc.page(clean, _user(clean, "USR-103"))
    assert got["index"] == 4.0 and [m["index"] for m in got["trend"]] == [2.0, 4.0]


def test_scores_are_for_hr_and_a_plan_is_for_its_owner(kernel, opened):
    plan = svc.make_plan(kernel, _user(kernel, "USR-103"), _plan(kernel, opened))["id"]
    rohan, arjun = svc.page(kernel, _user(kernel, "USR-111")), svc.page(kernel, _user(kernel, "USR-102"))
    assert plan in [p["id"] for p in rohan["plans"]] and "index" not in rohan and "themes" not in rohan
    assert plan not in [p["id"] for p in arjun["plans"]]
    assert svc.move_plan(kernel, _user(kernel, "USR-111"), plan, "done")["status"] == "done"
    with pytest.raises(svc.EngagementError, match="no such plan"):
        svc.move_plan(kernel, _user(kernel, "USR-102"), plan, "doing")


def test_the_same_plan_sent_twice_is_one_plan_recorded_once(kernel, opened):
    deepa = _user(kernel, "USR-103")
    first, again = (svc.make_plan(kernel, deepa, _plan(kernel, opened))["id"] for _ in range(2))
    assert first == again and len([p for p in svc.page(kernel, deepa)["plans"] if p["id"] == first]) == 1
    for status in ("doing", "to_do", "doing"):
        svc.move_plan(kernel, deepa, first, status)
    rows = kernel.store.query("SELECT event FROM lifecycle_events WHERE event LIKE 'engagement.%' AND payload LIKE ?", (f"%{first}%",))
    assert [r["event"].split("_")[1] for r in rows] == ["made", "moved", "moved", "moved"]


@pytest.mark.parametrize("change,says", [({"owner_id": "EMP-3310"}, "leads a team"), ({"due": ""}, "six months"), ({"due": "2020-01-01"}, "six months"),
                                         ({"step": " "}, "what will be done"), ({"theme": "weather"}, "from the list"), ({"audience_id": "DEP-MOON"}, "which group")])
def test_plans_that_are_refused(kernel, opened, change, says):
    with pytest.raises(svc.EngagementError, match=says):
        svc.make_plan(kernel, _user(kernel, "USR-103"), _plan(kernel, opened, **change))


def test_a_manager_cannot_make_a_plan(kernel, opened):
    with pytest.raises(svc.EngagementError, match="made by HR"):
        svc.make_plan(kernel, _user(kernel, "USR-111"), _plan(kernel, opened))


def test_the_demo_surveys_use_questions_that_count(kernel):
    asked = {q for t in kernel.registry.pack("engagement", kernel.clock.today()).tables["themes"].values() for q in t["questions"]}
    from tools.seed_modules import pulse_history
    assert set(pulse_seed.CLOSED_QUESTIONS + pulse_seed.OPEN_QUESTIONS + pulse_history.QUESTIONS) <= asked
