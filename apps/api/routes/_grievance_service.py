"""Speak up: anonymous workplace feedback grouped into themes, and the route-only doors for sensitive matters.

* Categories, where each goes, themes, k_min and every other number: policies/grievance.v1.yaml.
* Sensitive matters (POSH, bullying, safety, legal, whistleblowing) go to the human queue as route-only items, in
  the same shape chat uses today (core/intents.py). No model reads them and no theme is ever computed for them.
* General feedback is stored with NO link to the person:
    - no person id, user id, IP, session or idempotency key is stored;
    - only the day (no time) and a coarse group: the legal entity, and the department only if it is large enough
      (GR-007);
    - names, emails and phone numbers are removed from the text before it is stored (the PII proxy);
    - the receipt code is derived from the client's random request key and only its hash is stored, so a retry
      returns the same code and nobody can read the code back out of the database;
    - the table has no row order (WITHOUT ROWID, random primary key), so insertion order says nothing either.
* Grouping into themes runs in batches when HR opens insights (workflow `feedback_theme`), never at the moment
  of submission, so neither the run nor the history log can be lined up with someone's sign-in.
* HR sees a theme, a quote or a filtered view only for k_min or more entries (GR-004..GR-006), with
  complementary suppression so a hidden cell cannot be worked out by subtracting shown ones from a total.

The leading underscore keeps the route loader from treating this file as a route module.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import threading
from collections import Counter, defaultdict
from datetime import date
from typing import Any

from apps.api.auth import role_label
from core import org
from core.audit import AuditEntry

PACK = "grievance"
WORKFLOW = "feedback_theme"
BATCH = 60                       # texts per grouping run (a batch size, not a policy)

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS grievance_feedback (
        id TEXT PRIMARY KEY,                -- GRV-…, random
        receipt_hash TEXT NOT NULL UNIQUE,  -- sha256 of the receipt code; the code itself is never stored
        day TEXT NOT NULL,                  -- the date only, never a time
        entity_id TEXT,                     -- coarse group
        department_id TEXT,                 -- only for a department of min_department_size or more
        text TEXT NOT NULL,                 -- after names, emails and phone numbers were removed
        theme TEXT, sentiment TEXT,
        grouped INTEGER NOT NULL DEFAULT 0,
        wants_reply INTEGER NOT NULL DEFAULT 0,
        reply TEXT, reply_day TEXT, replied_by TEXT
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS grievance_actions (
        id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, theme TEXT NOT NULL, note TEXT NOT NULL,
        posted_by TEXT NOT NULL, day TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS grievance_routed (
        key_hash TEXT PRIMARY KEY, queue_id TEXT NOT NULL
    )""",
]
_lock = threading.Lock()


class GrievanceError(Exception):
    def __init__(self, message: str, status: int = 400, why: dict[str, Any] | None = None):
        super().__init__(message)
        self.status = status
        self.why = why or {}


# ── policy ──────────────────────────────────────────────────────────────────────

def pack(k: Any) -> Any:
    return k.registry.pack(PACK, k.clock.today())


def _rule(k: Any, facts: dict[str, Any]) -> dict[str, Any]:
    return pack(k).evaluate(facts).outputs


def k_min(k: Any) -> int:
    return int(_rule(k, {})["k_min"])


def theme_labels(k: Any) -> dict[str, str]:
    return {code: t["label"] for code, t in pack(k).tables["themes"].items()}


def _ensure(k: Any) -> None:
    with k.store.tx() as conn:
        for sql in SCHEMA:
            conn.execute(sql)


def may_view(k: Any, user: dict[str, Any]) -> bool:
    return any(_rule(k, {"role": r}).get("may_view_insights") for r in user.get("roles") or [])


def require_view(k: Any, user: dict[str, Any]) -> None:
    if not may_view(k, user):
        roles = pack(k).tables["may_view_insights"]["roles"]
        raise GrievanceError(f"Feedback insights are for {', '.join(r.replace('_', ' ') for r in roles)} "
                             f"(rule GR-009 in {pack(k).ref}).", 403, {"rule": "GR-009", "pack": pack(k).ref, "needs_roles": roles})


