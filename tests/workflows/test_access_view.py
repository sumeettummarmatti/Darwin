"""Who can see what: it shows what the rules decide, and only HR may look."""
from apps.api import auth
from apps.api.routes.access_view import view


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def test_it_shows_exactly_what_the_guard_decides(kernel, monkeypatch):
    monkeypatch.setattr(auth, "_kernel", lambda: kernel)
    people = {p["id"]: p for p in view(kernel, _user(kernel, "USR-103"))["people"]}
    assert len(people) == len(kernel.users())
    assert people["USR-103"]["full_access"] and all(a["allowed"] for a in people["USR-103"]["pages"].values())
    rahul = people["USR-3310"]
    assert rahul["pages"]["chat"]["allowed"] and not rahul["pages"]["audit"]["allowed"]
    assert rahul["pages"]["audit"] == auth.page_access(_user(kernel, "USR-3310"), "audit")


def test_only_hr_may_look(kernel):
    assert view(kernel, _user(kernel, "USR-3310")) is None and view(kernel, _user(kernel, "USR-109")) is None
