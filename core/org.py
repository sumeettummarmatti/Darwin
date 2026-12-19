"""The organisation: company → legal entity → branch, departments, positions, and who reports to whom.

Every module asks the same questions ("who approves for this person?", "which state's rules apply?",
"who is in Finance?"). Ask them here instead of reading ``people.attrs`` directly:

    from core import org
    org.manager_of(k, "EMP-3310")        # "EMP-2101"
    org.chain_up(k, "EMP-3310")          # ["EMP-2101", "EMP-1114", "EMP-1001"]
    org.state_of(k, "EMP-3310")          # "Karnataka"
    org.people_in(k, "DEP-FIN")          # everyone in Finance (also takes ENT-… and BR-… ids)

All helpers take the kernel (anything with ``.store``) and a person ID, and return IDs or plain dicts.
Writes go through ``place()``, which keeps the placement row and the legacy attrs (``manager_id``,
``manager_name``, ``org_unit``, ``location``, ``grade``, ``role_title``) in step, so existing workflows
keep working unchanged.
"""

from __future__ import annotations

import hashlib
from typing import Any

from core.db import loads

MAX_CHAIN = 25          # a reporting line deeper than this is treated as a cycle


def _q(k: Any, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    return k.store.query(sql, params)


def _one(k: Any, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    return k.store.one(sql, params)


# ── reading the structure ─────────────────────────────────────────────────────

def company(k: Any) -> dict[str, Any] | None:
    return _one(k, "SELECT * FROM org_companies ORDER BY id LIMIT 1")


def entities(k: Any) -> list[dict[str, Any]]:
    return _q(k, "SELECT * FROM org_entities ORDER BY id")


def branches(k: Any) -> list[dict[str, Any]]:
    return _q(k, "SELECT * FROM org_branches ORDER BY id")


def departments(k: Any) -> list[dict[str, Any]]:
    return _q(k, "SELECT * FROM org_departments ORDER BY name")


def positions(k: Any) -> list[dict[str, Any]]:
    return _q(k, "SELECT * FROM org_positions ORDER BY department_id, grade, title")


def entity(k: Any, entity_id: str | None) -> dict[str, Any] | None:
    return _one(k, "SELECT * FROM org_entities WHERE id=?", (entity_id,)) if entity_id else None


def branch(k: Any, branch_id: str | None) -> dict[str, Any] | None:
    return _one(k, "SELECT * FROM org_branches WHERE id=?", (branch_id,)) if branch_id else None


def department(k: Any, department_id: str | None) -> dict[str, Any] | None:
    return _one(k, "SELECT * FROM org_departments WHERE id=?", (department_id,)) if department_id else None


def position(k: Any, position_id: str | None) -> dict[str, Any] | None:
    return _one(k, "SELECT * FROM org_positions WHERE id=?", (position_id,)) if position_id else None


# ── one person ────────────────────────────────────────────────────────────────

def placement(k: Any, person_id: str) -> dict[str, Any] | None:
    return _one(k, "SELECT * FROM org_placements WHERE person_id=?", (person_id,))


def manager_of(k: Any, person_id: str) -> str | None:
    row = placement(k, person_id)
    return row["manager_id"] if row else None


def department_of(k: Any, person_id: str) -> dict[str, Any] | None:
    return department(k, (placement(k, person_id) or {}).get("department_id"))


def entity_of(k: Any, person_id: str) -> dict[str, Any] | None:
    return entity(k, (placement(k, person_id) or {}).get("entity_id"))


def branch_of(k: Any, person_id: str) -> dict[str, Any] | None:
    return branch(k, (placement(k, person_id) or {}).get("branch_id"))


def position_of(k: Any, person_id: str) -> dict[str, Any] | None:
    return position(k, (placement(k, person_id) or {}).get("position_id"))


def state_of(k: Any, person_id: str) -> str | None:
    """The state whose labour rules apply: the state of the branch the person works from."""
    b = branch_of(k, person_id)
    return b["state"] if b else None


def chain_up(k: Any, person_id: str) -> list[str]:
    """Manager, manager's manager, … up to the top. Stops (without looping) if the data has a cycle."""
    chain: list[str] = []
    seen = {person_id}
    current = manager_of(k, person_id)
    while current and current not in seen and len(chain) < MAX_CHAIN:
        chain.append(current)
        seen.add(current)
        current = manager_of(k, current)
    return chain


def reports_of(k: Any, manager_id: str) -> list[str]:
    """Direct reports."""
    return [r["person_id"] for r in _q(k, "SELECT person_id FROM org_placements WHERE manager_id=? ORDER BY person_id", (manager_id,))]


def all_reports_of(k: Any, manager_id: str) -> list[str]:
    """Everyone below a manager, at any depth."""
    out: list[str] = []
    frontier = [manager_id]
    seen = {manager_id}
    while frontier:
        nxt = []
        for m in frontier:
            for r in reports_of(k, m):
                if r not in seen:
                    seen.add(r)
                    out.append(r)
                    nxt.append(r)
        frontier = nxt
    return out


def is_above(k: Any, manager_id: str, person_id: str) -> bool:
    """True when ``manager_id`` is somewhere in ``person_id``'s reporting line."""
    return manager_id in chain_up(k, person_id)


def people_in(k: Any, unit_id: str) -> list[str]:
    """Everyone placed in a department (DEP-…), legal entity (ENT-…) or branch (BR-…)."""
    prefixes = {"DEP-": "department_id", "ENT-": "entity_id", "BR-": "branch_id"}
    column = next((col for prefix, col in prefixes.items() if unit_id.startswith(prefix)), None)
    if column is None:
        raise ValueError(f"{unit_id} is not a department, entity or branch id")
    return [r["person_id"] for r in _q(k, f"SELECT person_id FROM org_placements WHERE {column}=? ORDER BY person_id", (unit_id,))]


def person_for_user(k: Any, user: dict[str, Any]) -> str | None:
    """The employee record of a signed-in user: ``person_id`` from users.yaml, else the person whose
    ``attrs.user_id`` names them (staff accounts such as managers and HR)."""
    if user.get("person_id"):
        return str(user["person_id"])
    row = _one(k, "SELECT id FROM people WHERE json_extract(attrs, '$.user_id') = ?", (user.get("id"),))
    return row["id"] if row else None


def find_cycles(managers: dict[str, str | None]) -> list[list[str]]:
    """Reporting cycles in a person → manager map (pure; the importer uses it before writing anything).

    Each cycle is returned once, as the list of people in it, starting from its smallest ID.
    """
    cycles: list[list[str]] = []
    seen_cycles: set[frozenset[str]] = set()
    for start in sorted(managers):
        path: list[str] = []
        index: dict[str, int] = {}
        current: str | None = start
        while current is not None and current in managers and current not in index:
            index[current] = len(path)
            path.append(current)
            current = managers.get(current)
        if current is not None and current in index:
            loop = path[index[current]:]
            key = frozenset(loop)
            if key not in seen_cycles:
                seen_cycles.add(key)
                first = loop.index(min(loop))
                cycles.append(loop[first:] + loop[:first])
    return cycles


def manager_map(k: Any) -> dict[str, str | None]:
    return {r["person_id"]: r["manager_id"] for r in _q(k, "SELECT person_id, manager_id FROM org_placements")}


# ── writing the structure (all upserts: safe to re-run) ───────────────────────

def upsert_company(k: Any, company_id: str, name: str) -> None:
    with k.store.tx() as conn:
        conn.execute("INSERT INTO org_companies (id, name) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name",
                     (company_id, name))


def upsert_entity(k: Any, entity_id: str, *, company_id: str, name: str, country: str, state: str | None = None,
                  pan: str | None = None, tan: str | None = None, pf_registration: str | None = None,
                  kind: str | None = None) -> None:
    with k.store.tx() as conn:
        conn.execute(
            "INSERT INTO org_entities (id, company_id, name, country, state, pan, tan, pf_registration, kind) VALUES (?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET company_id=excluded.company_id, name=excluded.name, country=excluded.country, "
            "state=excluded.state, pan=excluded.pan, tan=excluded.tan, pf_registration=excluded.pf_registration, kind=excluded.kind",
            (entity_id, company_id, name, country, state, pan, tan, pf_registration, kind))


def upsert_branch(k: Any, branch_id: str, *, entity_id: str, name: str, city: str, state: str | None,
                  state_code: str | None, country: str) -> None:
    with k.store.tx() as conn:
        conn.execute(
            "INSERT INTO org_branches (id, entity_id, name, city, state, state_code, country) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET entity_id=excluded.entity_id, name=excluded.name, city=excluded.city, "
            "state=excluded.state, state_code=excluded.state_code, country=excluded.country",
            (branch_id, entity_id, name, city, state, state_code, country))


def upsert_department(k: Any, department_id: str, *, company_id: str, name: str, code: str,
                      head_person_id: str | None = None) -> None:
    with k.store.tx() as conn:
        conn.execute(
            "INSERT INTO org_departments (id, company_id, name, code, head_person_id) VALUES (?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET company_id=excluded.company_id, name=excluded.name, code=excluded.code, "
            "head_person_id=COALESCE(excluded.head_person_id, org_departments.head_person_id)",
            (department_id, company_id, name, code, head_person_id))


def band_for(k: Any, grade: str) -> str | None:
    """Grade → band comes from the org policy pack, not from code."""
    decision = k.registry.pack("org", k.clock.today()).evaluate({"grade": grade})
    return decision.outputs.get("band") if decision.ok else None


def position_id_for(department_id: str, title: str, grade: str) -> str:
    """Deterministic, so the same (department, title, grade) is always the same position."""
    digest = hashlib.sha1(f"{department_id}|{title.strip().lower()}|{grade}".encode()).hexdigest()[:6].upper()
    return f"POS-{digest}"


def ensure_position(k: Any, department_id: str, title: str, grade: str) -> str:
    position_id = position_id_for(department_id, title, grade)
    with k.store.tx() as conn:
        conn.execute("INSERT INTO org_positions (id, department_id, title, grade, band) VALUES (?,?,?,?,?) "
                     "ON CONFLICT(id) DO NOTHING", (position_id, department_id, title.strip(), grade, band_for(k, grade)))
    return position_id


def place(k: Any, person_id: str, *, branch_id: str, department_id: str, title: str, grade: str,
          manager_id: str | None, actor: str, reason: str) -> str:
    """Put a person in the tree (entity follows the branch) and keep the legacy attrs in step.

    Returns ``created``, ``changed`` or ``unchanged`` (see ``SystemOfRecord.place``).
    """
    b = branch(k, branch_id)
    d = department(k, department_id)
    if b is None:
        raise KeyError(f"unknown branch {branch_id}")
    if d is None:
        raise KeyError(f"unknown department {department_id}")
    manager = k.sor.person(manager_id) if manager_id else None
    if manager_id and manager is None:
        raise KeyError(f"unknown manager {manager_id}")
    if manager_id == person_id:
        raise ValueError(f"{person_id} cannot report to themselves")
    position_id = ensure_position(k, department_id, title, grade)
    attrs: dict[str, Any] = {"org_unit": d["code"], "grade": grade, "role_title": title,
                             "location": b["state_code"] or b["city"],
                             "manager_id": manager_id, "manager_name": manager["display_name"] if manager else None}
    return k.sor.place(person_id, {"entity_id": b["entity_id"], "branch_id": branch_id, "department_id": department_id,
                                   "position_id": position_id, "manager_id": manager_id},
                       attrs=attrs, actor=actor, reason=reason)


# ── views ─────────────────────────────────────────────────────────────────────

def directory_rows(k: Any) -> list[dict[str, Any]]:
    """One flat row per placed person, with names resolved (job information only, never PII)."""
    rows = _q(k, """
        SELECT p.id, p.display_name, p.attrs, pl.manager_id, m.display_name AS manager_name,
               pl.department_id, d.name AS department, d.code AS department_code,
               pl.branch_id, b.city, b.state, pl.entity_id, e.name AS entity,
               pos.title, pos.grade, pos.band
        FROM org_placements pl
        JOIN people p ON p.id = pl.person_id
        LEFT JOIN people m ON m.id = pl.manager_id
        LEFT JOIN org_departments d ON d.id = pl.department_id
        LEFT JOIN org_branches b ON b.id = pl.branch_id
        LEFT JOIN org_entities e ON e.id = pl.entity_id
        LEFT JOIN org_positions pos ON pos.id = pl.position_id
        ORDER BY p.display_name""")
    for r in rows:
        attrs = loads(r.pop("attrs"), {})
        r["status"] = attrs.get("status")
        r["work_email"] = attrs.get("email")
        r["date_of_joining"] = attrs.get("date_of_joining")
    return rows
