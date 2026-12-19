"""Turns a plain-English question into a report spec. The model proposes; code checks; a person runs it.

The model sees only the question and the allow-list (report names, dimensions, filter values). It never
sees data and never writes SQL. Its answer goes through `check_spec`; an answer outside the allow-list is
returned as refused with the reasons, never "repaired" into something that runs.
"""

from skills.report_query.spec_check import check_spec


def run(ctx):
    allowed = ctx.input("args.allowed") or {}
    out = ctx.ask_model()
    proposed = out.get("spec")
    spec, problems = check_spec(proposed, allowed)
    return {
        "proposed": proposed,
        "spec": spec,
        "problems": problems,
        "accepted": spec is not None,
        "explanation": out.get("explanation") or "",
        "confidence": out.get("confidence"),
    }
