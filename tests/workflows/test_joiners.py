"""New joiners: bulk start never starts anyone twice, and a joiner's list is their own."""

import pytest

from apps.api.routes import _joiner_service as svc
from tests.conftest import settle

HR, MEERA, RAHUL = "USR-103", "USR-4821", "USR-3310"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _ready(kernel):
    return [j["person_id"] for j in svc.page(kernel, _user(kernel, HR))["joiners"] if not j["blocked"]]


def _runs(kernel):
    return kernel.store.one("SELECT COUNT(*) AS n FROM workflow_runs WHERE workflow='onboarding'")["n"]


def test_bulk_start_starts_each_person_once(kernel):
    people, before = _ready(kernel)[:3], _runs(kernel)
    assert len(people) >= 2
    first = svc.start(kernel, _user(kernel, HR), people + people[:1])
    assert len(first["started"]) == len(people) and _runs(kernel) == before + len(people)
    settle(kernel)
    again = svc.start(kernel, _user(kernel, HR), people)
    assert again["started"] == [] and all("NJ-G2" in x["why"] for x in again["left_out"]) and _runs(kernel) == before + len(people)


def test_one_bad_record_does_not_stop_the_others(kernel):
    late, fine = _ready(kernel)[:2]
    kernel.sor.update_attrs(late, {"date_of_joining": "2020-01-01"}, "human:test", "test")
    result = svc.start(kernel, _user(kernel, HR), [late, fine, "EMP-3310"])
    assert len(result["started"]) == 1 and len(result["left_out"]) == 2 and "NJ-G3" in result["left_out"][0]["why"]


@pytest.mark.parametrize("user, people, says", [(RAHUL, ["EMP-4821"], "HR starts"), (HR, [], "one and twenty-five"), (HR, [f"X{n}" for n in range(26)], "one and twenty-five")])
def test_starts_that_are_refused(kernel, user, people, says):
    with pytest.raises(svc.JoinerError, match=says):
        svc.start(kernel, _user(kernel, user), people)


def test_a_joiner_answers_only_their_own_list(kernel):
    svc.answer(kernel, _user(kernel, MEERA), "hello", "I like trains.")
    page = svc.answer(kernel, _user(kernel, MEERA), "shirt", "M")
    assert page["mine"]["answers"] | {"hello": "I like trains.", "shirt": "M"} == page["mine"]["answers"] and page["joiners"] == []
    assert "trains" not in str(svc.page(kernel, _user(kernel, RAHUL)))
    assert next(j for j in svc.page(kernel, _user(kernel, HR))["joiners"] if j["person_id"] == "EMP-4821")["answers"]["shirt"] == "M"
    assert not kernel.store.one("SELECT 1 AS x FROM audit WHERE action='joiner.answered' AND inputs LIKE '%trains%'")


@pytest.mark.parametrize("user, task, text, says", [(RAHUL, "hello", "hi", "not started yet"), (MEERA, "salary", "x", "not on your list"), (MEERA, "shirt", "huge", "from the list"),
                                                    (MEERA, "hello", " ", "few words"), (MEERA, "hello", "x" * 301, "NJ-G5")])
def test_answers_that_are_refused(kernel, user, task, text, says):
    with pytest.raises(svc.JoinerError, match=says):
        svc.answer(kernel, _user(kernel, user), task, text)
