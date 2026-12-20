"""Organisation: structure, people directory, profile (masked by role), org chart, importer.

Who sees what on a profile comes from policies/org.v1.yaml (rules ORG-002..ORG-006), never from
an `if` here. Revealing a masked field needs a stated purpose and reason; the vault checks the
purpose against the field's DPDP tags and every reveal (or refusal) goes to the history log.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from apps.api import access, org_import
from apps.api.auth import AccessRefused, current_user
from apps.api.routes import kernel
from apps.api.routes import _past_profile as past
from apps.api.routes import _second_manager_service as second
from core import org
from core.audit import AuditEntry
from core.pii import PurposeViolation

router = APIRouter(prefix="/api/org", tags=["org"])

LEVELS = {"hidden": 0, "masked": 1, "full": 2}
PERSONAL_FIELDS = [("pan", "PAN"), ("uan", "UAN (provident fund)"), ("date_of_birth", "Date of birth"),
                   ("bank_account", "Bank account"), ("phone", "Personal phone"), ("personal_email", "Personal email")]
MASK = "•••• •••• ••••"
MIN_REASON = 10


# ── visibility (decided by the org pack) ──────────────────────────────────────

class Viewer:
    """The signed-in person and their relation to whoever's profile they are looking at."""

    def __init__(self, k: Any, user: dict[str, Any]):
        self.k = k
        self.user = user
        self.person_id = org.person_for_user(k, user)
        self.pack = k.registry.pack("org", k.clock.today())

    def relation(self, person_id: str) -> str:
        if self.person_id and self.person_id == person_id:
            return "self"
        if self.person_id and org.is_above(self.k, self.person_id, person_id):
            return "manager"
        return "other"

    def level(self, person_id: str, field: str, relation: str | None = None) -> dict[str, Any]:
        """The most open level any of the viewer's roles allows, with the rule that decided it."""
        relation = relation or self.relation(person_id)
        best: dict[str, Any] = {"visibility": "hidden", "rule_ids": [], "pack": self.pack.ref}
        for role in self.user.get("roles") or [""]:
            d = self.pack.evaluate({"role": role, "field": field, "relation": relation})
            if d.ok and LEVELS[d.outputs["visibility"]] > LEVELS[best["visibility"]]:
                best = {"visibility": d.outputs["visibility"], "rule_ids": d.rule_ids, "pack": self.pack.ref}
        best["revealable"] = best["visibility"] == "masked"
        best["relation"] = relation
        return best


def _why(level: dict[str, Any]) -> str:
    return f"Rule ORG-005 in {level['pack']}"


# ── structure ─────────────────────────────────────────────────────────────────

@router.get("/structure")
def structure(user: dict = Depends(current_user)) -> dict[str, Any]:
    k = kernel()
    counts = {}
    for column in ("entity_id", "branch_id", "department_id"):
        for r in k.store.query(f"SELECT {column} AS id, COUNT(*) AS n FROM org_placements GROUP BY {column}"):
            counts[r["id"]] = r["n"]
    names = {p["id"]: p["display_name"] for p in k.store.query("SELECT id, display_name FROM people")}
    branches = org.branches(k)
    entities = [{**e, "people": counts.get(e["id"], 0),
                 "branches": [{**b, "people": counts.get(b["id"], 0)} for b in branches if b["entity_id"] == e["id"]]}
                for e in org.entities(k)]
    departments = [{**d, "people": counts.get(d["id"], 0), "head_name": names.get(d["head_person_id"])} for d in org.departments(k)]
    grades = sorted({r["grade"] for r in org.positions(k)})
    return {"company": org.company(k), "entities": entities, "departments": departments, "grades": grades,
            "me": org.person_for_user(k, user)}


# ── directory ─────────────────────────────────────────────────────────────────

@router.get("/people")
def directory(q: str = "", department: str = "", branch: str = "", entity: str = "", grade: str = "", status: str = "",
              user: dict = Depends(current_user)) -> dict[str, Any]:
    """Job information only (name, title, department, branch, manager). Open to everyone signed in."""
    rows = org.directory_rows(kernel())
    needle = q.strip().lower()
    out = [r for r in rows
           if (not needle or needle in r["display_name"].lower() or needle in (r["title"] or "").lower() or needle == r["id"].lower())
           and (not department or r["department_id"] == department) and (not branch or r["branch_id"] == branch)
           and (not entity or r["entity_id"] == entity) and (not grade or r["grade"] == grade)
           and (not status or r["status"] == status)]
    return {"total": len(rows), "count": len(out), "people": out[:300]}


# ── profile ───────────────────────────────────────────────────────────────────

def _brief(k: Any, person_id: str | None) -> dict[str, Any] | None:
    if not person_id:
        return None
    p = k.sor.person(person_id)
    if p is None:
        return {"id": person_id, "name": "(not on file)"}
    pos = org.position_of(k, person_id)
    return {"id": person_id, "name": p["display_name"], "title": (pos or {}).get("title") or p["attrs"].get("role_title")}


