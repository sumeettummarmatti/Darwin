"""The feed and thanks: limits hold, votes stay secret, complaints never go public, and thanks never reach a rating."""

import pathlib

import pytest

from apps.api.routes import _together_service as svc

RAHUL, TANVI, ROHAN, DEEPA = "USR-3310", "USR-2207", "USR-111", "USR-103"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _post(kernel, by=RAHUL, key="k", **body):
    svc.post(kernel, _user(kernel, by), {"kind": "post", "text": "Hello all", "idempotency_key": key, **body})
    return kernel.store.one("SELECT * FROM feed_posts ORDER BY rowid DESC LIMIT 1")["id"]


def _thank(kernel, to, key, by=RAHUL, **body):
    return _post(kernel, by, key, kind="thanks", to=to, **{"value": "helped", "text": "Thank you", **body})


def _see(kernel, user_id, post_id):
    return next((p for p in svc.page(kernel, _user(kernel, user_id))["posts"] if p["id"] == post_id), None)


def test_five_thanks_a_month_and_two_to_one_person(kernel):
    _thank(kernel, "EMP-2207", "1"), _thank(kernel, "EMP-2207", "2")
    with pytest.raises(svc.TogetherError, match="twice"):
        _thank(kernel, "EMP-2207", "3")
    for n, to in enumerate(("EMP-2101", "EMP-1102", "EMP-1103")):
        _thank(kernel, to, f"x{n}")
    with pytest.raises(svc.TogetherError, match="five thanks"):
        _thank(kernel, "EMP-1109", "last")
    assert svc.page(kernel, _user(kernel, RAHUL))["thanks_left"] == 0
    assert len(svc.page(kernel, _user(kernel, TANVI))["received"]) == 2


@pytest.mark.parametrize("body, says", [
    ({"kind": "thanks", "to": "EMP-3310", "value": "helped"}, "thank yourself"), ({"kind": "thanks", "to": "EMP-2207", "value": "boss"}, "TG-G7"), ({"kind": "thanks", "to": "nobody", "value": "helped"}, "colleague"),
    ({"kind": "news"}, "only HR"), ({"kind": "poll", "choices": ["Yes", "Yes"]}, "two to five"), ({"kind": "event", "date": "2020-01-01"}, "not passed"), ({"kind": "event"}, "not passed"),
    ({"text": " "}, "write something"), ({"text": "My manager has been bullying me"}, "Speak up"), ({"kind": "advert"}, "TG-G1")])
def test_posts_that_are_refused(kernel, body, says):
    with pytest.raises(svc.TogetherError, match=f"(?i){says}"):
        _post(kernel, **body)


def test_votes_are_counted_once_and_never_named(kernel):
    poll = _post(kernel, ROHAN, kind="poll", choices=["Tea", "Coffee"])
    for choice in ("Tea", "Coffee"):
        svc.respond(kernel, _user(kernel, RAHUL), poll, {"what": "vote", "choice": choice})
    seen = _see(kernel, ROHAN, poll)
    assert seen["votes"] == 1 and seen["result_hidden"] and seen["choices"][0]["votes"] is None
    for voter in (TANVI, DEEPA):
        svc.respond(kernel, _user(kernel, voter), poll, {"what": "vote", "choice": "Tea"})
    assert [c["votes"] for c in _see(kernel, ROHAN, poll)["choices"]] == [3, 0] and RAHUL not in str(_see(kernel, ROHAN, poll))


def test_department_posts_stay_inside_and_only_the_author_or_hr_removes(kernel):
    inside = _post(kernel, only_department=True)
    outsider = next(u["id"] for u in kernel.users() if (svc._department(kernel, u) or {}).get("id") not in (None, svc._department(kernel, _user(kernel, RAHUL))["id"]) and u["id"] != DEEPA)
    assert _see(kernel, RAHUL, inside) and _see(kernel, outsider, inside) is None
    with pytest.raises(svc.TogetherError):
        svc.respond(kernel, _user(kernel, outsider), inside, {"what": "like"})
    public = _post(kernel, key="public")
    with pytest.raises(svc.TogetherError):
        svc.respond(kernel, _user(kernel, ROHAN), public, {"what": "remove"})
    svc.respond(kernel, _user(kernel, DEEPA), public, {"what": "remove"})
    assert _see(kernel, RAHUL, public) is None


def test_sending_twice_posts_once_and_the_log_holds_no_text(kernel):
    first = _post(kernel, text="A very particular sentence")
    assert _post(kernel, text="A very particular sentence") == first
    for _ in range(2):
        svc.respond(kernel, _user(kernel, TANVI), first, {"what": "comment", "text": "Agreed", "idempotency_key": "c1"})
    assert len(_see(kernel, RAHUL, first)["comments"]) == 1
    assert not kernel.store.one("SELECT 1 AS x FROM audit WHERE inputs LIKE '%particular sentence%'")


def test_nothing_that_rates_or_pays_people_reads_the_feed():
    root = pathlib.Path(__file__).parents[2]
    files = [*root.glob("core/**/*.py"), *root.glob("skills/**/*.py"), *(root / "apps/api/routes").glob("*.py")]
    readers = {f.name for f in files if "feed_posts" in f.read_text()}
    # The second one only hands a person their own posts when they ask what is held about them.
    # The third counts thanks received, for badges and points on the Awards page.
    # The fourth counts thanks by department for the Recognition dashboard, and never says who was thanked.
    assert readers == {"_together_service.py", "_own_records.py", "_awards_service.py", "_reports_service.py"}


def _group(kernel, by=RAHUL, name="Book swap"):
    return next(g for g in svc.start_group(kernel, _user(kernel, by), {"name": name, "about": "Bring one, take one"})["groups"] if g["name"] == name)["id"]


