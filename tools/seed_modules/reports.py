"""Reports demo data. SYNTHETIC: fictional people only.

The main seed has no one who has already left, so attrition and "leavers by month" would be empty. This adds
a dozen past leavers (status exited, with a last working day in the last twelve months) and books a few
days of leave for current employees through the leave workflow, so the leave report has real bookings.
IDs use the RPT- prefix. Deterministic: same seed, same data.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

UNITS = {"ENG": ("engineering", "IN-KA"), "DATA": ("data", "IN-HR"), "PRODUCT": ("product", "IN-HR"),
         "FIN": ("finance", "IN-HR"), "SALES": ("sales", "IN-MH"), "OPS": ("operations", "IN-MH")}
LEAVERS = [  # name, unit, grade, months ago they left, years of service
    ("Nikita Bansal", "ENG", "L3", 1, 2), ("Prateek Arora", "ENG", "L4", 3, 4), ("Gaurav Sethi", "ENG", "L5", 7, 6),
    ("Ritu Malhotra", "SALES", "L2", 2, 1), ("Ankit Tiwari", "SALES", "L3", 5, 3), ("Megha Rawat", "SALES", "L2", 9, 2),
    ("Sahil Khanna", "DATA", "L4", 4, 3), ("Tanya Bhalla", "PRODUCT", "L4", 6, 5), ("Vivek Pandey", "OPS", "L3", 8, 2),
    ("Shalini Dutta", "FIN", "L3", 10, 4), ("Karan Ahuja", "OPS", "L2", 11, 1), ("Bhavna Oberoi", "PRODUCT", "L7", 2, 8),
]


def seed(kernel: Any) -> dict[str, Any]:
    today = date.fromisoformat(kernel.clock.today())
    for n, (name, unit, grade, months_ago, years) in enumerate(LEAVERS, start=1):
        left = (today.replace(day=15) - timedelta(days=30 * months_ago))
        joined = left - timedelta(days=365 * years + 20)
        family, location = UNITS[unit]
        pid = f"RPT-L{n:02d}"
        kernel.sor.create_person(pid, "employee", name, {
            "status": "exited", "grade": grade, "role_family": family, "location": location, "org_unit": unit,
            "employment_type": "permanent", "date_of_joining": joined.isoformat(), "last_working_day": left.isoformat(),
        })
        kernel.sor.add_spell(f"SP-{pid}-1", pid, joined.isoformat(), "permanent", grade, end=left.isoformat())

    # Leave bookings: short casual leave a few weeks ahead, booked by rule through the leave workflow.
    rng = random.Random(7)
    people = [p for p in kernel.sor.people("employee", limit=1000)
              if p["id"].startswith("EMP-5") and (p["attrs"].get("leave_balance") or {}).get("casual", 0) >= 2]
    booked = 0
    for p in people[:10]:
        start = today + timedelta(days=rng.randint(5, 40))
        kernel.orchestrator.start("leave", subject_id=p["id"], principal=kernel.principal("USR-103"),
                                  inputs={"person_id": p["id"], "leave_type": "casual", "days": 1, "start_date": start.isoformat()})
        booked += 1
    return {"leavers": len(LEAVERS), "leave_runs": booked}
