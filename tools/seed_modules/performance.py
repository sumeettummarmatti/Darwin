"""Performance demo data. SYNTHETIC ONLY — fictional people, goals and comments.

Twelve people in the 2026 cycle at different stages, plus one improvement plan in progress. Every stage is
reached the real way: runs are started and each decision is made through the kernel by the demo user who
holds that role, so the receipts and the history log look exactly as they would in use. Employees without a
demo login act through a seed-only self-service principal named after them.

The whole seed runs one day in the past (the demo clock is moved back and then restored), so anything a
viewer or a test does afterwards is always newer than the seeded queue items.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from core.types import Principal

if TYPE_CHECKING:
    from core.kernel import Kernel

MANAGER, HRBP, DEPT_HEAD, HR_HEAD = "USR-111", "USR-101", "USR-114", "USR-103"

GOALS = {
    "engineering": [("Cut booking search latency", "p95 under 300 ms on the search API", 40),
                    ("Retire the legacy fare cache", "old cache switched off with no incidents", 35),
                    ("Mentor a new joiner", "they ship a feature on their own", 25)],
    "data": [("Publish the weekly bookings dashboard", "used by three teams every week", 40),
             ("Fix the hotel-mapping data quality", "duplicate rate below 1 per cent", 35),
             ("Document the data model", "reviewed and in the wiki", 25)],
    "product": [("Launch the group-booking flow", "live for all agents", 45),
                ("Run monthly customer interviews", "ten interviews written up", 30),
                ("Cut the support tickets about refunds", "refund tickets down by a fifth", 25)],
    "default": [("Close the quarter's top accounts", "renewals signed on time", 40),
                ("Improve the handover notes", "no repeat questions from the next shift", 30),
                ("Train two colleagues on the new tool", "both use it without help", 30)],
}
STRENGTH = ["{first} took ownership of {goal} and kept everyone informed.",
            "{first} unblocked the team twice when {goal} slipped.",
            "Clear, calm communication from {first} during the busy season."]
GROWTH = ["{first} could share early drafts more often instead of waiting until they are polished.",
          "{first} should delegate more; too much still runs through them.",
          "Estimates from {first} were late twice; they need to flag risk earlier."]
SELF = ("I delivered most of {goal} and learned a lot doing it. "
        "I could have asked for help sooner when things slipped.")


def seed(kernel: "Kernel") -> dict[str, Any]:
    clock = kernel.clock
    clock.advance(-86400)
    try:
        return _seed(kernel)
    finally:
        clock.advance(86400)


def _seed(k: "Kernel") -> dict[str, Any]:
    today = date.fromisoformat(k.clock.today())
    cycle = k.registry.pack("performance", k.clock.today()).tables["cycle"]
    people = ["EMP-3310"] + [p["id"] for p in k.sor.people("employee") if p["id"].startswith("EMP-50")][:11]

    def person(pid: str) -> dict[str, Any]:
        return k.sor.person(pid)

    def goals_for(pid: str) -> list[dict[str, Any]]:
        family = person(pid)["attrs"].get("role_family")
        rows = GOALS.get(family, GOALS["default"])
        due = (today + timedelta(days=12)).isoformat()
        return [{"title": t, "measure": m, "weight": w, "due": due} for t, m, w in rows]

    def comments_for(n: int, pid: str, recent: bool) -> list[dict[str, Any]]:
        first = person(pid)["display_name"].split(" ")[0]
        goal = goals_for(pid)[0]["title"].lower()
        ages = [5, 12, 20, 30] if recent else [200, 120, 60, 10]
        authors = ["Rohan", "Kavya", "Ishita", "Varun"]
        texts = [STRENGTH[n % 3], GROWTH[n % 3], STRENGTH[(n + 1) % 3], GROWTH[(n + 1) % 3]]
        return [{"id": f"c{i + 1}", "author": authors[i], "date": (today - timedelta(days=ages[i])).isoformat(),
                 "text": texts[i].format(first=first, goal=goal)} for i in range(4)]

    def employee(pid: str) -> Principal:
        return Principal(id=f"seed-employee:{pid}", kind="human", name=person(pid)["display_name"], roles=["employee"],
                         person_id=pid)

    def answer(item: dict[str, Any], who: str | Principal, decision: str, values: dict[str, Any]) -> None:
        if isinstance(who, str):
            k.decide(item["id"], who, decision, context_hash=item["context_hash"], values=values)
        else:   # a seeded employee with no demo login: the same two calls k.decide makes
            decided = k.queue.decide(item["id"], who, decision, context_hash_seen=item["context_hash"], values=values,
                                     subject=k.orchestrator.run(item["run_id"])["subject"])
            k.orchestrator.on_decision(decided)

    def decide(run_id: str, who: str, values: dict[str, Any] | None = None) -> None:
        item = next(i for i in k.queue.list("open") if i["run_id"] == run_id and i["kind"] == "reserved")
        answer(item, who, "approve", values or {})

    def submit_task(run_id: str, role: str, who: str | Principal, values: dict[str, Any]) -> None:
        item = next(i for i in k.queue.list("open") if i["run_id"] == run_id and role in i["approver_roles"])
        answer(item, who, "submit", values)

    # Stage plan: how far each person's review has got.
    #   0 goals with manager · 1 self review and feedback · 2 feedback only · 3 rating · 4 calibration (HRBP)
    #   5 calibration (dept head) · 6 ready to publish · 7 published, not read · 8 done
    plan = [(people[0], 1, None)]                                   # Rahul (demo login): write a self review
    plan += [(people[1], 0, None), (people[2], 0, None), (people[3], 2, None),
             (people[4], 3, None), (people[5], 3, None), (people[6], 3, None),
             (people[7], 4, 3), (people[8], 5, 4), (people[9], 6, 3), (people[10], 7, 4), (people[11], 8, 2)]
    runs: dict[str, str] = {}
    for n, (pid, stage, rating) in enumerate(plan):
        run_id = k.orchestrator.start("performance_review", subject_id=pid, principal=k.principal(HR_HEAD),
                                      inputs={"person_id": pid, "goals": goals_for(pid), "cycle": cycle["id"],
                                              "cycle_name": cycle["name"]})
        runs[pid] = run_id
        if stage < 1:
            continue
        decide(run_id, MANAGER)                                                     # goals approved
        if stage >= 2:
            first_goal = goals_for(pid)[0]["title"].lower()
            submit_task(run_id, "employee", employee(pid), {"self_review": SELF.format(goal=first_goal)})
        if stage < 3:
            continue
        submit_task(run_id, "reporting_manager", MANAGER, {"comments": comments_for(n, pid, recent=(n == 6))})
        if stage < 4:
            continue
        decide(run_id, MANAGER, {"rating": rating})                                 # the manager's rating
        if stage < 5:
            continue
        decide(run_id, HRBP, {"calibrated_rating": rating})
        if stage < 6:
            continue
        decide(run_id, DEPT_HEAD, {"calibrated_rating": rating})
        if stage < 7:
            continue
        decide(run_id, HR_HEAD, {"final_rating": rating})                           # published
        if stage < 8:
            continue
        submit_task(run_id, "employee", employee(pid), {"comment": "I have read it. I'd like to talk about support."})

    # One improvement plan in progress, for the person who finished with a 2.
    pip_person = people[11]
    pip_run = k.orchestrator.start("pip", subject_id=pip_person, principal=k.principal(HR_HEAD), inputs={
        "person_id": pip_person, "final_rating": 2, "cycle": cycle["id"], "start_date": (today - timedelta(days=20)).isoformat(),
        "reason": "Final rating of 2 in the 2026 review; agreed with the manager.",
        "goals": [{"title": "Hand over the weekly report on time", "measure": "every Monday by 11:00 for eight weeks",
                   "due": (today + timedelta(days=40)).isoformat()},
                  {"title": "Close open customer escalations", "measure": "none older than five working days",
                   "due": (today + timedelta(days=30)).isoformat()}]})
    decide(pip_run, HRBP)                                                           # HR starts the plan
    return {"reviews": len(runs), "pip_run": pip_run, "people": [p for p, _, _ in plan]}
