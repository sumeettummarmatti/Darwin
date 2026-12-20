"""Pulse surveys: short surveys for one department or legal entity, answered once, shown only in groups of k_min.

* Survey size, the 1–5 scale, how often a group may be surveyed, k_min and who may run surveys: policies/pulse.v1.yaml.
* Answers are stored with no link to the person and no date (`pulse_responses`, random key, no row order).
  A separate one-way mark (`pulse_taken`: a hash of survey + person) records only THAT someone answered, so nobody
  answers twice and a retried "Send" records one response. The two tables share nothing that joins them.
* Open comments lose names and contact details before they are stored, and are grouped into themes by the same
  small model as Speak up (workflow `feedback_theme`). HR sees theme counts, never a comment.

The leading underscore keeps the route loader from treating this file as a route module.
"""
from __future__ import annotations

import hashlib
import secrets
import threading
from collections import Counter
from datetime import date, timedelta
from typing import Any

from apps.api.routes import _people_groups_service as people_groups
from apps.api.routes import _grievance_service as grievance
from core import org
from core.audit import AuditEntry
from core.db import dumps, loads
from core.types import ProposedAction

PACK = "pulse"
SCHEMA = [
    """CREATE TABLE IF NOT EXISTS pulse_surveys (
        id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, title TEXT NOT NULL, audience_kind TEXT NOT NULL,
        audience_id TEXT NOT NULL, questions TEXT NOT NULL, comment_prompt TEXT NOT NULL, frequency TEXT NOT NULL,
        opens_on TEXT NOT NULL, closes_on TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        summary TEXT, summary_comments INTEGER NOT NULL DEFAULT 0, summary_run TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS pulse_responses (
        id TEXT PRIMARY KEY, survey_id TEXT NOT NULL, answers TEXT NOT NULL, comment TEXT
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS pulse_taken (
        mark TEXT PRIMARY KEY, survey_id TEXT NOT NULL
    ) WITHOUT ROWID""",
    "CREATE TABLE IF NOT EXISTS pulse_stopped (survey_id TEXT PRIMARY KEY, by_name TEXT NOT NULL, at TEXT NOT NULL)",
]
_lock = threading.Lock()


class PulseError(Exception):
    def __init__(self, message: str, status: int = 400, why: dict[str, Any] | None = None):
        super().__init__(message)
        self.status = status
        self.why = why or {}


def pack(k: Any) -> Any:
    return k.registry.pack(PACK, k.clock.today())


def _ensure(k: Any) -> None:
    with k.store.tx() as conn:
        for sql in SCHEMA:
            conn.execute(sql)


def may_run(k: Any, user: dict[str, Any]) -> bool:
    return any(pack(k).evaluate({"role": r}).outputs.get("may_run_surveys") for r in user.get("roles") or [])


def _require_run(k: Any, user: dict[str, Any]) -> None:
    if not may_run(k, user):
        roles = pack(k).tables["may_run_surveys"]["roles"]
        raise PulseError(f"Pulse surveys are run by {', '.join(r.replace('_', ' ') for r in roles)} (rule PL-004 in {pack(k).ref}).",
                         403, {"rule": "PL-004", "pack": pack(k).ref, "needs_roles": roles})


def _check(k: Any, facts: dict[str, Any]) -> dict[str, Any]:
    d = pack(k).evaluate(facts)
    if not d.ok:
        raise PulseError(f"{d.error} (rule {d.error_rule} in {d.pack_ref}).", 422, {"rule": d.error_rule, "pack": d.pack_ref})
    return d.outputs


def _audience_name(k: Any, kind: str, audience_id: str) -> str:
    if kind == "group":
        return (people_groups.find(k, audience_id) or {}).get("name", audience_id)
    unit = org.department(k, audience_id) if kind == "department" else org.entity(k, audience_id)
    return (unit or {}).get("name", audience_id)


def _in_audience(k: Any, survey: dict[str, Any], person_id: str | None) -> bool:
    if not person_id:
        return False
    if survey["audience_kind"] == "group":
        group = people_groups.find(k, survey["audience_id"])
        return group is not None and person_id in people_groups.members(k, group["made_from"])
    unit = org.department_of(k, person_id) if survey["audience_kind"] == "department" else org.entity_of(k, person_id)
    return bool(unit) and unit["id"] == survey["audience_id"]


