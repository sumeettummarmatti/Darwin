"""Goal progress demo data. SYNTHETIC. Rohan's own agreed goals, some progress, and one piece of work handed to Rahul.

Sorts after the org chart and the review cycle. People with a sign-in go through the page's own functions; the rest of
the team has no sign-in, so their progress is written straight to the table."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _goal_progress_service as svc
    from core.types import Principal

    users = {u["id"]: u for u in kernel.users()}
    rohan, rahul, today = users["USR-111"], users["USR-3310"], date.fromisoformat(kernel.clock.today())
    cycle = kernel.registry.pack("performance", kernel.clock.today()).tables["cycle"]
    due = (today + timedelta(days=40)).isoformat()
    goals = [{"title": "Fares platform ready for the summer peak", "measure": "twice last year's searches at the same speed", "weight": 50, "due": due},
             {"title": "Halve the number of urgent fixes", "measure": "six or fewer a month", "weight": 30, "due": due},
             {"title": "Grow two people into lead roles", "measure": "both run a project alone", "weight": 20, "due": due}]
    run_id = kernel.orchestrator.start("performance_review", subject_id="EMP-2101", principal=kernel.principal("USR-103"),
                                       inputs={"person_id": "EMP-2101", "goals": goals, "cycle": cycle["id"], "cycle_name": cycle["name"]})
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == run_id)
    # Sameer is Rohan's manager in the org chart; his demo sign-in holds only the department head role.
    sameer = Principal(id="seed-manager:EMP-1114", kind="human", name="Sameer Kapoor", roles=["reporting_manager"], person_id="EMP-1114")
    kernel.orchestrator.on_decision(kernel.queue.decide(item["id"], sameer, "approve", context_hash_seen=item["context_hash"], values={}, subject="EMP-2101"))
    for _ in range(4):
        kernel.orchestrator.tick()
    theirs = svc.page(kernel, rohan)["mine"]["goals"]
    svc.update(kernel, rohan, {"goal_id": theirs[0]["id"], "percent": 55, "state": "on_track", "note": "Load test passed for half the routes", "idempotency_key": "seed-1"})
    svc.update(kernel, rohan, {"goal_id": theirs[1]["id"], "percent": 30, "state": "at_risk", "note": "Two old services still page us at night", "idempotency_key": "seed-2"})
    svc.hand_down(kernel, rohan, {"goal_id": theirs[0]["id"], "title": "Make fare search hold twice the traffic", "due": due, "idempotency_key": "seed-3",
                                  "people": [{"person_id": "EMP-3310", "target": "under 300 ms at double the load"}]})
    own = svc.page(kernel, rahul)["mine"]["goals"]
    svc.update(kernel, rahul, {"goal_id": own[0]["id"], "percent": 70, "state": "on_track", "note": "Caching is live in two regions", "idempotency_key": "seed-4"})
    svc.add_activity(kernel, rahul, {"goal_id": own[0]["id"], "title": "Move the last region to the new cache", "target": "by month end", "due": due, "idempotency_key": "seed-5"})
    others = [t for t in svc.page(kernel, rohan)["team"] if t["goals"] and t["person_id"] != "EMP-3310"]
    with kernel.store.tx() as conn:
        for n, person in enumerate(others[:5]):
            for m, goal in enumerate(person["goals"]):
                conn.execute("INSERT OR IGNORE INTO goal_updates VALUES (?,?,?,?,?,?,?)",
                             (f"seed:{person['person_id']}:{m}", person["person_id"], goal["id"], (35, 60, 80, 45, 90)[(n + m) % 5], "on_track", "", kernel.clock.now_iso()))
    return {"goals": len(theirs), "people_with_progress": len(others[:5]) + 2}
