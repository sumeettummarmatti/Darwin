"""Org model: helpers, the seeded tree, cycle detection and the importer (idempotency, validation)."""

from __future__ import annotations

from pathlib import Path

from apps.api import org_import
from core import org

TEMPLATE = (Path(__file__).resolve().parents[2] / "data" / "import_template.csv").read_text()
HEADER = TEMPLATE.splitlines()[0]


def _sheet(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


# ── helpers on the seeded tree ────────────────────────────────────────────────

def test_helpers_return_the_right_manager_and_chain(kernel):
    assert org.manager_of(kernel, "EMP-3310") == "EMP-2101"                    # Rahul → Rohan
    assert org.chain_up(kernel, "EMP-3310") == ["EMP-2101", "EMP-1114", "EMP-1001"]
    assert org.chain_up(kernel, "EMP-4821")[0] == "EMP-1102"                   # Meera → Arjun Mehta
    assert "EMP-3310" in org.reports_of(kernel, "EMP-2101")
    assert org.department_of(kernel, "EMP-3310")["code"] == "ENG"
    assert org.branch_of(kernel, "EMP-3310")["city"] == "Bengaluru"
    assert org.entity_of(kernel, "EMP-3310")["id"] == "ENT-VTSL"
    assert org.state_of(kernel, "EMP-3310") == "Karnataka"
    assert "EMP-3310" in org.people_in(kernel, "DEP-ENG") and "EMP-3310" in org.people_in(kernel, "BR-BLR")
    assert org.is_above(kernel, "EMP-1114", "EMP-3310") and not org.is_above(kernel, "EMP-3310", "EMP-1114")


def test_seed_keeps_existing_people_and_links_staff_accounts(kernel):
    for pid in ("EMP-3310", "EMP-4821", "EMP-2207", "EMP-2101"):
        assert org.placement(kernel, pid) is not None
    assert kernel.sor.person("EMP-4821")["attrs"]["manager_name"] == "Arjun Mehta"
    assert kernel.sor.person("EMP-3310")["attrs"]["org_unit"] == "ENG"        # legacy attrs still there for workflows
    users = {u["id"]: u for u in kernel.users()}
    assert org.person_for_user(kernel, users["USR-111"]) == "EMP-2101"
    assert org.person_for_user(kernel, users["USR-102"]) == "EMP-1102"
    assert org.person_for_user(kernel, users["USR-3310"]) == "EMP-3310"
    assert org.department(kernel, "DEP-ENG")["head_person_id"] == org.person_for_user(kernel, users["USR-114"])
    placed = kernel.store.one("SELECT COUNT(*) AS n FROM org_placements")["n"]
    assert 140 <= placed <= 160
    assert org.find_cycles(org.manager_map(kernel)) == []
    assert len(org.entities(kernel)) == 3 and len(org.branches(kernel)) == 5 and len(org.departments(kernel)) == 8


def test_reseeding_changes_nothing(kernel):
    from tools.seed_modules import org as org_seed

    # Modules seeded after org (e.g. reports' past leavers) get placed on the first re-run; after that, nothing moves.
    org_seed.seed(kernel)
    events = kernel.store.one("SELECT COUNT(*) AS n FROM lifecycle_events")["n"]
    org_seed.seed(kernel)
    assert kernel.store.one("SELECT COUNT(*) AS n FROM lifecycle_events")["n"] == events


def test_find_cycles():
    assert org.find_cycles({"A": "B", "B": "C", "C": None}) == []
    assert org.find_cycles({"A": "B", "B": "C", "C": "A", "D": "A"}) == [["A", "B", "C"]]
    assert org.find_cycles({"X": "X"}) == [["X"]]


# ── importer ──────────────────────────────────────────────────────────────────

def test_template_dry_run_then_import(kernel):
    report = org_import.check(kernel, TEMPLATE)
    assert report["errors"] == [], report["errors"]
    assert report["summary"]["create"] == 10 and report["summary_text"].startswith("10 to create, 0 to update")
    assert kernel.sor.person("EMP-8001") is None                               # a dry run writes nothing

    result = org_import.apply(kernel, TEMPLATE, None, actor="human:USR-113", idempotency_key="t1")
    assert result["ok"] and result["created"] == 10 and result["updated"] == 0
    assert org.manager_of(kernel, "EMP-8002") == "EMP-8001"                    # manager created in the same sheet
    assert org.state_of(kernel, "EMP-8004") == "Dubai" and org.entity_of(kernel, "EMP-8004")["id"] == "ENT-VME"
    assert kernel.sor.person("EMP-8002")["attrs"]["date_of_joining"] == "2025-01-15"   # DD/MM/YYYY understood
    audit = kernel.store.query("SELECT * FROM audit WHERE action='org.import'")
    assert len(audit) == 1 and audit[0]["actor"] == "human:USR-113"


def test_reimport_updates_and_never_duplicates(kernel):
    org_import.apply(kernel, TEMPLATE, None, actor="human:USR-113", idempotency_key="first")
    people = kernel.store.one("SELECT COUNT(*) AS n FROM people")["n"]
    again = org_import.apply(kernel, TEMPLATE, None, actor="human:USR-113", idempotency_key="second")
    assert again["created"] == 0 and again["updated"] == 0 and again["unchanged"] == 10
    changed = TEMPLATE.replace("EMP-8004,Diya Menon,Account Manager,L3", "EMP-8004,Diya Menon,Senior Account Manager,L4")
    third = org_import.apply(kernel, changed, None, actor="human:USR-113", idempotency_key="third")
    assert third["created"] == 0 and third["updated"] == 1 and third["unchanged"] == 9
    assert kernel.store.one("SELECT COUNT(*) AS n FROM people")["n"] == people
    assert kernel.sor.person("EMP-8004")["attrs"]["grade"] == "L4"


def test_retry_storm_same_key_imports_once(kernel):
    results = [org_import.apply(kernel, TEMPLATE, None, actor="human:USR-113", idempotency_key="storm") for _ in range(5)]
    assert results[0]["created"] == 10
    assert all(r.get("replayed") for r in results[1:])
    assert len(kernel.store.query("SELECT seq FROM audit WHERE action='org.import'")) == 1
    assert len([e for e in kernel.sor.events("EMP-8001") if e["event"] == "employee.created"]) == 1


def test_validation_report_names_rows(kernel):
    sheet = _sheet(
        "EMP-9001,A One,Engineer,L3,Engineering,Hyderabad,EMP-9002,2024-01-01,,,",       # row 2: loop with 9002
        "EMP-9002,B Two,Engineer,L3,Engineering,Hyderabad,EMP-9001,2024-01-01,,,",       # row 3
        "EMP-9003,C Three,Engineer,L3,Astrology,Hyderabad,EMP-1501,2024-01-01,,,",       # row 4: unknown department
        "EMP-9004,D Four,Engineer,L3,Engineering,Atlantis,EMP-1501,2024-01-01,,,",       # row 5: unknown branch
        "EMP-9005,E Five,Engineer,L3,Engineering,Hyderabad,EMP-4040,2024-01-01,,,",      # row 6: missing manager
        "EMP-9005,E Again,Engineer,L3,Engineering,Hyderabad,EMP-1501,2024-01-01,,,",     # row 7: duplicate id
        "EMP-9006,F Six,Engineer,L3,Engineering,Hyderabad,EMP-1501,31/02/2024,,,",       # row 8: bad date
        "EMP-9007,G Seven,Engineer,L3,Engineering,Hyderabad,EMP-1501,2024-01-01,,,",     # row 9: fine
    )
    report = org_import.check(kernel, sheet)
    by_row = {}
    for e in report["errors"]:
        by_row.setdefault(e["row"], []).append(e["message"])
    assert any("Reporting loop" in m for m in by_row[2]) and any("Reporting loop" in m for m in by_row[3])
    assert any("Unknown department" in m for m in by_row[4])
    assert any("Unknown branch" in m for m in by_row[5])
    assert any("not on file" in m for m in by_row[6])
    assert any("appears twice" in m for m in by_row[7])
    assert any("not a date" in m for m in by_row[8])
    assert 9 not in by_row
    refused = org_import.apply(kernel, sheet, None, actor="human:USR-113", idempotency_key="bad")
    assert refused["ok"] is False and kernel.sor.person("EMP-9007") is None    # one error blocks the whole sheet


def test_loop_through_existing_people_is_caught(kernel):
    # Rohan (EMP-2101) is above Rahul (EMP-3310); making Rohan report to Rahul closes a loop.
    sheet = _sheet("EMP-2101,Rohan Das,Engineering Manager,L6,Engineering,Bengaluru,EMP-3310,2019-06-03,,,")
    report = org_import.check(kernel, sheet)
    assert any("Reporting loop" in e["message"] for e in report["errors"])


def test_personal_data_columns_are_ignored_and_named(kernel):
    sheet = TEMPLATE.replace("Status\n", "Status,PAN\n", 1)
    report = org_import.check(kernel, sheet)
    assert any(c["column"] == "PAN" and "personal" in c["reason"] for c in report["ignored_columns"])
