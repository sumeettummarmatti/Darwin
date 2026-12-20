"""Pulse surveys: create within the pack's limits, answer once (retry storm ⇒ one response), results only at k_min,
comment themes without quotes, and the AI decides nothing."""
from __future__ import annotations

import json

import pytest

from apps.api.routes import _pulse_service as svc


def _user(k, uid):
    return next(u for u in k.users() if u["id"] == uid)


def _open_survey(k):
    return next(s for s in svc.overview(k, _user(k, "USR-103"))["all"] if s["open"])


def test_open_survey_counts_down_then_shows_results(kernel):
    hr, rahul = _user(kernel, "USR-103"), _user(kernel, "USR-3310")
    survey = _open_survey(kernel)
    hidden = svc.results(kernel, hr, survey["id"])
    assert hidden["questions_results"] is None and hidden["responses_needed"] == 3
    mine = svc.overview(kernel, rahul)["for_me"]
    assert [s["id"] for s in mine] == [survey["id"]] and mine[0]["answered"] is False
    svc.answer(kernel, rahul, survey["id"], {"answers": [4, 4, 3], "comment": "Rohan Das gives great feedback."})
    stored = kernel.store.one("SELECT * FROM pulse_responses WHERE comment LIKE '%feedback%'")
    assert "Rohan" not in json.dumps(stored) and "EMP-3310" not in json.dumps(stored)
    assert svc.results(kernel, hr, survey["id"])["responses_needed"] == 2
    survey_row = svc._survey(kernel, survey["id"])
    from core import org
    others = [p for p in org.people_in(kernel, "DEP-ENG") if p != "EMP-3310"][2:4]
    for p in others:
        svc.record_response(kernel, survey_row, p, [3, 3, 3], "Too much overtime this month.")
    shown = svc.results(kernel, hr, survey["id"])
    assert shown["show_results"] and shown["questions_results"][0]["average"] is not None
    themes = shown["comment_themes"]["themes"]
    assert themes and all(set(t) == {"theme", "label", "count"} for t in themes)        # counts only, never a quote


def test_retry_storm_records_one_response(kernel):
    rahul = _user(kernel, "USR-3310")
    survey = _open_survey(kernel)
    outs = [svc.answer(kernel, rahul, survey["id"], {"answers": [3, 3, 3]}) for _ in range(5)]
    assert [o["recorded"] for o in outs] == [True, False, False, False, False]
    assert kernel.store.one("SELECT COUNT(*) AS n FROM pulse_responses WHERE survey_id=?", (survey["id"],))["n"] == 3


def test_pack_limits_refuse_bad_surveys_and_answers(kernel):
    hr = _user(kernel, "USR-103")
    with pytest.raises(svc.PulseError) as err:
        svc.create(kernel, hr, {"title": "Too long", "audience_kind": "department", "audience_id": "DEP-OPS",
                                "questions": [f"Q{i}" for i in range(6)], "frequency": "monthly"})
    assert err.value.why["rule"] == "PL-101"
    with pytest.raises(svc.PulseError) as err:      # Engineering was surveyed two days ago
        svc.create(kernel, hr, {"title": "Again", "audience_kind": "department", "audience_id": "DEP-ENG",
                                "questions": ["Q1"], "frequency": "monthly"})
    assert err.value.why["rule"] == "PL-103"
    with pytest.raises(svc.PulseError) as err:
        svc.answer(kernel, _user(kernel, "USR-3310"), _open_survey(kernel)["id"], {"answers": [6, 3, 3]})
    assert err.value.why["rule"] == "PL-104"


def test_create_is_idempotent_and_managers_cannot_run_surveys(kernel):
    hr = _user(kernel, "USR-103")
    body = {"title": "Ops pulse", "audience_kind": "department", "audience_id": "DEP-OPS", "questions": ["Q1", "Q2"],
            "frequency": "monthly", "idempotency_key": "t-ops-pulse"}
    ids = {svc.create(kernel, hr, body)["id"] for _ in range(5)}
    assert len(ids) == 1
    with pytest.raises(svc.PulseError) as err:
        svc.create(kernel, _user(kernel, "USR-111"), {**body, "idempotency_key": "t-other"})
    assert err.value.status == 403


def test_someone_outside_the_group_cannot_answer(kernel):
    with pytest.raises(svc.PulseError) as err:
        svc.answer(kernel, _user(kernel, "USR-2207"), _open_survey(kernel)["id"], {"answers": [3, 3, 3]})
    assert err.value.status == 403


def test_closed_survey_shows_results_and_ai_only_groups(kernel):
    hr = _user(kernel, "USR-103")
    closed = next(s for s in svc.overview(kernel, hr)["all"] if not s["open"])
    res = svc.results(kernel, hr, closed["id"])
    assert res["show_results"] and len(res["questions_results"]) == 4
    run = kernel.store.one("SELECT summary_run FROM pulse_surveys WHERE id=?", (closed["id"],))["summary_run"]
    steps = kernel.orchestrator.steps(run)
    assert list(steps) == ["classify"]                     # the AI's run has one step: grouping. It decides nothing.


def test_a_reminder_goes_to_the_whole_group_once_a_day(kernel):
    hr, survey = _user(kernel, "USR-103"), _open_survey(kernel)
    for _ in range(3):
        svc.remind(kernel, hr, survey["id"])
    sent = [m for m in kernel.mocks.records(system="mail", limit=500) if m["reference"].startswith(f"pulse:reminder:{survey['id']}")]
    assert len(sent) == 1 and sent[0]["data"]["to"].startswith("Everyone in")       # names nobody
    with pytest.raises(svc.PulseError):
        svc.remind(kernel, _user(kernel, "USR-3310"), survey["id"])


def test_results_show_how_many_took_part(kernel):
    hr = _user(kernel, "USR-103")
    done = next(s for s in svc.overview(kernel, hr)["all"] if s["show_results"])
    shown = svc.results(kernel, hr, done["id"])
    assert shown["asked"] >= shown["responses"] and 0 < shown["answered_pct"] <= 100
    assert all(q["positive"] + q["negative"] <= 101 for q in shown["questions_results"])


def test_closing_early_keeps_the_answers_and_takes_no_more(kernel):
    hr, survey = _user(kernel, "USR-103"), _open_survey(kernel)
    before = survey["responses"]
    for _ in range(2):
        card = svc.stop(kernel, hr, survey["id"])
    assert not card["open"] and card["responses"] == before
    with pytest.raises(svc.PulseError, match="closed"):
        svc.answer(kernel, _user(kernel, "USR-3310"), survey["id"], {"answers": [3] * len(survey["questions"])})
