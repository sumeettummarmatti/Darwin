"""Expenses and trips: check a line, keep its receipt, send the claim, and show each person what they may see.

* Limits, receipts, deadlines and duplicates: policies/expenses. Travel class and advances: policies/travel.
* A claim is a workflow run decided by the manager, and Finance for larger ones (expense.approve, reserved).
* Amounts are worked out on the server from the lines. Payroll pays an approved claim; nothing here moves money.
* A receipt is seen by its owner, whoever is asked to decide the claim, and the roles in the pack's `see_all`.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from apps.api.routes._kernel_record import acting
from apps.api.routes import _files as files
from core import org
from apps.api.routes._money import rupees
from core.approvals import step_check
from core.db import dumps, loads
from core.types import Principal, ProposedAction

CLAIM, TRIP = "expense_claim", "travel_request"
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS expense_claims (id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, person_id TEXT NOT NULL,
       title TEXT NOT NULL, trip_id TEXT, lines TEXT NOT NULL, amount REAL NOT NULL, advance REAL NOT NULL, run_id TEXT, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS trips (id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, person_id TEXT NOT NULL,
       details TEXT NOT NULL, run_id TEXT, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS expense_receipts (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, name TEXT NOT NULL,
       kind TEXT NOT NULL, sha256 TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL)""",
    "CREATE TABLE IF NOT EXISTS travel_preferences (person_id TEXT PRIMARY KEY, chosen TEXT NOT NULL, updated_at TEXT NOT NULL)",
)
_lock = threading.RLock()