def _history(k: Any, person_id: str) -> list[dict[str, Any]]:
    items = [{"at": e["at"], "what": e["event"], "by": e["actor"], "source": "record", "detail": e["payload"]}
             for e in k.sor.events(person_id)]
    for a in k.store.query("SELECT seq, at, actor, action, outcome, run_id FROM audit WHERE inputs LIKE ? ORDER BY seq DESC LIMIT 60",
                           (f'%"{person_id}"%',)):
        items.append({"at": a["at"], "what": a["action"], "by": a["actor"], "source": "history log", "outcome": a["outcome"],
                      "audit_seq": a["seq"], "run_id": a["run_id"]})
    for r in k.store.query("SELECT id, workflow, status, created_at FROM workflow_runs WHERE subject=? ORDER BY created_at", (person_id,)):
        items.append({"at": r["created_at"], "what": f"{r['workflow']} started", "by": "workflow", "source": "process",
                      "outcome": r["status"], "run_id": r["id"]})
    return sorted(items, key=lambda i: i["at"] or "", reverse=True)[:80]


def _documents(k: Any, person_id: str) -> list[dict[str, Any]]:
    from core.db import dumps

    docs = [{"title": f"{label} on file", "kind": "personal record", "status": "held in the vault"}
            for field, label in PERSONAL_FIELDS for f in k.vault.fields_for(person_id) if f["field"] == field and not f["deleted_at"]]
    for r in k.mocks.records(limit=2000):
        if person_id in dumps(r.get("data")):
            docs.append({"title": f"{r['system']} {r['kind']}".replace("_", " "), "kind": r["system"], "status": r["status"],
                         "at": r["created_at"]})
    return docs


@router.get("/people/{person_id}")
def profile(person_id: str, user: dict = Depends(current_user)) -> dict[str, Any]:
    k = kernel()
    person = k.sor.person(person_id)
    if person is None or person["kind"] != "employee":
        raise AccessRefused(404, "No employee with that ID.")
    viewer = Viewer(k, user)
    relation = viewer.relation(person_id)
    a = person["attrs"]
    place = org.placement(k, person_id) or {}
    pos, dept, br, ent = (org.position(k, place.get("position_id")), org.department(k, place.get("department_id")),
                          org.branch(k, place.get("branch_id")), org.entity(k, place.get("entity_id")))

    def section(field: str, value: Any) -> dict[str, Any]:
        """A profile section at the level the org pack allows; `value` may be a function (only called if shown)."""
        level = viewer.level(person_id, field, relation)
        out = {"visibility": level["visibility"], "rule": _why(level)}
        if level["visibility"] == "full":
            out["value"] = value() if callable(value) else value
        return out

    personal = []
    hidden_count = 0
    on_file = {f["field"]: f for f in k.vault.fields_for(person_id) if not f["deleted_at"]}
    for field, label in PERSONAL_FIELDS:
        if field not in on_file:
            continue
        level = viewer.level(person_id, field, relation)
        if level["visibility"] == "hidden":
            hidden_count += 1
            continue
        personal.append({"field": field, "label": label, "visibility": level["visibility"], "value": MASK,
                         "revealable": level["revealable"], "purposes": on_file[field]["purposes"]})
    return {
        "id": person_id, "name": person["display_name"], "status": a.get("status"), "relation": relation,
        "job": {"title": (pos or {}).get("title") or a.get("role_title"), "grade": (pos or {}).get("grade") or a.get("grade"),
                "band": (pos or {}).get("band"), "department": (dept or {}).get("name"), "department_id": (dept or {}).get("id"),
                "branch": (br or {}).get("name"), "city": (br or {}).get("city"), "state": (br or {}).get("state"),
                "entity": (ent or {}).get("name"), "entity_id": (ent or {}).get("id"),
                "date_of_joining": a.get("date_of_joining"), "employment_type": a.get("employment_type"), "work_email": a.get("email")},
        "manager": _brief(k, place.get("manager_id")),
        "second_managers": [_brief(k, p) for p in second.managers(k, person_id)], "guides": [_brief(k, p) for p in second.people(k, person_id)],
        "may_set_second": second.may_set(k, user),
        "chain": [_brief(k, p) for p in org.chain_up(k, person_id)],
        "reports": [_brief(k, p) for p in org.reports_of(k, person_id)],
        "personal": personal, "personal_hidden": hidden_count,
        "pay": section("basic_monthly", a.get("basic_monthly")),
        "leave": section("leave_balance", a.get("leave_balance")),
        "documents": section("documents", lambda: _documents(k, person_id)),
        "history": section("history", lambda: access.Viewer(k, user).history(_history(k, person_id))),
        "policy": viewer.pack.ref,
    }


