"""Teams bot: the secret is checked, unlinked users are turned away politely, answers match the web chat,
nothing is ever approved from Teams, a redelivered activity runs once, and cards only ever link out."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

SECRET = "test-teams-secret"
RAHUL = {"id": "29:demo-rahul-menon", "aadObjectId": "00000000-0000-4000-8000-000000003310", "name": "Rahul Menon"}
KABIR = {"id": "29:demo-kabir-singh", "aadObjectId": "00000000-0000-4000-8000-000000000109", "name": "Kabir Singh"}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    monkeypatch.setenv("SETU_WORKER", "0")
    monkeypatch.setenv("SETU_TEAMS_SECRET", SECRET)
    from apps.api import server
    server.holder.kernel = None
    with TestClient(server.app) as client:
        yield client, server
    if server.holder.kernel:
        server.holder.kernel.store.close()
    server.holder.kernel = None


def _login(client, user_id):
    assert client.post("/api/auth/login", json={"user_id": user_id, "password": "demo1234"}).status_code == 200


def _activity(sender, text, activity_id="act-1", conversation="conv-1"):
    return {"type": "message", "id": activity_id, "channelId": "msteams", "serviceUrl": "https://smba.example/",
            "conversation": {"id": conversation}, "from": sender, "recipient": {"id": "28:hr-autopilot", "name": "HR Autopilot"},
            "text": text}


def _send(client, activity, secret=SECRET):
    headers = {"Authorization": f"Bearer {secret}"} if secret else {}
    return client.post("/api/teams/messages", json=activity, headers=headers)


def _card_actions(reply):
    cards = [a["content"] for a in reply.get("attachments") or []]
    return [action for card in cards for action in card.get("actions", [])]


# ── the secret ──────────────────────────────────────────────────────────────────

def test_missing_or_wrong_secret_is_refused(api, monkeypatch):
    client, _ = api
    assert _send(client, _activity(RAHUL, "hi"), secret=None).status_code == 401
    assert _send(client, _activity(RAHUL, "hi"), secret="guess").status_code == 401
    assert client.post("/api/teams/messages?key=guess", json=_activity(RAHUL, "hi")).status_code == 401
    assert client.post(f"/api/teams/messages?key={SECRET}", json=_activity(RAHUL, "hi")).status_code == 200
    monkeypatch.delenv("SETU_TEAMS_SECRET")
    refused = _send(client, _activity(RAHUL, "hi"))
    assert refused.status_code == 503 and "not configured" in refused.json()["error"]


# ── who is talking ──────────────────────────────────────────────────────────────

def test_unknown_teams_user_gets_a_not_linked_reply_and_nothing_runs(api):
    client, server = api
    k = server.K()
    runs_before = k.store.one("SELECT COUNT(*) AS n FROM workflow_runs")["n"]
    stranger = {"id": "29:someone-else", "aadObjectId": "11111111-0000-4000-8000-000000000000", "name": "Visitor"}
    r = _send(client, _activity(stranger, "How many casual leaves do I have?"))
    assert r.status_code == 200
    reply = r.json()
    assert reply["type"] == "message" and "isn't linked" in reply["text"]
    assert reply["recipient"] == stranger and reply["replyToId"] == "act-1"
    assert k.store.one("SELECT COUNT(*) AS n FROM workflow_runs")["n"] == runs_before


# ── same answer as the web chat ─────────────────────────────────────────────────

def test_leave_balance_in_teams_matches_the_web_chat(api):
    client, _ = api
    _login(client, "USR-3310")
    web = client.post("/api/intent", json={"text": "How many casual leaves do I have?"}).json()
    teams = _send(client, _activity(RAHUL, "<at>HR Autopilot</at> How many casual leaves do I have?")).json()
    assert web["reply"] and teams["text"] == web["reply"]
    card = teams["attachments"][0]["content"]          # the reply cites its source, so it carries a card
    assert card["type"] == "AdaptiveCard" and card["body"][1]["text"] == web["reply"]


def test_channel_is_recorded_as_teams_in_the_history_log(api):
    client, server = api
    _send(client, _activity(RAHUL, "How many casual leaves do I have?"))
    rows = [e for e in server.K().audit.recent(200) if e["action"] == "intent.received"]
    assert any(e["inputs"].get("channel") == "teams" for e in rows)


# ── nothing is decided in Teams ─────────────────────────────────────────────────

def test_approve_my_leave_is_explained_not_approved(api):
    client, server = api
    k = server.K()
    open_before = len(k.queue.list("open"))
    receipts_before = k.store.one("SELECT COUNT(*) AS n FROM receipts")["n"]
    runs_before = k.store.one("SELECT COUNT(*) AS n FROM workflow_runs")["n"]
    for sender in (RAHUL, KABIR):
        reply = _send(client, _activity(sender, "approve my leave", activity_id=f"a-{sender['id']}")).json()
        assert "can't approve" in reply["text"] and "nothing has been changed" in reply["text"]
        assert all(a["type"] == "Action.OpenUrl" for a in _card_actions(reply))
    assert len(k.queue.list("open")) == open_before
    assert k.store.one("SELECT COUNT(*) AS n FROM receipts")["n"] == receipts_before
    assert k.store.one("SELECT COUNT(*) AS n FROM workflow_runs")["n"] == runs_before
    refusals = [e for e in k.audit.recent(200) if e["action"] == "teams.decision_refused"]
    assert len(refusals) == 2 and all("TM-003" in e["rule_ids"] for e in refusals)


def test_it_clearance_card_links_to_the_web_app_and_cannot_approve(api):
    client, server = api
    k = server.K()
    item = next((i for i in k.queue.list("open") if i["action"] == "exit.clearance_it"), None)
    if item is None:
        item = k.queue.create(kind="reserved", action="exit.clearance_it", approver_roles=["it_lead"],
                              title="IT clearance", question="Has the leaver returned the laptop and had access removed?",
                              packet={"summary": "synthetic test item"})
    _login(client, "USR-109")
    body = client.get("/api/teams/cards/USR-109").json()
    assert body["linked"] is True
    mine = next(c for c in body["cards"] if c["queue_id"] == item["id"])
    actions = mine["card"]["actions"]
    assert actions == [{"type": "Action.OpenUrl", "title": "Open in HR Autopilot", "url": actions[0]["url"]}]
    assert actions[0]["url"].endswith("/#/exit-tasks")
    text = json.dumps(mine["card"]).lower()
    assert "action.submit" not in text and "can't approve from teams" in text
    assert "synthetic test item" not in text and "computed" not in text      # the packet stays in HR Autopilot


def test_cards_are_private_to_the_person_unless_hr(api):
    client, _ = api
    _login(client, "USR-3310")
    assert client.get("/api/teams/cards/USR-109").status_code == 403
    assert client.get("/api/teams/cards/USR-3310").status_code == 200
    _login(client, "USR-103")
    assert client.get("/api/teams/cards/USR-109").status_code == 200


# ── retries ─────────────────────────────────────────────────────────────────────

def test_redelivered_activity_books_leave_once(api):
    client, server = api
    k = server.K()
    text = "Book 1 day of casual leave on 2026-12-29"
    replies = [_send(client, _activity(RAHUL, text, activity_id="same-activity")).json() for _ in range(5)]
    assert all(r == replies[0] for r in replies)
    # A user who retypes it with a new activity id is still booked once: the workflow's own key holds.
    again = _send(client, _activity(RAHUL, text, activity_id="typed-again")).json()
    assert "already" in again["text"] or again["text"] == replies[0]["text"]
    booked = k.store.one("SELECT COUNT(*) AS n FROM outbox WHERE idem_key LIKE 'leave:EMP-3310:casual:2026-12-29%' AND status='done'")
    assert booked["n"] == 1


# ── preview screen path ─────────────────────────────────────────────────────────

def test_preview_chats_as_the_signed_in_person(api):
    client, _ = api
    _login(client, "USR-3310")
    out = client.post("/api/teams/preview", json={"text": "approve my leave"}).json()
    assert out["activity"]["from"]["aadObjectId"] == RAHUL["aadObjectId"]
    assert "can't approve" in out["reply"]["text"]
    _login(client, "USR-114")                  # every account is linked to Teams now
    out = client.post("/api/teams/preview", json={"text": "hi"}).json()
    assert "isn't linked" not in out["reply"]["text"] and out["activity"]["from"]["name"] == "Sameer Kapoor"


def test_an_agent_acting_for_a_teams_user_cannot_decide_the_clearance(api):
    """The bot is an agent on the user's behalf; the kernel refuses it a person-only decision outright."""
    from core.queue import QueueError
    from core.types import Principal

    _, server = api
    k = server.K()
    item = next((i for i in k.queue.list("open") if i["action"] == "exit.clearance_it"), None) or k.queue.create(
        kind="reserved", action="exit.clearance_it", approver_roles=["it_lead"], title="IT clearance",
        question="Has the leaver returned the laptop and had access removed?", packet={"summary": "synthetic"})
    bot = Principal(id="agent:teams@v1", kind="agent", on_behalf_of=k.principal("USR-109"))
    with pytest.raises(QueueError):
        k.queue.decide(item["id"], bot, "approve", context_hash_seen=item["context_hash"])
    assert k.queue.get(item["id"])["status"] == "open"