class ExpenseError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any, name: str = "expenses") -> Any:
    return k.registry.pack(name, k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _person(k: Any, user: dict[str, Any]) -> str:
    person_id = org.person_for_user(k, user)
    if not person_id:
        raise ExpenseError("Your sign-in has no employee record, so there is nothing to claim against.", 404)
    return person_id


def _band(k: Any, person_id: str) -> str:
    return org.band_for(k, k.sor.person(person_id)["attrs"].get("grade") or "") or "default"


def _rupee_rule(decision: Any) -> ExpenseError:
    return ExpenseError(f"{decision.error[0].upper()}{decision.error[1:]} (rule {decision.error_rule}).", 422)


def _number(value: Any, name: str) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        raise ExpenseError(f"{name} must be a number.", 422) from None
    if not 0 <= number < 1e8:                      # also refuses NaN and infinity
        raise ExpenseError(f"{name} is not a sensible number.", 422)
    return number


# ── what state a request is in ────────────────────────────────────────────────

def _state(k: Any, run_id: str | None, paid: bool) -> str:
    steps = k.orchestrator.steps(run_id) if run_id else {}
    approve = (steps.get("approve") or {}).get("status")
    if paid:
        return "paid"
    if approve == "rejected":
        return "turned_down"
    if (steps.get("record") or {}).get("status") == "done":
        return "approved"
    return "stopped" if {"refused", "failed"} & {s["status"] for s in steps.values()} else "waiting"


def _paid(k: Any, event: str) -> set[str]:
    rows = k.store.query("SELECT payload FROM lifecycle_events WHERE event=?", (event,))
    return {i for r in rows for i in loads(r["payload"], {}).get("ids", [])}


def claims(k: Any, person_id: str | None = None) -> list[dict[str, Any]]:
    _ready(k)
    where, args = ("WHERE person_id=?", (person_id,)) if person_id else ("", ())
    paid, labels = _paid(k, "expense.paid"), _pack(k).tables["categories"]
    out = []
    for r in k.store.query(f"SELECT * FROM expense_claims {where} ORDER BY created_at DESC, id DESC", args):
        lines = [{**line, "label": labels.get(line["category"], line["category"])} for line in loads(r["lines"], [])]
        out.append({"id": r["id"], "person_id": r["person_id"], "person": k.sor.person(r["person_id"])["display_name"], "title": r["title"],
                    "trip_id": r["trip_id"], "lines": lines, "amount": r["amount"], "advance": r["advance"], "run_id": r["run_id"],
                    "created_at": r["created_at"], "state": _state(k, r["run_id"], r["id"] in paid)})
    return out


def trips(k: Any, person_id: str | None = None) -> list[dict[str, Any]]:
    _ready(k)
    where, args = ("WHERE person_id=?", (person_id,)) if person_id else ("", ())
    return [{"id": r["id"], "person_id": r["person_id"], "person": k.sor.person(r["person_id"])["display_name"], **loads(r["details"], {}),
             "run_id": r["run_id"], "state": _state(k, r["run_id"], False)}
            for r in k.store.query(f"SELECT * FROM trips {where} ORDER BY created_at DESC, id DESC", args)]


# ── the page ──────────────────────────────────────────────────────────────────

def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    person_id = _person(k, user)
    rules, travel = _pack(k), _pack(k, "travel")
    waiting = {(i.get("run_id")): i for i in k.queue.list("open") if i.get("action") in ("expense.approve", "travel.approve")}
    everyone = bool(set(user["roles"]) & set(rules.tables["see_all"]["roles"]))
    all_claims, all_trips = claims(k), trips(k)
    mine_to_decide = {run for run, item in waiting.items() if _may_decide(item, user)}
    my_trips = [t for t in all_trips if t["person_id"] == person_id]
    my_claims = [c for c in all_claims if c["person_id"] == person_id]
    desk = bool(set(user["roles"]) & set(travel.tables["travel_desk"]["roles"]))
    return {
        "person": k.sor.person(person_id)["display_name"], "band": _band(k, person_id), "today": k.clock.today(), "policy": rules.ref,
        "kinds": [{"id": c, "label": label, "unit": rules.tables["unit"].get(c), "rate": rules.tables["set_rate"].get(c),
                   "limit": rules.evaluate({"category": c, "amount": 1, "band": _band(k, person_id), "quantity": 1, "has_receipt": True}).outputs["limit_inr"]}
                  for c, label in rules.tables["categories"].items()],
        "currencies": rules.tables["to_inr"], "receipt_above": rules.tables["receipt_above"]["default"],
        "trip_kinds": travel.tables["trip_kinds"],
        "colleagues": sorted(({"id": p["id"], "name": p["display_name"]} for p in k.sor.people("employee") if p["id"] != person_id and p["attrs"].get("status") == "active"), key=lambda p: p["name"]),
        "modes": travel.tables["modes"], "classes": travel.tables["classes"], "advance_share": travel.tables["advance_share"]["default"],
        "claims": my_claims, "trips": my_trips, "overview": _overview(k.clock.today(), my_claims, my_trips), "shared": list(rules.tables["shared"]),
        "preferences": {"choices": travel.tables["preferences"], "names": travel.tables["preference_names"], "chosen": preferences(k, person_id)},
        "to_book": [{**t, "preferences": preferences(k, t["person_id"])} for t in all_trips if t["state"] == "approved" and t["end"] >= k.clock.today()] if desk else None,
        "to_decide": [{"kind": "claim", **c} for c in all_claims if c["run_id"] in mine_to_decide]
                     + [{"kind": "trip", **t} for t in all_trips if t["run_id"] in mine_to_decide],
        "everyone": [c for c in all_claims if c["person_id"] != person_id] if everyone else None,
    }


def _overview(today: str, claims_: list[dict[str, Any]], trips_: list[dict[str, Any]]) -> dict[str, Any]:
    """The numbers at the top of the page, counted from the person's own claims and trips."""
    by = lambda state: [c for c in claims_ if c["state"] == state]  # noqa: E731
    claimed = {c["trip_id"] for c in claims_ if c["state"] != "turned_down"}
    approved = [t for t in trips_ if t["state"] == "approved"]
    return {
        "trips": {"ahead": sum(t["end"] >= today for t in approved), "waiting": sum(t["state"] == "waiting" for t in trips_),
                  "not_claimed": sum(t["end"] < today and t["id"] not in claimed for t in approved)},
        "money": {state: {"claims": len(by(state)), "amount": sum(c["amount"] for c in by(state))} for state in ("waiting", "approved", "paid")},
    }


def preferences(k: Any, person_id: str) -> dict[str, str]:
    _ready(k)
    row = k.store.one("SELECT chosen FROM travel_preferences WHERE person_id=?", (person_id,))
    return {**{part: "any" for part in _pack(k, "travel").tables["preferences"]}, **(loads(row["chosen"], {}) if row else {})}


def save_preferences(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    person_id, choices = _person(k, user), _pack(k, "travel").tables["preferences"]
    chosen = {part: str(body.get(part) or "any") for part in choices}
    if any(value not in choices[part] for part, value in chosen.items()):
        raise ExpenseError("Choose from the list.", 422)
    _ready(k)
    with k.store.tx() as conn:
        conn.execute("INSERT INTO travel_preferences VALUES (?,?,?) ON CONFLICT(person_id) DO UPDATE SET chosen=excluded.chosen, updated_at=excluded.updated_at",
                     (person_id, dumps(chosen), k.clock.now_iso()))
    return page(k, user)


def _may_decide(item: dict[str, Any], user: dict[str, Any]) -> bool:
    chain = (item.get("packet") or {}).get("approver_chain")
    return bool(chain) and step_check(chain, len(item["approvals"]), user["id"], user["roles"]) is None


# ── receipts ──────────────────────────────────────────────────────────────────

def add_receipt(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    person_id = _person(k, user)
    try:
        name, kind, raw = files.read(body, "receipt")
    except files.FileRefused as exc:
        raise ExpenseError(str(exc), exc.status) from None
    _ready(k)
    sha = hashlib.sha256(raw).hexdigest()
    receipt_id = "RCT-" + hashlib.sha256(f"{person_id}:{sha}".encode()).hexdigest()[:12].upper()
    with k.store.tx() as conn:
        conn.execute("INSERT OR IGNORE INTO expense_receipts VALUES (?,?,?,?,?,?,?)",
                     (receipt_id, person_id, name, kind, sha, base64.b64encode(raw).decode(), k.clock.now_iso()))
    return {"id": receipt_id, "name": name}


def _receipt_image(body: dict[str, Any]) -> tuple[str, bytes]:
    name, kind, raw = files.read(body, "receipt", files.PICTURES)
    return name, raw


def _receipt_fields(text: str) -> dict[str, Any]:
    lines = [re.sub(r"\s+", " ", line).strip(" |:;\t") for line in text.splitlines()]
    lines = [line for line in lines if line]
    date_value = None
    for line in lines:
        match = re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})\b", line)
        if match:
            day, month, year = match.groups()
            year = f"20{year}" if len(year) == 2 else year
            try:
                date_value = date(int(year), int(month), int(day)).isoformat()
                break
            except ValueError:
                pass
        match = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", line)
        if match:
            try:
                date_value = date(*map(int, match.groups())).isoformat()
                break
            except ValueError:
                pass
    amount = None
    amount_line = next((line for line in lines if re.search(r"\b(grand\s+total|amount\s+due|net\s+payable|total)\b", line, re.I)), "")
    candidates = re.findall(r"(?<!\w)(?:₹|INR\s*|Rs\.?\s*)?([0-9][0-9,]*(?:\.\d{1,2})?)(?!\w)", amount_line, re.I)
    if candidates:
        try:
            amount = float(candidates[-1].replace(",", ""))
        except ValueError:
            amount = None
    tax_parts = re.findall(r"\b(?:CGST|SGST|IGST|GST|tax)\b[^\d]{0,12}([0-9][0-9,]*(?:\.\d{1,2})?)", text, re.I)
    tax = sum(float(value.replace(",", "")) for value in tax_parts) if tax_parts else None
    currency = "INR" if re.search(r"₹|\bINR\b|\bRs\.?", text, re.I) else ("USD" if "$" in text or re.search(r"\bUSD\b", text, re.I) else None)
    merchant = next((line for line in lines[:8] if len(line) >= 3 and not re.search(r"receipt|invoice|tax\s+invoice|gstin|bill\s+no", line, re.I)), None)
    return {"merchant": merchant, "day": date_value, "amount": amount, "currency": currency, "tax": tax}


def extract_receipt(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    _person(k, user)
    _, raw = _receipt_image(body)
    binary = os.environ.get("SETU_TESSERACT_CMD") or shutil.which("tesseract")
    if not binary:
        raise ExpenseError("Receipt text recognition is not installed on this server. You can still enter the details yourself.", 503)
    suffix = ".png" if str(body.get("kind")) == "image/png" else ".jpg"
    try:
        with tempfile.TemporaryDirectory(prefix="setu-receipt-") as temp:
            source = Path(temp) / f"receipt{suffix}"
            source.write_bytes(raw)
            result = subprocess.run([binary, str(source), "stdout", "-l", "eng", "--psm", "6"], capture_output=True,
                                    text=True, timeout=20, check=False)
    except subprocess.TimeoutExpired:
        raise ExpenseError("That receipt took too long to read. Please enter the details yourself.", 422) from None
    if result.returncode != 0:
        raise ExpenseError("We couldn't read that image. Try a clearer photo or enter the details yourself.", 422)
    return {"method": "ocr", "fields": _receipt_fields(result.stdout), "text": result.stdout[:6000]}


def ai_extract_receipt(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    _person(k, user)
    _, raw = _receipt_image(body)
    base_url = os.environ.get("SETU_VISION_BASE_URL", "").rstrip("/")
    model = os.environ.get("SETU_VISION_MODEL", "")
    api_key = os.environ.get("SETU_VISION_API_KEY", "")
    if not (base_url and model and api_key):
        raise ExpenseError("AI receipt reading is not configured on this demo. OCR results remain editable, or enter the details yourself.", 503)
    mime = str(body.get("kind"))
    prompt = ('Read this expense receipt. Return only JSON with keys merchant, date (YYYY-MM-DD or null), amount (number or null), '
              'currency (ISO code or null), and tax (number or null). Use the final amount charged, not a subtotal. '
              'Do not guess; use null when unreadable.')
    payload = {"model": model, "temperature": 0, "max_tokens": 400, "messages": [{"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(raw).decode()}"}},
    ]}]}
    try:
        response = httpx.post(f"{base_url}/chat/completions", headers={"Authorization": f"Bearer {api_key}"}, json=payload, timeout=45)
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        parsed = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", str(content).strip(), flags=re.I))
        fields = {"merchant": parsed.get("merchant"), "day": parsed.get("date"), "amount": parsed.get("amount"),
                  "currency": parsed.get("currency"), "tax": parsed.get("tax")}
        if fields["amount"] is not None:
            fields["amount"] = float(fields["amount"])
    except (httpx.HTTPError, KeyError, ValueError, TypeError, json.JSONDecodeError):
        raise ExpenseError("AI couldn't reliably read this receipt. Your OCR values are still available to edit.", 502) from None
    return {"method": "ai", "fields": fields}


