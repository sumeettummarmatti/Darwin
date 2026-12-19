"""State rules: leave, PF, gratuity and the F&F timeline per state, read from `policies/state_rules.vN.yaml`.

Every number is in the pack; this file only:

* answers "which rules apply to this person?" (the state of their branch, via core/org.py ``state_of``);
* builds the State rules screen: one editable row per state, and who each change would affect;
* makes an edited table live as a new pack version, after the pack's own tests (the statutory limits) pass.

Pinning: an exit case uses the version in force on its last working day. A new version is effective from
today (never earlier), so a case whose F&F clock is already running keeps the target it started with,
while cases still serving notice pick up the change. Leave uses the version in force on the day it is asked.
"""

from __future__ import annotations

import copy
from datetime import date
from typing import Any

import yaml

from apps.api import published
from core import config, org
from core.audit import AuditEntry
from core.rules.packs import PackLoadError, PolicyPack, parse_pack

PACK = "state_rules"
# The columns HR may edit on the screen: (table, label, kind). Everything else in the pack is fixed.
FIELDS = [
    ("earned_leave_days", "Earned leave (days a year)", "number"),
    ("casual_leave_days", "Casual leave (days a year)", "number"),
    ("sick_leave_days", "Sick leave (days a year)", "number"),
    ("pf_applies", "Provident Fund applies", "yes_no"),
    ("gratuity_min_years", "Gratuity after (years of service)", "number"),
    ("fnf_days", "F&F paid within (days after the last day)", "number"),
]
EDITABLE = {f[0] for f in FIELDS}
ENDED = ("closed", "cancelled", "compensated", "failed")


class StateRulesError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ── reading ────────────────────────────────────────────────────────────────────

def pack(k: Any, as_of: str | None = None) -> PolicyPack | None:
    try:
        return k.registry.pack(PACK, as_of or k.clock.today())
    except KeyError:
        return None


def rules_for_state(k: Any, state: str | None, as_of: str | None = None) -> dict[str, Any] | None:
    """The rules for one state, from the version in force on ``as_of``. ``None`` if no version is in force."""
    p = pack(k, as_of)
    if p is None:
        return None
    decision = p.evaluate({"state": state})
    if not decision.ok:
        return None
    return {**decision.outputs, "state": state, "pack": p.ref, "version": p.version, "rule_ids": decision.rule_ids}


def fnf_rule_for(k: Any, person_id: str, last_working_day: str | None) -> dict[str, Any] | None:
    """The F&F target for an exit: the employee's state's ``fnf_days``, from the version in force on their last
    working day. ``None`` (the company default applies) when the state or the last day is unknown."""
    state = org.state_of(k, person_id)
    if not state or not last_working_day:
        return None
    rules = rules_for_state(k, state, last_working_day)
    if rules is None or not rules.get("state_known"):
        return None
    return {"days": rules["fnf_days"], "state": state, "pack": rules["pack"], "version": rules["version"]}


def editor_roles(k: Any) -> list[str]:
    p = pack(k)
    return list(((p.tables.get("editors") or {}).get("roles")) if p else [])


def can_edit(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user.get("roles") or []) & set(editor_roles(k)))


def _states(p: PolicyPack) -> list[str]:
    return [s for s in p.tables["jurisdiction"] if s != "default"]


def _people_by_state(k: Any) -> dict[str, int]:
    rows = k.store.query("SELECT b.state AS state, COUNT(*) AS n FROM org_placements pl "
                         "JOIN org_branches b ON b.id = pl.branch_id GROUP BY b.state")
    return {r["state"]: r["n"] for r in rows}


def overview(k: Any) -> dict[str, Any]:
    p = pack(k)
    if p is None:
        raise StateRulesError("no state rules are in force", 404)
    counts = _people_by_state(k)
    cases = exit_cases_by_state(k)
    rows = []
    for state in _states(p):
        rows.append({
            "state": state, "jurisdiction": p.tables["jurisdiction"][state],
            "values": {f: p.tables[f].get(state, p.tables[f].get("default")) for f in EDITABLE},
            "limits": _limits(p, state), "people": counts.get(state, 0),
            "open_exits": len([c for c in cases if c["state"] == state]),
        })
    return {
        "ref": p.ref, "version": p.version, "effective_from": p.effective_from.isoformat(),
        "fields": [{"field": f, "label": label, "kind": kind} for f, label, kind in FIELDS],
        "rows": rows, "defaults": {f: p.tables[f].get("default") for f in EDITABLE},
        "clauses": p.clauses, "versions": [{"version": v.version, "effective_from": v.effective_from.isoformat()}
                                          for v in sorted(k.registry.packs.get(PACK, []), key=lambda v: v.version)],
        "today": k.clock.today(),
    }


