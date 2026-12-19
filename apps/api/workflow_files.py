"""Checking a workflow written on screen, and putting it into force. Used by the workflow editor and by automations, so
both pass exactly the same checks as `hrx validate`."""
from __future__ import annotations

import re
from typing import Any

import yaml

from apps.api import published
from core import config
from core.workflows import WorkflowLoadError, parse_workflow, validate_workflow

SAFE_NAME = re.compile(r"[a-z0-9_]+")


def check(k: Any, text: str) -> tuple[Any, dict[str, Any]]:
    """Schema, keys, reserved verbs and known systems, then the governance lint."""
    try:
        raw = yaml.safe_load(text)
        wf = parse_workflow(raw, "<console draft>")
        validate_workflow(wf, skills=k.registry.skills, connectors=k.registry.connectors, registry=k.registry.reserved)
    except (yaml.YAMLError, WorkflowLoadError, KeyError, TypeError, ValueError) as exc:
        return None, {"ok": False, "errors": [str(exc)], "warnings": []}
    findings = k.devils_advocate.gate_c(wf)
    errors = [f["message"] for f in findings if f["level"] == "error"]
    return wf, {"ok": not errors, "errors": errors, "warnings": [f["message"] for f in findings if f["level"] != "error"]}


def make_live(k: Any, name: str, text: str, current: int) -> dict[str, Any]:
    """Write a checked workflow as a new version file and reload. New runs use it; running ones keep theirs."""
    wf, result = check(k, text)
    if not result["ok"]:
        return {**result, "reason": "; ".join(result["errors"])}
    if not SAFE_NAME.fullmatch(wf.name) or wf.name != name:
        return {"ok": False, "reason": f"the file declares workflow '{wf.name}' but is being saved as '{name}'"}
    if wf.version <= current:
        return {"ok": False, "reason": f"bump the version above {current}"}
    path = config.ROOT / "workflows" / f"{wf.name}.v{wf.version}.yaml"
    if path.exists():
        return {"ok": False, "reason": f"{path.name} already exists"}
    path.write_text(text)
    reloaded = k.reload()
    if not reloaded["ok"]:
        path.unlink()
        return {"ok": False, "reason": "reload refused", "reload": reloaded}
    published.note(path)
    return {"ok": True, "path": str(path.relative_to(config.ROOT)), "ref": f"{wf.name}@v{wf.version}"}