@router.get("/people/{person_id}/on/{day}")
def profile_on(person_id: str, day: str, user: dict = Depends(current_user)) -> dict[str, Any]:
    """The job on a past day, for whoever may already read this person's history."""
    k = kernel()
    person = k.sor.person(person_id)
    if person is None or person["kind"] != "employee":
        raise AccessRefused(404, "No employee with that ID.")
    viewer = Viewer(k, user)
    if viewer.level(person_id, "history", viewer.relation(person_id))["visibility"] != "full":
        raise AccessRefused(403, "You cannot see this person's history.")
    try:
        return past.job_on(k, person_id, day)
    except past.PastRefused as exc:
        raise AccessRefused(exc.status, str(exc)) from None


class RevealBody(BaseModel):
    field: str
    purpose: str
    reason: str = ""


@router.post("/people/{person_id}/reveal")
def reveal(person_id: str, body: RevealBody, user: dict = Depends(current_user)) -> dict[str, Any]:
    """Show one masked field. Needs a purpose the field is tagged for and a reason; always audited."""
    k = kernel()
    viewer = Viewer(k, user)
    level = viewer.level(person_id, body.field)
    dpdp = k.registry.pack("dpdp", k.clock.today())

    def audit(outcome: str, why: str = "") -> int:
        return k.audit.append(AuditEntry(
            actor=f"human:{user['id']}", action="org.reveal_field", kind="human", outcome=outcome,
            inputs={"person": person_id, "field": body.field, "purpose": body.purpose},
            policy_versions=[level["pack"], dpdp.ref], rule_ids=level["rule_ids"],
            detail={"reason": body.reason.strip(), "relation": level["relation"], "why": why}))

    if not level["revealable"]:
        seq = audit("refused", f"visibility is {level['visibility']}")
        raise AccessRefused(403, f"Your role can't reveal this field ({_why(level)}).",
                            {"rule": "ORG-005", "pack": level["pack"], "audit_seq": seq})
    if len(body.reason.strip()) < MIN_REASON:
        raise AccessRefused(400, "Say why you need to see it (a short sentence). The reason is kept in the history log.")
    try:
        value = k.vault.read(person_id, body.field, body.purpose)
    except PurposeViolation as exc:
        seq = audit("refused", str(exc))
        allowed = next((f["purposes"] for f in k.vault.fields_for(person_id) if f["field"] == body.field), [])
        raise AccessRefused(403, f"“{body.purpose}” is not a purpose this field may be used for. "
                                 f"Allowed: {', '.join(allowed) or 'none'} ({dpdp.ref}).",
                            {"pack": dpdp.ref, "allowed_purposes": allowed, "audit_seq": seq}) from None
    seq = audit("ok")
    k.sor.event(person_id, "pii.revealed", {"field": body.field, "purpose": body.purpose, "by": user["id"], "audit_seq": seq},
                f"human:{user['id']}")
    return {"field": body.field, "value": value, "purpose": body.purpose, "audit_seq": seq,
            "note": "This view was written to the history log and to the person's own record."}


# ── org chart ─────────────────────────────────────────────────────────────────

@router.get("/chart")
def chart(user: dict = Depends(current_user)) -> dict[str, Any]:
    k = kernel()
    rows = org.directory_rows(k)
    reports: dict[str, int] = {}
    for r in rows:
        if r["manager_id"]:
            reports[r["manager_id"]] = reports.get(r["manager_id"], 0) + 1
    nodes = [{"id": r["id"], "name": r["display_name"], "title": r["title"], "department": r["department"], "city": r["city"],
              "entity_id": r["entity_id"], "entity": r["entity"], "manager_id": r["manager_id"], "status": r["status"],
              "reports": reports.get(r["id"], 0)} for r in rows]
    return {"entities": org.entities(k), "nodes": nodes, "me": org.person_for_user(k, user)}


# ── importer (HR only: route_roles in the rbac pack) ──────────────────

class ImportBody(BaseModel):
    csv: str
    mapping: dict[str, str | None] | None = None
    idempotency_key: str = ""


@router.get("/import/template")
def import_template(user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"csv": org_import.template_csv(), "filename": "import_template.csv",
            "columns": [{"key": key, "label": label, "required": req, "hint": hint} for key, label, req, hint in org_import.COLUMNS],
            "formats": "CSV only. Save Excel sheets as “CSV UTF-8” first."}


@router.post("/import/check")
def import_check(body: ImportBody, user: dict = Depends(current_user)) -> dict[str, Any]:
    return org_import.check(kernel(), body.csv, body.mapping)


@router.post("/import/apply")
def import_apply(body: ImportBody, user: dict = Depends(current_user)) -> dict[str, Any]:
    result = org_import.apply(kernel(), body.csv, body.mapping, actor=f"human:{user['id']}", idempotency_key=body.idempotency_key)
    if not result.get("ok"):
        raise AccessRefused(422, result.get("error", "Import refused."), {"report": result.get("report")})
    return result
