"""Tickets: the right team answers, nobody else can see one, and a private matter never becomes a ticket."""

import pytest

from apps.api.routes import _ticket_service as svc


def _user(kernel, user_id="USR-3310"):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _raise(kernel, key="k", **changes):
    svc.open_ticket(kernel, _user(kernel), {"topic": "it", "title": "VPN", "text": "It will not connect.", "idempotency_key": key, **changes})
    return svc.page(kernel, _user(kernel))["mine"][0]


def test_the_owning_team_answers_and_the_person_scores_it(kernel):
    ticket = _raise(kernel)
    with pytest.raises(svc.TicketError):
        svc.move(kernel, _user(kernel, "USR-112"), ticket["id"], {"move": "take"})                  # Admin does not own IT tickets
    svc.move(kernel, _user(kernel, "USR-109"), ticket["id"], {"move": "take"})
    with pytest.raises(svc.TicketError, match="reply first"):
        svc.move(kernel, _user(kernel, "USR-109"), ticket["id"], {"move": "close"})
    svc.move(kernel, _user(kernel, "USR-109"), ticket["id"], {"move": "close", "text": "Reset. Try now."})
    for score, ok in ((9, False), (4, True)):
        if ok:
            svc.move(kernel, _user(kernel), ticket["id"], {"move": "score", "score": score})
        else:
            with pytest.raises(svc.TicketError, match="one and five"):
                svc.move(kernel, _user(kernel), ticket["id"], {"move": "score", "score": score})
    mine = svc.page(kernel, _user(kernel))["mine"][0]
    assert mine["state"] == "closed" and mine["score"] == 4 and mine["taken_by"] == "Kabir Singh"


@pytest.mark.parametrize("text", ["I was harassed by a colleague", "My manager has been bullying me"])
def test_a_private_matter_is_never_saved_as_a_ticket(kernel, text):
    before = kernel.store.one("SELECT COUNT(*) AS n FROM tickets")["n"]
    with pytest.raises(svc.TicketError, match="Speak up") as caught:
        _raise(kernel, text=text)
    assert caught.value.private and kernel.store.one("SELECT COUNT(*) AS n FROM tickets")["n"] == before
    assert not kernel.store.one("SELECT 1 AS x FROM ticket_messages WHERE text LIKE ?", (f"%{text}%",))


def test_colleagues_cannot_see_it_and_the_log_holds_no_text(kernel):
    ticket = _raise(kernel)
    assert ticket["id"] not in str(svc.page(kernel, _user(kernel, "USR-2207")))
    with pytest.raises(svc.TicketError) as caught:
        svc.move(kernel, _user(kernel, "USR-2207"), ticket["id"], {"move": "reply", "text": "hi"})
    assert caught.value.status == 404 and not kernel.store.one("SELECT 1 AS x FROM audit WHERE inputs LIKE '%will not connect%'")


def test_sending_twice_makes_one_and_bad_topics_are_refused(kernel):
    first = _raise(kernel)
    assert _raise(kernel)["id"] == first["id"]
    with pytest.raises(svc.TicketError, match="TK-G1"):
        _raise(kernel, key="other", topic="weather")


def test_an_old_ticket_cannot_be_reopened(kernel):
    ticket = _raise(kernel)
    svc.move(kernel, _user(kernel, "USR-109"), ticket["id"], {"move": "close", "text": "Done."})
    with kernel.store.tx() as conn:
        conn.execute("UPDATE tickets SET closed_at='2020-01-01T00:00:00+00:00' WHERE id=?", (ticket["id"],))
    with pytest.raises(svc.TicketError, match="TK-G2"):
        svc.move(kernel, _user(kernel), ticket["id"], {"move": "reopen"})


def test_the_chat_drafts_a_ticket_and_saves_nothing(kernel):
    from core.intents import handle
    import apps.api.routes.chat_answers_daily  # noqa: F401  (registers the answers)

    before = len(svc.page(kernel, _user(kernel))["mine"])
    said = handle(kernel, "USR-3310", "My laptop is not working. The screen is black.")
    assert said["draft_ticket"]["topic"] == "it" and said["draft_ticket"]["title"] == "My laptop is not working"
    assert len(svc.page(kernel, _user(kernel))["mine"]) == before
    assert "draft_ticket" not in handle(kernel, "USR-3310", "Where are my tickets?")


def test_a_private_matter_never_becomes_a_draft(kernel):
    from core.intents import handle
    import apps.api.routes.chat_answers_daily  # noqa: F401
    said = handle(kernel, "USR-3310", "Raise a ticket, I was harassed by a colleague", anonymous=False)
    assert "draft_ticket" not in said and said["queue_id"]


def _pdf(name="error.pdf"):
    import base64
    return {"name": name, "kind": "application/pdf", "data": base64.b64encode(b"%PDF-1.4 the error").decode()}


def test_a_file_is_for_the_person_and_the_team_only(kernel):
    ticket = _raise(kernel, file=_pdf())
    sent = ticket["messages"][0]
    assert sent["file_name"] == "error.pdf"
    for who in ("USR-3310", "USR-109"):
        assert svc.file(kernel, _user(kernel, who), ticket["id"], sent["file_id"])[2] == b"%PDF-1.4 the error"
    for who in ("USR-112", "USR-2207"):
        with pytest.raises(svc.TicketError, match="no file like that"):
            svc.file(kernel, _user(kernel, who), ticket["id"], sent["file_id"])
    svc.move(kernel, _user(kernel, "USR-109"), ticket["id"], {"move": "reply", "text": "Follow this.", "file": _pdf("steps.pdf")})
    assert svc.page(kernel, _user(kernel))["mine"][0]["messages"][1]["file_name"] == "steps.pdf"


def test_a_file_that_is_not_what_it_says_stops_the_ticket(kernel):
    before = kernel.store.one("SELECT COUNT(*) AS n FROM tickets")["n"]
    with pytest.raises(svc.TicketError):
        _raise(kernel, file={**_pdf(), "kind": "image/png"})
    assert kernel.store.one("SELECT COUNT(*) AS n FROM tickets")["n"] == before
