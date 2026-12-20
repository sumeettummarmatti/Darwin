"""Engagement: the closed pulse surveys read together by theme, and the action plans that follow.

Themes, how a score is read and the plan rules are in policies/engagement.v1.yaml. Whether a survey has enough answers to
be shown is the pulse pack's decision. Only closed surveys count: watching an open one change after each answer would
show what the last person said.
"""
from __future__ import annotations

import hashlib
import threading
from collections import defaultdict
from datetime import date
from typing import Any

from apps.api.routes import _pulse_service as pulse
from apps.api.routes._kernel_record import NotRecorded, record_own
from apps.api.routes._private_words import sounds_private
from apps.api.routes._quiet_rules import evaluate_quietly
from core import org

SCHEMA = """CREATE TABLE IF NOT EXISTS engagement_plans (id TEXT PRIMARY KEY, theme TEXT NOT NULL, audience_kind TEXT NOT NULL,
    audience_id TEXT NOT NULL, step TEXT NOT NULL, owner_id TEXT NOT NULL, due TEXT NOT NULL, status TEXT NOT NULL,
    made_by TEXT NOT NULL, at TEXT NOT NULL)"""
_lock = threading.Lock()


class EngagementError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("engagement", k.clock.today())


def _is_hr(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user.get("roles") or []) & set(_pack(k).tables["may_see"]["roles"]))


def _average(scores: list[float]) -> float:
    return round(sum(scores) / len(scores), 2)


def _counted(k: Any) -> list[dict[str, Any]]:
    """Closed surveys with enough answers, newest first, each with its answers split by theme."""
    pulse._ensure(k)
    rules, today = _pack(k), date.fromisoformat(k.clock.today())
    theme_of = {q: t for t, theme in rules.tables["themes"].items() for q in theme["questions"]}
    out = []
    for row in k.store.query("SELECT id FROM pulse_surveys WHERE closes_on < ? ORDER BY closes_on DESC, id DESC", (today.isoformat(),)):
        survey = pulse._survey(k, row["id"])
        card = pulse._card(k, survey)
        months_ago = (today.year - int(survey["closes_on"][:4])) * 12 + today.month - int(survey["closes_on"][5:7])
        if not card["show_results"] or months_ago >= rules.tables["months_counted"]["default"]:
            continue
        answers = pulse._responses(k, survey["id"])
        questions = {q: [r["answers"][i] for r in answers] for i, q in enumerate(survey["questions"]) if q in theme_of}
        themes: dict[str, list[int]] = defaultdict(list)
        for question, scores in questions.items():
            themes[theme_of[question]] += scores
        if themes:
            out.append({**card, "audience_id": survey["audience_id"], "by_question": questions, "by_theme": dict(themes)})
    return out


def _index(themes: list[dict[str, list[int]]]) -> float:
    """Each theme counts the same, however many questions were asked about it."""
    joined: dict[str, list[int]] = defaultdict(list)
    for by_theme in themes:
        for theme, scores in by_theme.items():
            joined[theme] += scores
    return _average([sum(s) / len(s) for s in joined.values()])


def _scores(k: Any, surveys: list[dict[str, Any]]) -> dict[str, Any]:
    rules = _pack(k)
    latest: dict[str, dict[str, Any]] = {}
    for s in surveys:
        latest.setdefault(s["audience_id"], s)      # newest first, so the first one wins
    now = list(latest.values())
    mood = {n: rules.evaluate({"answer": n}).outputs["mood"] for n in range(1, rules.tables["scale"]["out_of"] + 1)}

    def split(scores: list[int]) -> dict[str, int]:
        return {m: sum(mood[x] == m for x in scores) for m in ("favourable", "neutral", "unfavourable")}

    themes = []
    for theme, words in rules.tables["themes"].items():
        scores = [x for s in now for x in s["by_theme"].get(theme, [])]
        if not scores:
            continue
        questions = [(q, [x for s in now for x in s["by_question"].get(q, [])]) for q in words["questions"]]
        themes.append({"id": theme, "label": words["label"], "average": _average(scores), "level": rules.evaluate({"average": _average(scores)}).outputs["level"],
                       "split": split(scores), "steps": words["steps"],
                       "questions": [{"question": q, "average": _average(x), "answers": len(x), "split": split(x)} for q, x in questions if x]})
    months: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in surveys:
        months[s["closes_on"][:7]].append(s)
    groups = []
    for s in now:
        cells = {t: _average(x) for t, x in s["by_theme"].items()}
        groups.append({"id": s["audience_id"], "kind": s["audience_kind"], "name": s["audience"], "survey": s["title"], "closed_on": s["closes_on"], "index": _index([s["by_theme"]]),
                       "answered": s["responses"], "asked": max(len(org.people_in(k, s["audience_id"])), s["responses"]),
                       "themes": {t: {"average": a, "level": rules.evaluate({"average": a}).outputs["level"]} for t, a in cells.items()}})
    return {"index": _index([s["by_theme"] for s in now]) if now else None, "split": split([x for s in now for v in s["by_theme"].values() for x in v]),
            "themes": sorted(themes, key=lambda t: t["average"]), "groups": sorted(groups, key=lambda g: g["name"]),
            "trend": [{"month": m, "index": _index([s["by_theme"] for s in rows]), "groups": sorted({s["audience"] for s in rows})} for m, rows in sorted(months.items())]}


