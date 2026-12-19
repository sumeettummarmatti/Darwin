"""Second managers (dotted lines). They see days away and can be asked for feedback; they decide nothing.

Kept apart from the reporting line on purpose: approvals, ratings and access to records read only the reporting line,
so a dotted line can never grant any of them.
"""
from __future__ import annotations

import threading
from typing import Any

from apps.api.routes._kernel_record import record_own
from core import org
from core.clock import new_id

SCHEMA = """CREATE TABLE IF NOT EXISTS second_managers (person_id TEXT NOT NULL, manager_id TEXT NOT NULL, since TEXT NOT NULL, PRIMARY KEY (person_id, manager_id))"""
_lock = threading.Lock()


class SecondManagerError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)


def _pack(k: Any) -> Any:
    return k.registry.pack("second_managers", k.clock.today())


def _works_here(k: Any, person_id: str) -> bool:
    person = k.sor.person(person_id)
    return bool(person) and person["kind"] == "employee" and person["attrs"].get("status") == "active"


def managers(k: Any, person_id: str) -> list[str]:
    _ready(k)
    return [r["manager_id"] for r in k.store.query("SELECT manager_id FROM second_managers WHERE person_id=? ORDER BY since, rowid", (person_id,)) if _works_here(k, r["manager_id"])]


def people(k: Any, manager_id: str) -> list[str]:
    """Who this person is a second manager of."""
    _ready(k)
    return [r["person_id"] for r in k.store.query("SELECT person_id FROM second_managers WHERE manager_id=? ORDER BY person_id", (manager_id,)) if _works_here(k, r["person_id"])]


def may_set(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables["setters"]["roles"]))


def add(k: Any, user: dict[str, Any], person_id: str, manager_id: str) -> None:
    if not _works_here(k, person_id):
        raise SecondManagerError("Choose an employee.", 404)
    with _lock:
        now = managers(k, person_id)
        ruled = _pack(k).evaluate({"may_set": may_set(k, user), "is_self": manager_id == person_id, "is_manager": org.manager_of(k, person_id) == manager_id, "works_for_them": org.is_above(k, person_id, manager_id),
                                   "already": manager_id in now, "active": _works_here(k, manager_id), "count": len(now)})
        if ruled.error:
            raise SecondManagerError(f"{ruled.error[0].upper()}{ruled.error[1:]}.", 403 if ruled.error_rule == "SM-G1" else 422)
        record_own(k, user, "team.second_manager_added", {"person_id": person_id, "manager_id": manager_id}, f"second-manager:{new_id('sm')}")
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO second_managers VALUES (?,?,?)", (person_id, manager_id, k.clock.now_iso()))


def remove(k: Any, user: dict[str, Any], person_id: str, manager_id: str) -> None:
    if not may_set(k, user):
        raise SecondManagerError("Only HR can change second managers.", 403)
    with _lock:
        if manager_id not in managers(k, person_id):
            return
        record_own(k, user, "team.second_manager_removed", {"person_id": person_id, "manager_id": manager_id}, f"second-manager:{new_id('sm')}")
        with k.store.tx() as conn:
            conn.execute("DELETE FROM second_managers WHERE person_id=? AND manager_id=?", (person_id, manager_id))
