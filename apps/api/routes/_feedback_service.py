"""Choosing who gives feedback for a review, and collecting it.

* The employee names colleagues, their manager agrees or removes names, and each colleague writes their own answer.
* The employee sees who was asked and whether they answered. Only the manager reads the words.
* Answers fill in the manager's comments form. The manager still reads and sends them: nothing here moves the review on.
* Words that read like a complaint are refused and the person is pointed to Speak up.
"""
from __future__ import annotations

import threading
from datetime import date
from typing import Any

from apps.api.routes._kernel_record import NotRecorded, record_own
from apps.api.routes._private_words import sounds_private
from apps.api.routes import _second_manager_service as second
from core import org

# state: named (waits for the manager), agreed (the colleague is asked), given, cannot (they have nothing to say),
# removed (by the manager), taken_back (by the employee)
SCHEMA = """CREATE TABLE IF NOT EXISTS feedback_asks (id TEXT PRIMARY KEY, run_id TEXT NOT NULL, about_id TEXT NOT NULL, giver_id TEXT NOT NULL, relation TEXT NOT NULL,
            state TEXT NOT NULL, text TEXT, asked_at TEXT NOT NULL, answered_at TEXT, UNIQUE (run_id, giver_id))"""
_lock = threading.Lock()


class FeedbackError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("feedback", k.clock.today())


def _me(k: Any, user: dict[str, Any]) -> str:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    me = org.person_for_user(k, user)
    if not me:
        raise FeedbackError("Your sign-in has no employee record.", 404)
    return me


def _check(k: Any, user: dict[str, Any], **facts: Any) -> None:
    ruled = k.pdp.evaluate("feedback", facts, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise FeedbackError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).")


def _record(k: Any, user: dict[str, Any], event: str, ask_id: str, since: str = "") -> None:
    """`since` is when the request last changed: a name can be removed and added again, and each time is its own event."""
    try:
        record_own(k, user, event, {"ask": ask_id}, f"{event}:{ask_id}:{since}")
    except NotRecorded as exc:
        raise FeedbackError(str(exc), 409) from None


def _attrs(k: Any, person_id: str) -> dict[str, Any]:
    return (k.sor.person(person_id) or {"attrs": {}})["attrs"]


def _name(k: Any, person_id: str) -> str:
    return k.sor.person(person_id)["display_name"]


def _review(k: Any, person_id: str) -> dict[str, Any] | None:
    """Their latest review, and whether it still takes feedback."""
    row = k.store.one("SELECT id, status FROM workflow_runs WHERE workflow='performance_review' AND subject=? ORDER BY created_at DESC, id DESC LIMIT 1", (person_id,))
    if not row:
        return None
    step = k.orchestrator.steps(row["id"]).get("collect_feedback") or {}
    return {"run_id": row["id"], "open": row["status"] in ("running", "waiting") and step.get("status") not in ("done", "skipped")}


def _asks(k: Any, run_id: str) -> list[dict[str, Any]]:
    return k.store.query("SELECT * FROM feedback_asks WHERE run_id=? AND state NOT IN ('removed', 'taken_back') ORDER BY rowid", (run_id,))


def _relation(k: Any, about_id: str, giver_id: str) -> str:
    """Read from the org chart, so nobody has to describe it."""
    about, giver = _attrs(k, about_id), _attrs(k, giver_id)
    if giver.get("manager_id") == about_id:
        return "report"
    return "peer" if about.get("manager_id") and giver.get("manager_id") == about["manager_id"] else "other"


def _line(k: Any, ask: dict[str, Any], words: bool) -> dict[str, Any]:
    waited = (date.fromisoformat(k.clock.today()) - date.fromisoformat(ask["asked_at"][:10])).days
    late = ask["state"] == "agreed" and _pack(k).evaluate({"waiting_days": waited}).outputs["late"]
    return {"id": ask["id"], "name": _name(k, ask["giver_id"]), "relation": _pack(k).tables["relations"][ask["relation"]], "state": ask["state"], "late": late,
            **({"text": ask["text"], "date": (ask["answered_at"] or "")[:10]} if words else {})}


def _people(k: Any, about_id: str, taken: set[str]) -> list[dict[str, Any]]:
    """Who can still be named. Second managers come first, then people with the same manager."""
    out = {*taken, about_id, _attrs(k, about_id).get("manager_id")}
    guides = second.managers(k, about_id)
    staff = [p for p in k.sor.people("employee") if p["attrs"].get("status") == "active" and p["id"] not in out]
    return [{"id": p["id"], "name": p["display_name"], "title": p["attrs"].get("role_title")}
            for p in sorted(staff, key=lambda p: (p["id"] not in guides, _relation(k, about_id, p["id"]) == "other", p["display_name"]))]


