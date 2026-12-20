"""Stories: the reports read out in plain sentences, one question at a time, with the numbers beside them.

Every figure comes from `_reports_service.run`, so a story shows a person exactly what their reports would: the same
scope, and nothing for groups too small to show. The sentences are written by code. No model is called.
"""
from __future__ import annotations

from typing import Any

from apps.api.routes import _reports_service as reports
from core.audit import AuditEntry

PINS = "CREATE TABLE IF NOT EXISTS story_pins (user_id TEXT NOT NULL, card_id TEXT NOT NULL, PRIMARY KEY (user_id, card_id))"


def _are(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _card(card_id: str, question: str, answer: str, result: dict[str, Any], rows: list[dict[str, Any]], measure: str, unit: str = "") -> dict[str, Any]:
    return {"id": card_id, "question": question, "answer": answer, "unit": unit, "spec": result["spec"], "note": result["note"],
            "bars": [{"label": r["label"], "value": r[measure]} for r in rows if r.get(measure) is not None]}


def _people(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    cards = []
    for dim, question in (("department", "Where do people work?"), ("location", "Which offices are they in?")):
        result = reports.run(k, user, {"report": "headcount", "group_by": dim})
        rows, total = sorted(result["rows"], key=lambda r: -r["people"]), result["total"]["people"]
        if total:
            share = round(100 * rows[0]["people"] / total)
            cards.append(_card(f"people.{dim}", question, f"{_are(total, 'person works', 'people work')} here. {rows[0]['label']} is the largest group, with {rows[0]['people']} ({share}%).", result, rows, "people"))
    moves = reports.run(k, user, {"report": "movements"})
    came, left = moves["total"]["joiners"], moves["total"]["leavers"]
    change = "about the same size" if came == left else f"{abs(came - left)} {'larger' if came > left else 'smaller'}"
    cards.append(_card("people.change", "Are we growing?", f"{_are(came, 'person', 'people')} joined this year and {left} left, so we are {change}.", moves,
                       [{**r, "net": r["joiners"] - r["leavers"]} for r in moves["rows"]], "net"))
    return cards


def _leaving(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    cards = []
    for dim, question in (("department", "Which departments lose the most people?"), ("location", "Does it differ by office?"), ("grade", "Does it differ by grade?")):
        result = reports.run(k, user, {"report": "attrition", "group_by": dim})
        rows = sorted((r for r in result["rows"] if not r.get("suppressed") and r.get("attrition_pct") is not None), key=lambda r: -r["attrition_pct"])
        overall = result["total"].get("attrition_pct")
        if rows and overall is not None:
            cards.append(_card(f"leaving.{dim}", question, f"{overall}% of people have left this year. The highest share is in {rows[0]['label']}, at {rows[0]['attrition_pct']}% ({rows[0]['leavers']} of {rows[0]['at_start']}).",
                               result, rows, "attrition_pct", "%"))
    return cards


def _waiting(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    cards, result = [], reports.run(k, user, {"report": "open_approvals"})
    if result["total"]["waiting"]:
        most = max(result["rows"], key=lambda r: r["waiting"])
        cards.append(_card("waiting.age", "How long have decisions been waiting?", f"{_are(result['total']['waiting'], 'decision is', 'decisions are')} open. Most common wait: {most['label'].lower()} ({most['waiting']}).", result, result["rows"], "waiting"))
    exits = reports.run(k, user, {"report": "exit_fnf"})
    if exits.get("headline", {}).get("signed"):
        head = exits["headline"]
        cards.append(_card("waiting.exits", "Do leavers get their final pay on time?", f"{head['on_time_pct']}% of the {head['signed']} signed settlements were on time. The target is {head['target_days']} days.", exits, exits["rows"], "cases"))
    return cards


STORIES = [("people", "Our people", _people, {"headcount", "movements"}), ("leaving", "Who is leaving", _leaving, {"attrition"}),
           ("waiting", "What is waiting", _waiting, {"open_approvals", "exit_fnf"})]


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    reports.require_view(k, user)
    with k.store.tx() as conn:
        conn.execute(PINS)
    mine = set(reports.allowed(k, user)["reports"])
    stories = [{"id": sid, "title": title, "cards": build(k, user)} for sid, title, build, needs in STORIES if needs <= mine]
    pins = {r["card_id"] for r in k.store.query("SELECT card_id FROM story_pins WHERE user_id=?", (user["id"],))}
    return {"stories": [s for s in stories if s["cards"]], "pins": sorted(pins & {c["id"] for s in stories for c in s["cards"]})}


def pin(k: Any, user: dict[str, Any], card_id: str, on: bool) -> dict[str, Any]:
    if card_id not in {c["id"] for s in page(k, user)["stories"] for c in s["cards"]}:
        raise reports.ReportError("That card is not in your stories.", 404)
    with k.store.tx() as conn:
        conn.execute("INSERT OR IGNORE INTO story_pins VALUES (?,?)" if on else "DELETE FROM story_pins WHERE user_id=? AND card_id=?", (user["id"], card_id))
    k.audit.append(AuditEntry(actor=k.principal(user["id"]).label, action="story.pinned" if on else "story.unpinned", kind="step", outcome="ok", inputs={"card": card_id}))
    return page(k, user)