def _limits(p: PolicyPack, state: str) -> dict[str, str]:
    """The statutory limit each editable value is checked against, in words, for the screen."""
    jurisdiction = p.tables["jurisdiction"].get(state, "India")

    def at(table: str) -> Any:
        data = p.tables.get(table) or {}
        return data.get(state, data.get("default"))

    return {
        "earned_leave_days": f"at least {at('floor_earned_leave_days')} (SR-C1)",
        "sick_leave_days": f"at least {at('floor_sick_leave_days')} (SR-C2)",
        "gratuity_min_years": f"at most {p.tables['max_gratuity_years'][jurisdiction]} (SR-C3)",
        "pf_applies": "must be yes in India (SR-C4)" if jurisdiction == "India" else "UAE: no Indian PF",
        "fnf_days": f"at most {at('max_fnf_days')} (SR-C5)",
    }


# ── who a change affects ────────────────────────────────────────────────────────

def exit_cases_by_state(k: Any) -> list[dict[str, Any]]:
    """Open exit cases (exit v2) with the state whose rules they follow and their F&F target today."""
    from apps.api.routes import _exit_v2_service as exits     # lazy: exits imports this module

    exits.ensure_tables(k)
    out = []
    for case in k.store.query("SELECT * FROM exit_v2_cases ORDER BY id"):
        run = k.orchestrator.run(case["run_id"])
        if run["status"] in ENDED or run["status"] == "completed":
            continue
        state = org.state_of(k, case["person_id"])
        lwd = run["facts"].get("last_working_day")
        rule = fnf_rule_for(k, case["person_id"], lwd)
        out.append({"case_id": case["id"], "person_id": case["person_id"], "state": state, "last_working_day": lwd,
                    "employee": (k.sor.person(case["person_id"]) or {}).get("display_name", case["person_id"]),
                    "fnf_days": rule["days"] if rule else None, "pinned_to": rule["pack"] if rule else None})
    return out


def _impact(k: Any, old: PolicyPack, new: PolicyPack, changes: list[dict[str, Any]]) -> dict[str, Any]:
    states = sorted({c["state"] for c in changes})
    counts = _people_by_state(k)
    fnf_states = {c["state"] for c in changes if c["field"] == "fnf_days"}
    leave_states = {c["state"] for c in changes if c["field"].endswith("_leave_days")}
    moves, keeps = [], []
    for case in exit_cases_by_state(k):
        if case["state"] not in fnf_states or not case["last_working_day"]:
            continue
        old_days = case["fnf_days"] if case["fnf_days"] is not None else old.tables["fnf_days"].get(case["state"])
        new_days = new.tables["fnf_days"].get(case["state"], new.tables["fnf_days"].get("default"))
        row = {**case, "old_days": old_days, "new_days": new_days,
               "old_due": _add(case["last_working_day"], old_days), "new_due": _add(case["last_working_day"], new_days)}
        if case["last_working_day"] >= new.effective_from.isoformat():
            moves.append(row)
        else:
            keeps.append({**row, "new_days": old_days, "new_due": row["old_due"]})
    return {
        "states": [{"state": s, "people": counts.get(s, 0)} for s in states],
        "people": sum(counts.get(s, 0) for s in states),
        "leave_people": sum(counts.get(s, 0) for s in leave_states),
        "exit_cases_moving": moves, "exit_cases_pinned": keeps,
    }


def _add(day: str, days: Any) -> str | None:
    from datetime import timedelta

    if days is None:
        return None
    return (date.fromisoformat(day[:10]) + timedelta(days=int(days))).isoformat()


# ── changing ──────────────────────────────────────────────────────────────────

