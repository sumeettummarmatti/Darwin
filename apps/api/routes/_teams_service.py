"""Microsoft Teams bot: the Bot Framework activity protocol, minimally, with the standard library.

Teams is a thin adapter over the same intent API as the web chat (`core.intents.handle`). This file
only translates: a Teams "message" activity in, a reply activity (text, plus an Adaptive Card when
there is something to cite or open) out. The kernel cannot tell Teams from the web except by
`channel="teams"` in the history log.

What this adapter deliberately does not do:

* take decisions. No approve, reject, accept or sign-off from a chat message or a card button
  (rule TM-003 in the `teams` pack). Cards only carry an "Open in HiRa" link, where the
  full context and the receipt flow live;
* talk to the outside world. The reply goes back in the HTTP response body. Posting to Teams'
  `serviceUrl` (proactive messages) would be network egress, which only `core/` may do; it would be
  a connector, and is listed as not built in docs/TEAMS.md;
* put the context packet into a card. A card carries the item's title and its one question; the
  computed values and clauses stay in HiRa.
"""
from __future__ import annotations

import hmac
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

from apps.api import access
from apps.api.auth import role_label
from apps.api.routes._work_calendar import holidays_off, is_working
from core import intents
from core.audit import AuditEntry

PACK = "teams"
CHANNEL = "teams"
LINKS_FILE = Path(__file__).resolve().parents[3] / "data" / "seed" / "teams_users.yaml"
CARD_TYPE = "application/vnd.microsoft.card.adaptive"
# Roles that make an item personal: such an item is for one named person, not for everyone in the role.
PERSONAL_ROLES = {"employee", "candidate"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams_activities (
    activity_key TEXT PRIMARY KEY, reply TEXT NOT NULL, created_at TEXT NOT NULL
)
"""


class TeamsRefused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# ── configuration ───────────────────────────────────────────────────────────────

def pack(k: Any) -> Any:
    return k.registry.pack(PACK, k.clock.today())


def base_url() -> str:
    """Where the web app is served, for the "Open in HiRa" links."""
    return (os.environ.get("SETU_PUBLIC_URL") or "http://localhost:8000").rstrip("/")


def check_secret(authorization: str | None, key: str | None) -> None:
    """The bot route has no web session, so it checks a shared secret instead.

    Accepted as `Authorization: Bearer <secret>`, or as `?key=<secret>` for the Bot Framework
    Emulator, which cannot add headers. Refused when SETU_TEAMS_SECRET is unset: an unconfigured bot
    is closed, not open.
    """
    secret = os.environ.get("SETU_TEAMS_SECRET") or ""
    if not secret:
        raise TeamsRefused(503, "The Teams bot is not configured: set SETU_TEAMS_SECRET.")
    offered = key or ""
    if authorization and authorization.lower().startswith("bearer "):
        offered = authorization[7:].strip()
    if not offered or not hmac.compare_digest(offered.encode(), secret.encode()):
        raise TeamsRefused(401, "Wrong or missing Teams bot secret.")


# ── who is this Teams user? ─────────────────────────────────────────────────────

def links(k: Any = None) -> list[dict[str, Any]]:
    """Seeded staff come from the links file; a hire is linked by their work email, the way a directory sync
    matches a Teams sign-in to an employee, so a new joiner works in Teams from their first day."""
    data = yaml.safe_load(LINKS_FILE.read_text()) or {}
    hires = [{"aad_object_id": None, "teams_id": f"29:{u['email']}", "user_id": u["id"]} for u in (k.hire_accounts() if k else [])]
    return list(data.get("links") or []) + hires


def linked_user(k: Any, sender: dict[str, Any]) -> dict[str, Any] | None:
    """The demo user a Teams sender is linked to: by `aadObjectId` first, then by `id`."""
    aad, teams_id = sender.get("aadObjectId"), sender.get("id")
    for link in links(k):
        if (aad and link.get("aad_object_id") == aad) or (teams_id and link.get("teams_id") == teams_id):
            return next((u for u in k.users() if u["id"] == link["user_id"]), None)
    return None


def link_for(user_id: str, k: Any = None) -> dict[str, Any] | None:
    return next((link for link in links(k) if link.get("user_id") == user_id), None)


# ── the activity protocol ───────────────────────────────────────────────────────

def _ensure(k: Any) -> None:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)


def _strip_mentions(text: str) -> str:
    """In a channel, Teams prefixes the bot's name as `<at>HiRa</at>`. It is not part of the question."""
    return re.sub(r"<at>.*?</at>", "", text or "").strip()


def handle_activity(k: Any, activity: dict[str, Any]) -> dict[str, Any] | None:
    """Answer one Bot Framework activity. Returns the reply activity, or None for non-message activities.

    Bot Framework redelivers an activity it thinks was lost. A redelivered activity (same conversation,
    same activity id) gets the stored reply back and runs nothing a second time.
    """
    if activity.get("type") != "message":
        return None
    _ensure(k)
    key = None
    if activity.get("id"):
        key = f"{(activity.get('conversation') or {}).get('id', '')}:{activity['id']}"
        seen = k.store.one("SELECT reply FROM teams_activities WHERE activity_key=?", (key,))
        if seen:
            k.audit.append(AuditEntry(actor="kernel", action="teams.activity", kind="step", outcome="duplicate",
                                      inputs={"channel": CHANNEL}, detail={"note": "redelivered activity; stored reply returned"}))
            return json.loads(seen["reply"])

    answer = _answer(k, activity)
    reply = _reply_activity(activity, answer["text"], answer.get("card"), answer.get("choices"))
    if key:
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO teams_activities (activity_key, reply, created_at) VALUES (?,?,?)",
                         (key, json.dumps(reply), k.clock.now_iso()))
    return reply


