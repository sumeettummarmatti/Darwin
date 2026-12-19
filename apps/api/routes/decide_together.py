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
    # Each request may carry its own decision and reason (from a filled-in sheet); otherwise the shared ones apply.
    # The same request listed twice is one request.
    asked = {str(i["id"]): {"hash": str(i["context_hash"]), "decision": i.get("decision") or body.get("decision"), "note": str(i.get("note") or body.get("note") or "").strip()}
             for i in body.get("items") or []}
    if not asked or any(a["decision"] not in ("approve", "reject") for a in asked.values()):
        return JSONResponse({"error": "choose the requests and a decision"}, status_code=422)
    try:
        items = [k.queue.get(item_id) for item_id in asked]
    except QueueError:
        return JSONResponse({"error": "one of these requests does not exist"}, status_code=404)
    if not all(viewer.sees_item(i) for i in items):
        return JSONResponse({"error": "one of these is not yours to see"}, status_code=403)
    # The rule is checked for every request before any is decided, so a wrong mix changes nothing.
    for item in items:
        mine = asked[item["id"]]
        ruled = _rules(k, action=item.get("action"), decision=mine["decision"], how_many=len(items), note_length=len(mine["note"]))
        if ruled.error or item["kind"] != "reserved":
            return JSONResponse({"error": ruled.error or "this kind of request is decided one at a time"}, status_code=422)
    results = []
    for item in items:
        mine = asked[item["id"]]
        try:
            viewer.require_offered(item, mine["decision"])
            done = k.decide(item["id"], user["id"], mine["decision"], context_hash=mine["hash"], note=mine["note"], channel="web")
            results.append({"id": item["id"], "ok": True, "status": done["status"]})
        except QueueError as exc:      # changed, already decided, or not theirs: say which, and carry on with the rest
            results.append({"id": item["id"], "ok": False, "why": str(exc)})
    return {"results": results, "done": sum(r["ok"] for r in results)}