def _survey(k: Any, survey_id: str) -> dict[str, Any]:
    _ensure(k)
    row = k.store.one("SELECT * FROM pulse_surveys WHERE id=?", (survey_id,))
    if not row:
        raise PulseError("No such survey.", 404)
    return {**row, "questions": loads(row["questions"], []), "summary": loads(row["summary"], None)}


def _is_open(k: Any, s: dict[str, Any]) -> bool:
    if k.store.one("SELECT 1 AS x FROM pulse_stopped WHERE survey_id=?", (s["id"],)):
        return False
    return s["opens_on"] <= k.clock.today() <= s["closes_on"]


def _responses(k: Any, survey_id: str) -> list[dict[str, Any]]:
    return [{**r, "answers": loads(r["answers"], [])}
            for r in k.store.query("SELECT answers, comment FROM pulse_responses WHERE survey_id=? ORDER BY id", (survey_id,))]


def _mark(survey_id: str, person_id: str) -> str:
    return hashlib.sha256(f"pulse-taken:{survey_id}:{person_id}".encode()).hexdigest()


def _card(k: Any, s: dict[str, Any], person_id: str | None = None) -> dict[str, Any]:
    n = k.store.one("SELECT COUNT(*) AS n FROM pulse_responses WHERE survey_id=?", (s["id"],))["n"]
    out = pack(k).evaluate({"responses": n}).outputs
    card = {"id": s["id"], "title": s["title"], "audience": _audience_name(k, s["audience_kind"], s["audience_id"]),
            "audience_kind": s["audience_kind"], "questions": s["questions"], "comment_prompt": s["comment_prompt"],
            "opens_on": s["opens_on"], "closes_on": s["closes_on"], "open": _is_open(k, s), "frequency": s["frequency"],
            "responses": n, "k_min": out["k_min"], "responses_needed": out["responses_needed"], "show_results": out["show_results"]}
    if person_id is not None:
        card["answered"] = k.store.one("SELECT 1 AS x FROM pulse_taken WHERE mark=?", (_mark(s["id"], person_id),)) is not None
    return card


# ── reading ────────────────────────────────────────────────────────────────────

