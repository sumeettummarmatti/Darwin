"""Interview slots where the whole panel is free. Hours, weekdays, window and count come from the pack."""

from datetime import date, datetime, timedelta

FMT = "%Y-%m-%dT%H:%M"


def _overlaps(busy, start, end):
    return any(b_start < end and start < b_end for b_start, b_end in busy)


def find_slots(rounds, panel, busy, from_date, rules):
    """Return {"1": option, "2": option, ...}. Pure: the handler and the tests use it."""
    total = sum(int(r["minutes"]) for r in rounds)
    step = timedelta(minutes=int(rules["step_minutes"]))
    first_day = date.fromisoformat(str(from_date)[:10]) + timedelta(days=1)
    options = {}
    for offset in range(int(rules["search_days"])):
        day = first_day + timedelta(days=offset)
        if day.weekday() not in rules["working_weekdays"]:
            continue
        start = datetime(day.year, day.month, day.day, int(rules["day_start_hour"]))
        day_end = datetime(day.year, day.month, day.day, int(rules["day_end_hour"]))
        while start + timedelta(minutes=total) <= day_end:
            plan, at, free = [], start, True
            for r in rounds:
                end = at + timedelta(minutes=int(r["minutes"]))
                people = list(panel.get(r["round"]) or [])
                window = (at.strftime(FMT), end.strftime(FMT))
                if any(_overlaps(busy.get(p) or [], *window) for p in people):
                    free = False
                    break
                plan.append({"round": r["round"], "name": r["name"], "start": window[0], "end": window[1], "interviewers": people})
                at = end
            if free:
                options[str(len(options) + 1)] = {"start": plan[0]["start"], "end": plan[-1]["end"], "rounds": plan,
                                                  "label": f"{start:%a %d %b}, {start:%H:%M}–{at:%H:%M}"}
                break                       # one option per day, so the candidate gets a real choice
            start += step
        if len(options) >= int(rules["slots_to_offer"]):
            break
    return options


def run(ctx):
    rules = ctx.lookup_policy_table("recruitment", "scheduling")
    busy = {k: [tuple(b) for b in v] for k, v in (ctx.input("args.busy") or {}).items()}
    options = find_slots(ctx.input("args.rounds") or [], ctx.input("args.panel") or {}, busy, ctx.input("args.from_date"), rules)
    if not options:
        ctx.needs_human("The panel has no common free time in the search window. Free up a panel member's calendar, "
                        "or change the panel, then retry?",
                        {"summary": "No common free slot", "computed": {"window_days": rules["search_days"]},
                         "options": ["retry", "mark_done"]}, kind="failure", title="No interview slot found")
    return {"options": options, "count": len(options)}
