"""Relieving and experience letters from a template. No model: the wording is fixed, only the facts change.

The letters are not sent here. They wait on the exit case for HR to send (see apps/api/routes/_exit_v2_service.py).
Neither letter mentions why someone left.
"""


def run(ctx):
    values = {
        "name": ctx.input("subject.display_name"),
        "role": ctx.input("subject.role_title") or "a member of staff",
        "joined": ctx.input("subject.date_of_joining"),
        "last_day": ctx.input("facts.last_working_day"),
    }
    templates = ctx.manifest["templates"]
    return {
        "relieving_letter": templates["relieving_letter"].format(**values).strip(),
        "experience_letter": templates["experience_letter"].format(**values).strip(),
        "template_version": str(ctx.manifest.get("template_version", "1")),
    }
