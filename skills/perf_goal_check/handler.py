"""Goal check. Code counts the goal list; the performance pack decides whether it is acceptable.

`goal_facts` is also used by the Performance screen's live "weights add to 100" check, so the screen
and the workflow can never disagree: both send the same counts to the same pack.
"""

from datetime import date


def _weight(goal):
    try:
        return float(goal.get("weight") or 0)
    except (TypeError, ValueError):
        return 0.0


def _is_date(value):
    try:
        date.fromisoformat(str(value))
        return True
    except ValueError:
        return False


def clean_goals(goals):
    """Keep only the fields a goal has, trimmed."""
    return [{"title": str(g.get("title") or "").strip(), "measure": str(g.get("measure") or "").strip(),
             "weight": _weight(g), "due": str(g.get("due") or "").strip()}
            for g in (goals or []) if isinstance(g, dict)]


def goal_facts(goals):
    goals = clean_goals(goals)
    weights = [g["weight"] for g in goals]
    total = sum(weights)
    return {
        "goal_count": len(goals),
        "weight_total": int(total) if total == int(total) else total,
        "min_weight": min(weights) if weights else 0,
        "goals_missing_measure": sum(1 for g in goals if not g["measure"]),
        "goals_missing_due_date": sum(1 for g in goals if not _is_date(g["due"])),
    }


def run(ctx):
    goals = clean_goals(ctx.input("args.goals"))
    facts = goal_facts(goals)
    decision = ctx.policy("performance", {"check": "goals", "enforce": True, **facts})
    return {**decision.outputs, **facts, "goals": goals}
