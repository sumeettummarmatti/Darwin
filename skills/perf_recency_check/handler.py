"""Recency check: is most of the evidence from the last few weeks?

The window length and the threshold both come from the performance pack. Code only counts.
"""

from datetime import date


def _date(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def run(ctx):
    comments = ctx.input("args.comments") or []
    window_days = ctx.lookup_policy_table("performance", "recency")["window_days"]
    today = date.fromisoformat(ctx.today)
    dated = [d for d in (_date(c.get("date")) for c in comments if isinstance(c, dict)) if d is not None]
    recent = sum(1 for d in dated if 0 <= (today - d).days <= window_days)
    decision = ctx.policy("performance", {"check": "recency", "evidence_total": len(dated), "evidence_recent": recent})
    return {**decision.outputs, "evidence_total": len(dated), "evidence_recent": recent}
