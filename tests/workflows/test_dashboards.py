"""Dashboards: a shared or sent chart never shows a reader more than Reports would, and each copy is sent once."""
from datetime import date

import pytest

from apps.api.routes import _dashboard_service as svc
from apps.api.routes import _reports_service as reports

DEEPA, SAMEER, RAHUL = "USR-103", "USR-114", "USR-3310"
NAME = "Monday people review"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _open(kernel, user_id):
    page = svc.page(kernel, _user(kernel, user_id))
    return svc.page(kernel, _user(kernel, user_id), next(d["id"] for d in page["dashboards"] if d["name"] == NAME))["open"]


def _labels(chart):
    return {b["label"] for b in chart["bars"]}


def test_a_shared_chart_shows_each_reader_their_own_departments(kernel):
    everyone, own = _open(kernel, DEEPA)["charts"][0], _open(kernel, SAMEER)["charts"][0]
    assert _labels(own) < _labels(everyone)
    direct = reports.run(kernel, _user(kernel, SAMEER), {"report": "headcount", "group_by": "department"})
    assert _labels(own) == {r["label"] for r in direct["rows"]}


def test_a_chart_about_another_department_shows_no_number(kernel):
    deepa, other = _user(kernel, DEEPA), _open(kernel, DEEPA)["id"]
    hidden = next(v for v in reports.allowed(kernel, deepa)["values"]["department"] if v not in reports.allowed(kernel, _user(kernel, SAMEER))["values"]["department"])
    svc.change(kernel, deepa, other, {"what": "add", "spec": {"report": "headcount", "group_by": "location", "filters": {"department": [hidden]}}})
    last = _open(kernel, SAMEER)["charts"][-1]
    assert last["bars"] == [] and "do not look after" in last["note"]


def test_a_copy_is_sent_once_with_the_readers_own_access(kernel):
    assert svc.page(kernel, _user(kernel, SAMEER))["received"] == []
    kernel.clock.advance(7 * 86400)
    for _ in range(3):
        svc.page(kernel, _user(kernel, DEEPA))
    got = svc.page(kernel, _user(kernel, SAMEER))["received"]
    assert len(got) == 1 and date.fromisoformat(got[0]["due_on"]).isoweekday() == 1
    assert _labels(got[0]["charts"][0]) < _labels(svc.page(kernel, _user(kernel, DEEPA))["received"][0]["charts"][0])
    kernel.clock.advance(28 * 86400)                                     # four quiet weeks: the latest one only
    assert len(svc.page(kernel, _user(kernel, SAMEER))["received"]) == 2


@pytest.mark.parametrize("today, every, day, due", [("2026-12-20", "week", 1, "2026-12-21"), ("2026-12-21", "week", 1, "2026-12-28"), ("2026-12-20", "month", 5, "2027-01-05"),
                                                     ("2027-01-31", "month", 28, "2027-02-28"), ("2026-12-20", "month", 28, "2026-12-28")])
def test_the_next_day_it_is_due(today, every, day, due):
    assert svc._next(date.fromisoformat(today), every, day) == date.fromisoformat(due)


def test_only_people_who_may_open_reports(kernel):
    with pytest.raises(svc.Refused):
        svc.page(kernel, _user(kernel, RAHUL))
    with pytest.raises(svc.Refused, match="only to people who may"):
        svc.change(kernel, _user(kernel, DEEPA), _open(kernel, DEEPA)["id"], {"what": "send", "every": "week", "day": 1, "people": [RAHUL]})


def test_only_the_maker_changes_it_and_a_deleted_one_stops_sending(kernel):
    mine = _open(kernel, DEEPA)["id"]
    with pytest.raises(svc.Refused, match="not yours"):
        svc.change(kernel, _user(kernel, SAMEER), mine, {"what": "delete"})
    svc.change(kernel, _user(kernel, DEEPA), mine, {"what": "delete"})
    kernel.clock.advance(14 * 86400)
    assert svc.page(kernel, _user(kernel, SAMEER))["received"] == [] and svc.page(kernel, _user(kernel, SAMEER))["dashboards"] == []


def test_the_same_chart_is_added_once(kernel):
    deepa = _user(kernel, DEEPA)
    made = svc.make(kernel, deepa, "Second one")["open"]["id"]
    for _ in range(3):
        shown = svc.change(kernel, deepa, made, {"what": "add", "spec": {"report": "open_approvals"}})["open"]
    assert len(shown["charts"]) == 1


