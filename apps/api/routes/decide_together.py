"""Decide several everyday requests at once. Each one goes through the queue on its own, exactly as if it were opened."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api.access import Viewer
from apps.api.auth import current_user
from apps.api.routes import kernel
from core.queue import QueueError

router = APIRouter(prefix="/api/decide-together", tags=["approvals"])


def _rules(k: Any, **facts: Any) -> Any:
    return k.registry.pack("decide_together", k.clock.today()).evaluate(facts)


def can_join(k: Any, item: dict[str, Any]) -> bool:
    """Whether this request may be ticked together with others."""
    return item["kind"] == "reserved" and not _rules(k, action=item.get("action")).error


@router.post("")
def decide(body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> Any:
    k, viewer = kernel(), Viewer(kernel(), user)
    # The same request ticked twice is one request.
    asked = {str(i["id"]): str(i["context_hash"]) for i in body.get("items") or []}
    decision, note = body.get("decision"), str(body.get("note") or "").strip()
    if not asked or decision not in ("approve", "reject"):
        return JSONResponse({"error": "choose the requests and a decision"}, status_code=422)
    items = [k.queue.get(item_id) for item_id in asked]
    if not all(viewer.sees_item(i) for i in items):
        return JSONResponse({"error": "one of these is not yours to see"}, status_code=403)
    # The rule is checked for every request before any is decided, so a wrong mix changes nothing.
    for item in items:
        ruled = _rules(k, action=item.get("action"), decision=decision, how_many=len(items), note_length=len(note))
        if ruled.error or item["kind"] != "reserved":
            return JSONResponse({"error": ruled.error or "this kind of request is decided one at a time"}, status_code=422)
    results = []
    for item in items:
        try:
            viewer.require_offered(item, decision)
            done = k.decide(item["id"], user["id"], decision, context_hash=asked[item["id"]], note=note, channel="web")
            results.append({"id": item["id"], "ok": True, "status": done["status"]})
        except QueueError as exc:      # changed, already decided, or not theirs: say which, and carry on with the rest
            results.append({"id": item["id"], "ok": False, "why": str(exc)})
    return {"results": results, "done": sum(r["ok"] for r in results)}
