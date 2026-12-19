"""Who gives feedback: the manager agrees, only the manager reads it, and none of it reaches the log or the employee."""
import json

import pytest

from apps.api.routes import _feedback_service as svc

RAHUL, ROHAN, TANVI, KABIR, NIKHIL = "USR-3310", "USR-111", "USR-2207", "USR-109", "USR-112"
WORDS = "Kabir saw Rahul keep the pager quiet through the whole festival week."


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _mine(kernel):
    return svc.page(kernel, _user(kernel, RAHUL))["mine"]


def _kabirs(kernel):
    return next(a for a in _mine(kernel)["asks"] if a["name"].startswith("Kabir"))


def _do(kernel, who, ask, what, **body):
    return svc.answer(kernel, _user(kernel, who), ask["id"], {"what": what, **body})


def test_from_a_name_to_the_managers_page(kernel):
    ask = _kabirs(kernel)
    assert ask["state"] == "named" and svc.page(kernel, _user(kernel, KABIR))["to_write"] == []
    with pytest.raises(svc.FeedbackError):
        _do(kernel, KABIR, ask, "give", text=WORDS)                       # not asked until the manager agrees
    _do(kernel, ROHAN, ask, "agree")
    for _ in range(3):
        _do(kernel, KABIR, ask, "give", text=WORDS)
    team = next(t for t in svc.page(kernel, _user(kernel, ROHAN))["team"] if t["person_id"] == "EMP-3310")
    assert WORDS in [a.get("text") for a in team["asks"]]
    assert kernel.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE event='feedback.given' AND person_id='EMP-1109'")["n"] == 1


def test_the_words_reach_neither_the_employee_nor_the_log(kernel):
    ask = _kabirs(kernel)
    _do(kernel, ROHAN, ask, "agree"), _do(kernel, KABIR, ask, "give", text=WORDS)
    assert _kabirs(kernel)["state"] == "given" and WORDS not in json.dumps(svc.page(kernel, _user(kernel, RAHUL)))
    assert WORDS not in json.dumps([dict(r) for r in kernel.store.query("SELECT * FROM audit")], default=str)


@pytest.mark.parametrize("giver, says", [("EMP-3310", "themselves"), ("EMP-2101", "already writes"), ("EMP-0000", "works here")])
def test_who_cannot_be_named(kernel, giver, says):
    with pytest.raises(svc.FeedbackError, match=says):
        svc.name(kernel, _user(kernel, RAHUL), {"giver": giver})


def test_only_the_manager_agrees_and_a_removed_name_stays_removed(kernel):
    ask = _kabirs(kernel)
    with pytest.raises(svc.FeedbackError, match="(?i)only their manager"):
        _do(kernel, RAHUL, ask, "agree")
    with pytest.raises(svc.FeedbackError, match="no request"):
        _do(kernel, NIKHIL, ask, "agree")
    _do(kernel, ROHAN, ask, "remove")
    with pytest.raises(svc.FeedbackError, match="took that name off"):
        svc.name(kernel, _user(kernel, RAHUL), {"giver": "EMP-1109"})
    svc.name(kernel, _user(kernel, ROHAN), {"about": "EMP-3310", "giver": "EMP-1109"})
    assert _kabirs(kernel)["state"] == "agreed"


def test_you_can_change_your_mind_before_the_manager_agrees(kernel):
    _do(kernel, RAHUL, _kabirs(kernel), "remove")
    assert len(_mine(kernel)["asks"]) == 1
    svc.name(kernel, _user(kernel, RAHUL), {"giver": "EMP-1109"})
    assert _kabirs(kernel)["state"] == "named"


def test_nobody_names_people_for_somebody_elses_review(kernel):
    with pytest.raises(svc.FeedbackError, match="no review"):
        svc.name(kernel, _user(kernel, TANVI), {"about": "EMP-3310", "giver": "EMP-1109"})


def test_a_complaint_is_sent_to_speak_up_instead(kernel):
    ask = _kabirs(kernel)
    _do(kernel, ROHAN, ask, "agree")
    with pytest.raises(svc.FeedbackError, match="Speak up"):
        _do(kernel, KABIR, ask, "give", text="He keeps harassing me and will not stop when I ask him to")


def test_a_closed_review_takes_no_more_feedback(kernel):
    ask = _kabirs(kernel)
    _do(kernel, ROHAN, ask, "agree")
    item = next(i for i in kernel.queue.list("open") if i["step_id"] == "collect_feedback" and i["packet"].get("subject_id") == "EMP-3310")
    kernel.decide(item["id"], ROHAN, "submit", context_hash=item["context_hash"], values={"comments": [{"id": "c1", "author": "Tanvi", "date": kernel.clock.today(), "text": "Clear notes"}]})
    assert svc.page(kernel, _user(kernel, KABIR))["to_write"] == []
    with pytest.raises(svc.FeedbackError, match="closed"):
        _do(kernel, KABIR, ask, "give", text=WORDS)


def test_the_manager_and_the_employee_each_see_their_own_task(kernel, monkeypatch):
    """Both are open at the same time. The manager used to wait for the self review before the comments form showed."""
    from apps.api.routes import performance

    monkeypatch.setattr(performance, "kernel", lambda: kernel)
    seen = {who: next(r for r in performance.overview(_user(kernel, who))["reviews"] if r["person_id"] == "EMP-3310")["task"]["task"] for who in (RAHUL, ROHAN)}
    assert seen == {RAHUL: "self_review", ROHAN: "feedback"}
