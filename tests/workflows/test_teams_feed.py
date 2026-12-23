"""The Teams window outside the chat: news about the person's own requests, and a conversation that never keeps private words."""
import json

from apps.api.routes import _teams_feed as feeds
from apps.api.routes import _teams_service as teams

RAHUL, ROHAN = "USR-3310", "USR-111"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _say(kernel, text):
    reply = teams.handle_activity(kernel, teams.preview_activity(_user(kernel, RAHUL), text, activity_id=text))
    return feeds.remember(kernel, _user(kernel, RAHUL), text, reply["text"])


def _finish(kernel, workflow, decision):
    """A request of Rahul's that Rohan decided, as the records would show it."""
    now = kernel.clock.now_iso()
    with kernel.store.tx() as conn:
        def add(table, **row):
            needed = [r for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
            for r in needed:
                if r["notnull"] and r["dflt_value"] is None and r["name"] not in row:
                    row[r["name"]] = 0 if "INT" in r["type"].upper() or "REAL" in r["type"].upper() else "{}"
            conn.execute(f"INSERT INTO {table} ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
        add("workflow_runs", id=f"RUN-{workflow}", workflow=workflow, version=1, subject="EMP-3310", created_at=now, closed_at=now,
            status="completed" if decision == "approve" else "rejected")
        add("human_queue", id=f"Q-{workflow}", run_id=f"RUN-{workflow}", status="decided", created_at=now)
        add("receipts", id=f"R-{workflow}", queue_id=f"Q-{workflow}", approver=json.dumps({"id": ROHAN, "name": "Rohan Das"}), decision=decision, decided_at=now)


def test_the_person_hears_back_in_teams_and_only_about_their_own_request(kernel):
    _finish(kernel, "leave", "approve")
    _finish(kernel, "expense_claim", "reject")
    news = [a["text"] for a in feeds.feed(kernel, _user(kernel, RAHUL))["activity"] if a["kind"] == "decided"]
    assert sorted(news) == ["Your expense claim was turned down by Rohan Das.", "Your leave request was approved by Rohan Das."]
    assert not [a for a in feeds.feed(kernel, _user(kernel, "USR-2207"))["activity"] if a["kind"] == "decided"]


def test_hard_news_is_never_a_pop_up(kernel):
    for workflow in ("pip", "performance_review", "exit"):
        _finish(kernel, workflow, "approve")
    assert not [a for a in feeds.feed(kernel, _user(kernel, RAHUL))["activity"] if a["kind"] == "decided"]


def test_opening_activity_clears_the_count(kernel):
    _finish(kernel, "leave", "approve")
    assert feeds.feed(kernel, _user(kernel, RAHUL))["unread"] >= 1
    kernel.clock.advance(60)
    feeds.mark_seen(kernel, _user(kernel, RAHUL))
    assert feeds.feed(kernel, _user(kernel, RAHUL))["unread"] == 0


def test_the_conversation_is_kept_but_a_complaint_never_is(kernel):
    assert _say(kernel, "How many casual leaves do I have?")
    for private in ("my manager keeps harassing me", "my boss shouts and insults me daily"):
        assert not _say(kernel, private)
    history = feeds.feed(kernel, _user(kernel, RAHUL))["history"]
    assert [h["said"] for h in history] == ["How many casual leaves do I have?", feeds.NOT_KEPT, feeds.NOT_KEPT]
    assert "insults" not in str(kernel.store.query("SELECT * FROM teams_chat")) and history[1]["reply"] == ""
    assert not feeds.feed(kernel, _user(kernel, ROHAN))["history"]
    feeds.forget(kernel, _user(kernel, RAHUL))
    assert not feeds.feed(kernel, _user(kernel, RAHUL))["history"]
