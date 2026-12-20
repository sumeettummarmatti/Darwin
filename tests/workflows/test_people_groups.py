"""Groups of people: made by HR from safe facts only, never small enough to pick somebody out, and usable for a survey."""
import pytest

from apps.api.routes import _people_groups_service as svc
from apps.api.routes import _pulse_service as pulse
from core import org


def _user(k, user_id):
    return next(u for u in k.users() if u["id"] == user_id)


ENGINEERS = {"name": "All engineers", "made_from": {"department": ["ENG"]}}


def test_a_group_is_made_once_and_follows_the_org(kernel):
    hr = _user(kernel, "USR-103")
    for _ in range(3):
        page = svc.make(kernel, hr, ENGINEERS)
    group = next(g for g in page["groups"] if g["name"] == "All engineers")
    assert len(page["groups"]) == 1 and group["people"] == len(svc.members(kernel, {"department": ["ENG"]})) >= 8
    with pytest.raises(svc.GroupError, match="already a group"):
        svc.make(kernel, hr, {"name": "all ENGINEERS", "made_from": {"department": ["SALES"]}})


def test_small_groups_and_private_facts_are_refused(kernel):
    hr = _user(kernel, "USR-103")
    assert svc.count(kernel, hr, {"made_from": {"department": ["LEGAL"]}})["people"] is None
    with pytest.raises(svc.GroupError, match="at least eight"):
        svc.make(kernel, hr, {"name": "Just legal", "made_from": {"department": ["LEGAL"]}})
    with pytest.raises(svc.GroupError, match="at least one"):
        svc.make(kernel, hr, {"name": "By age", "made_from": {"gender": ["F"], "age": ["50"]}})


def test_only_hr_makes_groups(kernel):
    for who in ("USR-3310", "USR-102", "USR-104"):
        with pytest.raises(svc.GroupError, match="made by HR"):
            svc.page(kernel, _user(kernel, who))


def test_a_survey_for_a_group_reaches_only_the_people_in_it(kernel):
    hr = _user(kernel, "USR-103")
    group = next(g for g in svc.make(kernel, hr, ENGINEERS)["groups"] if g["name"] == "All engineers")
    card = pulse.create(kernel, hr, {"title": "Engineers", "audience_kind": "group", "audience_id": group["id"], "questions": ["Is the build fast enough?"]})
    assert card["audience"] == "All engineers"
    assert card["id"] in [s["id"] for s in pulse.overview(kernel, _user(kernel, "USR-3310"))["for_me"]]
    outsider = next(u for u in kernel.users() if (p := org.person_for_user(kernel, u)) and p not in svc.members(kernel, {"department": ["ENG"]}))
    with pytest.raises(pulse.PulseError, match="another group"):
        pulse.answer(kernel, outsider, card["id"], {"answers": [5]})