def _answer(k: Any, activity: dict[str, Any]) -> dict[str, Any]:
    sender = activity.get("from") or {}
    user = linked_user(k, sender)
    if user is None:
        k.audit.append(AuditEntry(actor="teams:unlinked", action="teams.activity", kind="step", outcome="refused",
                                  inputs={"channel": CHANNEL}, detail={"reason": "Teams user is not linked to a HiRa account"}))
        return {"text": "Hello! Your Teams account isn't linked to HiRa yet, so I can't look anything up for you. "
                        "Please ask HR Operations to link it, or use HiRa in your browser."}

    text = _strip_mentions(activity.get("text") or "")
    actor = f"human:{user['id']}"
    # audit=False: the policy engine would log the message itself, which may be a complaint. Log the outcome only.
    decision = k.pdp.evaluate(PACK, {"text": text}, actor=actor, audit=False)
    if not decision.outputs.get("refuse_in_chat"):
        k.audit.append(AuditEntry(actor=actor, action="teams.message_checked", kind="policy", outcome="ok",
                                  inputs={"channel": CHANNEL, "chars": len(text)}, policy_versions=[decision.pack_ref],
                                  rule_ids=decision.rule_ids))
    else:
        k.audit.append(AuditEntry(actor=actor, action="teams.decision_refused", kind="policy", outcome="refused",
                                  inputs={"channel": CHANNEL, "chars": len(text)}, policy_versions=[decision.pack_ref],
                                  rule_ids=decision.rule_ids))
        waiting = len(items_for(k, user))
        waiting_text = (f" You have {waiting} item{'s' if waiting != 1 else ''} waiting for you there." if waiting else "")
        text_out = ("I can't approve, reject, accept or sign off anything from Teams, and nothing has been changed. "
                    "Decisions are recorded in HiRa, where you see the full details and get a receipt."
                    f"{waiting_text} If you meant to ask for leave, say something like \"book 2 days of casual leave from Monday\".")
        citation = {"clause": f"Teams channel rules ({', '.join(decision.rule_ids)})", "pack": decision.pack_ref}
        card = adaptive_card(title="Decisions happen in HiRa", text=text_out, facts=[_fact(citation)],
                             url=f"{base_url()}/#/inbox",
                             note="Approving from Teams is not allowed. Open HiRa to decide with a receipt.")
        return {"text": text_out, "card": card}

    try:
        result = intents.handle(k, user["id"], text, channel=CHANNEL, send_to=(activity.get("value") or {}).get("send_to"),
                                anonymous=(activity.get("value") or {}).get("anonymous"))
    except Exception as exc:   # an adapter never leaves the chat without an answer
        k.audit.append(AuditEntry(actor=actor, action="teams.activity", kind="step", outcome="failed",
                                  inputs={"channel": CHANNEL}, detail={"error": type(exc).__name__}))
        return {"text": "Sorry, something went wrong on our side and nothing was changed. Please try again, or use HiRa in your browser."}

    reply = result.get("reply") or ""
    citations = result.get("citations") or []
    if not citations:
        return {"text": reply, "choices": result.get("choices")}
    if result.get("link"):      # a module answer names its own screen
        url = f"{base_url()}/{result['link']['route']}"
    elif result.get("run_id"):
        url = f"{base_url()}/#/runs/{result['run_id']}"
    else:
        url = f"{base_url()}/#/chat"
    card = adaptive_card(title="HiRa", text=reply, facts=[_fact(c) for c in citations], url=url)
    return {"text": reply, "card": card}


