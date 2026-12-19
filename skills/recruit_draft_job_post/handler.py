"""Job post draft: the model writes, code checks the wording against the fair-hiring phrase list.

Flags are shown to the person who publishes; nothing is silently rewritten and nothing is published here.
"""


def _lines(value):
    return [str(v).strip() for v in value if str(v).strip()] if isinstance(value, list) else []


def run(ctx):
    out = ctx.ask_model()
    post = {
        "title": str(out.get("title") or ctx.input("args.role_title") or "").strip(),
        "summary": str(out.get("summary") or "").strip(),
        "responsibilities": _lines(out.get("responsibilities")),
        "requirements": _lines(out.get("requirements")),
    }
    text = "\n".join([post["title"], post["summary"], *post["responsibilities"], *post["requirements"]])
    flags = ctx.challenge_rationales({"job_post": text})
    return {**post, "body": text, "flags": flags, "confidence": out.get("confidence", 0),
            "label": "AI draft — a person edits and publishes it"}
