"""The intent API — one entry point behind every conversational surface.

Web chat, Slack and Teams are thin adapters over ``handle``; the kernel cannot
tell them apart except by the ``channel`` field in the audit log. Intent
recognition is rules-first (the ``intents`` pack); no model is needed to
recognise "I want to resign". Informal wording gets a second look (``core.understanding``),
which may offer buttons or a private route but never starts anything.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Callable

from core.audit import AuditEntry
from core.db import loads
from core.leave_text import read_leave
from core.understanding import buttons, second_look

if TYPE_CHECKING:
    from core.kernel import Kernel

# Record readers for module intents ("where is my F&F?", "what do I need to do?").
# The intents pack decides WHICH intent a message is; a module registers a reader that answers it from its own
# records, with no model (tier 0). Readers live with their module, outside core, so a new module adds an
# intent without widening the kernel. Signature: reader(kernel, user_profile, text) -> {"reply", ...}.
RecordReader = Callable[["Kernel", dict[str, Any], str], dict[str, Any]]
_RECORD_READERS: dict[str, RecordReader] = {}


def record_reader(intent: str) -> Callable[[RecordReader], RecordReader]:
    """Register the reader that answers ``intent`` from a module's records."""
    def register(fn: RecordReader) -> RecordReader:
        _RECORD_READERS[intent] = fn
        return fn
    return register


def parse_leave(kernel: "Kernel", profile: dict[str, Any], text: str) -> dict[str, Any]:
    """The leave a message asks for. Short forms and Hinglish words come from the ``chat_words`` pack.

    The leave module's calendar says which days this person already has off. ``day_off`` is why the first day
    needs no leave, or None; ``next_day`` is then the first working day after it.
    """
    today = kernel.clock.today()
    reader = _RECORD_READERS.get("leave.calendar")
    why_off = reader(kernel, profile, text)["why_off"] if reader else (lambda day: None)
    slots = read_leave(text, date.fromisoformat(today), kernel.registry.pack("chat_words", today).tables["words"],
                       **({"is_off": why_off} if reader else {}))
    day = date.fromisoformat(slots["start_date"])
    slots["day_off"] = why_off(day)
    while why_off(day):
        day += timedelta(days=1)
    return {**slots, "next_day": day.isoformat()}


def understood(kernel: "Kernel", actor: str, text: str) -> str | None:
    """The meaning a surface may open a form for: the rule's reading, or a clear guess. None when the chat should ask first."""
    decision = kernel.pdp.evaluate("intents", {"text": text}, actor=actor, audit=False)
    intent = decision.outputs.get("intent")
    if intent == "route_only":
        return intent
    look = second_look(kernel, actor, text, decision)
    return {"rule": intent, "guess": (look["meanings"] or [None])[0]}.get(look["do"])


def _confirm_leave(kernel: "Kernel", slots: dict[str, Any]) -> dict[str, Any]:
    """What was understood, as a button. Nothing is booked until the person presses it."""
    asked, day = date.fromisoformat(slots["start_date"]), date.fromisoformat(slots["next_day"])
    off = f"{asked.strftime('%A')} {asked.day} {asked.strftime('%B')} is already a day off ({slots['day_off']})"
    if slots["day_off"] and slots["days"] == 1:
        return {"reply": f"{off}, so you don't need leave for it. Nothing was booked.",
                "link": {"route": "#/leave", "label": "Pick another day"}}
    what = f"{slots['days']} {'day' if slots['days'] == 1 else 'days'} of {slots['leave_type']} leave from"
    return {"reply": (f"{off}, so your leave would start on the next working day. Is this right?" if slots["day_off"] else
                      "I want to be sure of the dates before booking anything. Is this right?"),
            "choices": [{"label": f"Yes, {what} {day.strftime('%a')} {day.day} {day.strftime('%b')}", "say": f"Book {what} {slots['next_day']}"}],
            "link": {"route": "#/leave", "label": "Pick the days myself"}}


