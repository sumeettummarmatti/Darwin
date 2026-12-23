"""Teams bot API: the Bot Framework messaging endpoint, the card preview, and the demo chat preview.

* `POST /api/teams/messages` is what Teams (or the Bot Framework Emulator) calls. It has no web
  session; it checks the shared secret in SETU_TEAMS_SECRET instead (see `check_secret`).
* `GET /api/teams/cards/{user_id}` shows the cards a person would be sent. Signed-in only; you may
  look at your own, and HR roles named in the `teams` pack may look at anyone's (read-only).
* `POST /api/teams/preview` lets a signed-in person chat with the bot as themselves, through the
  same code path as a real Teams message, so the demo works without Teams.
* `POST /api/teams/card` says which card a sentence opens in the chat window, already filled in. It does nothing else.

The logic lives in `_teams_service.py`.
"""
from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Body, Depends, Header, Query
from fastapi.responses import JSONResponse, Response

from apps.api.auth import current_user
from apps.api.routes import _teams_feed as feeds
from apps.api.routes import _teams_service as svc
from apps.api.routes import kernel

router = APIRouter(prefix="/api/teams", tags=["teams"])


@router.post("/messages")
def messages(activity: dict[str, Any] = Body(...), authorization: str | None = Header(default=None),
             key: str | None = Query(default=None)) -> Any:
    try:
        svc.check_secret(authorization, key)
    except svc.TeamsRefused as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
    reply = svc.handle_activity(kernel(), activity)
    if reply is None:                      # conversationUpdate, typing, …: acknowledged, nothing to say
        return Response(status_code=200)
    if activity.get("deliveryMode") == "expectReplies":
        return {"activities": [reply]}     # the Bot Framework "expected replies" shape
    return reply


@router.get("/cards/{user_id}")
def cards(user_id: str, viewer: dict = Depends(current_user)) -> Any:
    k = kernel()
    user = next((u for u in k.users() if u["id"] == user_id), None)
    if user is None:
        return JSONResponse({"error": "No such person."}, status_code=404)
    if not svc.may_preview(k, viewer, user_id):
        return JSONResponse({"error": "You can see your own Teams cards only. Rule TM-005 in the Teams channel rules.",
                             "why": {"rule": "TM-005", "pack": svc.pack(k).ref}}, status_code=403)
    return svc.cards_for(k, user)


@router.get("/linked")
def linked(viewer: dict = Depends(current_user)) -> dict[str, Any]:
    """Who is linked to Teams (for the preview screen's person picker), and whether the viewer is."""
    k = kernel()
    names = {u["id"]: u for u in k.users()}
    people = [{"id": link["user_id"], "name": names[link["user_id"]]["name"], "title": names[link["user_id"]].get("title")}
              for link in svc.links(k) if link.get("user_id") in names]
    others = any(svc.may_preview(k, viewer, p["id"]) for p in people if p["id"] != viewer["id"])
    return {"me": viewer["id"], "me_linked": svc.link_for(viewer["id"], k) is not None, "people": people,
            "may_preview_others": others}


@router.get("/feed")
def feed(viewer: dict = Depends(current_user)) -> dict[str, Any]:
    """The viewer's own news, unread count and earlier conversation. There is no way to ask for somebody else's."""
    return feeds.feed(kernel(), viewer)


@router.post("/seen")
def seen(viewer: dict = Depends(current_user)) -> dict[str, bool]:
    feeds.mark_seen(kernel(), viewer)
    return {"ok": True}


@router.post("/chat/clear")
def clear_chat(viewer: dict = Depends(current_user)) -> dict[str, bool]:
    feeds.forget(kernel(), viewer)
    return {"ok": True}


@router.post("/preview")
def preview(body: dict[str, Any] = Body(...), viewer: dict = Depends(current_user)) -> Any:
    text = str(body.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "Type a message first."}, status_code=400)
    activity = svc.preview_activity(viewer, text, activity_id=f"preview-{secrets.token_hex(6)}",
                                    send_to=body.get("send_to"), anonymous=body.get("anonymous"))
    reply = svc.handle_activity(kernel(), activity)
    if body.get("send_to") is None:        # a complaint on its way to a named person is never kept here
        feeds.remember(kernel(), viewer, text, (reply or {}).get("text") or "")
    return {"activity": activity, "reply": reply}


@router.post("/card")
def card(body: dict[str, Any] = Body(...), viewer: dict = Depends(current_user)) -> dict[str, Any]:
    text = str(body.get("text") or "").strip()
    found = svc.card_to_open(kernel(), viewer, text)
    if found:
        feeds.remember(kernel(), viewer, text, "I opened a card for this.", opened_card=True)
    return {"card": found}
