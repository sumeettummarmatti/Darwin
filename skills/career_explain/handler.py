"""Explains a career verdict the rules already reached. The model writes; it cannot change the verdict.

Only `explanation` and `learning_suggestion` leave this function. The readiness shown on screen is the rule's
(CR-006), passed through from the input, never the model's: a model answer that claims a different verdict
changes nothing on the screen or in the workflow.
"""


def run(ctx):
    out = ctx.ask_model()
    return {
        "explanation": str(out.get("explanation") or "").strip()[:400],
        "learning_suggestion": str(out.get("learning_suggestion") or "").strip()[:300],
        "readiness": ctx.input("args.readiness"),          # the rule's verdict, echoed, not the model's
        "confidence": out.get("confidence") if isinstance(out.get("confidence"), (int, float)) else 0.0,
    }
