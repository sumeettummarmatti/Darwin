"""Keys for other systems: totals only, shown once, limited, and dead the moment they are switched off."""
import pytest

from apps.api.routes import _outside_service as svc

DEEPA, PRIYA = "USR-103", "USR-101"
WANTS = {"name": "Office planning tool", "reads": ["people_by_department"], "days": 30}


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _key(kernel, **changes):
    return svc.make(kernel, _user(kernel, DEEPA), {**WANTS, **changes})["new_key"]


def test_a_key_reads_totals_without_names_or_small_groups(kernel):
    result = svc.read(kernel, _key(kernel), "people_by_department")
    assert result["groups"] and all(set(g) == {"group", "people"} and g["people"] >= 5 for g in result["groups"])


def test_small_groups_are_joined_until_nobody_can_be_picked_out():
    rows = [{"label": "A", "people": 30}, {"label": "B", "people": 6}, {"label": "C", "people": 2}]
    assert svc._join_small(rows, 5) == [{"group": "A", "people": 30}, {"group": "Smaller groups together", "people": 8}]
    assert svc._join_small([{"label": "C", "people": 2}], 5) == []


def test_the_key_itself_is_never_kept_or_shown_again(kernel):
    key = _key(kernel)
    svc.read(kernel, key, "people_by_department")
    assert key not in str(svc.page(kernel, _user(kernel, DEEPA)))
    assert key not in str(kernel.store.query("SELECT * FROM outside_keys")) and key not in str(kernel.store.query("SELECT * FROM audit"))


def test_a_key_reads_only_what_it_was_given(kernel):
    with pytest.raises(svc.OutsideError, match="not given") as refused:
        svc.read(kernel, _key(kernel), "people_by_office")
    assert refused.value.status == 403 and svc.page(kernel, _user(kernel, DEEPA))["keys"][0]["refused"] == 1


@pytest.mark.parametrize("key", [None, "", "hra_guess"])
def test_a_wrong_key_gets_nothing(kernel, key):
    with pytest.raises(svc.OutsideError, match="does not work") as refused:
        svc.read(kernel, key, "people_by_department")
    assert refused.value.status == 401


def test_a_key_stops_when_switched_off_and_when_it_runs_out(kernel):
    key = _key(kernel)
    svc.switch_off(kernel, _user(kernel, DEEPA), "KEY-1")
    with pytest.raises(svc.OutsideError, match="does not work"):
        svc.read(kernel, key, "people_by_department")
    key = _key(kernel, days=1)
    kernel.clock.advance(2 * 86400)
    with pytest.raises(svc.OutsideError, match="does not work"):
        svc.read(kernel, key, "people_by_department")


def test_a_key_dies_with_its_makers_role(kernel, monkeypatch):
    key, users = _key(kernel), kernel.users()
    monkeypatch.setattr(kernel, "users", lambda: [{**u, "roles": ["employee"]} if u["id"] == DEEPA else u for u in users])
    with pytest.raises(svc.OutsideError, match="no longer share"):
        svc.read(kernel, key, "people_by_department")


def test_too_many_calls_in_an_hour_are_refused_until_the_hour_passes(kernel):
    key = _key(kernel)
    for _ in range(60):
        svc.read(kernel, key, "people_by_department")
    with pytest.raises(svc.OutsideError, match="too often") as refused:
        svc.read(kernel, key, "people_by_department")
    assert refused.value.status == 429
    kernel.clock.advance(3700)
    assert svc.read(kernel, key, "people_by_department")


@pytest.mark.parametrize("who, change, says", [(PRIYA, {}, "only the HR head"), (DEEPA, {"reads": ["pay"]}, "cannot be shared"), (DEEPA, {"days": 400}, "ninety days"), (DEEPA, {"name": " "}, "which system")])
def test_keys_that_are_refused(kernel, who, change, says):
    with pytest.raises(svc.OutsideError, match=f"(?i){says}"):
        svc.make(kernel, _user(kernel, who), {**WANTS, **change})


def test_pressing_make_twice_gives_one_key(kernel):
    _key(kernel)
    with pytest.raises(svc.OutsideError, match="already has a key"):
        _key(kernel)
    assert len(svc.page(kernel, _user(kernel, DEEPA))["keys"]) == 1