# ── removing names and contact details ──────────────────────────────────────────

_TOKEN = re.compile(r"«([A-Z]+)_\d+»")
_PLAIN = {"PERSON": "[a person]", "EMAIL": "[email removed]", "PHONE": "[phone removed]"}


def strip_pii(k: Any, text: str) -> str:
    """The PII proxy removes every known name (all employees and staff accounts), emails, phone numbers and ID
    numbers; the placeholders are then written as plain words. The original text is never stored."""
    names = [p["display_name"] for p in k.sor.people(limit=100000) if p.get("display_name")]
    names += [u["name"] for u in k.users() if u.get("name")]
    minimised = k.proxy.minimise({"text": text}, ["text"], extra_names=names)
    cleaned = str(minimised.payload.get("text") or "")
    return _TOKEN.sub(lambda m: _PLAIN.get(m.group(1), "[number removed]"), cleaned)


# ── receipt codes ───────────────────────────────────────────────────────────────

def _receipt_for(key: str) -> str:
    digest = hashlib.sha256(f"speak-up-receipt:{key}".encode()).hexdigest().upper()
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    chars = "".join(alphabet[int(digest[i:i + 2], 16) % len(alphabet)] for i in range(0, 24, 2))
    return f"{chars[:4]}-{chars[4:8]}-{chars[8:12]}"


