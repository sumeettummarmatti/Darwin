"""Journeys: dated tasks for three owners, and private ones a manager can never find out about."""

from datetime import date

import pytest

from apps.api.routes import _journey_service as svc
from core import org


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


ROHAN, RAHUL, TANVI, DEEPA = "USR-111", "USR-3310", "USR-2207", "USR-103"


def _start(kernel, by, person, template, **more):
    svc.start(kernel, _user(kernel, by), {"person_id": person, "template": template, **more})
    return kernel.store.one("SELECT * FROM journeys ORDER BY rowid DESC LIMIT 1")["id"]


def test_each_owner_ticks_only_their_own_tasks(kernel):
    journey = _start(kernel, ROHAN, "EMP-3310", "first_90_days")
    with pytest.raises(svc.JourneyError, match="manager"):
        svc.tick(kernel, _user(kernel, RAHUL), journey, "hello")
    with pytest.raises(svc.JourneyError, match="Only they"):
        svc.tick(kernel, _user(kernel, ROHAN), journey, "setup")
    svc.tick(kernel, _user(kernel, RAHUL), journey, "setup")
    first = kernel.store.one("SELECT done_at FROM journey_tasks WHERE journey_id=? AND task_id='setup'", (journey,))
    svc.tick(kernel, _user(kernel, RAHUL), journey, "setup")
    assert first == kernel.store.one("SELECT done_at FROM journey_tasks WHERE journey_id=? AND task_id='setup'", (journey,))
    assert next(j for j in svc.page(kernel, _user(kernel, ROHAN))["team"] if j["id"] == journey)["done"] == 1


def test_a_private_journey_is_invisible_to_the_manager(kernel):
    journey = _start(kernel, RAHUL, "EMP-3310", "new_parent")
    rohan = _user(kernel, ROHAN)
    before = svc.page(kernel, rohan)
    assert journey not in str([before["team"], before["waiting"]]) and not any(j["template"] == "new_parent" for j in before["team"])
    for move in (lambda: svc.tick(kernel, rohan, journey, "leave"), lambda: svc.stop(kernel, rohan, journey)):
        with pytest.raises(svc.JourneyError) as caught:
            move()
        assert caught.value.status == 404
    with pytest.raises(svc.JourneyError, match="person themselves"):       # the same answer whether or not one is running
        _start(kernel, ROHAN, "EMP-3310", "new_parent")
    assert any(j["id"] == journey for j in svc.page(kernel, _user(kernel, DEEPA))["team"])
    assert not kernel.store.one("SELECT 1 AS x FROM audit WHERE action LIKE 'journey.%' AND inputs LIKE '%new_parent%'")


@pytest.mark.parametrize("by, person, template, more, says", [
    (RAHUL, "EMP-2207", "new_role", {}, "reports to you"), (ROHAN, "EMP-4821", "new_role", {}, "reports to you"), (DEEPA, "EMP-2207", "coming_back", {}, "person themselves"),
    (DEEPA, "EMP-2207", "moon", {}, "from the list"), (DEEPA, "EMP-2207", "new_role", {"start": "2031-01-01"}, "three months"), (DEEPA, "EMP-2207", "new_role", {"start": "soon"}, "start date"),
    (ROHAN, "EMP-3310", "new_role", {}, "already")])
def test_journeys_that_may_not_start(kernel, by, person, template, more, says):
    with pytest.raises(svc.JourneyError, match=says):
        _start(kernel, by, person, template, **more)


def test_no_task_is_due_on_a_day_off_and_late_ones_show(kernel):
    from apps.api.routes import _work_calendar as calendar

    journey = _start(kernel, ROHAN, "EMP-3310", "first_90_days")
    off = calendar.holidays_off(kernel, "EMP-3310")
    assert all(calendar.is_working(kernel, date.fromisoformat(t["due"]), off) for t in kernel.store.query("SELECT due FROM journey_tasks WHERE journey_id=?", (journey,)))
    with kernel.store.tx() as conn:
        conn.execute("UPDATE journey_tasks SET due='2020-01-01' WHERE journey_id=? AND task_id='hello'", (journey,))
    assert next(j for j in svc.page(kernel, _user(kernel, ROHAN))["team"] if j["id"] == journey)["state"] == "late"


def test_stopping_is_for_the_side_that_started_it(kernel):
    journey = _start(kernel, ROHAN, "EMP-3310", "first_90_days")
    with pytest.raises(svc.JourneyError, match="started it"):
        svc.stop(kernel, _user(kernel, RAHUL), journey)
    svc.stop(kernel, _user(kernel, ROHAN), journey)
    with pytest.raises(svc.JourneyError, match="not open"):
        svc.tick(kernel, _user(kernel, RAHUL), journey, "setup")
    assert org.manager_of(kernel, "EMP-3310") == "EMP-2101"


def test_every_task_page_exists_and_every_journey_has_a_kind(kernel):
    import re
    from pathlib import Path
    web = Path(__file__).resolve().parents[2] / "apps" / "web" / "src"
    pages = set(re.findall(r'\{ id: "([^"]+)"', (web / "modules.ts").read_text() + (web / "App.tsx").read_text()))
    tables = kernel.registry.pack("journeys", "2026-12-20").tables
    assert {t["page"] for j in tables["templates"].values() for t in j["tasks"] if t.get("page")} <= pages
    assert set(tables["kinds"]) == set(tables["templates"])
