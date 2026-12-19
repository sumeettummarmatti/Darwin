"""Stories: sentences built by code from the same figures as Reports, with the same limits on who sees what."""
import pytest

from apps.api.routes import _reports_service as reports
from apps.api.routes import _stories_service as svc


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _cards(page):
    return {c["id"]: c for s in page["stories"] for c in s["cards"]}


def test_the_sentence_uses_the_report_figures(kernel):
    deepa = _user(kernel, "USR-103")
    total = reports.run(kernel, deepa, {"report": "headcount", "group_by": "department"})["total"]["people"]
    card = _cards(svc.page(kernel, deepa))["people.department"]
    assert card["answer"].startswith(f"{total} people work here") and sum(b["value"] for b in card["bars"]) == total


def test_groups_too_small_to_show_are_left_out(kernel):
    deepa = _user(kernel, "USR-103")
    small = {r["label"] for d in ("department", "location", "grade") for r in reports.run(kernel, deepa, {"report": "attrition", "group_by": d})["rows"] if r.get("suppressed")}
    shown = {b["label"] for cid, c in _cards(svc.page(kernel, deepa)).items() if cid.startswith("leaving") for b in c["bars"]}
    assert small and not small & shown


def test_pins_belong_to_one_person(kernel):
    deepa = _user(kernel, "USR-103")
    assert svc.pin(kernel, deepa, "people.change", True)["pins"] == ["people.change"]
    assert svc.page(kernel, _user(kernel, "USR-104"))["pins"] == []
    assert svc.pin(kernel, deepa, "people.change", False)["pins"] == []
    with pytest.raises(reports.ReportError):
        svc.pin(kernel, deepa, "made.up", True)


def test_an_employee_has_no_stories(kernel):
    with pytest.raises(reports.ReportError):
        svc.page(kernel, _user(kernel, "USR-3310"))


def test_no_model_is_called(kernel):
    before = kernel.store.one("SELECT COUNT(*) AS n FROM model_calls")["n"]
    svc.page(kernel, _user(kernel, "USR-103"))
    assert kernel.store.one("SELECT COUNT(*) AS n FROM model_calls")["n"] == before