def _leave_receipt(kernel: "Kernel", person_id: str, slots: dict[str, Any]) -> tuple[bool, str]:
    """Whether this leave is booked now, and the receipt number to book it under.

    A repeated message finds the booking already there. Only a cancelled booking frees the day, and the next
    one then gets the number the leave page would give it, so the two can never book the same day twice.
    """
    key = f"leave:{person_id}:{slots['leave_type']}:{slots['start_date']}:"
    cancelled = {loads(r["payload"], {}).get("run_id") for r in kernel.store.query(
        "SELECT payload FROM lifecycle_events WHERE person_id=? AND event='leave.cancelled'", (person_id,))}
    booked = {r["idem_key"][len(key):]: r["run_id"] for r in kernel.store.query(
        "SELECT idem_key, run_id FROM outbox WHERE substr(idem_key, 1, ?)=? AND status='done'", (len(key), key))}
    whole_days = {name: run_id for name, run_id in booked.items() if name.split("-")[0] == "v1"}
    if any(run_id not in cancelled for run_id in whole_days.values()):
        return True, ""
    again = max([int(name.partition("-again")[2] or 0) + 1 for name in whole_days], default=0)
    return False, f"v1-again{again}" if again else "v1"


def handle(kernel: "Kernel", user_id: str, text: str, channel: str = "web", send_to: str | None = None,
           anonymous: bool | None = None) -> dict[str, Any]:
    """Answer one message. ``send_to`` is set when the person pressed a button saying where their words should go:
    a private route, or HR policy answers."""
    user = kernel.principal(user_id)
    profile = next((u for u in kernel.users() if u["id"] == user_id), {})
    person_id = profile.get("person_id")
    # The policy engine logs the facts it is given. Here the fact is the person's own words (perhaps a complaint), so
    # that entry is off; "intent.received" below records the pack, the rule that fired and the length instead.
    decision = kernel.pdp.evaluate("intents", {"text": text}, actor=user.label, audit=False)
    intent = decision.outputs.get("intent")
    base = {"intent": intent, "rule_ids": decision.rule_ids, "policy": decision.pack_ref, "channel": channel}
    kernel.audit.append(AuditEntry(actor=user.label, action="intent.received", kind="step", outcome="ok",
                                   policy_versions=[decision.pack_ref], rule_ids=decision.rule_ids,
                                   inputs={"channel": channel, "intent": intent, "chars": len(text)}))

    if send_to == "helpdesk.answer" and intent != "route_only":
        intent = base["intent"] = send_to
    elif send_to not in (None, "helpdesk.answer"):
        return {**base, "intent": "route_only", **_route_privately(kernel, user.id, text, channel, send_to,
                                                                  "the person chose who should get it", base, anonymous),
                "noticed_by_matcher": True}
    elif intent == "route_only":
        return {**base, **_route_privately(kernel, user.id, text, channel, decision.outputs["action"],
                                           "matched a route-only lexicon rule", base, anonymous)}

    look = second_look(kernel, user.label, text, decision) if send_to is None else {"do": "rule"}
    if look["do"] != "rule":        # said on screen: a small model on this server recognised the message
        base["recognised_locally"] = True
    if look["do"] == "private":
        return {**base, "intent": "private.offer", "tier": 0, "rule_ids": look["rule_ids"], "policy": look["policy"],
                "choices": look["pack"].tables["private"], "reply": (
                    "This sounds like something a person should handle privately, so I have stopped here. Nothing has been sent yet. "
                    "Who should get your message, exactly as you wrote it?")}
    screen = decision.outputs.get("screen") if send_to is None else None
    if look["do"] in ("guess", "ask"):
        meaning, answers = look["meanings"][0], look["pack"].tables["answers"]
        if look["do"] == "guess" and meaning == "leave.apply" and person_id:
            slots = parse_leave(kernel, profile, text)
            return {**base, "intent": "clarify", "tier": 0, **_confirm_leave(kernel, slots)}
        if look["do"] == "ask" or meaning not in answers:
            return {**base, "intent": "clarify", "tier": 0, "choices": buttons(look, 3 if look["do"] == "ask" else 1), "reply": (
                "I'm not sure what you need. Did you mean one of these?" if look["do"] == "ask" else
                "I think this is what you need. Nothing has been started yet.")}
        intent, screen = meaning, answers[meaning]
        base["intent"] = intent

    first_name = (profile.get("name") or "there").split()[0]
    if intent == "greeting":
        return {**base, "tier": 0, "reply": (
            f"Hi {first_name}! I can check your leave balance, book leave, tell you where your joining stands, "
            "show what's waiting for you, your review, open surveys and openings, where your exit and F&F stand, "
            "and answer HR policy questions like what to bring on day one. Anything sensitive, like a complaint, "
            "goes privately to the right person.")}

    if screen:   # a module intent: answered from that module's records, and linked to its screen
        return {**base, **_module_answer(kernel, user.label, decision, intent, screen, profile, text)}

    if person_id is None:
        return {**base, "reply": "I can only act for employees with a record. Please use the console."}
    subject = kernel.sor.person(person_id)

    if intent == "self.profile":
        return {**base, "tier": 0, "reply": _profile_reply(subject),
                "citations": [{"source": "system_of_record", "field": "employee record"}]}

    if intent == "onboarding.status":
        return {**base, "tier": 0, **_onboarding_status(kernel, person_id, subject)}

    if intent == "exit.resign":
        hrbp = kernel.principal(subject["attrs"].get("hrbp_id", "USR-101"))
        facts = _RECORD_READERS.get("exit.facts")       # what other modules know that the exit needs, such as an open loan
        run_id = kernel.orchestrator.start("exit", subject_id=person_id, principal=hrbp, channel=channel,
                                           inputs={"person_id": person_id, "letter_text": text, "requested_last_day": None,
                                                   **(facts(kernel, profile, text) if facts else {})})
        return {**base, "run_id": run_id,
                "reply": "Your resignation has been received. I have prepared the notice-period and settlement details for your manager "
                         "and HR. Nothing is final until they accept it — you will hear back here."}

    if intent == "leave.apply":
        slots = parse_leave(kernel, profile, text)
        if not slots["clear"] or slots["day_off"]:
            return {**base, "tier": 0, **_confirm_leave(kernel, slots)}
        slots = {k: slots[k] for k in ("leave_type", "days", "start_date")}
        already, receipt = _leave_receipt(kernel, person_id, slots)
        if already:
            left = (subject.get("attrs", {}).get("leave_balance") or {}).get(slots["leave_type"])
            left_text = f" You have {left:g} {slots['leave_type']} days left." if isinstance(left, (int, float)) else ""
            return {**base, "reply": f"You already have {slots['leave_type']} leave booked from {slots['start_date']}, "
                                     f"so nothing new was booked.{left_text}"}
        run_id = kernel.orchestrator.start("leave", subject_id=person_id, principal=user, channel=channel,
                                           inputs={"person_id": person_id, **slots, "receipt": receipt})
        run = kernel.orchestrator.run(run_id)
        steps = kernel.orchestrator.steps(run_id)
        evaluation = (steps["evaluate"]["outputs"] or {})
        days = slots["days"]
        day_word = "day" if days == 1 else "days"
        # The rule reference travels as a citation, so the reply itself stays plain.
        rules = [{"clause": f"leave rules ({', '.join(evaluation.get('rule_ids', []))})", "pack": evaluation.get("policy")}]
        if run["status"] == "completed":
            booked = (steps.get("book_leave") or {}).get("outputs") or {}
            left = booked.get("balance_after", evaluation.get("balance_after"))   # the record's figure, after booking
            left_text = f" You have {left:g} {slots['leave_type']} days left." if isinstance(left, (int, float)) else ""
            reply = f"Done. {days} {day_word} of {slots['leave_type']} leave booked from {slots['start_date']}.{left_text}"
        else:
            route = evaluation.get("route")
            who = "your manager" if route == "manager" else "the HR Head as an exception"
            reply = (f"I've sent your request for {days} {day_word} of {slots['leave_type']} leave from {slots['start_date']} "
                     f"to {who} ({evaluation.get('reason')}). You'll hear back here.")
        return {**base, "run_id": run_id, "slots": slots, "reply": reply, "citations": rules}

    kind = "leave_balance" if intent == "helpdesk.leave_balance" else "policy"
    if kind == "leave_balance":   # rules only, in its own workflow: an AI-answer pause never blocks it
        run_id = kernel.orchestrator.start("leave_balance", subject_id=person_id, principal=user, channel=channel,
                                           inputs={"person_id": person_id})
    else:
        run_id = kernel.orchestrator.start("helpdesk", subject_id=person_id, principal=user, channel=channel,
                                           inputs={"person_id": person_id, "question": text, "kind": kind})
    run = kernel.orchestrator.run(run_id)
    steps = kernel.orchestrator.steps(run_id)
    step = steps["leave_balance" if kind == "leave_balance" else "answer"]
    out = step["outputs"] or {}
    if step["status"] == "paused" or run["status"] == "paused":
        return {**base, "run_id": run_id, "escalated": True, "reply": (
            "Automatic answers are paused right now by a safety switch, so I've passed your question to HR "
            "and they'll reply here.")}
    if step["status"] != "done":
        return {**base, "run_id": run_id, "escalated": True, "reply": (
            "I couldn't answer that confidently from HR policy, so I've passed it to HR and they'll reply here. "
            "I can help with leave, your joining, notice periods and other policy questions.")}
    return {**base, "run_id": run_id, "reply": out.get("answer"), "citations": out.get("citations", []),
            "tier": step["tier"], "cost_inr": round(run["cost_inr"], 5), "retrieval_support": out.get("retrieval_support")}


