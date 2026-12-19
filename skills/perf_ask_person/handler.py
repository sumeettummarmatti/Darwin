"""Ask a person for input and wait.

The workflow engine pauses a run only for a person (or a clock). This skill always pauses: it
puts a task on the human queue for the roles named in the step's `escalate_to_roles`, and what
the person submits becomes the step's output. It decides nothing and calls no model.
"""


def run(ctx):
    ctx.needs_human(
        ctx.input("args.question"),
        {
            "summary": ctx.input("args.summary") or ctx.input("args.title"),
            "task": ctx.input("args.task"),
            "fields": ctx.input("args.fields") or {},
            "options": ["submit"],
            "assignee_person": ctx.input("args.assignee_person"),
        },
        kind="person_task",
        title=ctx.input("args.title"),
    )