def overview(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    """Surveys open to this person (and whether they answered), plus every survey for the people who run them."""
    _ensure(k)
    person = org.person_for_user(k, user)
    surveys = [{**r, "questions": loads(r["questions"], [])} for r in k.store.query("SELECT * FROM pulse_surveys ORDER BY opens_on DESC, id DESC")]
    mine = [_card(k, s, person) for s in surveys if _is_open(k, s) and _in_audience(k, s, person)]
    out: dict[str, Any] = {"for_me": mine, "may_run": may_run(k, user), "policy": pack(k).ref,
                           "limits": {"max_questions": pack(k).tables["max_questions"]["default"], "scale": pack(k).tables["scale"],
                                      "open_days": pack(k).tables["open_days"], "words": pack(k).tables["scale_words"],
                                      "frequencies": {c: v["label"] for c, v in pack(k).tables["frequency"].items()}}}
    if out["may_run"]:
        out["all"] = [_card(k, s) for s in surveys]
        out["audiences"] = ([{"kind": "department", "id": d["id"], "name": d["name"]} for d in org.departments(k)] +
                            [{"kind": "entity", "id": e["id"], "name": e["name"]} for e in org.entities(k)] +
                            [{"kind": "group", "id": g["id"], "name": g["name"]} for g in people_groups.groups(k)])
    return out


def results(k: Any, user: dict[str, Any], survey_id: str) -> dict[str, Any]:
    """Per-question results only at k_min responses or more (PL-002); comments as theme counts, never quotes."""
    _require_run(k, user)
    s = _survey(k, survey_id)
    card = _card(k, s)
    if not card["show_results"]:
        return {**card, "questions_results": None, "comment_themes": None,
                "why_hidden": f"{card['responses']} of {card['k_min']} responses so far: results appear at {card['k_min']} "
                              f"(rule PL-002 in {pack(k).ref})."}
    responses = _responses(k, survey_id)
    scale = pack(k).tables["scale"]
    counted, per_q = pack(k).tables["counted_as"], []
    share = lambda some, scores: round(100 * len(some) / len(scores)) if scores else 0   # noqa: E731
    for i, q in enumerate(s["questions"]):
        scores = [r["answers"][i] for r in responses if i < len(r["answers"])]
        dist = Counter(scores)
        per_q.append({"question": q, "average": round(sum(scores) / len(scores), 2) if scores else None,
                      "positive": share([x for x in scores if x >= counted["positive_from"]], scores),
                      "negative": share([x for x in scores if x <= counted["negative_to"]], scores),
                      "distribution": [{"score": v, "count": dist.get(v, 0)} for v in range(scale["min"], scale["max"] + 1)]})
    asked = _asked(k, s)
    return {**card, "asked": asked, "answered_pct": min(100, round(100 * card["responses"] / asked)) if asked else None,
            "questions_results": per_q, "comment_themes": _comment_themes(k, user, s, responses)}


def _comment_themes(k: Any, user: dict[str, Any], s: dict[str, Any], responses: list[dict[str, Any]]) -> dict[str, Any]:
    comments = [r["comment"] for r in responses if r["comment"]]
    if s["summary"] is None or s["summary_comments"] != len(comments):
        grouped = grievance.theme_texts(k, user["id"], comments)
        if grouped is None:
            return {"themes": [], "comments": len(comments), "note": "Grouping is paused; try again shortly."}
        labels = grievance.theme_labels(k)
        counts = Counter(g["theme"] for g in grouped)
        summary = {"themes": [{"theme": t, "label": labels.get(t, t), "count": n} for t, n in counts.most_common()],
                   "comments": len(comments)}
        with k.store.tx() as conn:
            conn.execute("UPDATE pulse_surveys SET summary=?, summary_comments=?, summary_run=? WHERE id=?",
                         (dumps(summary), len(comments), grouped[0]["run_id"] if grouped else None, s["id"]))
        return summary
    return s["summary"]


def _asked(k: Any, s: dict[str, Any]) -> int:
    """How many people employed now the survey is for."""
    return sum((p["attrs"].get("status") or "active") == "active" and _in_audience(k, s, p["id"]) for p in k.sor.people("employee", limit=100000))


# ── writing ────────────────────────────────────────────────────────────────────

def create(k: Any, user: dict[str, Any], body: dict[str, Any], *, opens_on: str | None = None) -> dict[str, Any]:
    """HR creates a survey. Same idempotency key ⇒ the same survey. Every limit is checked by the pulse pack."""
    _require_run(k, user)
    title = str(body.get("title") or "").strip()[:120]
    if not title:
        raise PulseError("Give the survey a title.", 422)
    kind = str(body.get("audience_kind") or "")
    audience_id = str(body.get("audience_id") or "")
    find = {"department": org.department, "entity": org.entity, "group": people_groups.find}.get(kind)
    if find is None or not find(k, audience_id):
        raise PulseError("Choose a department, a legal entity or a group of people.", 422)
    questions = [str(q).strip()[:200] for q in body.get("questions") or [] if str(q).strip()]
    frequency = str(body.get("frequency") or "monthly")
    try:
        open_days = int(body.get("open_days") or pack(k).tables["open_days"]["default"])
    except (TypeError, ValueError):
        raise PulseError("How many days should it stay open? Enter a number.", 422) from None
    opens = opens_on or k.clock.today()
    _ensure(k)
    key = str(body.get("idempotency_key") or "") or hashlib.sha256(
        f"{user['id']}|{title}|{kind}|{audience_id}|{opens}".encode()).hexdigest()[:24]
    with _lock:
        row = k.store.one("SELECT * FROM pulse_surveys WHERE idem_key=?", (key,))
        if row is None:
            last = k.store.one("SELECT MAX(opens_on) AS d FROM pulse_surveys WHERE audience_kind=? AND audience_id=?", (kind, audience_id))["d"]
            facts: dict[str, Any] = {"question_count": len(questions), "frequency": frequency, "open_days": open_days}
            if last:
                facts["days_since_last"] = (date.fromisoformat(opens) - date.fromisoformat(last)).days
            _check(k, facts)
            count = k.store.one("SELECT COUNT(*) AS n FROM pulse_surveys")["n"]
            row = {"id": f"PLS-{1001 + count}", "idem_key": key, "title": title, "audience_kind": kind, "audience_id": audience_id,
                   "questions": dumps(questions), "comment_prompt": str(body.get("comment_prompt") or "Anything else you'd like to tell us?")[:200],
                   "frequency": frequency, "opens_on": opens,
                   "closes_on": (date.fromisoformat(opens) + timedelta(days=open_days)).isoformat(),
                   "created_by": user["name"], "created_at": k.clock.now_iso()}
            with k.store.tx() as conn:
                conn.execute(f"INSERT INTO pulse_surveys ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
            k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="pulse.survey.created", kind="human", outcome="ok",
                                      inputs={"survey": row["id"], "audience": f"{kind}:{audience_id}", "questions": len(questions)},
                                      policy_versions=[pack(k).ref], rule_ids=["PL-101", "PL-102", "PL-103", "PL-105"]))
    return _card(k, _survey(k, row["id"]))


