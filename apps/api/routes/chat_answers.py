"""Chat answers from the newer modules' records: exit and F&F, tasks, review, pulse, openings, Speak up.

The intents pack (`policies/intents.v4.yaml`) decides which intent a message is. Each reader below answers
one intent from the module's own service functions, so chat and the module's screen never disagree. No
reader calls a model (tier 0), changes anything, or shows another person's data.

This file has no routes. The route loader imports every module in this package at start-up, which is what
registers these readers with `core.intents`; tests import it directly.
"""

from __future__ import annotations

from typing import Any

from apps.api.routes import _career_service as career
from apps.api.routes import _exit_v2_service as exits
from apps.api.routes import _grievance_service as grievance
from apps.api.routes import _pulse_service as pulse
from apps.api.routes import _teams_service as teams
from apps.api.routes import performance
from core import org
from core.intents import record_reader

# Display names for who a step waits on (what a person reads, not who may act).
WAITING_FOR = {"reporting_manager": "your manager", "hr_business_partner": "HR", "hr_head": "the HR Head",
               "dept_head": "the department head", "employee": "you"}
MAX_LISTED = 5


def _person(k: Any, profile: dict[str, Any]) -> str | None:
    return org.person_for_user(k, profile) if profile else None


def _listed(lines: list[str]) -> str:
    shown = "; ".join(lines[:MAX_LISTED])
    more = f"; and {len(lines) - MAX_LISTED} more" if len(lines) > MAX_LISTED else ""
    return shown + more + "."


# ── "Where is my F&F?" ──────────────────────────────────────────────────────────

def _exit_case(k: Any, person_id: str) -> dict[str, Any] | None:
    """The person's latest exit case. A resignation made in chat has a run but no case number yet."""
    exits.ensure_tables(k)
    row = k.store.one("SELECT * FROM exit_v2_cases WHERE person_id=? ORDER BY created_at DESC LIMIT 1", (person_id,))
    if row:
        return row
    run = k.store.one("SELECT id, version, inputs, created_at FROM workflow_runs WHERE workflow=? AND subject=? "
                      "ORDER BY created_at DESC LIMIT 1", (exits.WORKFLOW, person_id))
    if not run or run["version"] < 2:      # case views are built for exit v2
        return None
    return {"id": None, "run_id": run["id"], "person_id": person_id, "exit_type": "voluntary", "reason": None,
            "created_by": person_id, "created_at": run["created_at"]}


def _fnf_line(view: dict[str, Any]) -> str:
    if view["fnf_done"]:
        return f"Your F&F was signed off on {view['fnf_signed_on']}."
    if not view["fnf_due_on"]:
        return "Your F&F due date is set once your last working day is agreed."
    due = f"Your F&F is due by {view['fnf_due_on']}"
    status = view["fnf_status"]
    if status == "breached":
        return due + ", and it is late." + (" HR has been alerted." if view["escalate"] else "")
    if status == "amber":
        return due + ". It is close to the due date, so Payroll has been reminded."
    if status == "on_time":
        return due + ", and it is on time."
    if status == "ended":
        return "This exit was stopped, so there is no F&F to pay."
    return due + ". The clock starts the day after your last working day."


@record_reader("exit.status")
def exit_status(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    person = _person(k, profile)
    if not person:
        return {"reply": "I can only look up an exit for someone with an employee record."}
    case = _exit_case(k, person)
    if case is None:
        return {"reply": "You don't have an exit under way. If you want to resign, tell me here and I'll start it. "
                         "Nothing is final until your manager and HR accept it."}
    view = exits.case_view(k, case)
    lines = [f"Your exit: {view['stage']}."]
    if view["last_working_day"]:
        lines.append(f"Your last working day is {view['last_working_day']}.")
    clearance = [t for t in view["tasks"] if t["task"] != exits.FNF_STEP]
    done = [t["team"] for t in clearance if t["state"] == "done"]
    waiting = []
    for t in clearance:
        if t["state"] == "blocked":
            note = f" ({t['reason_text']})" if t.get("reason_text") else ""
            waiting.append(f"{t['team']} ({t['reason_label'].lower()}{note})")
        elif t["state"] == "open":
            waiting.append(f"{t['team']} (no update yet)")
    if done:
        lines.append(f"Done: {', '.join(done)}.")
    if waiting:
        lines.append(f"Waiting: {', '.join(waiting)}.")
    if not view["ended"]:
        lines.append(_fnf_line(view))
    return {"reply": " ".join(lines), "run_id": view["run_id"],
            "link": {"route": f"#/runs/{view['run_id']}", "label": "Open your exit"},
            "citations": [{"clause": f"exit clearance rules ({', '.join(view['rule_ids'])})", "pack": view["policy"]}]}


# ── "What do I need to do?" ─────────────────────────────────────────────────────

@record_reader("tasks.mine")
def my_tasks(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    items = teams.items_for(k, profile) if profile else []
    source = [{"source": "your HR Autopilot inbox", "field": "tasks waiting for you"}]
    if not items:
        return {"reply": "Nothing is waiting for you right now.", "citations": source}
    count = f"{len(items)} thing{'s are' if len(items) != 1 else ' is'} waiting for you: "
    lines = [item["title"] for item in items]
    pages = {teams.pack(k).evaluate({"action": i.get("action")}).outputs.get("open_page") or "inbox" for i in items}
    page = pages.pop() if len(pages) == 1 else "inbox"
    return {"reply": count + _listed(lines) + " Open HR Autopilot to act on them; each decision gets a receipt there.",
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
    row = performance._review_row(k, run, performance._policy_view(k)["rating_labels"])
    cycle = run["inputs"].get("cycle_name") or "current"
    lines = [f"Your {cycle} review: {row['stage']}."]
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
    return {"reply": " ".join(lines), "run_id": run["id"],
            "citations": [{"source": "performance review", "field": "review stage"}]}


# ── "Any surveys for me?" ───────────────────────────────────────────────────────

@record_reader("pulse.open")
def open_surveys(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    open_to_me = pulse.overview(k, profile)["for_me"] if profile else []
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
    if "interview" in text.lower() and "candidate" not in (profile.get("roles") or []):
        lines.append("I don't see an application from you, so there's no interview to show. "
                     "Candidates see their interview time on the status link sent when they applied.")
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
             "privately, as you wrote it, to the one person who handles it. I haven't saved what you typed here.")
    return {"reply": reply, "citations": [{"clause": "Speak up rules", "pack": grievance.pack(k).ref}]}
