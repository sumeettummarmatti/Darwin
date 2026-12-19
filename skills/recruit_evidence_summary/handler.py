"""Evidence summary: the model drafts, code checks every point.

Reuses the performance module's sentence checker (source + span + verbatim quote, and a never-say list), with
the recruitment pack's `summary_never_says` so nothing reads like a hire / no-hire recommendation. Fields the
model adds (a "recommendation", a "fit score") are never returned.
"""

from skills.perf_feedback_summary.handler import check_sentences

KINDS = ("strength", "concern", "note")


def run(ctx):
    person_name = ctx.input("subject.display_name") or ""
    sources = [{"id": str(s.get("id")), "label": str(s.get("label") or ""), "text": str(s.get("text") or "")}
               for s in ctx.input("args.sources") or [] if isinstance(s, dict) and str(s.get("text") or "").strip()]
    out = ctx.ask_model({"args.sources": sources})

    by_id = {s["id"]: s["text"] for s in sources}
    never_say = list(ctx.lookup_policy_table("recruitment", "summary_never_says")["default"])
    points, dropped = [], []
    items = out.get("points") if isinstance(out.get("points"), list) else []
    for kind in KINDS:
        group = [p for p in items if isinstance(p, dict) and (p.get("kind") if p.get("kind") in KINDS else "note") == kind]
        kept, gone = check_sentences(group, by_id, never_say, person_name)
        points += [{**p, "kind": kind} for p in kept]
        dropped += gone
    dropped += [{"text": str(p), "reason": "not a sentence"} for p in items if not isinstance(p, dict)]
    flags = ctx.challenge_rationales({p["source"]: p["text"] for p in points})
    return {"points": points, "dropped": dropped, "flags": flags, "sources": sources,
            "ignored_fields": sorted(k for k in out if k not in ("points", "confidence")),
            "confidence": out.get("confidence", 0), "label": "AI summary — no recommendation; a person decides"}
