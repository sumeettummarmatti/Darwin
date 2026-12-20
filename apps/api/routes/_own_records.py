"""Everything the everyday pages hold about one person, for a data access request. Add a line when a page adds a table.

Left out on purpose: that somebody named them as a successor (another person's opinion, given in confidence), what colleagues wrote about them for a review, and who
answered a poll, which nobody is shown. The answer says so, instead of hiding it.
"""
from __future__ import annotations

from typing import Any

from apps.api.routes import _payroll_service as payroll

# table, the column that says whose it is, and whether that column holds a person id or a sign-in id
TABLES = [("attendance_requests", "person_id", "person"), ("expense_claims", "person_id", "person"), ("trips", "person_id", "person"), ("travel_preferences", "person_id", "person"),
          ("hours_requests", "person_id", "person"), ("hr_letters", "person_id", "person"), ("pay_extras", "person_id", "person"), ("form_answers", "person_id", "person"), ("tax_choices", "person_id", "person"), ("tax_proofs", "person_id", "person"), ("talent_places", "person_id", "person"), ("award_nominations", "person_id", "person"), ("award_gifts", "person_id", "person"), ("journeys", "person_id", "person"), ("joiner_answers", "person_id", "person"), ("joiner_sections", "person_id", "person"),
          ("one_to_ones", "person_id", "person"), ("one_to_one_lines", "author_id", "person"), ("goal_updates", "person_id", "person"), ("goal_activities", "person_id", "person"),
          ("development_goals", "person_id", "person"), ("career_skills", "person_id", "person"), ("career_skill_levels", "person_id", "person"), ("career_requests", "person_id", "person"),
          ("engagement_plans", "owner_id", "person"), ("tickets", "user_id", "user"), ("feed_posts", "user_id", "user"), ("feed_follows", "user_id", "user"), ("feed_answers", "user_id", "user"), ("feedback_asks", "giver_id", "person"), ("handbook_signatures", "person_id", "person"), ("dashboards", "user_id", "user"), ("stand_ins", "user_id", "user"), ("second_managers", "person_id", "person"), ("feed_group_members", "user_id", "user"), ("referral_links", "user_id", "user")]


def everything_about(k: Any, person_id: str) -> dict[str, Any]:
    users = [u["id"] for u in k.users() if u.get("person_id") == person_id]
    there = {r["name"] for r in k.store.query("SELECT name FROM sqlite_master WHERE type='table'")}
    out: dict[str, Any] = {}
    for table, column, holds in TABLES:
        ids = [person_id] if holds == "person" else users
        if table in there and ids:
            rows = k.store.query(f"SELECT * FROM {table} WHERE {column} IN ({','.join('?' * len(ids))})", tuple(ids))
            if rows:
                out[table] = rows
    payslips = [line for run in payroll.runs(k) if run["state"] == "signed" for line in run["lines"] if line["person_id"] == person_id]
    if payslips:
        out["payslips"] = payslips
    return {"records": out, "not_included": ["Whether anyone named you for another role: that is their confidential opinion. Ask HR.", "What colleagues wrote about you for a review: they wrote it for your manager in confidence. Ask HR.", "How you voted in polls: nobody is shown this."]}
