"""Demo organisation for the people directory and org chart. SYNTHETIC: every name, company and
registration number here is fictional.

Voyagent Group (a made-up travel-tech group) has three legal entities, five branches and eight
departments. The people the main seed already created keep their IDs and are placed in the tree;
staff accounts in data/seed/users.yaml get an employee record linked by ``attrs.user_id``; about
55 more employees fill out the Hyderabad and Dubai teams, for roughly 150 people in all.

Deterministic (own seeded RNG), and every write is an upsert, so running it twice changes nothing.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

from core import org
from tools.seed import BASIC, FIRST, LAST, _pii, paid

ACTOR = "system:seed"
COMPANY = ("CMP-VOY", "Voyagent Group")

ENTITIES = [
    # id, name, country, state, kind, PAN, TAN, PF registration (all synthetic)
    ("ENT-VTPL", "Voyagent Technologies Pvt Ltd", "India", "Haryana", "Indian parent", "SYNCP0001V", "SYNT00001V", "SYN/GGN/0000001"),
    ("ENT-VTSL", "Voyagent Travel Services Pvt Ltd", "India", "Karnataka", "Indian subsidiary", "SYNCP0002V", "SYNT00002V", "SYN/BLR/0000002"),
    ("ENT-VME", "Voyagent Middle East FZ-LLC", "United Arab Emirates", "Dubai", "Overseas subsidiary", None, None, None),
]

BRANCHES = [
    # id, entity, name, city, state, state code, country
    ("BR-GGN", "ENT-VTPL", "Gurugram head office", "Gurugram", "Haryana", "IN-HR", "India"),
    ("BR-BOM", "ENT-VTPL", "Mumbai office", "Mumbai", "Maharashtra", "IN-MH", "India"),
    ("BR-BLR", "ENT-VTSL", "Bengaluru tech centre", "Bengaluru", "Karnataka", "IN-KA", "India"),
    ("BR-HYD", "ENT-VTSL", "Hyderabad tech centre", "Hyderabad", "Telangana", "IN-TG", "India"),
    ("BR-DXB", "ENT-VME", "Dubai office", "Dubai", "Dubai", "AE-DU", "United Arab Emirates"),
]

# code (= the org_unit workflows already use) → (department id, name, role family, IC titles)
DEPARTMENTS = {
    "ENG": ("DEP-ENG", "Engineering", "engineering", ["Software Engineer", "Senior Software Engineer", "QA Engineer"]),
    "DATA": ("DEP-DATA", "Data & Analytics", "data", ["Data Analyst", "Data Engineer"]),
    "PRODUCT": ("DEP-PRODUCT", "Product", "product", ["Product Manager", "Product Designer"]),
    "FIN": ("DEP-FIN", "Finance", "finance", ["Finance Associate", "Accountant"]),
    "SALES": ("DEP-SALES", "Sales", "sales", ["Account Manager", "Sales Executive"]),
    "OPS": ("DEP-OPS", "Operations", "operations", ["Operations Associate", "Travel Desk Executive"]),
    "HR": ("DEP-HR", "People & HR", "hr", ["HR Associate", "Payroll Associate"]),
    "LEGAL": ("DEP-LEGAL", "Legal & Compliance", "legal", ["Compliance Associate"]),
}
BRANCH_OF_LOCATION = {"IN-KA": "BR-BLR", "IN-HR": "BR-GGN", "IN-MH": "BR-BOM", "IN-TG": "BR-HYD", "AE-DU": "BR-DXB"}

# Leaders and staff accounts: id, name, title, dept code, branch, grade, manager, user account, heads dept
LEADERS = [
    ("EMP-1001", "Raghav Malhotra", "Chief Executive Officer", "OPS", "BR-GGN", "L8", None, None, None),
    ("EMP-1114", "Sameer Kapoor", "Head of Engineering", "ENG", "BR-BLR", "L7", "EMP-1001", "USR-114", "ENG"),
    ("EMP-1201", "Kavita Bhatt", "Head of Product", "PRODUCT", "BR-GGN", "L7", "EMP-1001", None, "PRODUCT"),
    ("EMP-1104", "Vikram Shah", "Finance Controller", "FIN", "BR-GGN", "L7", "EMP-1001", "USR-104", "FIN"),
    ("EMP-1301", "Vivek Anand", "Head of Sales", "SALES", "BR-BOM", "L7", "EMP-1001", None, "SALES"),
    ("EMP-1401", "Meenakshi Sundaram", "Head of Operations", "OPS", "BR-BOM", "L7", "EMP-1001", None, "OPS"),
    ("EMP-1103", "Deepa Krishnan", "HR Head", "HR", "BR-GGN", "L7", "EMP-1001", "USR-103", "HR"),
    ("EMP-1105", "Leela Fernandes", "Legal Counsel", "LEGAL", "BR-GGN", "L7", "EMP-1001", "USR-105", "LEGAL"),
    ("EMP-1102", "Arjun Mehta", "Head of Data & Analytics", "DATA", "BR-GGN", "L6", "EMP-1114", "USR-102", "DATA"),
    ("EMP-1101", "Priya Raman", "HR Business Partner", "HR", "BR-GGN", "L5", "EMP-1103", "USR-101", None),
    ("EMP-1108", "Sana Qureshi", "HR Business Partner", "HR", "BR-BOM", "L5", "EMP-1103", "USR-108", None),
    ("EMP-1113", "Pooja Nair", "HR Operations Lead", "HR", "BR-GGN", "L5", "EMP-1103", "USR-113", None),
    ("EMP-1110", "Ananya Rao", "Talent Acquisition Lead", "HR", "BR-BLR", "L5", "EMP-1103", "USR-110", None),
    ("EMP-1106", "Farah Khan", "Data Protection Officer", "LEGAL", "BR-GGN", "L6", "EMP-1105", "USR-106", None),
    ("EMP-1107", "Ishaan Bose", "Ethics Officer", "LEGAL", "BR-GGN", "L6", "EMP-1105", "USR-107", None),
    ("EMP-1109", "Kabir Singh", "IT Lead", "OPS", "BR-GGN", "L6", "EMP-1401", "USR-109", None),
    ("EMP-1112", "Nikhil Joshi", "Admin & Facilities Lead", "OPS", "BR-GGN", "L5", "EMP-1401", "USR-112", None),
    ("EMP-1501", "Lakshmi Prasad", "Engineering Manager", "ENG", "BR-HYD", "L6", "EMP-1114", None, None),
    ("EMP-1502", "Naveen Reddy", "Data Engineering Manager", "DATA", "BR-HYD", "L6", "EMP-1102", None, None),
    ("EMP-1503", "Zoya Merchant", "Sales Manager", "SALES", "BR-BOM", "L6", "EMP-1301", None, None),
    ("EMP-1504", "Adil Sheikh", "Sales Manager, Middle East", "SALES", "BR-DXB", "L6", "EMP-1301", None, None),
    ("EMP-1505", "Gaurav Iyer", "Finance Manager", "FIN", "BR-GGN", "L6", "EMP-1104", None, None),
    ("EMP-1506", "Ritu Agarwal", "Operations Manager, Middle East", "OPS", "BR-DXB", "L6", "EMP-1401", None, None),
    ("EMP-1507", "Harini Subramanian", "Engineering Manager", "ENG", "BR-BLR", "L6", "EMP-1114", None, None),
]

# Who the main seed's people report to, by department (they keep their own branch).
EXISTING_MANAGER = {"ENG": "EMP-2101", "DATA": "EMP-1102", "PRODUCT": "EMP-1201", "FIN": "EMP-1505",
                    "SALES": "EMP-1503", "OPS": "EMP-1401"}

# New teams: (dept code, branch, manager, how many)
NEW_TEAMS = [
    ("ENG", "BR-HYD", "EMP-1501", 13), ("DATA", "BR-HYD", "EMP-1502", 8), ("SALES", "BR-DXB", "EMP-1504", 8),
    ("OPS", "BR-DXB", "EMP-1506", 5), ("HR", "BR-GGN", "EMP-1113", 4), ("LEGAL", "BR-GGN", "EMP-1105", 3),
    ("ENG", "BR-BLR", "EMP-1507", 6), ("PRODUCT", "BR-GGN", "EMP-1201", 3), ("FIN", "BR-GGN", "EMP-1505", 4),
]
PAY = {**BASIC, "L8": 300000}


def seed(kernel: Any) -> dict[str, Any]:
    rng = random.Random(7)
    today = date.fromisoformat(kernel.clock.today())

    org.upsert_company(kernel, *COMPANY)
    for eid, name, country, state, kind, pan, tan, pf in ENTITIES:
        org.upsert_entity(kernel, eid, company_id=COMPANY[0], name=name, country=country, state=state,
                          pan=pan, tan=tan, pf_registration=pf, kind=kind)
    for bid, eid, name, city, state, code, country in BRANCHES:
        org.upsert_branch(kernel, bid, entity_id=eid, name=name, city=city, state=state, state_code=code, country=country)
    heads = {row[8]: row[0] for row in LEADERS if row[8]}
    heads["ENG"] = "EMP-1114"
    for code, (did, name, _family, _titles) in DEPARTMENTS.items():
        org.upsert_department(kernel, did, company_id=COMPANY[0], name=name, code=code, head_person_id=heads.get(code))

    def new_person(pid: str, name: str, code: str, branch_id: str, grade: str, title: str, *, years: float,
                   user_id: str | None = None) -> None:
        leave = {"earned": float(rng.randint(4, 30)), "casual": float(rng.randint(1, 8)), "sick": float(rng.randint(3, 10))}
        if kernel.sor.person(pid):
            return                               # already seeded: keep the record (random draws above keep re-runs identical)
        n = int(pid.split("-")[1])
        doj = today - timedelta(days=int(years * 365))
        local = name.lower().replace(" ", ".")
        _did, _dname, family, _titles = DEPARTMENTS[code]
        attrs = {
            "status": "active", "grade": grade, "role_family": family, "role_title": title, "org_unit": code,
            "employment_type": "permanent", "date_of_joining": doj.isoformat(), "start_date": doj.isoformat(),
            "basic_monthly": paid(pid, grade, PAY) if not user_id else PAY[grade], "contract_notice_days": None,
            "leave_balance": leave,
            "email": f"{local}@tbo-synthetic.example", "email_local": local,
            "hrbp_id": "USR-101" if code in ("ENG", "PRODUCT", "DATA") else "USR-108",
        }
        if user_id:
            attrs["user_id"] = user_id
        kernel.sor.create_person(pid, "employee", name, attrs, pii=_pii(f"{n % 10000:04d}", "M", n), actor=ACTOR)
        kernel.sor.add_spell(f"SP-{pid}-1", pid, doj.isoformat(), "permanent", grade)

    def place(pid: str, code: str, branch_id: str, title: str, grade: str, manager: str | None) -> str:
        return org.place(kernel, pid, branch_id=branch_id, department_id=DEPARTMENTS[code][0], title=title, grade=grade,
                         manager_id=manager, actor=ACTOR, reason="demo organisation seed")

    # Leaders first, top-down, so every manager exists before their reports are placed.
    for pid, name, title, code, branch_id, grade, _manager, user_id, _heads in LEADERS:
        new_person(pid, name, code, branch_id, grade, title, years=rng.uniform(3, 12), user_id=user_id)
    for pid, _name, title, code, branch_id, grade, manager, _user, _heads in LEADERS:
        place(pid, code, branch_id, title, grade, manager)

    # Rohan Das (EMP-2101) already exists: link him to his sign-in and put him under the Head of Engineering.
    rohan = kernel.sor.person("EMP-2101")
    if rohan and rohan["attrs"].get("user_id") != "USR-111":
        kernel.sor.update_attrs("EMP-2101", {"user_id": "USR-111"}, ACTOR, "link staff account")
    place("EMP-2101", "ENG", "BR-BLR", "Engineering Manager", "L6", "EMP-1114")

    # Everyone the main seed created keeps their ID, department, branch, title and grade.
    placed_existing = 0
    for person in kernel.sor.people("employee", limit=1000):
        a = person["attrs"]
        if org.placement(kernel, person["id"]) is not None or a.get("org_unit") not in EXISTING_MANAGER:
            continue
        place(person["id"], a["org_unit"], BRANCH_OF_LOCATION.get(a.get("location"), "BR-GGN"), a.get("role_title") or "Associate",
              a.get("grade") or "L3", EXISTING_MANAGER[a["org_unit"]])
        placed_existing += 1

    # New teams.
    number = 7000
    for code, branch_id, manager, count in NEW_TEAMS:
        titles = DEPARTMENTS[code][3]
        for _ in range(count):
            pid = f"EMP-{number}"
            number += 1
            grade = rng.choice(["L2", "L3", "L3", "L4", "L4", "L5"])
            title = rng.choice(titles)
            new_person(pid, f"{rng.choice(FIRST)} {rng.choice(LAST)}", code, branch_id, grade, title, years=rng.uniform(0.6, 8))
            place(pid, code, branch_id, title, grade, manager)

    placed = kernel.store.one("SELECT COUNT(*) AS n FROM org_placements")["n"]
    return {"entities": len(ENTITIES), "branches": len(BRANCHES), "departments": len(DEPARTMENTS),
            "people_placed": placed, "existing_people_placed": placed_existing}