def test_every_ready_made_dashboard_opens_with_the_readers_own_view(kernel):
    everyone, head = _user(kernel, DEEPA), _user(kernel, SAMEER)
    for card in svc.page(kernel, everyone)["ready_made"]:
        shown = svc.page(kernel, everyone, card["id"])["open"]
        assert len(shown["charts"]) == card["charts"] and not any("do not look after" in c["note"] for c in shown["charts"]), card["id"]
    assert _labels(svc.page(kernel, head, "ready:people")["open"]["charts"][0]) <= {"Engineering", "Data"}
    with pytest.raises(reports.ReportError):
        svc.page(kernel, _user(kernel, RAHUL), "ready:people")


def test_the_new_reports_add_up_and_keep_small_groups_and_ticket_words_out(kernel):
    hr = _user(kernel, DEEPA)
    assert reports.run(kernel, hr, {"report": "length_of_service"})["total"]["people"] == reports.run(kernel, hr, {"report": "headcount"})["total"]["people"]
    desk = reports.drill(kernel, hr, {"report": "helpdesk"}, None)
    assert desk["rows"] and not {"title", "text", "name"} & set(desk["rows"][0])
    thanks = reports.run(kernel, hr, {"report": "thanks", "group_by": "department"})
    if any(r["suppressed"] for r in thanks["rows"]):
        assert thanks["total"]["thanks"] == reports.TOO_FEW


def test_the_thanks_report_never_opens_to_people(kernel):
    with pytest.raises(reports.ReportError, match="by group only"):
        reports.drill(kernel, _user(kernel, DEEPA), {"report": "thanks", "group_by": "department"}, "ENG")


def test_pay_reports_are_for_the_payroll_desk(kernel):
    assert reports.run(kernel, _user(kernel, DEEPA), {"report": "pay_months"})
    with pytest.raises(reports.ReportError, match="This report is for"):
        reports.run(kernel, _user(kernel, SAMEER), {"report": "pay_cost", "group_by": "department"})
    assert "pay_cost" not in reports.allowed(kernel, _user(kernel, SAMEER))["reports"]
    assert "ready:pay" not in [c["id"] for c in svc.page(kernel, _user(kernel, SAMEER))["ready_made"]]


def test_a_small_groups_pay_is_hidden_and_so_is_the_total(kernel, monkeypatch):
    monkeypatch.setattr(reports, "_signed_pay", lambda *a: [("2026-11", [{"department": d, "gross": 100, "unpaid_days": 0} for d in ["ENG"] * 6 + ["LEGAL"] * 2])])
    result = reports.run(kernel, _user(kernel, DEEPA), {"report": "pay_cost", "group_by": "department"})
    assert [r["gross"] for r in result["rows"]] == [600, reports.TOO_FEW] and result["total"] is None


def test_hiring_counts_match_the_pipeline(kernel):
    stages, jobs = (reports.run(kernel, _user(kernel, DEEPA), {"report": r}) for r in ("hiring_stages", "applicants"))
    assert stages["total"]["people"] == jobs["total"]["people"] == sum(r["people"] for r in stages["rows"])


def test_attendance_and_goals_show_no_figure_for_a_small_group(kernel):
    hr = _user(kernel, DEEPA)
    for report, figure in (("attendance_hours", "hours"), ("goal_progress", "percent")):
        rows = reports.run(kernel, hr, {"report": report, "group_by": "department"})["rows"]
        assert any(not r.get("suppressed") for r in rows)
        assert all(r[figure] == reports.TOO_FEW if r.get("suppressed") else r["people"] >= 5 for r in rows)
        with pytest.raises(reports.ReportError):
            reports.drill(kernel, hr, {"report": report, "group_by": "department"}, "ENG")


def test_one_persons_attendance_cannot_be_reached_by_filtering(kernel):
    hr = _user(kernel, DEEPA)
    few = reports.run(kernel, hr, {"report": "attendance_days", "filters": {"department": ["OPS"]}})
    assert few["rows"] == [] and few["total"] is None


def test_review_stages_count_every_review_and_no_ratings(kernel):
    stages = reports.run(kernel, _user(kernel, DEEPA), {"report": "review_stages"})
    people = kernel.store.one("SELECT count(DISTINCT subject) n FROM workflow_runs WHERE workflow='performance_review'")["n"]
    assert stages["total"]["people"] == people and [c[0] for c in stages["columns"]] == ["label", "people"]