def _route_privately(kernel: "Kernel", user_id: str, text: str, channel: str, action: str, why: str,
                     base: dict[str, Any], anonymous: bool | None = None) -> dict[str, Any]:
    """Hand the person's own words to the one role that may see them. Nothing is classified or summarised.

    For the routes listed in the ``understanding`` pack (harassment, bullying), the person first chooses whether their
    name goes with it. Until they choose, nothing is sent."""
    role = kernel.registry.reserved.route_only.get(action)
    if role is None:
        raise ValueError(f"{action} is not a private route")
    who = role.replace("_", " ").replace("posh", "POSH")
    asks = kernel.registry.pack("understanding", kernel.clock.today()).tables["ask_name_for"]
    if anonymous is None and action in asks:
        return {"intent": "private.name", "tier": 0, "queue_id": None, "reply": (
            f"This will go to the {who}, as you wrote it. Should it carry your name? {asks[action]} Nothing has been sent yet."),
            "choices": [{"label": "Send it with my name", "send_to": action, "anonymous": False},
                        {"label": "Send it without my name", "send_to": action, "anonymous": True},
                        {"label": "Don't send it", "close": "All right, nothing was sent to anyone."}]}
    item = kernel.queue.create(
        kind="route_only", title=f"Route only · {action}", action=action, approver_roles=[role],
        question=f"Acknowledge receipt by the {role.replace('_', ' ')}; the matter is handled outside the platform.",
        packet={"summary": "Route-only matter received through chat. The platform has not classified, scored or summarised it.",
                "matter_text": text, "visible_to": [role], "reported_by": None if anonymous else user_id,
                "anonymous": bool(anonymous), "channel": channel,
                "platform_did": [why, "stopped", "handed off"],
                "platform_did_not": ["classify", "summarise", "recommend", "notify anyone named"],
                "clauses": [{"pack": base["policy"], "rule_ids": base["rule_ids"]}]})
    return {"reply": f"Thank you for telling us. This has been passed, as you wrote it, to the {who} — no one else, and no automated "
                     "system has judged or summarised it. " + ("Your name was not sent, so they cannot contact you; you can add your name later "
                     "from Speak up." if anonymous else "They will contact you directly."),
            "queue_id": item["id"]}


