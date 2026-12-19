"""Referrals: a colleague shares a personal link to a job, and the friend applies for themselves.

* A colleague cannot type in anything about the friend. Until the friend applies, nothing about them exists here.
* The colleague is told how many people applied and how many joined, never who or how it went.
* Recruiters, the score and the AI are not told that an application was referred, so it cannot tip a decision.
* Anyone who helps decide on a job cannot share it (policies/referrals).
"""
from __future__ import annotations

import secrets
from typing import Any

from apps.api.routes import _recruitment_service as recruitment
from core import org
from core.audit import AuditEntry

SCHEMA = ("CREATE TABLE IF NOT EXISTS referral_links (code TEXT PRIMARY KEY, user_id TEXT NOT NULL, job_id TEXT NOT NULL, at TEXT NOT NULL, UNIQUE (user_id, job_id))",
          "CREATE TABLE IF NOT EXISTS referral_uses (application_id TEXT PRIMARY KEY, code TEXT NOT NULL)")


class ReferralError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _helps_decide(k: Any, user: dict[str, Any], job_id: str) -> bool:
    req = recruitment._requisition_row(k, job_id=job_id)
    involved = {p for people in req["panel"].values() for p in people} | {req["raised_by"], req["hiring_manager"]}
    return bool({user["id"], org.person_for_user(k, user)} & involved) or bool(
        set(user["roles"]) & set(k.registry.pack("referrals", k.clock.today()).tables["hiring_roles"]["roles"]))


def mine(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    out, titles = [], {j["job_id"]: j["title"] for j in recruitment.published_jobs(k)}
    for link in k.store.query("SELECT * FROM referral_links WHERE user_id=? ORDER BY at", (user["id"],)):
        used = [r["application_id"] for r in k.store.query("SELECT application_id FROM referral_uses WHERE code=?", (link["code"],))]
        joined = sum(bool(k.store.one("SELECT 1 AS x FROM recruitment_handoffs WHERE application_id=?", (a,))) for a in used)
        out.append({"job_id": link["job_id"], "title": titles.get(link["job_id"]), "route": f"#/careers/{link['job_id']}:{link['code']}", "applied": len(used), "joined": joined})
    return {"links": out}


def share(k: Any, user: dict[str, Any], job_id: str) -> dict[str, Any]:
    """One link for each person and job: asking again gives the same one."""
    _ready(k)
    if not org.person_for_user(k, user):
        raise ReferralError("Only employees can refer someone.", 403)
    recruitment.careers_job(k, job_id)                      # refuses a job that is not published
    if not k.store.one("SELECT 1 AS x FROM referral_links WHERE user_id=? AND job_id=?", (user["id"], job_id)):
        live = {j["job_id"] for j in recruitment.published_jobs(k)} & {r["job_id"] for r in k.store.query("SELECT job_id FROM referral_links WHERE user_id=?", (user["id"],))}
        ruled = k.pdp.evaluate("referrals", {"helps_decide": _helps_decide(k, user, job_id), "live_links": len(live)}, actor=f"human:{user['id']}")
        if not ruled.ok:
            raise ReferralError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 403)
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO referral_links VALUES (?,?,?,?)", (secrets.token_hex(4), user["id"], job_id, k.clock.now_iso()))
        k.audit.append(AuditEntry(actor=k.principal(user["id"]).label, action="referral.shared", kind="step", outcome="ok", policy_versions=[ruled.pack_ref],
                                  rule_ids=ruled.rule_ids, inputs={"job": job_id}))
    return mine(k, user)


def note_use(k: Any, user: dict[str, Any], job_id: str, code: Any, result: dict[str, Any]) -> None:
    """Called after somebody applied. A wrong code, a link for another job, or one's own link is simply ignored."""
    _ready(k)
    link = k.store.one("SELECT * FROM referral_links WHERE code=? AND job_id=?", (str(code), job_id)) if code else None
    if link and link["user_id"] != user["id"] and not result["duplicate"]:
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO referral_uses VALUES (?,?)", (result["application_id"], link["code"]))