# ── cards that collect details ──────────────────────────────────────────────────

def _card(client, text):
    return client.post("/api/teams/card", json={"text": text}).json()["card"]


def test_a_sentence_opens_a_filled_in_leave_card_and_books_nothing(api):
    client, server = api
    _login(client, "USR-3310")
    runs = len(server.holder.kernel.store.query("SELECT id FROM workflow_runs"))
    card = _card(client, "I need 2 days of leave from 2026-12-24")
    # 25 December is a holiday and then comes a weekend, so the second working day is the 28th.
    assert card == {"kind": "leave", "values": {"leave_type": "casual", "start": "2026-12-24", "end": "2026-12-28"}}
    assert len(server.holder.kernel.store.query("SELECT id FROM workflow_runs")) == runs


@pytest.mark.parametrize("text", ["show me the menu, my manager is harassing me", "I want to resign", "approve my leave", "Can I take leave during my notice?"])
def test_a_complaint_a_resignation_a_decision_or_a_question_opens_no_card(api, text):
    client, _ = api
    _login(client, "USR-3310")
    assert _card(client, text) is None


def test_the_history_keeps_the_offer_but_never_the_words(api):
    client, server = api
    _login(client, "USR-3310")
    assert _card(client, "recognise a colleague called Zebedee")["kind"] == "thanks"
    rows = [dict(r) for r in server.holder.kernel.store.query("SELECT * FROM audit WHERE action='teams.card_offered'")]
    assert rows and "Zebedee" not in json.dumps(rows, default=str)
