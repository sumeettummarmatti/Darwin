"""Succession: named by people with a reason, invisible to the person named and to the one who holds the role."""

import pytest

from apps.api.routes import _succession_service as svc
from core import org

DEEPA, ROHAN, RAHUL = "USR-103", "USR-111", "USR-3310"
OK = {"person_id": "EMP-2207", "ready": "now", "reason": "Led the move"}


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def test_neither_the_holder_nor_the_named_person_can_see_it(kernel):
    svc.name(kernel, _user(kernel, DEEPA), "EMP-2101", OK)
    for who in (ROHAN, RAHUL, "USR-2207"):
        page = svc.page(kernel, _user(kernel, who))
        assert "EMP-2101" not in [r["holder_id"] for r in page["roles"]]
        with pytest.raises(svc.SuccessionError):
            svc.name(kernel, _user(kernel, who), "EMP-2101", OK)
    assert svc.page(kernel, _user(kernel, RAHUL)) | {"policy": 0, "ready": 0} == {"policy": 0, "ready": 0, "roles": [], "people": []}
    assert not kernel.store.one("SELECT 1 AS x FROM audit WHERE action='succession.changed' AND inputs LIKE '%EMP-2207%'")


def test_a_leader_plans_for_the_leaders_below(kernel):
    boss = org.manager_of(kernel, "EMP-2101")
    user = next((u for u in kernel.users() if org.person_for_user(kernel, u) == boss), None)
    assert user and [r for r in svc.name(kernel, user, "EMP-2101", OK)["roles"] if r["holder_id"] == "EMP-2101"][0]["state"] == "covered"


@pytest.mark.parametrize("change, says", [({"reason": " "}, "SU-G4"), ({"ready": "soon"}, "SU-G1"), ({"person_id": "EMP-2101"}, "SU-G2"), ({"person_id": "EMP-1103"}, "SU-G3"), ({"person_id": "nobody"}, "work here")])
def test_names_that_are_refused(kernel, change, says):
    with pytest.raises(svc.SuccessionError, match=says):
        svc.name(kernel, _user(kernel, DEEPA), "EMP-2101", {**OK, **change})


def test_naming_twice_changes_the_line_and_removing_takes_it_off(kernel):
    deepa = _user(kernel, DEEPA)
    for ready in ("later", "now"):
        page = svc.name(kernel, deepa, "EMP-2101", {**OK, "ready": ready})
    line = [n for r in page["roles"] if r["holder_id"] == "EMP-2101" for n in r["named"] if n["person_id"] == "EMP-2207"]
    assert len(line) == 1 and line[0]["ready"] == "now"
    assert "EMP-2207" not in str([r["named"] for r in svc.name(kernel, deepa, "EMP-2101", {"person_id": "EMP-2207", "remove": True})["roles"]])


def test_people_named_can_be_set_side_by_side_without_a_score(kernel):
    deepa = _user(kernel, DEEPA)
    for person in ("EMP-3310", "EMP-2207"):
        svc.name(kernel, deepa, "EMP-2101", {**OK, "person_id": person})
    named = next(r for r in svc.page(kernel, deepa)["roles"] if r["holder_id"] == "EMP-2101")["named"]
    both = [n for n in named if n["person_id"] in ("EMP-3310", "EMP-2207")]
    assert len(both) == 2 and all(n["years_here"] > 0 and n["grade"] and "leads" in n for n in both)
    assert not any("score" in n or "rank" in n for n in both)
