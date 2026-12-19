"""Career demo data. SYNTHETIC.

Rahul Menon (EMP-3310, Software Engineer for 4 years) has three skills his manager confirmed and one ("Mentoring
others") he added himself that is not confirmed yet, so My career says "1 skill away from Senior Engineer". His
manager Rohan Das (USR-111) can confirm it from My career → My team, which makes him ready. No request is seeded:
"I'm interested" is part of the demo.
"""
from __future__ import annotations

from typing import Any

RAHUL = "EMP-3310"
CONFIRMED = ["system_design", "code_review", "cloud_basics"]
DECLARED = ["mentoring"]


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _career_service as svc

    svc._ensure(kernel)
    now = kernel.clock.now_iso()
    with kernel.store.tx() as conn:
        for skill in CONFIRMED:
            conn.execute("INSERT OR IGNORE INTO career_skills (person_id, skill, status, declared_at, confirmed_by, confirmed_at) "
                         "VALUES (?,?,?,?,?,?)", (RAHUL, skill, "confirmed", now, "Rohan Das", now))
        for skill in DECLARED:
            conn.execute("INSERT OR IGNORE INTO career_skills (person_id, skill, status, declared_at) VALUES (?,?,?,?)",
                         (RAHUL, skill, "declared", now))
    return {"skills_seeded": len(CONFIRMED) + len(DECLARED)}