def _hash(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


# ── the employee's side ─────────────────────────────────────────────────────────

def overview(k: Any) -> dict[str, Any]:
    """What the Speak up screen needs: the categories, which ones are private, and the "You said, we did" board."""
    p = pack(k)
    cats = [{"code": c, "label": v["label"], "anonymous": v["route"] == "anonymous",
             "goes_to": None if v["route"] == "anonymous" else role_label(k.registry.reserved.route_only.get(v["route"], ""))}
            for c, v in p.tables["categories"].items()]
    return {"categories": cats, "k_min": k_min(k), "policy": p.ref, "actions": actions(k),
            "max_text_chars": _rule(k, {})["max_text_chars"]}


def submit(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    category = str(body.get("category") or "")
    text = str(body.get("text") or "").strip()
    rules = _rule(k, {"category": category})
    if rules["route"] == "unknown":
        raise GrievanceError("Choose what this is about first.", 422)
    if not text:
        raise GrievanceError("Write what you would like to say first.", 422)
    if len(text) > rules["max_text_chars"]:
        raise GrievanceError(f"Please keep it under {rules['max_text_chars']} characters.", 422)
    key = str(body.get("idempotency_key") or "")
    if rules["route"] != "anonymous":
        return _route_only(k, user, rules["route"], category, text, key)
    return _store_anonymous(k, user, text, bool(body.get("wants_reply")), key)


def _route_only(k: Any, user: dict[str, Any], action: str, category: str, text: str, key: str) -> dict[str, Any]:
    """Exactly what chat does for a route-only matter: one queue item for the named role, nothing read or judged."""
    role = k.registry.reserved.route_only[action]
    key_hash = hashlib.sha256(f"{user['id']}|{key or text}".encode()).hexdigest()
    with _lock:
        _ensure(k)
        seen = k.store.one("SELECT queue_id FROM grievance_routed WHERE key_hash=?", (key_hash,))
        if seen:
            item = k.queue.get(seen["queue_id"])
        else:
            item = k.queue.create(
                kind="route_only", title=f"Route only · {action}", action=action, approver_roles=[role],
                question=f"Acknowledge receipt by the {role.replace('_', ' ')}; the matter is handled outside the platform.",
                packet={"summary": "Route-only matter received through Speak up. The platform has not classified, scored or summarised it.",
                        "matter_text": text, "visible_to": [role], "reported_by": user["id"], "channel": "speak_up",
                        "platform_did": ["took the category the person chose", "stopped", "handed off"],
                        "platform_did_not": ["classify", "summarise", "recommend", "notify anyone named", "send it to any AI"],
                        "clauses": [{"pack": pack(k).ref, "rule_ids": ["GR-002", "GR-003"]}]})
            with k.store.tx() as conn:
                conn.execute("INSERT INTO grievance_routed (key_hash, queue_id) VALUES (?,?)", (key_hash, item["id"]))
    who = role_label(role)
    return {"anonymous": False, "routed_to": who, "queue_id": item["id"], "category": category,
            "message": f"Thank you for telling us. This has been passed, as you wrote it, to the {who} and no one else. "
                       "No automated system has read or assessed it. They will contact you directly."}


def _store_anonymous(k: Any, user: dict[str, Any], text: str, wants_reply: bool, key: str) -> dict[str, Any]:
    # A text that reads like harassment, bullying or fraud is not grouped by AI: it belongs behind a private door.
    intents = k.registry.pack("intents", k.clock.today()).evaluate({"text": text})
    if intents.outputs.get("intent") == "route_only":
        action = intents.outputs.get("action")
        suggest = next((c for c, v in pack(k).tables["categories"].items() if v["route"] == action), None)
        raise GrievanceError(
            "This sounds like it may be about harassment, bullying, discrimination or wrongdoing. Those go privately to the "
            "right person and are never read by AI, so they are not taken as anonymous feedback. Please choose that option "
            "above instead. Nothing you wrote has been saved.", 409,
            {"rule": intents.rule_ids[0] if intents.rule_ids else None, "pack": intents.pack_ref, "suggested_category": suggest})
    key = key if len(key) >= 16 else secrets.token_hex(16)     # a weak or missing key gets a random one (no retry dedupe)
    receipt = _receipt_for(key)
    person = org.person_for_user(k, user)
    entity = org.entity_of(k, person) if person else None
    department = org.department_of(k, person) if person else None
    keep_department = bool(department) and _rule(k, {"department_size": len(org.people_in(k, department["id"]))})["keep_department"]
    row = record(k, receipt=receipt, day=k.clock.today(), entity_id=entity["id"] if entity else None,
                 department_id=department["id"] if keep_department else None, text=strip_pii(k, text), wants_reply=wants_reply)
    return {"anonymous": True, "receipt": receipt, "stored_text": row["text"], "day": row["day"],
            "group": {"entity": (entity or {}).get("name"), "department": department["name"] if keep_department else None},
            "department_kept": keep_department,
            "message": "Your words are grouped into themes by AI after names are removed. HR sees themes, not you."}


def record(k: Any, *, receipt: str, day: str, entity_id: str | None, department_id: str | None, text: str,
           wants_reply: bool = False) -> dict[str, Any]:
    """Store one already-stripped entry. Same receipt ⇒ the same row, however many times it is sent."""
    with _lock:
        _ensure(k)
        row = k.store.one("SELECT * FROM grievance_feedback WHERE receipt_hash=?", (_hash(receipt),))
        if row is None:
            row = {"id": f"GRV-{secrets.token_hex(4).upper()}", "receipt_hash": _hash(receipt), "day": day,
                   "entity_id": entity_id, "department_id": department_id, "text": text, "wants_reply": 1 if wants_reply else 0}
            with k.store.tx() as conn:
                conn.execute("INSERT INTO grievance_feedback (id, receipt_hash, day, entity_id, department_id, text, wants_reply) "
                             "VALUES (?,?,?,?,?,?,?)", tuple(row.values()))
    return row


def status(k: Any, receipt: str) -> dict[str, Any]:
    """What a receipt code can see: the stored (name-free) text, its theme, HR's reply and actions on that theme."""
    _ensure(k)
    row = k.store.one("SELECT * FROM grievance_feedback WHERE receipt_hash=?", (_hash(receipt or ""),))
    if row is None:
        raise GrievanceError("No feedback has that receipt code. Check the code and try again.", 404)
    labels = theme_labels(k)
    visible = None
    if row["grouped"]:
        n = k.store.one("SELECT COUNT(*) AS n FROM grievance_feedback WHERE grouped=1 AND theme=?", (row["theme"],))["n"]
        visible = bool(_rule(k, {"count": n})["show_theme"])
    return {
        "day": row["day"], "text": row["text"],
        "state": "replied" if row["reply"] else ("grouped" if row["grouped"] else "received"),
        "theme": labels.get(row["theme"]) if row["grouped"] else None,
        "theme_visible_to_hr": visible, "k_min": k_min(k),
        "wants_reply": bool(row["wants_reply"]), "reply": row["reply"], "reply_day": row["reply_day"],
        "actions": [a for a in actions(k) if row["grouped"] and a["theme"] == row["theme"]],
    }


# ── grouping into themes (batch, AI) ────────────────────────────────────────────

def theme_texts(k: Any, user_id: str, texts: list[str]) -> list[dict[str, Any]] | None:
    """Group PII-stripped texts into themes with the small model. Returns [{theme, sentiment}] in the same order,
    or None if the run did not finish (kill switch, budget): the caller then leaves them waiting.
    Whether the AI's theme is used is decided by rule GR-008; an unsure or unknown theme becomes `other`."""
    if not texts:
        return []
    labels = theme_labels(k)
    items = [{"n": i + 1, "text": t} for i, t in enumerate(texts)]
    run_id = k.orchestrator.start(WORKFLOW, subject_id=None, principal=k.principal(user_id), inputs={"items": items, "themes": labels})
    step = k.orchestrator.steps(run_id)["classify"]
    if step["status"] != "done":
        return None
    by_n = {r["n"]: r for r in (step["outputs"] or {}).get("results") or []}
    out = []
    for item in items:
        r = by_n.get(item["n"]) or {}
        accepted = _rule(k, {"theme": r.get("theme") or "other", "confidence": float(r.get("confidence") or 0)})["theme_accepted"]
        out.append({"theme": r.get("theme") if accepted else "other", "sentiment": r.get("sentiment") or "neutral", "run_id": run_id})
    return out


def group_pending(k: Any, user_id: str) -> int:
    """Group every waiting entry. Logged as one batch entry (a count), never one entry per submission."""
    _ensure(k)
    grouped = 0
    while True:
        rows = k.store.query("SELECT id, text FROM grievance_feedback WHERE grouped=0 ORDER BY id LIMIT ?", (BATCH,))
        if not rows:
            break
        results = theme_texts(k, user_id, [r["text"] for r in rows])
        if results is None:
            break
        with k.store.tx() as conn:
            for row, res in zip(rows, results):
                conn.execute("UPDATE grievance_feedback SET theme=?, sentiment=?, grouped=1 WHERE id=?",
                             (res["theme"], res["sentiment"], row["id"]))
        k.audit.append(AuditEntry(actor=f"human:{user_id}", action="grievance.feedback.grouped", kind="step", outcome="ok",
                                  run_id=results[0]["run_id"], policy_versions=[pack(k).ref], rule_ids=["GR-008"],
                                  inputs={"entries": len(rows)},
                                  detail={"identity_stored": False, "note": "entries are counted here, in a batch, not logged one by one"}))
        grouped += len(rows)
    return grouped


# ── HR: insights ────────────────────────────────────────────────────────────────

def suppress(cells: dict[str, int], total: int, kmin: int) -> dict[str, int | None]:
    """Show a cell only if it has k_min or more. If the shown cells leave a remainder of 1..k_min-1 under a shown
    total, that remainder could be worked out by subtraction, so the smallest shown cell is hidden too, until the
    remainder is zero or at least k_min."""
    shown = {c: n for c, n in cells.items() if n >= kmin or n == 0}       # a zero points at nobody
    while any(shown.values()):
        rest = total - sum(shown.values())
        if rest == 0 or rest >= kmin:
            break
        del shown[min((c for c in shown if shown[c]), key=lambda c: (shown[c], c))]
    return {c: shown.get(c) for c in cells}


def _months_back(today: str, months: int) -> str:
    d = date.fromisoformat(today)
    y, m = d.year, d.month - (months - 1)
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1).isoformat()


def _month_label(month: str) -> str:
    return date.fromisoformat(month + "-01").strftime("%b %Y")


def insights(k: Any, user: dict[str, Any], months: int = 6, department: str | None = None,
             entity: str | None = None) -> dict[str, Any]:
    require_view(k, user)
    group_pending(k, user["id"])
    kmin = k_min(k)
    months = months if months in (3, 6, 12) else 6
    start = _months_back(k.clock.today(), months)
    labels = theme_labels(k)
    all_rows = k.store.query("SELECT * FROM grievance_feedback WHERE grouped=1 AND day>=? ORDER BY id", (start,))

    # Which departments and entities may be picked as a filter: only groups with k_min or more entries (GR-006).
    dept_counts = Counter(r["department_id"] for r in all_rows if r["department_id"])
    ent_counts = Counter(r["entity_id"] for r in all_rows if r["entity_id"])
    filters = {
        "departments": [{"id": d, "name": (org.department(k, d) or {}).get("name", d), "entries": n}
                        for d, n in sorted(dept_counts.items()) if _rule(k, {"group_size": n})["filter_allowed"]],
        "entities": [{"id": e, "name": (org.entity(k, e) or {}).get("name", e), "entries": n}
                     for e, n in sorted(ent_counts.items()) if _rule(k, {"group_size": n})["filter_allowed"]],
    }
    rows = [r for r in all_rows if (not department or r["department_id"] == department) and (not entity or r["entity_id"] == entity)]
    if department or entity:
        if not _rule(k, {"group_size": len(rows)})["filter_allowed"]:
            raise GrievanceError(f"That filter leaves fewer than {kmin} entries, so nothing can be shown for it without "
                                 f"pointing at people. Choose a wider group (rule GR-006 in {pack(k).ref}).", 422,
                                 {"rule": "GR-006", "pack": pack(k).ref, "k_min": kmin})

    by_theme: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_theme[r["theme"]].append(r)
    month_keys = sorted({r["day"][:7] for r in all_rows} | {k.clock.today()[:7]})
    month_keys = [m for m in month_keys if m >= start[:7]]
    themes, hidden_entries, hidden_themes = [], 0, 0
    max_quotes = int(_rule(k, {})["max_quotes"])
    for code, entries in sorted(by_theme.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        n = len(entries)
        if not _rule(k, {"count": n})["show_theme"]:
            hidden_entries += n
            hidden_themes += 1
            continue
        sentiments = Counter(e["sentiment"] for e in entries)
        over_time = suppress({m: sum(1 for e in entries if e["day"][:7] == m) for m in month_keys}, n, kmin)
        by_dept = suppress(dict(Counter(e["department_id"] for e in entries if e["department_id"])), n, kmin)
        quotes = [e["text"] for e in entries][:max_quotes] if _rule(k, {"count": n})["show_quotes"] else []
        themes.append({
            "theme": code, "label": labels.get(code, code), "count": n, "mood": sentiments.most_common(1)[0][0],
            "over_time": [{"month": m, "label": _month_label(m), "count": over_time[m]} for m in month_keys],
            "by_department": [{"department": d, "name": (org.department(k, d) or {}).get("name", d), "count": c}
                              for d, c in sorted(by_dept.items()) if c is not None],
            "quotes": quotes,
        })
    pending = k.store.one("SELECT COUNT(*) AS n FROM grievance_feedback WHERE grouped=0")["n"]
    return {
        "policy": pack(k).ref, "k_min": kmin, "months": months, "from": start, "to": k.clock.today(),
        "department": department, "entity": entity, "filters": filters,
        "total": len(rows), "themes": themes, "hidden": {"themes": hidden_themes, "entries": hidden_entries},
        "waiting_to_group": pending, "actions": actions(k), "replies": replies(k, user),
    }


# ── HR: replies and "You said, we did" ──────────────────────────────────────────

def replies(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    """Entries whose writer asked for a reply. HR sees the name-free text and the theme only if that theme is shown;
    no day, no department, no entity."""
    require_view(k, user)
    _ensure(k)
    labels = theme_labels(k)
    counts = {r["theme"]: r["n"] for r in k.store.query("SELECT theme, COUNT(*) AS n FROM grievance_feedback WHERE grouped=1 GROUP BY theme")}
    rows = k.store.query("SELECT id, text, theme, grouped, reply FROM grievance_feedback WHERE wants_reply=1 ORDER BY id")
    return [{"id": r["id"], "text": r["text"], "reply": r["reply"],
             "theme": labels.get(r["theme"]) if r["grouped"] and _rule(k, {"count": counts.get(r["theme"], 0)})["show_theme"] else None}
            for r in rows]


def reply(k: Any, user: dict[str, Any], entry_id: str, text: str) -> dict[str, Any]:
    require_view(k, user)
    text = (text or "").strip()[:1000]
    if not text:
        raise GrievanceError("Write a reply first.", 422)
    _ensure(k)
    row = k.store.one("SELECT id, wants_reply FROM grievance_feedback WHERE id=?", (entry_id,))
    if not row or not row["wants_reply"]:
        raise GrievanceError("That feedback did not ask for a reply.", 404)
    with k.store.tx() as conn:                       # setting the same reply twice changes nothing
        conn.execute("UPDATE grievance_feedback SET reply=?, reply_day=?, replied_by=? WHERE id=?",
                     (text, k.clock.today(), user["name"], entry_id))
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="grievance.reply", kind="human", outcome="ok",
                              inputs={"entry": entry_id, "chars": len(text)}, policy_versions=[pack(k).ref]))
    return {"id": entry_id, "reply": text}


def actions(k: Any) -> list[dict[str, Any]]:
    _ensure(k)
    labels = theme_labels(k)
    return [{**a, "label": labels.get(a["theme"], a["theme"])}
            for a in k.store.query("SELECT id, theme, note, posted_by, day FROM grievance_actions ORDER BY day DESC, id DESC")]


def post_action(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """'You said, we did': HR marks a shown theme as acted on, with a note everyone can read."""
    require_view(k, user)
    theme = str(body.get("theme") or "")
    note = str(body.get("note") or "").strip()[:500]
    if theme not in theme_labels(k):
        raise GrievanceError("Choose a theme.", 422)
    if not note:
        raise GrievanceError("Say what was done.", 422)
    _ensure(k)
    n = k.store.one("SELECT COUNT(*) AS n FROM grievance_feedback WHERE grouped=1 AND theme=?", (theme,))["n"]
    if not _rule(k, {"count": n})["show_theme"]:
        raise GrievanceError(f"That theme is raised by fewer than {k_min(k)} people, so it is not shown and cannot be "
                             f"answered publicly yet (rule GR-004).", 422, {"rule": "GR-004", "pack": pack(k).ref})
    key = str(body.get("idempotency_key") or "") or hashlib.sha256(f"{user['id']}|{theme}|{note}".encode()).hexdigest()[:24]
    with _lock:
        row = k.store.one("SELECT * FROM grievance_actions WHERE idem_key=?", (key,))
        if row is None:
            row = {"id": f"GRV-ACT-{secrets.token_hex(3).upper()}", "idem_key": key, "theme": theme, "note": note,
                   "posted_by": user["name"], "day": k.clock.today()}
            with k.store.tx() as conn:
                conn.execute("INSERT INTO grievance_actions (id, idem_key, theme, note, posted_by, day) VALUES (?,?,?,?,?,?)",
                             tuple(row.values()))
            k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="grievance.you_said_we_did", kind="human", outcome="ok",
                                      inputs={"theme": theme}, policy_versions=[pack(k).ref], rule_ids=["GR-004"]))
    return {k_: v for k_, v in row.items() if k_ != "idem_key"}
