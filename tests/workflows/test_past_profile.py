"""The job on a past day: exact after several moves, honest before records begin, and only for those who may see history."""
import pytest

from apps.api.routes import _past_profile as past
from core import org

TANVI = "EMP-2207"


def _move(kernel, **changes):
    place = {**org.placement(kernel, TANVI), **changes}
    kernel.sor.place(TANVI, place, actor="human:USR-113", reason="test move")


def test_each_day_shows_the_job_held_that_day(kernel):
    first, started = org.placement(kernel, TANVI), kernel.clock.today()
    name = lambda d: org.department(kernel, d)["name"]
    others = [d["id"] for d in kernel.store.query("SELECT id FROM org_departments ORDER BY id") if d["id"] != first["department_id"]]
    kernel.clock.advance(10 * 86400)
    _move(kernel, department_id=others[0])
    middle = kernel.clock.today()
    kernel.clock.advance(10 * 86400)
    _move(kernel, department_id=others[1])
    assert [past.job_on(kernel, TANVI, d)["job"]["department"] for d in (started, middle, kernel.clock.today())] == [name(first["department_id"]), name(others[0]), name(others[1])]
    assert [past.job_on(kernel, TANVI, d)["moves_since"] for d in (started, middle, kernel.clock.today())] == [2, 1, 0]


def test_days_we_cannot_answer_for(kernel):
    joined = kernel.sor.person(TANVI)["attrs"]["date_of_joining"]
    for day, why in (("2099-01-01", "earlier day"), ("1990-01-01", "had not joined"), ("soon", "Choose a date")):
        with pytest.raises(past.PastRefused, match=why):
            past.job_on(kernel, TANVI, day)
    assert past.job_on(kernel, TANVI, joined)["records_begin"]         # the demo's records begin after they joined
