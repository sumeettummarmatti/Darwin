"""Forms made by HR: the right person approves, the team acts after that, and the answers stay off the history log."""
import pytest

from apps.api.routes import _forms_service as svc
from tests.conftest import settle

RAHUL, ROHAN, DEEPA, KABIR, TANVI = "USR-3310", "USR-111", "USR-103", "USR-109", "USR-2207"
ASK = [{"label": "Which screen do you need?", "kind": "choice", "choices": ["24 inch", "27 inch"], "needed": True}, {"label": "How many?", "kind": "number"}, {"label": "What is it for?", "kind": "long"}]


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _page(kernel, user_id):
    return svc.page(kernel, _user(kernel, user_id))


def _make(kernel, by=DEEPA, **body):
    svc.make(kernel, _user(kernel, by), {"title": "A second screen", "questions": ASK, "approver": "manager", "team": "it_lead", **body})
    return kernel.store.one("SELECT id FROM forms ORDER BY rowid DESC LIMIT 1")["id"]


def _send(kernel, form, answers=("27 inch", "1", "Reading fare tables"), key="k"):
    out = svc.send(kernel, _user(kernel, RAHUL), form, {"answers": list(answers), "idempotency_key": key})
    settle(kernel)
    return out


def _decide(kernel, who, decision="approve"):
    item = next(i for i in kernel.queue.list("open") if (i["action"] or "").startswith("forms."))
    kernel.decide(item["id"], who, decision, context_hash=item["context_hash"], note="Seen")
    settle(kernel)


def test_from_form_to_manager_to_team(kernel):
    seq = kernel.store.one("SELECT MAX(seq) AS n FROM audit")["n"]
    form = _make(kernel)
    for _ in range(3):
        _send(kernel, form)
    assert len(_page(kernel, RAHUL)["mine"]) == 1 and _page(kernel, KABIR)["for_team"] == [] and _page(kernel, TANVI)["to_approve"] == []
    assert _page(kernel, ROHAN)["to_approve"][0]["answers"][0]["answer"] == "27 inch"
    _decide(kernel, ROHAN)
    waiting = _page(kernel, KABIR)["for_team"]
    assert [w["state"] for w in waiting] == ["with_team"]
    svc.finish(kernel, _user(kernel, KABIR), waiting[0]["id"])
    assert _page(kernel, RAHUL)["mine"][0]["state"] == "done"
    assert "fare tables" not in str(kernel.store.query("SELECT * FROM audit WHERE seq > ?", (seq,)))


def test_turned_down_never_reaches_the_team(kernel):
    _send(kernel, _make(kernel))
    _decide(kernel, ROHAN, "reject")
    assert _page(kernel, RAHUL)["mine"][0]["state"] == "turned_down" and _page(kernel, KABIR)["for_team"] == []


def test_a_form_for_hr_is_decided_by_hr(kernel):
    _send(kernel, _make(kernel, approver="hr"))
    assert _page(kernel, ROHAN)["to_approve"] == [] and len(_page(kernel, "USR-101")["to_approve"]) == 1
    _decide(kernel, "USR-101")
    assert [w["state"] for w in _page(kernel, KABIR)["for_team"]] == ["with_team"]


def test_a_form_without_an_approver_goes_straight_to_the_team(kernel):
    _send(kernel, _make(kernel, approver="none"))
    assert [w["state"] for w in _page(kernel, KABIR)["for_team"]] == ["with_team"]
    with pytest.raises(svc.FormError):
        svc.finish(kernel, _user(kernel, TANVI), _page(kernel, KABIR)["for_team"][0]["id"])


@pytest.mark.parametrize("by, change, says", [(RAHUL, {}, "only HR"), (DEEPA, {"questions": []}, "one to twelve"), (DEEPA, {"approver": "ai"}, "who approves"), (DEEPA, {"team": "sales"}, "which team"),
                                              (DEEPA, {"questions": [{"label": "Your bank account number", "kind": "text"}]}, "cannot ask"), (DEEPA, {"questions": [{"label": "Pick", "kind": "choice", "choices": ["One"]}]}, "two choices")])
def test_forms_that_cannot_be_made(kernel, by, change, says):
    with pytest.raises(svc.FormError, match=f"(?i){says}"):
        _make(kernel, by, **change)


@pytest.mark.parametrize("answers, says", [(("", "1", ""), "marked as needed"), (("30 inch", "", ""), "does not fit"), (("24 inch", "lots", ""), "does not fit"), (("24 inch", "", "My manager is bullying me"), "Speak up")])
def test_answers_that_are_refused(kernel, answers, says):
    with pytest.raises(svc.FormError, match=says):
        _send(kernel, _make(kernel), answers)


def test_a_closed_form_takes_no_answers(kernel):
    form = _make(kernel)
    svc.close(kernel, _user(kernel, DEEPA), form)
    with pytest.raises(svc.FormError, match="closed"):
        _send(kernel, form)
