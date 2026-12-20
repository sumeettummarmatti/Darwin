"""Awards: points follow from thanks and awards, HR chooses winners fairly, and a retry never spends points twice."""
import pathlib

import pytest

from apps.api.routes import _awards_service as svc
from apps.api.routes import _together_service as together

RAHUL, TANVI, ROHAN, DEEPA, PRIYA = "USR-3310", "USR-2207", "USR-111", "USR-103", "USR-101"
WHY = "Stayed until the booking feed was back for every customer"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _mine(kernel, user_id):
    return svc.page(kernel, _user(kernel, user_id))["mine"]


def _nominate(kernel, by=ROHAN, person="EMP-5042", award="traveller", reason=WHY):
    svc.nominate(kernel, _user(kernel, by), {"person_id": person, "award": award, "reason": reason})
    return kernel.store.one("SELECT id FROM award_nominations ORDER BY rowid DESC LIMIT 1")["id"]


def test_a_thanks_adds_points_and_a_badge_and_taking_it_down_removes_them(kernel):
    before = _mine(kernel, TANVI)["balance"]
    together.post(kernel, _user(kernel, ROHAN), {"kind": "thanks", "to": "EMP-2207", "value": "taught", "text": "Thank you", "idempotency_key": "a"})
    assert _mine(kernel, TANVI)["balance"] == before + 10 and "Taught me something" in [b["label"] for b in _mine(kernel, TANVI)["badges"]]
    post = kernel.store.one("SELECT id FROM feed_posts ORDER BY rowid DESC LIMIT 1")["id"]
    together.respond(kernel, _user(kernel, ROHAN), post, {"what": "remove"})
    assert _mine(kernel, TANVI)["balance"] == before


def test_hr_chooses_one_winner_and_not_their_own_nominee(kernel):
    own, other = _nominate(kernel, by=DEEPA), _nominate(kernel, person="EMP-2207")
    for who, which, says in ((ROHAN, other, "only HR"), (DEEPA, own, "someone else")):
        with pytest.raises(svc.AwardError, match=f"(?i){says}"):
            svc.choose(kernel, _user(kernel, who), which)
    before = _mine(kernel, TANVI)["balance"]
    for _ in range(2):
        svc.choose(kernel, _user(kernel, DEEPA), other)
    assert _mine(kernel, TANVI)["balance"] == before + 200
    with pytest.raises(svc.AwardError, match="already has a winner"):
        svc.choose(kernel, _user(kernel, PRIYA), own)


@pytest.mark.parametrize("body, says", [({"person": "EMP-2101"}, "yourself"), ({"person": "nobody"}, "colleague"), ({"award": "best"}, "choose an award"), ({"reason": "Nice"}, "what they did"),
                                        ({"reason": "They helped me while my manager was bullying me"}, "leave out")])
def test_nominations_that_are_refused(kernel, body, says):
    with pytest.raises(svc.AwardError, match=f"(?i){says}"):
        _nominate(kernel, **body)


def test_a_gift_spends_points_once_and_never_more_than_there_are(kernel):
    svc.choose(kernel, _user(kernel, DEEPA), _nominate(kernel, person="EMP-2207"))
    before = _mine(kernel, TANVI)["balance"]
    for _ in range(3):
        svc.ask_for_gift(kernel, _user(kernel, TANVI), {"gift": "book", "idempotency_key": "one"})
    assert _mine(kernel, TANVI)["balance"] == before - 100
    with pytest.raises(svc.AwardError, match="enough points"):
        svc.ask_for_gift(kernel, _user(kernel, TANVI), {"gift": "lunch", "idempotency_key": "two"})


def test_the_words_stay_off_the_log_and_out_of_pay_and_performance(kernel):
    seq = kernel.store.one("SELECT MAX(seq) AS n FROM audit")["n"]
    _nominate(kernel)
    assert "booking feed" not in str(kernel.store.query("SELECT * FROM audit WHERE seq > ?", (seq,)))
    files = [f for folder in ("apps", "core", "skills") for f in pathlib.Path(folder).rglob("*.py")]
    assert {f.name for f in files if "award_nominations" in f.read_text()} == {"_awards_service.py", "_own_records.py"}


def test_the_quarters_thanks_are_counted_for_giver_and_receiver(kernel):
    before = svc.page(kernel, _user(kernel, RAHUL))
    def count(page, side, name): return next((r["count"] for r in page[side] if r["name"] == name), 0)
    for key, to in (("a", "EMP-2207"), ("b", "EMP-3310")):
        together.post(kernel, _user(kernel, ROHAN), {"kind": "thanks", "to": to, "value": "taught", "text": "Thank you", "idempotency_key": key})
    after, rohan = svc.page(kernel, _user(kernel, RAHUL)), _user(kernel, ROHAN)["name"]
    assert count(after, "gave_most", rohan) == count(before, "gave_most", rohan) + 2
    assert after["activity"][0]["by"] == rohan and after["mine"]["earned"] - after["mine"]["used"] == after["mine"]["balance"]
