"""Files people send in: check that one is what it says it is, keep it, and hand it back.

Who may open a file is the page's decision, so `fetch` is called only after that check.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
from typing import Any

PICTURES = {"image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8\xff"}
DOCUMENTS = {**PICTURES, "application/pdf": b"%PDF"}
MAX_BYTES = 1_500_000
SCHEMA = """CREATE TABLE IF NOT EXISTS kept_files (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
            sha256 TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL)"""


class FileRefused(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def read(body: dict[str, Any], what: str, allowed: dict[str, bytes] = DOCUMENTS) -> tuple[str, str, bytes]:
    """The file's safe name, its kind and its bytes. The first bytes must match the kind it claims to be."""
    kind = str(body.get("kind") or "")
    if kind not in allowed:
        raise FileRefused(f"A {what} is a PNG or JPEG picture" + (", or a PDF." if "application/pdf" in allowed else "."))
    try:
        raw = base64.b64decode(str(body.get("data") or ""), validate=True)
    except (binascii.Error, ValueError):
        raise FileRefused("That file did not arrive in one piece. Choose it again.") from None
    if not raw.startswith(allowed[kind]):
        raise FileRefused("That file is not what its name says it is.")
    if len(raw) > MAX_BYTES:
        raise FileRefused(f"Keep a {what} under 1.5 MB.", 413)
    name = "".join(ch for ch in str(body.get("name") or what) if ch.isalnum() or ch in " ._-")[:80] or what
    return name, kind, raw


def keep(k: Any, person_id: str, body: dict[str, Any], what: str, allowed: dict[str, bytes] = DOCUMENTS) -> dict[str, str]:
    """Keep a file once: the same person sending the same file again gets the same id."""
    name, kind, raw = read(body, what, allowed)
    sha = hashlib.sha256(raw).hexdigest()
    file_id = "FIL-" + hashlib.sha256(f"{person_id}:{sha}".encode()).hexdigest()[:16].upper()
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
        conn.execute("INSERT OR IGNORE INTO kept_files VALUES (?,?,?,?,?,?,?)", (file_id, person_id, name, kind, sha, base64.b64encode(raw).decode(), k.clock.now_iso()))
    return {"id": file_id, "name": name}


def fetch(k: Any, file_id: str) -> tuple[str, str, bytes]:
    row = k.store.one("SELECT * FROM kept_files WHERE id=?", (file_id,))
    if row is None:
        raise FileRefused("There is no file like that for you to open.", 404)
    return row["name"], row["kind"], base64.b64decode(row["body"])