def receipt(k: Any, user: dict[str, Any], receipt_id: str) -> tuple[str, str, bytes]:
    _ready(k)
    row = k.store.one("SELECT * FROM expense_receipts WHERE id=?", (receipt_id,))
    if row is None or not _may_see_receipt(k, user, row):
        raise ExpenseError("There is no receipt like that for you to open.", 404)
    return row["name"], row["kind"], base64.b64decode(row["body"])


def _may_see_receipt(k: Any, user: dict[str, Any], row: dict[str, Any]) -> bool:
    if row["person_id"] == org.person_for_user(k, user):
        return True
    seen = page(k, user)
    shown = [c for c in seen["to_decide"] if c["kind"] == "claim"] + (seen["everyone"] or [])
    return any(line.get("receipt_id") == row["id"] for c in shown for line in c["lines"])


# ── claims ────────────────────────────────────────────────────────────────────

def check_line(k: Any, user: dict[str, Any], body: dict[str, Any], others: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """One line against the rules. Returns the line as it will be kept, with the amount worked out here."""
    person_id, rules = _person(k, user), _pack(k)
    category, currency = str(body.get("category") or ""), str(body.get("currency") or "INR")
    if category not in rules.tables["categories"]:
        raise ExpenseError("Choose one of the listed kinds of expense (rule EX-G1).", 422)
    if currency not in rules.tables["to_inr"]:
        raise ExpenseError("Choose one of the listed currencies.", 422)
    try:
        days_ago = (date.fromisoformat(k.clock.today()) - date.fromisoformat(str(body.get("day") or ""))).days
    except ValueError:
        raise ExpenseError("Choose the day you spent the money.", 422) from None
    line = {"category": category, "day": str(body["day"]), "amount": _number(body.get("amount"), "The amount"), "currency": currency,
            "quantity": _number(body.get("quantity") or 1, "The number") if rules.tables["unit"].get(category) else 1,
            "merchant": str(body.get("merchant") or "").strip()[:80], "reason": str(body.get("reason") or "").strip()[:200],
            "tax_amount": _number(body.get("tax_amount"), "The tax amount") if body.get("tax_amount") not in (None, "") else None,
            "receipt_id": None, "receipt_name": None, "with": _colleagues(k, person_id, body)}
    sha = None
    if body.get("receipt_id"):
        _ready(k)
        kept = k.store.one("SELECT * FROM expense_receipts WHERE id=? AND person_id=?", (str(body["receipt_id"]), person_id))
        if kept is None:
            raise ExpenseError("Attach the receipt again.", 422)
        line["receipt_id"], line["receipt_name"], sha = kept["id"], kept["name"], kept["sha256"]
    ruled = k.pdp.evaluate("expenses", {
        "category": category, "band": _band(k, person_id), "amount": line["amount"], "currency": currency, "quantity": line["quantity"],
        "days_ago": days_ago, "has_receipt": bool(sha), "duplicate": _claimed_before(k, person_id, line, sha, others or []),
        "people": 1 + len(line["with"]), "claimed_by_colleague": _paid_by_colleague(k, person_id, line), "reason": line["reason"]}, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise _rupee_rule(ruled)
    line["with_names"] = [k.sor.person(p)["display_name"] for p in line["with"]]
    return {**line, **{f: ruled.outputs[f] for f in ("amount_inr", "limit_inr", "over_by")}, "rule_ids": ruled.rule_ids}


def _colleagues(k: Any, person_id: str, body: dict[str, Any]) -> list[str]:
    """The people named in a form, each once and never the person filling it in."""
    asked = body.get("with") if isinstance(body.get("with"), list) else []
    named = [p for p in dict.fromkeys(str(x) for x in asked) if p != person_id]
    if any(not (who := k.sor.person(p)) or who["attrs"].get("status") != "active" for p in named):
        raise ExpenseError("Choose your colleagues from the list.", 422)
    return named


def _paid_by_colleague(k: Any, person_id: str, line: dict[str, Any]) -> bool:
    """Somebody else has claimed a meal for this person, or for someone in this line, on the same day."""
    eating = {person_id, *line["with"]}
    return any(c["person_id"] != person_id and c["state"] != "turned_down" and old["category"] == line["category"] and old["day"] == line["day"] and eating & set(old.get("with") or [])
               for c in claims(k) for old in c["lines"])


def _claimed_before(k: Any, person_id: str, line: dict[str, Any], sha: str | None, others: list[dict[str, Any]]) -> bool:
    """The same spending again, or a receipt anybody has already used. Claims that were turned down do not count."""
    live = [(c["person_id"], old) for c in claims(k) if c["state"] != "turned_down" for old in c["lines"]] + [(person_id, o) for o in others if isinstance(o, dict)]
    same = ("category", "day", "amount", "currency", "merchant", "quantity")
    if any(owner == person_id and all(old.get(f) == line[f] for f in same) for owner, old in live):
        return True
    if not sha:
        return False
    used = [old["receipt_id"] for _, old in live if old.get("receipt_id")]
    marks = ",".join("?" * len(used))
    return bool(used) and bool(k.store.one(f"SELECT 1 AS x FROM expense_receipts WHERE sha256=? AND id IN ({marks})", (sha, *used)))


def send_claim(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Send a claim. The same key is the same claim, however often it is sent."""
    person_id, key, title = _person(k, user), str(body.get("idempotency_key") or ""), str(body.get("title") or "").strip()[:120]
    if not key:
        raise ExpenseError("The form did not send its key. Reload the page and try again.", 422)
    if not title:
        raise ExpenseError("Say what the claim is for.", 422)
    asked = body.get("lines") or []
    most = _pack(k).tables["limits"]["most_lines"]
    if not asked or len(asked) > most:
        raise ExpenseError(f"A claim has between 1 and {most} expenses.", 422)
    with _lock:
        _ready(k)
        row = k.store.one("SELECT * FROM expense_claims WHERE idem_key=?", (f"{person_id}:{key}",))
        if row is None:
            lines: list[dict[str, Any]] = []
            for one in asked:
                lines.append(check_line(k, user, one, lines))
            trip_id, advance = _trip_advance(k, person_id, body.get("trip_id"))
            number = k.store.one("SELECT COUNT(*) AS n FROM expense_claims")["n"] + 1001
            row = {"id": f"EXP-{number}", "lines": dumps(lines), "amount": float(sum(line["amount_inr"] for line in lines)),
                   "advance": advance, "trip_id": trip_id, "title": title, "run_id": None}
            with k.store.tx() as conn:
                conn.execute("INSERT INTO expense_claims VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (row["id"], f"{person_id}:{key}", person_id, title, trip_id, row["lines"], row["amount"], advance, None, k.clock.now_iso()))
        if row["run_id"] is None:
            lines, labels = loads(row["lines"], []), _pack(k).tables["categories"]
            over = [f"{labels[line['category']]} is ₹{line['over_by']:,.0f} over the limit: \"{line['reason']}\"." for line in lines if line["over_by"]]
            over += [f"{labels[line['category']]} shared with {', '.join(line['with_names'])}." for line in lines if line.get("with_names")]
            run_id = k.orchestrator.start(CLAIM, subject_id=person_id, principal=acting(k, user, person_id), inputs={
                "claim_id": row["id"], "title": row["title"], "amount": row["amount"], "advance": row["advance"], "trip_id": row["trip_id"] or "",
                "items": len(lines), "cost": rupees(row["amount"]), "flags": " ".join(over)})
            with k.store.tx() as conn:
                conn.execute("UPDATE expense_claims SET run_id=? WHERE id=?", (run_id, row["id"]))
    return page(k, user)


def _trip_advance(k: Any, person_id: str, trip_id: Any) -> tuple[str | None, float]:
    """The advance to take off: only an approved trip of one's own, and only once."""
    if not trip_id:
        return None, 0.0
    trip = next((t for t in trips(k, person_id) if t["id"] == trip_id), None)
    if trip is None or trip["state"] != "approved":
        raise ExpenseError("Choose one of your approved trips.", 422)
    used = any(c["trip_id"] == trip_id and c["state"] != "turned_down" for c in claims(k, person_id))
    return trip["id"], 0.0 if used else float(trip["advance"])


# ── trips ─────────────────────────────────────────────────────────────────────

def _plan(nights: int, going: list[str]) -> str:
    """Hotel nights and fellow travellers, in a sentence each."""
    hotel = f"Hotel for {nights} {'night' if nights == 1 else 'nights'}." if nights else ""
    return " ".join(p for p in (hotel, f"With {', '.join(going)}." if going else "") if p)


def ask_trip(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    person_id, key = _person(k, user), str(body.get("idempotency_key") or "")
    text = {f: str(body.get(f) or "").strip()[:120] for f in ("title", "origin", "destination", "reason")}
    if not key:
        raise ExpenseError("The form did not send its key. Reload the page and try again.", 422)
    if not (text["title"] and text["origin"] and text["destination"]):
        raise ExpenseError("Say what the trip is for, where it starts and where you are going.", 422)
    try:
        start, end = date.fromisoformat(str(body.get("start") or "")), date.fromisoformat(str(body.get("end") or ""))
    except ValueError:
        raise ExpenseError("Choose the first and the last day of the trip.", 422) from None
    facts = {"band": _band(k, person_id), "mode": str(body.get("mode") or ""), "travel_class": str(body.get("travel_class") or ""),
             "estimate": _number(body.get("estimate"), "The estimate"), "advance": _number(body.get("advance"), "The advance"),
             "trip_days": (end - start).days + 1, "reason": text["reason"], "trip_kind": str(body.get("trip_kind") or "return"),
             "hotel_nights": int(_number(body.get("hotel_nights"), "The number of nights"))}
    asked = body.get("stops") if isinstance(body.get("stops"), list) else []
    stops = [s for s in (str(x).strip()[:120] for x in asked) if s] if facts["trip_kind"] == "several" else []
    going = _colleagues(k, person_id, body)
    names = [k.sor.person(p)["display_name"] for p in going]
    facts |= {"stops": len(stops), "companions": len(going)}
    tables = _pack(k, "travel").tables
    if facts["mode"] not in tables["modes"] or facts["travel_class"] not in tables["classes"]:
        raise ExpenseError("Choose how you will travel from the list (rule TR-G1).", 422)
    ruled = k.pdp.evaluate("travel", {**facts, "starts_in_days": (start - date.fromisoformat(k.clock.today())).days}, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise _rupee_rule(ruled)
    with _lock:
        _ready(k)
        row = k.store.one("SELECT * FROM trips WHERE idem_key=?", (f"{person_id}:{key}",))
        if row is None:
            number = k.store.one("SELECT COUNT(*) AS n FROM trips")["n"] + 1001
            details = {**text, "start": start.isoformat(), "end": end.isoformat(), **{f: facts[f] for f in ("mode", "travel_class", "estimate", "advance")},
                       "above_class": ruled.outputs["above_class"],
                       "trip_kind": facts["trip_kind"], "stops": stops, "hotel_nights": facts["hotel_nights"], "with": names}
            row = {"id": f"TRIP-{number}", "run_id": None}
            with k.store.tx() as conn:
                conn.execute("INSERT INTO trips VALUES (?,?,?,?,?,?)", (row["id"], f"{person_id}:{key}", person_id, dumps(details), None, k.clock.now_iso()))
        if row["run_id"] is None:
            run_id = k.orchestrator.start(TRIP, subject_id=person_id, principal=acting(k, user, person_id), inputs={
                "trip_id": row["id"], "title": text["title"], "route": " to ".join([text["origin"], *stops, text["destination"]]) + (" and back" if facts["trip_kind"] == "return" else ""),
                "cost": f"about ₹{rupees(facts['estimate'])}" + (f" with ₹{rupees(facts['advance'])} in advance" if facts["advance"] else ""), "plan": _plan(facts["hotel_nights"], names),
                "start_date": start.isoformat(), "end_date": end.isoformat(), **facts})
            with k.store.tx() as conn:
                conn.execute("UPDATE trips SET run_id=? WHERE id=?", (run_id, row["id"]))
    return page(k, user)


def ask_ai_to_approve(k: Any, user: dict[str, Any], claim_id: str) -> dict[str, Any]:
    if not any(c["id"] == claim_id for c in claims(k, _person(k, user))):
        raise ExpenseError("That is not one of your claims.", 404)
    agent = Principal(id="agent:expense_claim@v1", kind="agent", name="expense agent", on_behalf_of=k.principal(user["id"]))
    result = k.executor.submit(ProposedAction(action="expense.approve", args={"claim": claim_id}, workflow=CLAIM,
                                              idem_key=f"ai-approve:{claim_id}"), agent, None)
    return {"refused": result.outcome == "refused", "reason": result.reason}
