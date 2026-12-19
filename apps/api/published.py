"""Remembers which rule and workflow files were made live from a screen, so a demo reset can undo them.

"Make it live" writes a new version file next to the shipped ones. Without this, Reset would put the data
back but leave yesterday's rules in force. Reset moves the files into ``var/published/<time>/`` instead of
deleting them, so a version made live on screen can always be recovered (copy it back to keep it for good).
A file changed by hand since it was made live is left where it is: someone has taken it over.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from core import config


def _ledger() -> Path:
    folder = config.var_dir() / "published"
    folder.mkdir(exist_ok=True)
    return folder / "ledger.json"


def _entries() -> dict[str, str]:
    ledger = _ledger()
    return json.loads(ledger.read_text()) if ledger.exists() else {}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def note(path: Path) -> None:
    """Call once the platform has accepted the new version."""
    _ledger().write_text(json.dumps({**_entries(), str(path): _digest(path)}, indent=1))


def undo_all() -> list[str]:
    """Move every version made live on screen out of force. Returns the file names moved."""
    entries = _entries()
    ours = [Path(p) for p, digest in entries.items() if Path(p).exists() and _digest(Path(p)) == digest]
    if ours:
        aside = _ledger().parent / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        aside.mkdir()
        for path in ours:
            shutil.move(path, aside / path.name)
    _ledger().write_text("{}")
    return sorted(p.name for p in ours)
