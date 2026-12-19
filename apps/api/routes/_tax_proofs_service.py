"""Tax proofs: a person sends the paper behind an amount they declared, HR operations checks it, payroll counts it.

* When proofs are due and how much of an amount counts: policies/tax_proofs.
* What was accepted is read from the recorded events; the amount and the paper stay here and on the Pay page.
* A paper is opened by its owner and by the roles that check proofs, nobody else.
"""
from __future__ import annotations

import threading
from typing import Any

from apps.api.routes._kernel_record import acting
from apps.api.routes import _files as files
from apps.api.routes import _payroll_service as payroll
from apps.api.routes._quiet_rules import evaluate_quietly
from core import org
from core.db import loads

SCHEMA = """CREATE TABLE IF NOT EXISTS tax_proofs (id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, person_id TEXT NOT NULL, tax_year INTEGER NOT NULL,
            kind TEXT NOT NULL, amount REAL NOT NULL, file_id TEXT NOT NULL, file_name TEXT NOT NULL, run_id TEXT, at TEXT NOT NULL)"""
_lock = threading.Lock()


def _pack(k: Any) -> Any:
    return k.registry.pack("tax_proofs", k.clock.today())


def _when(day: str) -> dict[str, int]:
    return {"year": int(day[:4]), "month": int(day[5:7])}


def _rows(k: Any, person_id: str | None = None) -> list[dict[str, Any]]:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    accepted = {loads(e["payload"], {}).get("proof_id") for e in k.store.query("SELECT payload FROM lifecycle_events WHERE event='tax.proof_accepted'")}
    out = []
    for r in k.store.query("SELECT * FROM tax_proofs WHERE run_id IS NOT NULL ORDER BY at DESC, rowid DESC"):
        if person_id and r["person_id"] != person_id:
            continue
        refused = (k.orchestrator.steps(r["run_id"]).get("check") or {}).get("status") == "rejected"
        out.append({**r, "state": "accepted" if r["id"] in accepted else "turned_down" if refused else "waiting"})
    return out


def _standing(k: Any, person_id: str, said: dict[str, Any], day: str) -> dict[str, Any]:
    """What the rules make of one person's declared and proven amounts on a day."""
    pack = _pack(k)
    tax_year = pack.evaluate(_when(day)).outputs["tax_year_from"]
    proven = {f"proven_{kind}": 0 for kind in payroll.DECLARED}
    for r in _rows(k, person_id):
        if r["state"] == "accepted" and r["tax_year"] == tax_year:
            proven[f"proven_{r['kind']}"] += r["amount"]
    return {**proven, **pack.evaluate({**_when(day), **proven, **{f: said[f] for f in payroll.DECLARED}}).outputs}


def counted(k: Any, person_id: str, said: dict[str, Any], day: str) -> dict[str, Any]:
    """The tax choice as payroll uses it on a day."""
    if said["regime"] != "old":                              # amounts change nothing under the new rules
        return said
    now = _standing(k, person_id, said, day)
    return {**said, **{f: now[f"counted_{f}"] for f in payroll.DECLARED}}


def _may_check(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables["checkers"]["roles"]))


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    me, pack, rows = org.person_for_user(k, user), _pack(k), _rows(k)
    now = _standing(k, me, payroll.declaration(k, me), k.clock.today()) if me else {}
    fields = ("id", "kind", "amount", "file_name", "state", "at", "tax_year")
    view = lambda r: {**{f: r[f] for f in fields}, "label": pack.tables["kinds"][r["kind"]], "name": k.sor.person(r["person_id"])["display_name"]}  # noqa: E731
    return {"policy": pack.ref, "kinds": pack.tables["kinds"], "proofs_needed": now.get("proofs_needed", False), "tax_year": now.get("tax_year_from"),
            "proven": {f: now.get(f"proven_{f}", 0) for f in payroll.DECLARED}, "mine": [view(r) for r in rows if r["person_id"] == me],
            "to_check": [view(r) for r in rows if r["person_id"] != me and r["state"] == "waiting"] if _may_check(k, user) else []}


def send(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    me, kind, key = org.person_for_user(k, user), str(body.get("kind") or ""), str(body.get("idempotency_key") or "")
    if not me or not key:
        raise payroll.PayrollError("Your sign-in has no employee record, so there is no tax to prove." if not me else "Load the page again and send it once more.", 422)
    try:
        amount = round(float(body.get("amount") or 0))
    except (TypeError, ValueError, OverflowError):
        raise payroll.PayrollError("Give the amount as a number.", 422) from None
    with _lock:
        _rows(k)
        idem = f"{user['id']}:{key}"
        row = k.store.one("SELECT * FROM tax_proofs WHERE idem_key=?", (idem,))
        if row and row["run_id"]:
            return page(k, user)
        paper = body.get("file") or {}
        ruled = evaluate_quietly(k, "tax_proofs", {**_when(k.clock.today()), "kind": kind, "amount": amount, "has_file": bool(paper.get("data"))}, user, ("year", "month"))
        if not ruled.ok:
            raise payroll.PayrollError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
        if row is None:
            try:
                kept = files.keep(k, me, paper, "proof")
            except files.FileRefused as exc:
                raise payroll.PayrollError(str(exc), exc.status) from None
            proof_id = f"PRF-{k.store.one('SELECT COUNT(*) AS n FROM tax_proofs')['n'] + 1001}"
            with k.store.tx() as conn:
                conn.execute("INSERT INTO tax_proofs VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (proof_id, idem, me, ruled.outputs["tax_year_from"], kind, amount, kept["id"], kept["name"], None, k.clock.now_iso()))
        else:
            proof_id, kind = row["id"], row["kind"]          # kept earlier but never sent: send that one
        run_id = k.orchestrator.start("tax_proof", subject_id=me, principal=acting(k, user, me), inputs={"proof_id": proof_id, "label": _pack(k).tables["kinds"][kind].lower()})
        with k.store.tx() as conn:
            conn.execute("UPDATE tax_proofs SET run_id=? WHERE id=?", (run_id, proof_id))
    return page(k, user)


def file(k: Any, user: dict[str, Any], proof_id: str) -> tuple[str, str, bytes]:
    _rows(k)
    row = k.store.one("SELECT * FROM tax_proofs WHERE id=?", (proof_id,))
    if row is None or not (row["person_id"] == org.person_for_user(k, user) or _may_check(k, user)):
        raise payroll.PayrollError("There is no paper like that for you to open.", 404)
    return files.fetch(k, row["file_id"])
