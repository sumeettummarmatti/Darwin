"""HR letters: facts from the record only, the same letter once a day, and a code that proves it without showing it."""

import pytest

from apps.api.routes import _letter_service as svc


def _user(kernel, user_id="USR-3310"):
    return next(u for u in kernel.users() if u["id"] == user_id)


def test_a_letter_repeats_the_record_and_pay_only_when_asked_for(kernel):
    for letter in ("employment", "salary", "address"):
        page = svc.make(kernel, _user(kernel), letter)
    text = {m["letter"]: m["text"] for m in page["mine"]}
    assert "Rahul Menon" in text["employment"] and "{" not in "".join(text.values()) and "None" not in "".join(text.values())
    assert "₹92,000" in text["salary"] and "₹" not in text["employment"] + text["address"]
    assert svc.page(kernel, _user(kernel, "USR-2207"))["mine"] == []


def test_asking_twice_gives_the_same_letter(kernel):
    first = svc.make(kernel, _user(kernel), "employment")["mine"]
    assert svc.make(kernel, _user(kernel), "employment")["mine"] == first


def test_the_code_confirms_a_letter_without_showing_it(kernel):
    letter = svc.make(kernel, _user(kernel), "salary")["mine"][0]
    seen = svc.check(kernel, letter["code"].lower())
    assert seen["fingerprint"] == letter["fingerprint"] and "Rahul" not in str(seen) and "92,000" not in str(seen)
    with pytest.raises(svc.LetterError, match="did not issue"):
        svc.check(kernel, "0000000000")


@pytest.mark.parametrize("user, letter, says", [("USR-4821", "employment", "LT-G2"), ("USR-3310", "praise", "LT-G1")])
def test_letters_that_are_refused(kernel, user, letter, says):
    with pytest.raises(svc.LetterError, match=says):
        svc.make(kernel, _user(kernel, user), letter)


def test_rupees_are_grouped_the_indian_way():
    assert [svc._rupees(n) for n in (500, 92000, 140000, 12345678)] == ["₹500", "₹92,000", "₹1,40,000", "₹1,23,45,678"]
