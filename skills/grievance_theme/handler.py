"""Groups anonymous feedback into themes. The model proposes a theme per text; code keeps only known themes.

The texts reach this skill already stripped of names and contact details, numbered 1..n. The model's answer
is narrowed to `{n, theme, sentiment, confidence}` per text: any other field it returns (a guess at the author,
a reply, a severity) never leaves this function. Whether a theme is used at all (known theme, sure enough) is
decided by the grievance pack (GR-008) in the caller, not here.
"""

SENTIMENTS = ("negative", "neutral", "positive")


def run(ctx):
    items = ctx.input("args.items") or []
    themes = ctx.input("args.themes") or {}
    out = ctx.ask_model()
    by_n = {}
    for r in out.get("results") or []:
        if isinstance(r, dict) and "n" in r:
            by_n[str(r["n"])] = r
    results = []
    for item in items:
        r = by_n.get(str(item.get("n"))) or {}
        theme = r.get("theme") if r.get("theme") in themes else "other"
        sentiment = r.get("sentiment") if r.get("sentiment") in SENTIMENTS else "neutral"
        try:
            confidence = max(0.0, min(1.0, float(r.get("confidence", 0))))
        except (TypeError, ValueError):
            confidence = 0.0
        results.append({"n": item.get("n"), "theme": theme, "sentiment": sentiment, "confidence": confidence})
    return {"results": results, "count": len(results), "confidence": min((r["confidence"] for r in results), default=1.0)}
