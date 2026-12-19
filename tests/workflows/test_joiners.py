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


CONTACT = {"answers": {"name": "Asha Iyer", "relation": "Parent", "phone": "+91 90000 00001"}}
LICENCE = {"answers": {"which": "Driving licence"}, "file": {"name": "licence.png", "kind": "image/png", "data": "iVBORw0KGgo="}}


def _send(kernel, section, body):
    return svc.save_section(kernel, _user(kernel, MEERA), section, body)["mine"]["sections"][section]


def _joiner(kernel, user_id):
    return next(j for j in svc.page(kernel, _user(kernel, user_id))["joiners"] if j["person_id"] == "EMP-4821")


def test_hr_checks_a_section_and_a_change_is_checked_again(kernel):
    sent, hr = _send(kernel, "emergency", CONTACT), _user(kernel, HR)
    svc.check_section(kernel, hr, "EMP-4821", "emergency", {"right": True, "at": sent["at"]})
    assert _joiner(kernel, HR)["sections"]["emergency"]["state"] == "checked"
    kernel.clock.advance(60)
    assert _send(kernel, "emergency", {"answers": {**CONTACT["answers"], "name": "Ravi Iyer"}})["state"] == "sent"
    with pytest.raises(svc.JoinerError, match="changed this"):
        svc.check_section(kernel, hr, "EMP-4821", "emergency", {"right": True, "at": sent["at"]})


def test_a_section_sent_back_counts_as_still_to_do(kernel):
    sent, before, hr = _send(kernel, "emergency", CONTACT), _joiner(kernel, HR)["left"], _user(kernel, HR)
    with pytest.raises(svc.JoinerError, match="what needs to change"):
        svc.check_section(kernel, hr, "EMP-4821", "emergency", {"right": False, "at": sent["at"]})
    svc.check_section(kernel, hr, "EMP-4821", "emergency", {"right": False, "note": "Add a second number", "at": sent["at"]})
    assert _joiner(kernel, HR)["left"] == before + 1


def test_the_manager_and_the_log_never_see_the_details(kernel):
    from core import org
    _send(kernel, "emergency", CONTACT), _send(kernel, "identity", LICENCE)
    boss = org.manager_of(kernel, "EMP-4821")
    manager = next((u for u in kernel.users() if org.person_for_user(kernel, u) == boss), None)
    assert manager, "the demo joiner's manager can sign in"
    if not set(manager["roles"]) & {"hr_head", "hr_ops", "hr_business_partner"}:
        assert "Asha" not in str(svc.page(kernel, manager)) and "licence.png" not in str(svc.page(kernel, manager))
    for user_id in (manager["id"], RAHUL):
        with pytest.raises(svc.JoinerError):
            svc.document(kernel, _user(kernel, user_id), "EMP-4821")
    assert svc.document(kernel, _user(kernel, HR), "EMP-4821")[2].startswith(b"\x89PNG")
    log = str([dict(r) for r in kernel.store.query("SELECT * FROM audit WHERE action LIKE 'joiner.%'")])
    assert "section_sent" in log and "Asha" not in log and "90000" not in log


@pytest.mark.parametrize("section, body, says", [
    ("emergency", {"answers": {"name": "Asha"}}, "every box"), ("emergency", {"answers": {**CONTACT["answers"], "phone": "12345"}}, "ten digits"),
    ("education", {"answers": {"level": "School", "place": "Pune", "year": "soon"}}, "check the year|Check the year"), ("identity", {"answers": {"which": "Passport"}}, "every box"),
    ("identity", {**LICENCE, "file": {**LICENCE["file"], "kind": "application/pdf"}}, "not what its name says"), ("emergency", {"skip": True}, "every box")])
def test_sections_that_are_refused(kernel, section, body, says):
    with pytest.raises(svc.JoinerError, match=says):
        _send(kernel, section, body)


def test_a_first_job_can_be_said_in_one_press(kernel):
    assert _send(kernel, "last_job", {"skip": True})["answers"] == {"skipped": "This is my first job"}


def test_one_reminder_in_three_days(kernel):
    svc.remind(kernel, _user(kernel, HR), "EMP-4821")
    assert svc.page(kernel, _user(kernel, MEERA))["mine"]["reminded"]["by_name"]
    with pytest.raises(svc.JoinerError, match="last three days"):
        svc.remind(kernel, _user(kernel, HR), "EMP-4821")
    with pytest.raises(svc.JoinerError, match="HR sends"):
        svc.remind(kernel, _user(kernel, RAHUL), "EMP-4821")