def _sheet(k: Any, person_id: str, words: bool) -> dict[str, Any] | None:
    review = _review(k, person_id)
    if not review:
        return None
    asks = _asks(k, review["run_id"])
    return {"person_id": person_id, "name": _name(k, person_id), "open": review["open"], "asks": [_line(k, a, words) for a in asks],
            "enough": _pack(k).evaluate({"asked": len(asks)}).outputs["enough"], "people": _people(k, person_id, {a["giver_id"] for a in asks}) if review["open"] else []}


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    me = _me(k, user)
    waiting = [a for a in k.store.query("SELECT * FROM feedback_asks WHERE giver_id=? AND state='agreed' ORDER BY rowid", (me,))
               if (r := _review(k, a["about_id"])) and r["run_id"] == a["run_id"] and r["open"]]
    team = [sheet for p in k.sor.people("employee") if p["attrs"].get("manager_id") == me and (sheet := _sheet(k, p["id"], words=True))]
    return {"policy": _pack(k).ref, "limits": _pack(k).tables["limits"], "mine": _sheet(k, me, words=False), "team": team,
            "to_write": [{"id": a["id"], "about": _name(k, a["about_id"]), "relation": a["relation"], "asked_at": a["asked_at"]} for a in waiting]}


def name(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Name a colleague. Named by the employee it waits for the manager; named by the manager it is agreed already."""
    me = _me(k, user)
    about, giver = str(body.get("about") or me), str(body.get("giver") or "")
    with _lock:
        manager = _attrs(k, about).get("manager_id") == me
        review = _review(k, about) if about == me or manager else None
        if not review:
            raise FeedbackError("There is no review like that for you to add people to.", 404)
        person = k.sor.person(giver)
        if not person or person["kind"] != "employee" or person["attrs"].get("status") != "active":
            raise FeedbackError("Choose a colleague who works here.")
        asks = _asks(k, review["run_id"])
        if any(a["giver_id"] == giver for a in asks):
            return page(k, user)                                             # a retry, or a second press
        _check(k, user, open=review["open"], asked=len(asks) + 1, about_self=giver == about, is_manager_of_them=giver == _attrs(k, about).get("manager_id"))
        old = k.store.one("SELECT id, state, asked_at FROM feedback_asks WHERE run_id=? AND giver_id=?", (review["run_id"], giver))
        if old and old["state"] == "removed" and not manager:
            raise FeedbackError("Your manager took that name off. Talk to them, or choose somebody else.", 409)
        ask_id = old["id"] if old else f"FBK-{k.store.one('SELECT COUNT(*) AS n FROM feedback_asks')['n'] + 1}"
        _record(k, user, "feedback.agreed" if manager else "feedback.named", ask_id, old["state"] + old["asked_at"] if old else "")
        with k.store.tx() as conn:
            conn.execute("""INSERT INTO feedback_asks (id, run_id, about_id, giver_id, relation, state, asked_at) VALUES (?,?,?,?,?,?,?)
                            ON CONFLICT (run_id, giver_id) DO UPDATE SET state=excluded.state, asked_at=excluded.asked_at""",
                         (ask_id, review["run_id"], about, giver, _relation(k, about, giver), "agreed" if manager else "named", k.clock.now_iso()))
    return page(k, user)


def answer(k: Any, user: dict[str, Any], ask_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """agree and remove are for the manager; give and cannot are for the colleague who was asked."""
    me, what = _me(k, user), str(body.get("what") or "")
    with _lock:
        ask = k.store.one("SELECT * FROM feedback_asks WHERE id=?", (ask_id,))
        manager = bool(ask) and _attrs(k, ask["about_id"]).get("manager_id") == me
        if not ask or me not in (ask["giver_id"], ask["about_id"]) and not manager or me == ask["giver_id"] and ask["state"] in ("named", "removed", "taken_back") and not manager:
            raise FeedbackError("There is no request like that for you.", 404)
        review = _review(k, ask["about_id"])
        is_open = bool(review and review["open"] and review["run_id"] == ask["run_id"])
        if what in ("agree", "remove"):
            own_name = what == "remove" and me == ask["about_id"] and ask["state"] == "named"         # changing your own mind
            _check(k, user, open=is_open, can_agree=manager or own_name)
            if ask["state"] not in (("named",) if what == "agree" else ("named", "agreed")):
                return page(k, user)
            state, text = ("agreed" if what == "agree" else "taken_back" if own_name else "removed"), None
        elif what in ("give", "cannot") and me == ask["giver_id"]:
            if ask["state"] != "agreed":
                return page(k, user)
            text = str(body.get("text") or "").strip() if what == "give" else None
            if text and sounds_private(k, text):
                raise FeedbackError("This sounds like something to raise in private, so it was not sent. Use Speak up: it goes straight to the right person.", 409)
            _check(k, user, open=is_open, **({"length": len(text)} if text is not None else {}))
            state = "given" if what == "give" else "cannot"
        else:
            raise FeedbackError("You cannot do that with this request.", 403)
        _record(k, user, f"feedback.{state}", ask_id, ask["asked_at"])
        with k.store.tx() as conn:
            now = k.clock.now_iso()
            conn.execute("UPDATE feedback_asks SET state=?, text=?, answered_at=?, asked_at=? WHERE id=?",
                         (state, text, now if state in ("given", "cannot") else None, now if state == "agreed" else ask["asked_at"], ask_id))
    return page(k, user)