# ── answers from the record (tier 0: no model) ────────────────────────────────

def _module_answer(kernel: "Kernel", actor: str, decision: Any, intent: str, screen: str, profile: dict[str, Any],
                   text: str) -> dict[str, Any]:
    """Run the module's reader. Without one (module not loaded), point to the screen rather than guess."""
    link = {"route": f"#/{screen}", "label": "Open in HiRa"}
    reader = _RECORD_READERS.get(intent)
    answer = reader(kernel, profile, text) if reader else {
        "reply": "I can't look that up from here yet. The screen linked below has it."}
    kernel.audit.append(AuditEntry(actor=actor, action="intent.answered", kind="step", outcome="ok" if reader else "no_reader",
                                   policy_versions=[decision.pack_ref], rule_ids=decision.rule_ids, tier=0, inr=0.0,
                                   inputs={"intent": intent, "source": "record" if reader else "none"}))
    return {**answer, "tier": 0, "link": answer.get("link", link)}   # a reader may pass None: no screen to open


def _profile_reply(subject: dict[str, Any]) -> str:
    a = subject.get("attrs", {})
    parts = [f"You're {subject.get('display_name')}"]
    if a.get("role_title"):
        parts[0] += f", {a['role_title']}"
    if a.get("org_unit"):
        parts[0] += f" in {a['org_unit']}"
    lines = [parts[0] + "."]
    if a.get("manager_name"):
        lines.append(f"Your manager is {a['manager_name']}.")
    if a.get("buddy_name"):
        lines.append(f"Your buddy is {a['buddy_name']}.")
    if a.get("status") == "pre_joining" and a.get("date_of_joining"):
        lines.append(f"You join on {a['date_of_joining']}.")
    return " ".join(lines)