def _plans(k: Any, me: str | None, everyone: bool) -> list[dict[str, Any]]:
    rules, today = _pack(k), date.fromisoformat(k.clock.today())
    rows = k.store.query("SELECT * FROM engagement_plans ORDER BY due, id")
    return [{**r, "label": rules.tables["themes"].get(r["theme"], {}).get("label", r["theme"]), "owner": k.sor.person(r["owner_id"])["display_name"],
             "audience": pulse._audience_name(k, r["audience_kind"], r["audience_id"]), "yours": r["owner_id"] == me,
             "late": rules.evaluate({"status": r["status"], "days_to_due": (date.fromisoformat(r["due"]) - today).days}).outputs["late"]}
            for r in rows if everyone or r["owner_id"] == me]


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    """HR sees the scores and every plan. Somebody who owns a plan sees that plan."""
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    rules, hr, me = _pack(k), _is_hr(k, user), org.person_for_user(k, user)
    out = {"policy": rules.ref, "hr": hr, "today": k.clock.today(), "statuses": rules.tables["statuses"], "plans": _plans(k, me, hr)}
    if not hr:
        return out
    leaders = [p for p in k.sor.people("employee") if p["attrs"].get("status") == "active" and org.reports_of(k, p["id"])]
    return {**out, **_scores(k, _counted(k)), "out_of": rules.tables["scale"]["out_of"], "k_min": pulse.pack(k).evaluate({}).outputs["k_min"],
            "all_themes": [{"id": i, "label": t["label"], "steps": t["steps"], "questions": t["questions"]} for i, t in rules.tables["themes"].items()],
            "audiences": [{"kind": "department", "id": d["id"], "name": d["name"]} for d in org.departments(k)] + [{"kind": "entity", "id": e["id"], "name": e["name"]} for e in org.entities(k)],
            "leaders": sorted(({"id": p["id"], "name": p["display_name"]} for p in leaders), key=lambda p: p["name"])}


def _ruled(k: Any, user: dict[str, Any], facts: dict[str, Any]) -> None:
    ruled = evaluate_quietly(k, "engagement", facts, user)
    if not ruled.ok:
        raise EngagementError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)


def _record(k: Any, user: dict[str, Any], event: str, payload: dict[str, Any], key: str) -> None:
    try:
        record_own(k, user, event, payload, key)
    except NotRecorded as exc:
        raise EngagementError(str(exc), 403) from None


def make_plan(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    if not _is_hr(k, user):
        raise EngagementError("Action plans are made by HR.", 403)
    theme, step, owner = str(body.get("theme") or ""), str(body.get("step") or "").strip()[:200], str(body.get("owner_id") or "")
    kind, audience = str(body.get("audience_kind") or ""), str(body.get("audience_id") or "")
    if not ((kind == "department" and org.department(k, audience)) or (kind == "entity" and org.entity(k, audience))):
        raise EngagementError("Choose which group the plan is for.", 422)
    person = k.sor.person(owner)
    leads = bool(person) and person["kind"] == "employee" and person["attrs"].get("status") == "active" and bool(org.reports_of(k, owner))
    try:
        days = (date.fromisoformat(str(body.get("due") or "")) - date.fromisoformat(k.clock.today())).days
    except ValueError:
        days = None
    _ruled(k, user, {"theme": theme, "step": step, "owner_leads": leads, "days_to_due": days})
    if sounds_private(k, step):
        raise EngagementError("That reads like something private about a person. Write what will change for the group instead.", 422)
    # The same plan sent twice is one plan.
    plan_id = "PLAN-" + hashlib.sha256("|".join((theme, audience, owner, str(body["due"]), step)).encode()).hexdigest()[:8].upper()
    with _lock:
        with k.store.tx() as conn:
            conn.execute(SCHEMA)
        _record(k, user, "engagement.plan_made", {"plan": plan_id, "theme": theme, "group": audience}, f"engagement:{plan_id}:made")
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO engagement_plans VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (plan_id, theme, kind, audience, step, owner, body["due"], "to_do", user["name"], k.clock.now_iso()))
    return {"id": plan_id}


def move_plan(k: Any, user: dict[str, Any], plan_id: str, status: str) -> dict[str, Any]:
    with _lock:
        plan = next((p for p in page(k, user)["plans"] if p["id"] == plan_id), None)
        if not plan:
            raise EngagementError("There is no such plan for you.", 404)
        _ruled(k, user, {"status": status})
        if status != plan["status"]:
            turn = k.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE event='engagement.plan_moved' AND payload LIKE ?", (f'%"{plan_id}"%',))["n"]
            _record(k, user, "engagement.plan_moved", {"plan": plan_id, "to": status}, f"engagement:{plan_id}:{turn}:{status}")
            with k.store.tx() as conn:
                conn.execute("UPDATE engagement_plans SET status=? WHERE id=?", (status, plan_id))
    return {"id": plan_id, "status": status}