def _candidate(k: Any, edits: dict[str, dict[str, Any]], effective_from: str | None) -> tuple[PolicyPack, dict, list]:
    current = pack(k)
    if current is None:
        raise StateRulesError("no state rules are in force", 404)
    today = k.clock.today()
    effective = effective_from or today
    try:
        date.fromisoformat(effective)
    except ValueError as exc:
        raise StateRulesError("the start date must look like 2026-12-31") from exc
    if effective < today:
        raise StateRulesError("a change can start today or later, never earlier: cases already running keep their rules")
    raw = copy.deepcopy(current.raw)
    changes = []
    for state, values in (edits or {}).items():
        if state not in _states(current):
            raise StateRulesError(f"unknown state '{state}'")
        for field, value in (values or {}).items():
            if field not in EDITABLE:
                raise StateRulesError(f"'{field}' is a statutory limit or not a state rule, and cannot be edited here")
            value = _coerce(field, value)
            old = raw["tables"][field].get(state)
            if old != value:
                raw["tables"][field][state] = value
                changes.append({"state": state, "field": field, "label": dict((f, l) for f, l, _ in FIELDS)[field],
                                "old": old, "new": value})
    version = max(p.version for p in k.registry.packs[PACK]) + 1
    raw["version"] = version
    raw["effective_from"] = date.fromisoformat(effective)
    return current, raw, changes


def _coerce(field: str, value: Any) -> Any:
    kind = next(kind for f, _, kind in FIELDS if f == field)
    if kind == "yes_no":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("yes", "true", "1")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise StateRulesError(f"{field} must be a number") from exc
    return int(number) if number == int(number) else number


def check(k: Any, edits: dict[str, dict[str, Any]], effective_from: str | None = None) -> dict[str, Any]:
    """The same checks as `hrx validate`: the pack's tests (every state within the statutory limits)."""
    current, raw, changes = _candidate(k, edits, effective_from)
    if not changes:
        return {"ok": False, "errors": ["nothing changed"], "changes": []}
    try:
        candidate = parse_pack(raw, f"state_rules.v{raw['version']} (draft)")
    except PackLoadError as exc:
        return {"ok": False, "errors": [_plain(str(exc))], "changes": changes}
    return {"ok": True, "errors": [], "changes": changes, "version": raw["version"],
            "effective_from": raw["effective_from"].isoformat(), "impact": _impact(k, current, candidate, changes)}


def _plain(message: str) -> str:
    """'…: 1 pack test(s) failing — Haryana is within the statutory limits: unexpected error: X' → readable."""
    if "failing —" in message:
        detail = message.split("failing —", 1)[1].strip()
        parts = [p.replace("unexpected error: ", "") for p in detail.split("; ")]
        return "Refused by the statutory limits: " + "; ".join(parts)
    return message


def activate(k: Any, user: dict[str, Any], edits: dict[str, dict[str, Any]], effective_from: str | None = None) -> dict[str, Any]:
    """Write the edited rules as a new pack version and hot-reload. Cases already past their last day keep theirs."""
    result = check(k, edits, effective_from)
    if not result["ok"]:
        return result
    _current, raw, changes = _candidate(k, edits, effective_from)
    path = config.POLICIES_DIR / f"{PACK}.v{raw['version']}.yaml"
    if path.exists():
        return {"ok": False, "errors": [f"{path.name} already exists: someone else made a change; reload and try again"]}
    summary = "; ".join(f"{c['state']} {c['label'].lower()}: {c['old']} → {c['new']}" for c in changes)
    header = (f"# State rules, version {raw['version']}: made live by {user['name']} on {k.clock.today()} from the State rules screen.\n"
              f"# Changed: {summary}\n# Effective from {raw['effective_from'].isoformat()}. Earlier versions stay for cases they already govern.\n")
    path.write_text(header + yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, width=120))
    reloaded = k.reload()
    if not reloaded["ok"]:
        path.unlink()
        return {"ok": False, "errors": ["the platform refused to load the new version"], "reload": reloaded}
    published.note(path)
    ref = f"{PACK}@v{raw['version']}"
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="state_rules.make_live", kind="policy", outcome="ok",
                              policy_versions=[ref], inputs={"changes": changes, "effective_from": raw["effective_from"].isoformat()},
                              detail={"path": str(path.relative_to(config.ROOT)), "impact": {
                                  "people": result["impact"]["people"],
                                  "exit_cases_moving": [c["case_id"] for c in result["impact"]["exit_cases_moving"]]}}))
    return {**result, "ok": True, "ref": ref, "path": str(path.relative_to(config.ROOT))}