def answer(k: Any, user: dict[str, Any], survey_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """An employee answers once. A retry (or a second visit) records nothing new and says so."""
    s = _survey(k, survey_id)
    person = org.person_for_user(k, user)
    if not _in_audience(k, s, person):
        raise PulseError("This survey is for another group.", 403)
    if not _is_open(k, s):
        raise PulseError("This survey is closed.", 409)
    return record_response(k, s, person, body.get("answers") or [], str(body.get("comment") or ""))


def record_response(k: Any, s: dict[str, Any], person_id: str, answers: list[Any], comment: str) -> dict[str, Any]:
    if len(answers) != len(s["questions"]):
        raise PulseError("Answer every question first.", 422)
    try:
        scores = [int(a) for a in answers]
    except (TypeError, ValueError):
        raise PulseError("Each answer is a number from 1 to 5.", 422) from None
    for score in scores:
        _check(k, {"score": score})
    clean = grievance.strip_pii(k, comment.strip()[:1000]) if comment.strip() else None
    mark = _mark(s["id"], person_id)
    with _lock:
        if k.store.one("SELECT 1 AS x FROM pulse_taken WHERE mark=?", (mark,)):
            return {"recorded": False, "already_answered": True, "message": "You have already answered this survey. Thank you."}
        with k.store.tx() as conn:
            conn.execute("INSERT INTO pulse_taken (mark, survey_id) VALUES (?,?)", (mark, s["id"]))
            conn.execute("INSERT INTO pulse_responses (id, survey_id, answers, comment) VALUES (?,?,?,?)",
                         (secrets.token_hex(8), s["id"], dumps(scores), clean))
        k.audit.append(AuditEntry(actor="anonymous", action="pulse.response.recorded", kind="step", outcome="ok",
                                  inputs={"survey": s["id"]}, policy_versions=[pack(k).ref], rule_ids=["PL-104"],
                                  detail={"identity_stored": False}))
    return {"recorded": True, "already_answered": False, "comment_stored": clean,
            "message": "Thank you. Your answers are stored without your name; results appear only in groups of "
                       f"{pack(k).evaluate({}).outputs['k_min']} or more."}


def remind(k: Any, user: dict[str, Any], survey_id: str) -> dict[str, Any]:
    """One reminder a day, to the whole group. Writing only to those who have not answered would show who they are."""
    _require_run(k, user)
    s = _survey(k, survey_id)
    if not _is_open(k, s):
        raise PulseError("This survey is closed.", 409)
    sent = k.executor.submit(ProposedAction(
        action="mail.send", connector="mail", connector_action="send", idem_key=f"pulse:reminder:{s['id']}:{k.clock.today()}:v1", workflow="pulse",
        args={"to": f"Everyone in {_audience_name(k, s['audience_kind'], s['audience_id'])}", "subject": f"Reminder: {s['title']}",
              "body": f"This short survey closes on {s['closes_on']}. If you have already answered, thank you. Nobody can see who has."}), k.principal(user["id"]), None)
    if not sent.done:
        raise PulseError(f"Not sent: {sent.reason}", 409)
    return {"message": "Reminder sent to the whole group, once for today. It does not say who has answered."}


def stop(k: Any, user: dict[str, Any], survey_id: str) -> dict[str, Any]:
    """Close a survey early. Answers already given are kept."""
    _require_run(k, user)
    s = _survey(k, survey_id)
    with _lock:
        if _is_open(k, s):
            with k.store.tx() as conn:
                conn.execute("INSERT OR IGNORE INTO pulse_stopped VALUES (?,?,?)", (s["id"], user["name"], k.clock.now_iso()))
            k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="pulse.survey.stopped", kind="human", outcome="ok",
                                      inputs={"survey": s["id"]}, policy_versions=[pack(k).ref]))
    return _card(k, _survey(k, survey_id))
