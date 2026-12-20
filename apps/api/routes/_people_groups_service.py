"""Named groups of people, for surveys. A group is a rule (departments, offices, grades), so it keeps itself up to date."""
from __future__ import annotations

from typing import Any

from apps.api.routes import _org_dimensions as dims
from core.audit import AuditEntry
from core.db import dumps, loads

SCHEMA = """CREATE TABLE IF NOT EXISTS people_groups (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, made_from TEXT NOT NULL, by_name TEXT NOT NULL, at TEXT NOT NULL)"""


class GroupError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _rules(k: Any) -> Any:
    return k.registry.pack("people_groups", k.clock.today())


def _may(k: Any, user: dict[str, Any]) -> None:
    if not set(user["roles"]) & set(_rules(k).tables["may_make"]["roles"]):
        raise GroupError("Groups of people are made by HR.", 403)


def groups(k: Any) -> list[dict[str, Any]]:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    return [{**r, "made_from": loads(r["made_from"], {})} for r in k.store.query("SELECT * FROM people_groups ORDER BY name")]


def find(k: Any, group_id: str) -> dict[str, Any] | None:
    return next((g for g in groups(k) if g["id"] == group_id), None)


def members(k: Any, made_from: dict[str, list[str]]) -> list[str]:
    """Everyone employed now who matches every part that was chosen."""
    return [p["id"] for p in dims.employees(k) if dims.status_of(p) == "active"
            and all(dims.dimension_of(p, part) in chosen for part, chosen in made_from.items() if chosen)]


def _words(made_from: dict[str, list[str]]) -> str:
    return ", ".join(" or ".join(dims.label_of(part, v) for v in chosen) for part, chosen in made_from.items() if chosen)


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _may(k, user)
    active = [p for p in dims.employees(k) if dims.status_of(p) == "active"]
    parts = _rules(k).tables["made_from"]
    return {"groups": [{"id": g["id"], "name": g["name"], "who": _words(g["made_from"]), "people": len(members(k, g["made_from"])), "by": g["by_name"]} for g in groups(k)],
            "parts": [{"id": part, "label": label, "choices": [{"id": v, "name": dims.label_of(part, v)} for v in sorted({dims.dimension_of(p, part) for p in active} - {None, ""})]}
                      for part, label in parts.items()],
            "fewest_people": _rules(k).tables["limits"]["fewest_people"]}


def _chosen(k: Any, body: dict[str, Any]) -> dict[str, list[str]]:
    said = body.get("made_from") if isinstance(body.get("made_from"), dict) else {}
    return {part: sorted({str(v) for v in said.get(part) or []}) for part in _rules(k).tables["made_from"]}


def count(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, int | None]:
    """How many people a choice covers, before saving. Below the limit it says only that there are too few."""
    _may(k, user)
    n, fewest = len(members(k, _chosen(k, body))), _rules(k).tables["limits"]["fewest_people"]
    return {"people": n if n >= fewest else None, "fewest_people": fewest}


def make(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    _may(k, user)
    name, made_from = " ".join(str(body.get("name") or "").split()), _chosen(k, body)
    same = next((g for g in groups(k) if g["name"].lower() == name.lower()), None)
    if same:
        if same["made_from"] == made_from:
            return page(k, user)                        # the same request again
        raise GroupError("There is already a group with that name.", 409)
    ruled = k.pdp.evaluate("people_groups", {"name_length": len(name), "choices": sum(map(len, made_from.values())), "people": len(members(k, made_from))}, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise GroupError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    group_id = f"GRP-{1 + max([int(g['id'][4:]) for g in groups(k)] or [100])}"
    with k.store.tx() as conn:
        conn.execute("INSERT INTO people_groups VALUES (?,?,?,?,?)", (group_id, name, dumps(made_from), user["name"], k.clock.now_iso()))
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="people_group.made", kind="human", outcome="ok",
                              inputs={"group": group_id, "name": name, "made_from": made_from}, policy_versions=[ruled.pack_ref], rule_ids=ruled.rule_ids))
    return page(k, user)
