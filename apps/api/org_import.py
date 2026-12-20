"""People importer: CSV → column mapping → validation report → dry run → import.

CSV only. openpyxl is not installed and we don't add dependencies for the demo, so an Excel
file is saved as CSV first (Excel: File → Save As → CSV UTF-8). The browser reads the file
and sends its text, so no upload library is needed either.

Safe to re-run:
* people are matched on employee ID, so a re-import updates and never duplicates;
* a row that matches what is on file is "unchanged" and writes nothing;
* ``apply`` takes an idempotency key; a retried request with the same key returns the first
  result instead of importing again.

Nothing is written unless the whole sheet passes: one error blocks the import.
Personal identifiers (PAN, bank, phone, date of birth…) are never imported this way;
those columns are ignored and named in the report.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import datetime
from typing import Any

from core import org
from core.audit import AuditEntry
from core.db import dumps, loads

MAX_ROWS = 5000

# key, label, required, hint
COLUMNS: list[tuple[str, str, bool, str]] = [
    ("employee_id", "Employee ID", True, "EMP- followed by digits, e.g. EMP-8001"),
    ("full_name", "Full name", True, ""),
    ("job_title", "Job title", True, ""),
    ("grade", "Grade", True, "L1 to L8"),
    ("department", "Department", True, "name or code, e.g. Engineering or ENG"),
    ("branch", "Branch", True, "city, e.g. Bengaluru"),
    ("manager_id", "Manager's employee ID", False, "empty only for the person at the top"),
    ("date_of_joining", "Date of joining", True, "YYYY-MM-DD or DD/MM/YYYY"),
    ("work_email", "Work email", False, ""),
    ("employment_type", "Employment type", False, "permanent, fixed_term, contract or intern"),
    ("status", "Status", False, "active or pre_joining"),
]
LABEL = {key: label for key, label, _req, _hint in COLUMNS}

# Header spellings we recognise for each column (lower-case, spaces and punctuation collapsed).
SYNONYMS: dict[str, list[str]] = {
    "employee_id": ["employee id", "emp id", "employee no", "employee number", "emp code", "employee code", "id"],
    "full_name": ["full name", "name", "employee name"],
    "job_title": ["job title", "title", "designation", "role"],
    "grade": ["grade", "level", "job grade"],
    "department": ["department", "dept", "function"],
    "branch": ["branch", "location", "office", "city", "work location"],
    "manager_id": ["manager id", "manager", "reports to", "reporting manager", "reporting manager id", "manager employee id", "managers employee id"],
    "date_of_joining": ["date of joining", "doj", "joining date", "start date", "joined on"],
    "work_email": ["work email", "email", "official email", "company email"],
    "employment_type": ["employment type", "type", "contract type"],
    "status": ["status", "employee status"],
}
PERSONAL_DATA = ["pan", "aadhaar", "aadhar", "bank", "account", "ifsc", "phone", "mobile", "dob", "birth", "uan",
                 "personal email", "address", "passport", "salary", "ctc", "gender", "religion", "caste"]
EMP_ID = re.compile(r"^EMP-\d{3,6}$")


def _norm(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", header.lower().replace("'", "").replace("’", "")).strip()


def parse_csv(text: str) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    rows = [r for r in reader]
    if not rows:
        return [], []
    headers = [h.strip() for h in rows[0]]
    body = []
    for values in rows[1:]:
        if not any(v.strip() for v in values):
            body.append({})                      # keep row numbers aligned with the spreadsheet
            continue
        body.append({h: (values[i].strip() if i < len(values) else "") for i, h in enumerate(headers)})
    return headers, body


def suggest_mapping(headers: list[str]) -> dict[str, str | None]:
    normalised = {_norm(h): h for h in headers}
    mapping: dict[str, str | None] = {}
    for key, _label, _req, _hint in COLUMNS:
        mapping[key] = next((normalised[s] for s in [key.replace("_", " "), *SYNONYMS.get(key, [])] if s in normalised), None)
    return mapping


def _personal_columns(headers: list[str], mapping: dict[str, str | None]) -> list[dict[str, str]]:
    used = {h for h in mapping.values() if h}
    out = []
    for h in headers:
        if h in used:
            continue
        n = _norm(h)
        if any(re.search(rf"\b{re.escape(word)}\b", n) for word in PERSONAL_DATA):
            out.append({"column": h, "reason": "Looks like personal or sensitive data. It is not imported here; "
                                              "personal identifiers are collected through onboarding, with consent and a purpose."})
        else:
            out.append({"column": h, "reason": "Not used by the importer."})
    return out


def parse_date(value: str) -> str | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _match(value: str, options: list[dict[str, Any]], keys: list[str]) -> str | None:
    v = value.strip().lower()
    for o in options:
        if any(str(o.get(key) or "").lower() == v for key in keys):
            return o["id"]
    return None


def check(k: Any, text: str, mapping: dict[str, str | None] | None = None) -> dict[str, Any]:
    """Validate a sheet and work out what an import would do. Writes nothing."""
    headers, raw_rows = parse_csv(text)
    mapping = {**suggest_mapping(headers), **{key: v for key, v in (mapping or {}).items() if key in LABEL}}
    mapping = {key: (v if v in headers else None) for key, v in mapping.items()}
    pack = k.registry.pack("org", k.clock.today())
    statuses = set(pack.tables.get("importable_status") or {})
    types = set(pack.tables.get("employment_types") or {})
    departments, branches = org.departments(k), org.branches(k)

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def err(row: int | None, column: str | None, message: str, emp: str | None = None) -> None:
        errors.append({"row": row, "column": LABEL.get(column or "", column), "employee_id": emp, "message": message})

    if not headers:
        err(None, None, "The file is empty. Download the template to see the expected columns.")
    for key, label, required, _hint in COLUMNS:
        if required and headers and not mapping.get(key):
            err(None, key, f"No column is mapped to “{label}”. Pick one in the mapping step.")
    if len(raw_rows) > MAX_ROWS:
        err(None, None, f"The sheet has {len(raw_rows)} rows; the limit is {MAX_ROWS}. Split it into smaller files.")
        raw_rows = raw_rows[:MAX_ROWS]

    # ── row by row ─────────────────────────────────────────────────────────────
    rows: list[dict[str, Any]] = []
    first_seen: dict[str, int] = {}
    for index, raw in enumerate(raw_rows):
        line = index + 2                        # row 1 is the header
        if not raw:
            continue
        get = lambda key: (raw.get(mapping[key]) or "").strip() if mapping.get(key) else ""  # noqa: E731
        emp = get("employee_id").upper()
        row = {"row": line, "employee_id": emp, "full_name": get("full_name"), "job_title": get("job_title"),
               "grade": get("grade").upper(), "manager_id": get("manager_id").upper() or None,
               "work_email": get("work_email") or None, "employment_type": (get("employment_type") or "").lower() or None,
               "status": (get("status") or "").lower() or None, "errors": 0}
        before = len(errors)
        if not emp:
            err(line, "employee_id", "Employee ID is empty.")
        elif not EMP_ID.match(emp):
            err(line, "employee_id", f"“{emp}” is not an employee ID (expected EMP- and digits, e.g. EMP-8001).", emp)
        elif emp in first_seen:
            err(line, "employee_id", f"{emp} appears twice: rows {first_seen[emp]} and {line}.", emp)
        else:
            first_seen[emp] = line
        for key in ("full_name", "job_title"):
            if not row[key]:
                err(line, key, f"{LABEL[key]} is empty.", emp)
        if not row["grade"]:
            err(line, "grade", "Grade is empty.", emp)
        elif not pack.evaluate({"grade": row["grade"]}).outputs.get("band"):
            err(line, "grade", f"Grade “{row['grade']}” is not in the grade table ({pack.ref}).", emp)
        dept_value = get("department")
        row["department_id"] = _match(dept_value, departments, ["id", "code", "name"]) if dept_value else None
        if not row["department_id"]:
            err(line, "department", f"Unknown department “{dept_value}”. Known: {', '.join(d['name'] for d in departments)}." if dept_value
                else "Department is empty.", emp)
        branch_value = get("branch")
        row["branch_id"] = _match(branch_value, branches, ["id", "city", "name"]) if branch_value else None
        if not row["branch_id"]:
            err(line, "branch", f"Unknown branch “{branch_value}”. Known: {', '.join(b['city'] for b in branches)}." if branch_value
                else "Branch is empty.", emp)
        doj_value = get("date_of_joining")
        row["date_of_joining"] = parse_date(doj_value) if doj_value else None
        if not row["date_of_joining"]:
            err(line, "date_of_joining", f"“{doj_value}” is not a date (use YYYY-MM-DD or DD/MM/YYYY)." if doj_value
                else "Date of joining is empty.", emp)
        if row["employment_type"] and row["employment_type"] not in types:
            err(line, "employment_type", f"Employment type “{row['employment_type']}” must be one of {', '.join(sorted(types))}.", emp)
        if row["status"] and row["status"] not in statuses:
            err(line, "status", f"Status “{row['status']}” must be one of {', '.join(sorted(statuses))}.", emp)
        if row["manager_id"] and row["manager_id"] == emp:
            err(line, "manager_id", "A person cannot be their own manager.", emp)
        existing = k.sor.person(emp) if emp else None
        if existing and existing["kind"] != "employee":
            err(line, "employee_id", f"{emp} is on file but is not an employee record.", emp)
        row["existing"] = existing
        row["errors"] = len(errors) - before
        rows.append(row)

    # ── across rows: managers and reporting loops ──────────────────────────────
    in_file = {r["employee_id"] for r in rows if r["employee_id"]}
    for r in rows:
        m = r["manager_id"]
        if m and m not in in_file and k.sor.person(m) is None:
            err(r["row"], "manager_id", f"Manager {m} is not on file and not in this sheet.", r["employee_id"])
            r["errors"] += 1
        elif not m:
            warnings.append({"row": r["row"], "employee_id": r["employee_id"],
                             "message": "No manager given: this person will sit at the top of the org chart."})
    managers = org.manager_map(k)
    managers.update({r["employee_id"]: r["manager_id"] for r in rows if r["employee_id"]})
    row_of = {r["employee_id"]: r for r in rows}
    for loop in org.find_cycles(managers):
        if not any(p in row_of for p in loop):
            continue                             # an old loop already on file; not this sheet's doing
        path = " → ".join(loop + [loop[0]])
        for person in loop:
            if person in row_of:
                err(row_of[person]["row"], "manager_id", f"Reporting loop: {path}.", person)
                row_of[person]["errors"] += 1

    # ── what would change ─────────────────────────────────────────────────────
    for r in rows:
        if r["errors"]:
            r["action"], r["changes"] = "error", []
        elif r["existing"] is None:
            r["action"], r["changes"] = "create", []
        else:
            r["changes"] = _diff(k, r)
            r["action"] = "update" if r["changes"] else "unchanged"
    counts = {a: sum(1 for r in rows if r["action"] == a) for a in ("create", "update", "unchanged")}
    summary = {**counts, "errors": len(errors), "warnings": len(warnings), "rows": len(rows)}
    return {
        "file_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "headers": headers, "mapping": mapping, "ignored_columns": _personal_columns(headers, mapping),
        "columns": [{"key": key, "label": label, "required": req, "hint": hint} for key, label, req, hint in COLUMNS],
        "errors": errors, "warnings": warnings, "summary": summary,
        "summary_text": f"{counts['create']} to create, {counts['update']} to update, {counts['unchanged']} unchanged, "
                        f"{len(errors)} error{'s' if len(errors) != 1 else ''}",
        "rows": [{key: v for key, v in r.items() if key != "existing"} for r in rows],
        "policy": pack.ref,
    }


def _diff(k: Any, r: dict[str, Any]) -> list[dict[str, Any]]:
    person = r["existing"]
    a = person["attrs"]
    place = org.placement(k, r["employee_id"]) or {}
    wanted = {
        "full_name": (person["display_name"], r["full_name"]),
        "job_title": (a.get("role_title"), r["job_title"]),
        "grade": (a.get("grade"), r["grade"]),
        "date_of_joining": (a.get("date_of_joining"), r["date_of_joining"]),
        "department": (place.get("department_id"), r["department_id"]),
        "branch": (place.get("branch_id"), r["branch_id"]),
        "manager_id": (place.get("manager_id"), r["manager_id"]),
    }
    if r["work_email"]:
        wanted["work_email"] = (a.get("email"), r["work_email"])
    if r["employment_type"]:
        wanted["employment_type"] = (a.get("employment_type"), r["employment_type"])
    if r["status"]:
        wanted["status"] = (a.get("status"), r["status"])
    return [{"field": LABEL[key], "from": old, "to": new} for key, (old, new) in wanted.items() if old != new]


def apply(k: Any, text: str, mapping: dict[str, str | None] | None, *, actor: str, idempotency_key: str) -> dict[str, Any]:
    """Import the sheet if it passes. Same idempotency key again → the first result, nothing re-run."""
    if not idempotency_key:
        return {"ok": False, "error": "An idempotency key is required."}
    reference = f"org.import:{idempotency_key}"
    prior = k.store.one("SELECT data FROM sor_effects WHERE reference=?", (reference,))
    if prior:
        return {**loads(prior["data"], {}), "replayed": True}
    report = check(k, text, mapping)
    if report["errors"]:
        return {"ok": False, "error": f"Nothing was imported: the sheet has {report['summary']['errors']} error(s). Fix them and check again.",
                "report": report}
    rows = [r for r in report["rows"] if r["action"] in ("create", "update")]
    created = updated = 0
    with k.store.tx() as conn:
        for r in rows:                          # people first, so every manager exists before placement
            if r["action"] == "create":
                attrs = {"status": r["status"] or "active", "grade": r["grade"], "role_title": r["job_title"],
                         "employment_type": r["employment_type"] or "permanent", "date_of_joining": r["date_of_joining"],
                         "start_date": r["date_of_joining"], "email": r["work_email"], "contract_notice_days": None,
                         "leave_balance": {"earned": 0.0, "casual": 0.0, "sick": 0.0}, "imported": True}
                k.sor.create_person(r["employee_id"], "employee", r["full_name"], attrs, actor=actor)
                k.sor.add_spell(f"SP-{r['employee_id']}-1", r["employee_id"], r["date_of_joining"], attrs["employment_type"], r["grade"])
                created += 1
            else:
                person = k.sor.person(r["employee_id"])
                if person["display_name"] != r["full_name"]:
                    k.sor.rename(r["employee_id"], r["full_name"], actor, "people import")
                changes = {"date_of_joining": r["date_of_joining"]}
                for key, attr in (("work_email", "email"), ("employment_type", "employment_type"), ("status", "status")):
                    if r[key]:
                        changes[attr] = r[key]
                changes = {a: v for a, v in changes.items() if person["attrs"].get(a) != v}
                if changes:
                    k.sor.update_attrs(r["employee_id"], changes, actor, "people import")
                updated += 1
        for r in rows:
            org.place(k, r["employee_id"], branch_id=r["branch_id"], department_id=r["department_id"], title=r["job_title"],
                      grade=r["grade"], manager_id=r["manager_id"], actor=actor, reason="people import")
        result = {"ok": True, "created": created, "updated": updated, "unchanged": report["summary"]["unchanged"],
                  "summary_text": f"{created} created, {updated} updated, {report['summary']['unchanged']} unchanged",
                  "file_sha256": report["file_sha256"], "idempotency_key": idempotency_key}
        seq = k.audit.append(AuditEntry(
            actor=actor, action="org.import", kind="human", outcome="ok",
            inputs={"file_sha256": report["file_sha256"], "rows": report["summary"]["rows"], "idempotency_key": idempotency_key,
                    "people": [r["employee_id"] for r in rows]},
            policy_versions=[report["policy"]], detail={"created": created, "updated": updated,
                                                        "unchanged": report["summary"]["unchanged"]}))
        result["audit_seq"] = seq
        conn.execute("INSERT INTO sor_effects (reference, op, data, at) VALUES (?,?,?,?)",
                     (reference, "org.import", dumps(result), k.clock.now_iso()))
    return result


def template_csv() -> str:
    """The sample file shipped at data/import_template.csv."""
    from pathlib import Path

    return (Path(__file__).resolve().parents[2] / "data" / "import_template.csv").read_text()
