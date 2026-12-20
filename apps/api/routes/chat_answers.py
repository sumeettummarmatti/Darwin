"""Chat answers from the newer modules' records: exit and F&F, tasks, review, pulse, openings, Speak up.

The intents pack (`policies/intents`) decides which intent a message is. Each reader below answers
one intent from the module's own service functions, so chat and the module's screen never disagree. No
reader calls a model (tier 0), changes anything, or shows another person's data.

The everyday pages (pay, claims, tickets, time) answer in `chat_answers_daily.py`. This file has no routes. The route loader imports every module in this package at start-up, which is what
registers these readers with `core.intents`; tests import it directly.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from apps.api.routes import _career_service as career
from apps.api.routes import _exit_v2_service as exits
from apps.api.routes import _grievance_service as grievance
from apps.api.routes import _pulse_service as pulse
from apps.api.routes import _teams_service as teams
from apps.api.routes import performance
from core import org
from core.approvals import step_check
from core.db import loads
from core.intents import record_reader

# Display names for who a step waits on (what a person reads, not who may act).
WAITING_FOR = {"reporting_manager": "your manager", "hr_business_partner": "HR", "hr_head": "the HR Head",
               "dept_head": "the department head", "employee": "you"}
MAX_LISTED = 5


def _person(k: Any, profile: dict[str, Any]) -> str | None:
    return org.person_for_user(k, profile)


def _listed(lines: list[str]) -> str:
    shown = "; ".join(lines[:MAX_LISTED])
    more = f"; and {len(lines) - MAX_LISTED} more" if len(lines) > MAX_LISTED else ""
    return shown + more + "."


# ── "Where is my F&F?" ──────────────────────────────────────────────────────────

def _exit_case(k: Any, person_id: str) -> dict[str, Any] | None:
    """The person's latest exit that may be shown to them. A resignation made in chat has a run but no case number.

    An involuntary exit is left out until HR Head and Legal have both decided: chat must never be how someone
    learns that their termination is being considered, or was considered and turned down.
    """
    exits.ensure_tables(k)
    runs = k.store.query("SELECT id, version, inputs, created_at FROM workflow_runs WHERE workflow=? AND subject=? "
                         "ORDER BY created_at DESC, rowid DESC", (exits.WORKFLOW, person_id))
    for run in runs:
        if run["version"] < 2:            # the case view is built for exit v2
            continue
        exit_type = loads(run["inputs"], {}).get("exit_type") or "voluntary"
        if exit_type != "voluntary" and k.orchestrator.steps(run["id"])["terminate"]["status"] != "done":
            continue
        row = k.store.one("SELECT * FROM exit_v2_cases WHERE run_id=?", (run["id"],))
        return row or {"id": None, "run_id": run["id"], "person_id": person_id, "exit_type": exit_type, "reason": None,
                       "created_by": None, "created_at": run["created_at"]}
    return None


def _fnf_line(view: dict[str, Any]) -> str:
    if view["fnf_done"]:
        late = view["fnf_status"] == "breached"
        return f"Your F&F was signed off on {view['fnf_signed_on']}, {'after its due date' if late else 'on time'}."
    if not view["fnf_due_on"]:
        return "Your F&F due date is set once your last working day is agreed."
    due = f"Your F&F is due by {view['fnf_due_on']}"
    status = view["fnf_status"]
    if status == "breached":
        return due + ", and it is late."
    if status == "amber":
        return due + ". It is close to its due date."
    if status == "on_time":
        return due + ", and it is on time."
    return due + ". The clock starts the day after your last working day."


@record_reader("exit.status")
def exit_status(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    person = _person(k, profile)
    if not person:
        return {"reply": "I can only look up an exit for someone with an employee record."}
    case = _exit_case(k, person)
    if case is None:
        return {"reply": "I don't have an exit I can show you. If you want to resign, tell me here and I'll start it; nothing is "
                         "final until your manager and HR accept it. For anything else about leaving, please ask HR."}
    view = exits.case_view(k, case)
    lines = [f"Your exit: {view['stage']}."]
    if view["last_working_day"]:
        lines.append(f"Your last working day is {view['last_working_day']}.")
    clearance = [t for t in view["tasks"] if t["task"] != exits.FNF_STEP]
    done = [t["team"] for t in clearance if t["state"] == "done"]
    waiting = []
    for t in clearance:
        if t["state"] == "blocked":
            waiting.append(f"{t['team']} ({t['reason_label'].lower()})")   # the team's free-text note stays internal
        elif t["state"] == "open":
            waiting.append(f"{t['team']} (no update yet)")
    if done:
        lines.append(f"Done: {', '.join(done)}.")
    if waiting:
        lines.append(f"Waiting: {', '.join(waiting)}.")
    if not view["ended"]:
        lines.append(_fnf_line(view))
    # Employees have no exit screen (it lists everyone's cases), so only HR gets the link.
    runs_exits = set(exits.pack(k).tables["may_start_exit"]["roles"]) & set(profile.get("roles") or [])
    return {"reply": " ".join(lines),
            "link": {"route": "#/exit-cases", "label": "Open exit cases"} if runs_exits else None,
            "citations": [{"clause": f"exit clearance rules ({', '.join(view['rule_ids'])})", "pack": view["policy"]}]}


# ── "How long is my notice?" ────────────────────────────────────────────────────

@record_reader("exit.notice")
def notice_period(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    """The notice rules, worked out for the person asking. Asking starts nothing."""
    person = _person(k, profile)
    if not person:
        return {"reply": "I can only work out notice for someone with an employee record.", "link": None}
    attrs = k.sor.person(person)["attrs"]
    facts = {f: attrs.get(f) for f in ("grade", "employment_type", "contract_notice_days")} | {"state": attrs.get("location")}
    ruled = k.pdp.evaluate("notice_period", facts, actor=f"human:{profile['id']}")
    days = ruled.outputs.get("notice_days") if ruled.ok else None
    if not days:
        return {"reply": "I can't work out your notice from your record. Please ask HR; nothing has been started.", "link": None}
    return {"reply": f"Your notice period is {days} days, counted from the day you resign. You can ask to leave sooner: the days you "
                     "don't serve may have to be paid for, and people decide that, not me. Asking has not started anything.",
            "link": None, "citations": [{"clause": f"notice rules ({', '.join(ruled.rule_ids[:1])})", "pack": ruled.pack_ref}]}


# ── "How do I apply for leave?" ─────────────────────────────────────────────────

@record_reader("leave.how")
def how_to_take_leave(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    return {"reply": "Tell me here, for example \"I need leave next Monday and Tuesday\", or pick the days on the Leave page. "
                     "You'll see what is left and who decides. Asking has not booked anything.",
            "link": {"route": "#/leave", "label": "Open Leave"}}


# ── "What do I need to do?" ─────────────────────────────────────────────────────

def _their_turn(k: Any, item: dict[str, Any], profile: dict[str, Any]) -> bool:
    """In a step-by-step approval, only the next approver has something to do now."""
    done = len(item["approvals"])
    roles = profile.get("roles") or []
    chain = item["packet"].get("approver_chain")
    if chain:
        return step_check(chain, done, profile["id"], roles) is None
    entry = k.registry.reserved.entries.get(item.get("action") or "")
    if entry and entry.mode == "sequential":
        return item["approver_roles"][done] in roles
    return True


@record_reader("tasks.mine")
def my_tasks(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    items = [i for i in teams.items_for(k, profile) if _their_turn(k, i, profile)]
    source = [{"source": "your HR Autopilot inbox", "field": "tasks waiting for you"}]
    if not items:
        return {"reply": "Nothing is waiting for you right now.", "citations": source}
    count = f"{len(items)} thing{'s are' if len(items) != 1 else ' is'} waiting for you: "
    titles = Counter(item["title"] for item in items)
    lines = [f"{title} ({n} of these)" if n > 1 else title for title, n in titles.items()]
    pages = {teams.pack(k).evaluate({"action": i.get("action")}).outputs.get("open_page") or "inbox" for i in items}
    page = pages.pop() if len(pages) == 1 else "inbox"
    return {"reply": count + _listed(lines) + " Open HR Autopilot to do this; chat can't decide anything for you.",
            "link": {"route": f"#/{page}", "label": "Open my tasks"}, "citations": source}


# ── "What's my review status?" ──────────────────────────────────────────────────

@record_reader("performance.status")
def review_status(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    person = _person(k, profile)
    run_row = person and k.store.one("SELECT id FROM workflow_runs WHERE workflow=? AND subject=? ORDER BY created_at DESC LIMIT 1",
                                     (performance.REVIEW, person))
    if not run_row:
        return {"reply": "You don't have a performance review open right now. HR starts reviews at the start of each cycle."}
    run = k.orchestrator.run(run_row["id"])
    row = performance._review_row(k, run, performance._policy_view(k)["rating_labels"], own=True)
    lines = [f"{run['inputs'].get('cycle_name') or 'Your review'}: {row['stage']}."]
    mine = next((i for i in teams.items_for(k, profile) if i["run_id"] == run["id"]), None)
    task = row["task"]
    if mine:
        lines.append(f"Your next step: {mine['title']}.")
    elif task:
        roles = [task["next_role"]] if task.get("next_role") else task["approver_roles"]
        lines.append(f"Next: waiting for {' or '.join(WAITING_FOR.get(r, r.replace('_', ' ')) for r in roles)}.")
    # Only the published rating is ever shown; a manager's or calibrated rating stays with the reviewers.
    if row["final_label"]:
        lines.append(f"Your final rating is published: {row['final_label']}.")
    elif run["status"] not in ("completed", "closed", "cancelled"):
        lines.append("Your rating is shown to you once it is published.")
    return {"reply": " ".join(lines),
            # No run_id: the process page shows the manager's rating before it is published.
            "citations": [{"source": "performance review", "field": "review stage"}]}


# ── "Any surveys for me?" ───────────────────────────────────────────────────────

@record_reader("pulse.open")
def open_surveys(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    open_to_me = pulse.overview(k, profile)["for_me"]
    todo = [s for s in open_to_me if not s.get("answered")]
    source = [{"clause": "pulse survey rules", "pack": pulse.pack(k).ref}]
    if not todo:
        done = " You've answered every survey open to you. Thank you." if open_to_me else ""
        return {"reply": "There are no surveys waiting for you." + done, "citations": source}
    lines = [f"{s['title']} ({len(s['questions'])} question{'s' if len(s['questions']) != 1 else ''}, open until {s['closes_on']})"
             for s in todo]
    return {"reply": f"{len(todo)} survey{'s' if len(todo) != 1 else ''} waiting for you: " + _listed(lines)
                     + " Your answers are anonymous: nobody sees who answered what.",
            "citations": source}


# ── "Open jobs" / "when is my interview?" ───────────────────────────────────────

@record_reader("jobs.open")
def openings(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    jobs = career.openings(k)
    lines = []
    if "interview" in text.lower():
        lines.append("If you applied for a role, your interview time is on the private status page you were given when you applied.")
    if jobs:
        lines.append(f"{len(jobs)} opening{'s' if len(jobs) != 1 else ''}: "
                     + _listed([f"{j['title']} ({j['location']})" if j.get("location") else j["title"] for j in jobs]))
    else:
        lines.append("There are no openings right now.")
    person = _person(k, profile)
    citations = [{"source": jobs[0]["source"] if jobs else "recruitment", "field": "published openings"}]
    if person:
        standing = career.standing(k, person, f"human:{profile.get('id')}")
        lines.append(f"Where you stand: {standing['label']}.".replace("..", "."))
        if standing.get("rule"):
            citations.append({"clause": f"career rules ({', '.join(standing['rule']['rule_ids'])})", "pack": standing["rule"]["pack"]})
    return {"reply": " ".join(lines), "citations": citations}


# ── "I want to raise a complaint anonymously" ───────────────────────────────────

@record_reader("speakup.info")
def speak_up(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    reply = ("You can use Speak up, linked below. Anonymous feedback has names removed and is grouped into themes; "
             f"HR sees a theme only once at least {grievance.k_min(k)} people raise it, never who wrote it. "
             "Harassment, bullying, discrimination or wrongdoing is never grouped by AI: choose that option and it goes "
             "privately, as you wrote it, to the one person who handles it. What you typed here has not been sent to anyone.")
    return {"reply": reply, "citations": [{"clause": "Speak up rules", "pack": grievance.pack(k).ref}]}
