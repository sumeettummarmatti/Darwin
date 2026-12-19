"""Deterministic stand-in for a tier-1 model. Receives the tokenised résumé only.

Like a real model, when it finds no evidence for scale it sometimes "guesses" anyway and returns a claim with no
quote; the handler discards it because it has no span.
"""

import re

PATTERNS = {
    "years_backend": r"(\d+) years (?:building|running|writing) (?:backend|server-side)[^.]*",
    "years_analytics": r"(\d+) years (?:in|of) (?:analytics|business intelligence|data analysis)[^.]*",
    "production_scale": r"\d+ (?:million|billion) (?:requests|events|bookings)[^.]*|p99 latency[^.]*",
    "domain_travel_or_fintech": r"payments platform|travel booking|fintech|online travel|hotel supply",
    "sql": r"(?:wrote|write|writing) SQL[^.]*|SQL (?:queries|models)[^.]*",
    "dashboards": r"(?:built|build|own|owned) (?:\w+ ){0,3}dashboards?[^.]*",
    "languages": r"(?:Languages|Stack): [^.]+",
}
LANGS = ("Java", "Go", "Kotlin", "Python", "Rust", "Scala", "TypeScript")


def respond(payload, tier):
    text = payload.get("args.resume_text") or ""
    wanted = {c.get("name"): c for c in payload.get("args.criteria") or [] if isinstance(c, dict)}
    claims = []
    for name in wanted:
        pattern = PATTERNS.get(name)
        m = re.search(pattern, text, re.IGNORECASE) if pattern else None
        if not m:
            if name in ("production_scale", "dashboards") and len(text) % 3 == 0:
                claims.append({"criterion": name, "value": True})          # a guess with no quote
            continue
        quote = m.group(0).strip()
        if name.startswith("years_"):
            value = int(m.group(1))
        elif name == "languages":
            value = [lang.lower() for lang in LANGS if re.search(rf"\b{lang}\b", quote)]
        else:
            value = True
        claims.append({"criterion": name, "value": value, "quote": quote})
    return {"claims": claims, "confidence": 0.83 if tier == 1 else 0.9}
