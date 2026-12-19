"""Speak up demo data. SYNTHETIC: every text below was written for the demo; no real person said any of it.

41 anonymous entries over roughly the last three months, so trends show:
  workload 12, tools 8, facilities 6, process 6, pay transparency 5, team culture 4.
Team culture sits at exactly 4, one below k_min, so it is hidden: one more entry ("Team morale is low and nobody
gets recognition") makes it appear on Feedback insights. The entries are grouped into themes by the same batch run
HR's page uses (workflow feedback_theme, small model under the simulator), then HR posts one "You said, we did" and
answers one entry that asked for a reply. Its receipt code is fixed so the demo can check it.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

HR_HEAD = "USR-103"
REPLY_DEMO_KEY = "seed:grievance:reply-demo"

# (days ago, department code, text). Entity follows the department (ENG → Bengaluru entity, others → parent).
ENTRIES = [
    # workload: 7 Engineering, 5 Operations (Oct and Nov)
    (66, "ENG", "Our sprint deadlines keep moving up and overtime has become normal."),
    (64, "ENG", "Working most weekends to close tickets; burnout is real."),
    (61, "ENG", "Too much work for the current headcount, we are understaffed since March."),
    (58, "OPS", "Weekend shifts are added at short notice and the workload never drops."),
    (55, "OPS", "Peak season overtime for the booking support crew is every day now."),
    (40, "ENG", "Late nights before every release, the hours are not sustainable."),
    (38, "ENG", "On call every other week plus regular deadlines is a lot."),
    (35, "OPS", "We are understaffed on the night shift and hours keep stretching."),
    (33, "ENG", "Deadlines for the migration are unrealistic, people are burnt out."),
    (30, "OPS", "My workload doubled after two people left and nobody was hired."),
    (28, "ENG", "Overtime is expected but never planned for."),
    (26, "OPS", "Long hours during holiday peaks with no breaks on weekends."),
    # tools: 5 Engineering, 3 Operations (Nov and Dec)
    (36, "ENG", "Our laptops are four years old and take ages to start."),
    (31, "ENG", "VPN drops every hour, we lose work."),
    (27, "ENG", "Waiting two weeks for a software licence."),
    (24, "OPS", "The booking engine is so slow that searches time out."),
    (22, "OPS", "The CRM tool crashes when we load large accounts."),
    (12, "ENG", "Need a second monitor; the current laptop screen is tiny."),
    (9, "ENG", "Access request for test servers takes too long, tools are outdated."),
    (6, "OPS", "The VPN and the booking engine both slow down at peak."),
    # facilities: 3 Sales, 3 Operations (Dec)
    (14, "SALES", "The cafeteria runs out of food by 1:30."),
    (13, "OPS", "Air conditioning on the third floor office is broken again."),
    (11, "SALES", "Not enough parking for two-wheelers at the head office."),
    (8, "OPS", "Washrooms on our floor are not cleaned through the day."),
    (5, "SALES", "Chairs at the hot desks hurt after an hour."),
    (3, "OPS", "The shuttle from the metro is always full and the canteen queue is long."),
    # process: 3 Finance, 3 Sales (Oct)
    (70, "FIN", "Travel claims take two months to reimburse."),
    (68, "FIN", "Too many approvals for a simple purchase."),
    (65, "SALES", "The reimbursement process needs five signatures."),
    (63, "SALES", "Paperwork for a client visit takes longer than the visit."),
    (60, "FIN", "Every policy change adds another approval step."),
    (57, "SALES", "Expense forms get sent back for small formatting issues."),
    # pay transparency: 2 Engineering, 3 Data (Nov and Dec)
    (34, "ENG", "Nobody explains how salary bands are worked out."),
    (29, "DATA", "Increments this year were not explained at all."),
    (16, "DATA", "We do not know which pay band we are in."),
    (10, "ENG", "The bonus formula is a mystery to most of us."),
    (4, "DATA", "Compensation reviews feel opaque; please publish the pay scale."),
    # team culture: 4 (Dec) — one below k_min, hidden until a fifth person raises it
    (15, "ENG", "Credit for good work goes to the loudest people, not the ones who did it."),
    (7, "PRODUCT", "There is very little recognition for quieter colleagues."),
    (5, "ENG", "Our departments work in silos and rarely share."),
    (2, "PRODUCT", "Morale has dropped since the reorganisation."),
]
DEPARTMENT_ID = {"ENG": "DEP-ENG", "OPS": "DEP-OPS", "SALES": "DEP-SALES", "FIN": "DEP-FIN", "DATA": "DEP-DATA", "PRODUCT": "DEP-PRODUCT"}
ENTITY_OF = {"ENG": "ENT-VTSL"}


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _grievance_service as svc

    today = date.fromisoformat(kernel.clock.today())
    for i, (ago, dept, text) in enumerate(ENTRIES):
        key = REPLY_DEMO_KEY if i == 1 else f"seed:grievance:{i}"
        svc.record(kernel, receipt=svc._receipt_for(key), day=(today - timedelta(days=ago)).isoformat(),
                   entity_id=ENTITY_OF.get(dept, "ENT-VTPL"), department_id=DEPARTMENT_ID[dept],
                   text=svc.strip_pii(kernel, text), wants_reply=i in (1, 13, 26))
    grouped = svc.group_pending(kernel, HR_HEAD)

    hr_head = next(u for u in kernel.users() if u["id"] == HR_HEAD)
    svc.post_action(kernel, hr_head, {
        "theme": "workload", "idempotency_key": "seed:grievance:action:workload",
        "note": "Two more people join the night shift in January, and release cut-offs move from Friday night to Thursday noon."})
    demo = kernel.store.one("SELECT id FROM grievance_feedback WHERE receipt_hash=?", (svc._hash(svc._receipt_for(REPLY_DEMO_KEY)),))
    svc.reply(kernel, hr_head, demo["id"], "Thank you for raising this. Weekend work now needs a director's sign-off and "
                                           "is paid back as time off within the month.")
    return {"entries": len(ENTRIES), "grouped": grouped, "reply_demo_receipt": svc._receipt_for(REPLY_DEMO_KEY)}