def test_a_groups_posts_reach_its_members_only(kernel):
    group = _group(kernel)
    assert _group(kernel) == group                                        # a retry starts one group
    post = _post(kernel, group=group)
    assert _see(kernel, RAHUL, post) and not _see(kernel, TANVI, post) and not _see(kernel, DEEPA, post)
    with pytest.raises(svc.TogetherError, match="(?i)join the group"):
        _post(kernel, TANVI, "t", group=group)
    svc.join_or_leave(kernel, _user(kernel, TANVI), group, True)
    assert _see(kernel, TANVI, post)
    with pytest.raises(svc.TogetherError, match="already a group"):
        _group(kernel, TANVI, "book SWAP")


def _photo(hidden=b""):
    import base64
    segment = b"\xff\xe1" + (len(hidden) + 2).to_bytes(2, "big") + hidden if hidden else b""
    return {"name": "lunch.jpg", "kind": "image/jpeg", "data": base64.b64encode(b"\xff\xd8" + segment + b"\xff\xda\x00\x02picture\xff\xd9").decode()}


def test_a_photo_loses_its_hidden_place_and_follows_the_post(kernel):
    post = _post(kernel, group=_group(kernel), photo=_photo(b"Exif GPS 12.97 77.59"), photo_says="Lunch on the terrace")
    body = svc.photo(kernel, _user(kernel, RAHUL), post)[2]
    assert b"GPS" not in body and b"picture" in body
    with pytest.raises(svc.TogetherError, match="no photo"):
        svc.photo(kernel, _user(kernel, TANVI), post)
    svc.respond(kernel, _user(kernel, RAHUL), post, {"what": "remove"})
    with pytest.raises(svc.TogetherError, match="no photo"):
        svc.photo(kernel, _user(kernel, RAHUL), post)


def test_a_photo_needs_a_description_and_must_be_a_picture(kernel):
    with pytest.raises(svc.TogetherError, match="what the photo shows"):
        _post(kernel, photo=_photo())
    with pytest.raises(svc.TogetherError, match="PNG or JPEG"):
        _post(kernel, photo={**_photo(), "kind": "application/pdf"}, photo_says="A file")


def test_saving_a_post_is_private_and_switches_off_again(kernel):
    post = _post(kernel)
    def seen(user): return next(p for p in svc.page(kernel, _user(kernel, user))["posts"] if p["id"] == post)
    svc.respond(kernel, _user(kernel, TANVI), post, {"what": "save"})
    assert seen(TANVI)["saved"] and not seen(RAHUL)["saved"]
    assert not seen(TANVI)["touched"] and seen(RAHUL)["touched"]           # saving is not activity; writing it is
    svc.respond(kernel, _user(kernel, TANVI), post, {"what": "save"})
    assert not seen(TANVI)["saved"]
    svc.respond(kernel, _user(kernel, TANVI), post, {"what": "comment", "text": "Good idea", "idempotency_key": "c1"})
    assert seen(TANVI)["touched"]


def test_every_starter_is_a_kind_of_post_people_can_make(kernel):
    page = svc.page(kernel, _user(kernel, RAHUL))
    assert page["starters"] and all(s["kind"] in page["kinds"] and s["text"] for s in page["starters"].values())


def test_hr_pins_a_post_to_the_top_and_nobody_else_can(kernel):
    first, _ = _post(kernel), _post(kernel, key="k2")
    with pytest.raises(svc.TogetherError, match="cannot do that"):
        svc.respond(kernel, _user(kernel, RAHUL), first, {"what": "pin"})
    assert svc.respond(kernel, _user(kernel, DEEPA), first, {"what": "pin"})["posts"][0]["id"] == first


def test_a_report_reaches_hr_as_a_count_and_takes_nothing_down(kernel):
    post = _post(kernel)
    def seen(user): return next(p for p in svc.page(kernel, _user(kernel, user))["posts"] if p["id"] == post)
    with pytest.raises(svc.TogetherError, match="cannot do that"):
        svc.respond(kernel, _user(kernel, RAHUL), post, {"what": "report", "reason": "unkind"})        # not your own
    for _ in range(3):
        svc.respond(kernel, _user(kernel, TANVI), post, {"what": "report", "reason": "unkind"})
    assert seen(DEEPA)["reports"] == ["Unkind or offensive"] and seen(RAHUL)["reports"] == []             # the author is not told
    assert "Tanvi" not in str(seen(DEEPA))
    svc.respond(kernel, _user(kernel, DEEPA), post, {"what": "keep"})
    assert seen(DEEPA)["reports"] == []


def test_following_is_switched_on_and_off_and_shows_only_to_the_follower(kernel):
    post = _post(kernel)
    def followed(user): return next(p for p in svc.page(kernel, _user(kernel, user))["posts"] if p["id"] == post)["followed"]
    svc.respond(kernel, _user(kernel, TANVI), post, {"what": "follow"})
    assert followed(TANVI) and not followed(RAHUL)
    svc.respond(kernel, _user(kernel, TANVI), post, {"what": "follow"})
    assert not followed(TANVI)


def test_a_scheduled_post_waits_for_its_day(kernel):
    from datetime import date, timedelta
    day = date.fromisoformat(kernel.clock.today()) + timedelta(days=2)
    post = _post(kernel, goes_out=day.isoformat())
    def seen(user): return post in [p["id"] for p in svc.page(kernel, _user(kernel, user))["posts"]]
    assert seen(RAHUL) and not seen(TANVI) and not seen(DEEPA)
    kernel.clock.advance(2 * 86400)
    assert seen(TANVI)
    with pytest.raises(svc.TogetherError, match="later day"):
        _post(kernel, key="k2", goes_out=kernel.clock.today())