def _fact(citation: dict[str, Any]) -> dict[str, str]:
    title = "Source"
    value = citation.get("clause") or citation.get("field") or citation.get("source") or citation.get("title") or "policy"
    where = citation.get("pack") or citation.get("doc") or citation.get("source")
    if where and where != value:
        value = f"{value} — {where}"
    return {"title": title, "value": str(value)}


def _reply_activity(incoming: dict[str, Any], text: str, card: dict[str, Any] | None,
                    choices: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """A reply in the Bot Framework shape: sender and recipient swapped, same conversation, replyToId set."""
    reply: dict[str, Any] = {
        "type": "message",
        "channelId": incoming.get("channelId", "msteams"),
        "serviceUrl": incoming.get("serviceUrl"),
        "conversation": incoming.get("conversation"),
        "from": incoming.get("recipient") or {"id": "hr-autopilot", "name": "HiRa"},
        "recipient": incoming.get("from"),
        "replyToId": incoming.get("id"),
        "textFormat": "plain",
        "text": text,
    }
    if card:
        reply["attachments"] = [{"contentType": CARD_TYPE, "content": card}]
    if choices:     # Teams shows these as buttons under the message; none of them decides anything
        reply["suggestedActions"] = {"actions": [{"type": "messageBack", "title": c["label"], "value": c} for c in choices]}
    return reply


# ── Adaptive Cards ──────────────────────────────────────────────────────────────

def adaptive_card(*, title: str, text: str, url: str, facts: list[dict[str, str]] | None = None,
                  note: str | None = None) -> dict[str, Any]:
    """An Adaptive Card whose only action is a link. There is never an Action.Submit: nothing is decided in Teams."""
    body: list[dict[str, Any]] = [
        {"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium", "wrap": True},
        {"type": "TextBlock", "text": text, "wrap": True},
    ]
    if facts:
        body.append({"type": "FactSet", "facts": facts})
    if note:
        body.append({"type": "TextBlock", "text": note, "isSubtle": True, "size": "Small", "wrap": True})
    return {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",
        "body": body,
        "actions": [{"type": "Action.OpenUrl", "title": "Open in HiRa", "url": url}],
    }


def items_for(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    """Open queue items addressed to this person: their role may decide it, and a personal item names them.

    The same items Approvals would show them (apps/api/access.py), narrowed to the ones they act on.
    Route-only matters (complaints, whistleblowing) never become cards: their words stay with the named role.
    """
    roles = set(user.get("roles") or [])
    mine = []
    for item in access.Viewer(k, user).queue_items("open"):
        if item["kind"] == "route_only":
            continue
        matching = roles & set(item["approver_roles"] or [])
        if not matching:
            continue
        if matching <= PERSONAL_ROLES and item["packet"].get("assignee_person") != user.get("person_id"):
            continue
        mine.append(item)
    return mine


def card_for_item(k: Any, item: dict[str, Any]) -> dict[str, Any]:
    """A proactive card for one waiting item: title, the one question, who it waits for, and a link."""
    rules = pack(k)
    decision = rules.evaluate({"action": item.get("action")})
    page = decision.outputs.get("open_page") or "inbox"
    waiting_for = ", ".join(role_label(r) for r in item["approver_roles"] or [])
    facts = [{"title": "Waiting for", "value": waiting_for}, {"title": "Raised", "value": str(item["created_at"])[:10]}]
    return adaptive_card(title=item["title"], text=item["question"], facts=facts, url=f"{base_url()}/#/{page}",
                         note="You can't approve from Teams. Open HiRa to see the full details and record "
                              "your decision with a receipt.")


def cards_for(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    """Every card this person would be sent in Teams, with the proactive activity that would carry it (not sent)."""
    link = link_for(user["id"], k)
    cards = []
    for item in items_for(k, user):
        card = card_for_item(k, item)
        cards.append({
            "queue_id": item["id"],
            "title": item["title"],
            "card": card,
            "activity": {"type": "message", "channelId": "msteams",
                         "recipient": {"aadObjectId": (link or {}).get("aad_object_id")},
                         "attachments": [{"contentType": CARD_TYPE, "content": card}]},
        })
    return {"user": {"id": user["id"], "name": user["name"]}, "linked": link is not None, "cards": cards,
            "policy": pack(k).ref,
            "note": "Cards are built here but not sent: posting to Teams would be an outside call, which only the kernel may make."}


def may_preview(k: Any, viewer: dict[str, Any], user_id: str) -> bool:
    if viewer["id"] == user_id:
        return True
    rules = pack(k)
    return any(rules.evaluate({"role": role}).outputs.get("may_preview_others") for role in viewer.get("roles") or [])


def preview_activity(user: dict[str, Any], text: str, activity_id: str, send_to: str | None = None,
                     anonymous: bool | None = None) -> dict[str, Any]:
    """The activity Teams would send if this person typed `text` to the bot — for the preview screen."""
    link = link_for(user["id"]) or ({"teams_id": f"29:{user['email']}"} if user.get("hire") else {})   # hires: by work email
    return {
        "type": "message", "id": activity_id, "channelId": "msteams", "serviceUrl": "https://preview.invalid/",
        "conversation": {"id": f"preview:{user['id']}"},
        "from": {"id": link.get("teams_id") or f"unlinked:{user['id']}", "aadObjectId": link.get("aad_object_id"),
                 "name": user["name"]},
        "recipient": {"id": "hr-autopilot", "name": "HiRa"},
        "text": text, **({"value": {"send_to": send_to, "anonymous": anonymous}} if send_to else {}),
    }


def card_to_open(k: Any, user: dict[str, Any], text: str) -> dict[str, Any] | None:
    """The card this sentence opens, with what could be read from it already filled in. Nothing is done or sent.

    The `teams` pack decides, after the `intents` pack has had its say. The sentence may be a complaint, so neither
    evaluation logs it; the entry below keeps only its length and which card was offered.
    """
    actor = f"human:{user['id']}"
    intent = intents.understood(k, actor, text)
    decision = k.pdp.evaluate(PACK, {"text": text, "intent": intent or "route_only"}, actor=actor, audit=False)
    values = _leave_values(k, user, text) if intent == "leave.apply" and user.get("person_id") else {}
    kind = None if values is None else next((name.removeprefix("card_") for name, on in decision.outputs.items() if name.startswith("card_") and on), None)
    k.audit.append(AuditEntry(actor=actor, action="teams.card_offered", kind="policy", outcome=kind or "none",
                              inputs={"channel": CHANNEL, "chars": len(text)}, policy_versions=[decision.pack_ref], rule_ids=decision.rule_ids))
    if kind is None:
        return None
    return {"kind": kind, "values": values}


def _leave_values(k: Any, user: dict[str, Any], text: str) -> dict[str, Any] | None:
    """Type, first and last day as the chat understands them. Leave counts working days, so the last day steps over days off.
    None when the first day is already off: the chat then says so instead of opening a form."""
    slots = intents.parse_leave(k, user, text)
    if slots["day_off"]:
        return None
    day, off = date.fromisoformat(slots["start_date"]), holidays_off(k, user["person_id"])
    last, left = day, min(slots["days"], 60)
    for _ in range(120):
        if is_working(k, day, off):
            last, left = day, left - 1
        if left <= 0:
            break
        day += timedelta(days=1)
    return {"leave_type": slots["leave_type"], "start": slots["start_date"], "end": last.isoformat()}