_ONBOARDING_ITEMS = [("allocate_laptop", "Laptop"), ("issue_access_card", "Access card"),
                     ("create_account", "Email account"), ("schedule_induction", "Induction")]
_DONE_WORD = {"allocate_laptop": "issued", "issue_access_card": "issued", "create_account": "created", "schedule_induction": "booked"}
_STEP_WORDS = {"done": "ready", "skipped": "not needed", "awaiting_human": "waiting for HR", "scheduled": "scheduled",
               "pending": "not started yet", "running": "in progress", "failed": "delayed, HR is on it",
               "refused": "on hold, HR is on it"}


def _onboarding_status(kernel: "Kernel", person_id: str, subject: dict[str, Any]) -> dict[str, Any]:
    row = kernel.store.one("SELECT id FROM workflow_runs WHERE workflow='onboarding' AND subject=? ORDER BY created_at DESC LIMIT 1",
                           (person_id,))
    if not row:
        when = subject.get("attrs", {}).get("date_of_joining")
        return {"reply": "Your joining hasn't started yet. HR starts it once your offer is accepted"
                         + (f", ahead of your first day on {when}." if when else ".")}
    steps = kernel.orchestrator.steps(row["id"])
    lines = []
    for step_id, label in _ONBOARDING_ITEMS:
        st = steps.get(step_id)
        if not st:
            continue
        word = _DONE_WORD[step_id] if st["status"] == "done" else _STEP_WORDS.get(st["status"], st["status"].replace("_", " "))
        out = st.get("outputs") or {}
        serial = (out.get("response") or {}).get("serial") if isinstance(out.get("response"), dict) else None
        if st["status"] == "scheduled" and st.get("scheduled_for"):
            word = f"scheduled for {str(st['scheduled_for'])[:10]}"
        lines.append(f"{label}: {word}{f' ({serial})' if serial and step_id == 'allocate_laptop' else ''}.")
    waiting = any(s["status"] == "awaiting_human" for s in steps.values())
    tail = " One item is waiting for HR to check something; you don't need to do anything." if waiting else ""
    return {"reply": "Here's where your joining stands. " + " ".join(lines) + tail, "run_id": row["id"],
            "citations": [{"source": "onboarding process", "field": "joining status"}]}
