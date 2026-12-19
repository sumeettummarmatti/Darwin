"""Company policies: the right people are asked, a signature is for one exact text, and a change asks again."""
import pytest

from apps.api.routes import _handbook_service as svc

RAHUL, MEERA, DEEPA, ROHAN = "USR-3310", "USR-4821", "USR-103", "USR-111"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _page(kernel, user_id):
    return {p["title"]: p for p in svc.page(kernel, _user(kernel, user_id))["policies"]}


def _sign(kernel, user_id, policy, **body):
    return svc.sign(kernel, _user(kernel, user_id), policy["id"], {"read_to_end": True, "fingerprint": policy["fingerprint"], **body})


def test_joiners_get_their_own_policy_and_staff_do_not(kernel):
    assert "Before your first day" in _page(kernel, MEERA) and "Before your first day" not in _page(kernel, RAHUL)


def test_signing_needs_reading_and_counts_once(kernel):
    policy = _page(kernel, RAHUL)["Respect at work"]
    with pytest.raises(svc.HandbookError, match="read|Read"):
        _sign(kernel, RAHUL, policy, read_to_end=False)
    for _ in range(3):
        _sign(kernel, RAHUL, policy)
    assert not _page(kernel, RAHUL)["Respect at work"]["must_sign"]
    assert kernel.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE event='handbook.signed' AND person_id='EMP-3310'")["n"] == 1


def test_a_changed_policy_is_signed_again(kernel):
    old = _page(kernel, RAHUL)["Respect at work"]
    _sign(kernel, RAHUL, old)
    svc.publish(kernel, _user(kernel, DEEPA), {"id": old["id"], "title": old["title"], "audience": "everyone", "text": old["text"] + "\n\nManagers pass on what they hear the same day."})
    new = _page(kernel, RAHUL)["Respect at work"]
    assert new["must_sign"] and new["version"] == 2
    with pytest.raises(svc.HandbookError, match="has changed"):
        _sign(kernel, RAHUL, old)


def test_only_hr_publishes_and_sees_who_is_missing(kernel):
    with pytest.raises(svc.HandbookError, match="Only HR"):
        svc.publish(kernel, _user(kernel, ROHAN), {"title": "My own rule", "audience": "everyone", "text": "x" * 100})
    assert "missing" not in _page(kernel, RAHUL)["Respect at work"]
    missing = _page(kernel, DEEPA)["Respect at work"]["missing"]
    assert "Rahul Menon" in missing and "Rohan Das" not in missing
