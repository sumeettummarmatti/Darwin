"""Improvement plan layout. The pack sets eligibility, length and check-in rhythm; code lists the dates."""

from datetime import date, timedelta

from skills.perf_goal_check.handler import clean_goals, goal_facts


def run(ctx):
    goals = clean_goals(ctx.input("args.goals"))
    start = str(ctx.input("args.start_date"))
    facts = goal_facts(goals)
    decision = ctx.policy("performance", {
        "check": "pip_plan", "start_date": start, "final_rating": int(ctx.input("args.final_rating")),
        "goal_count": facts["goal_count"], "goals_missing_measure": facts["goals_missing_measure"],
        "goals_missing_due_date": facts["goals_missing_due_date"],
    })
    plan = decision.outputs
    first = date.fromisoformat(start)
    checkins = [(first + timedelta(days=plan["checkin_every_days"] * n)).isoformat()
                for n in range(1, plan["checkin_count"] + 1)]
    return {**plan, "start_date": start, "checkins": checkins, "goals": goals}
