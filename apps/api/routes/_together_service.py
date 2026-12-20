"""Together: the company feed, and thanking a colleague.

* What can be posted, by whom, and the limit on thanks: policies/together.
* Thanks are for people, not for scoring: nothing in performance, pay or any AI prompt reads these tables.
* A vote is stored so nobody votes twice, but the page never says who chose what, and small polls hide their result.
* A group is open for anyone to join. Its posts and photos are shown to its members only.
* Text that reads like a complaint is refused and the person is pointed to Speak up. The log never holds the text.
"""
from __future__ import annotations

import threading
from datetime import date
from typing import Any

from apps.api.routes import _files as files
from apps.api.routes._private_words import sounds_private
from core import org
from core.audit import AuditEntry
from core.db import dumps, loads

SCHEMA = ("""CREATE TABLE IF NOT EXISTS feed_posts (id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, user_id TEXT NOT NULL, name TEXT NOT NULL,
             kind TEXT NOT NULL, text TEXT NOT NULL, detail TEXT NOT NULL, department TEXT, to_person TEXT, value TEXT, removed INTEGER NOT NULL DEFAULT 0, at TEXT NOT NULL)""",
          # One row per person, post and kind of answer: like, vote or going.
          "CREATE TABLE IF NOT EXISTS feed_answers (post_id TEXT NOT NULL, user_id TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (post_id, user_id, kind))",
          "CREATE TABLE IF NOT EXISTS feed_comments (post_id TEXT NOT NULL, idem_key TEXT NOT NULL UNIQUE, name TEXT NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL)",
          "CREATE TABLE IF NOT EXISTS feed_follows (user_id TEXT NOT NULL, follows TEXT NOT NULL, PRIMARY KEY (user_id, follows))",
          "CREATE TABLE IF NOT EXISTS feed_pins (post_id TEXT PRIMARY KEY, at TEXT NOT NULL)",
          "CREATE TABLE IF NOT EXISTS feed_groups (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, about TEXT NOT NULL, user_id TEXT NOT NULL, at TEXT NOT NULL)",
          "CREATE TABLE IF NOT EXISTS feed_group_members (group_id TEXT NOT NULL, user_id TEXT NOT NULL, PRIMARY KEY (group_id, user_id))")
_lock = threading.Lock()


class TogetherError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("together", k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _can_announce(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables["announcers"]["roles"]))


def _log(k: Any, user: dict[str, Any], move: str, post_id: str, rules: Any = None) -> None:
    k.audit.append(AuditEntry(actor=k.principal(user["id"]).label, action=f"feed.{move}", kind="step", outcome="ok", policy_versions=[_pack(k).ref],
                              rule_ids=rules.rule_ids if rules else [], inputs={"post": post_id}))


def _department(k: Any, user: dict[str, Any]) -> dict[str, Any] | None:
    me = org.person_for_user(k, user)
    return org.department_of(k, me) if me else None


def _check(k: Any, user: dict[str, Any], facts: dict[str, Any], text: str) -> Any:
    if sounds_private(k, text):
        raise TogetherError("This sounds private, so it was not posted. Use Speak up: it goes straight to the right person.", 409)
    ruled = k.pdp.evaluate("together", {**facts, "length": len(text)}, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise TogetherError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    return ruled


def _my_groups(k: Any, user: dict[str, Any]) -> set[str]:
    return {r["group_id"] for r in k.store.query("SELECT group_id FROM feed_group_members WHERE user_id=?", (user["id"],))}


def _visible(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    _ready(k)
    mine, joined = (_department(k, user) or {}).get("id"), _my_groups(k, user)
    return [r for r in k.store.query("SELECT * FROM feed_posts WHERE removed=0 ORDER BY at DESC, rowid DESC LIMIT 200")
            if (not r["department"] or r["department"] == mine or r["user_id"] == user["id"])
            and loads(r["detail"], {}).get("group") in {None, *joined}
            # A scheduled post is seen only by its author until its day comes.
            and (str(loads(r["detail"], {}).get("goes_out") or "") <= k.clock.today() or r["user_id"] == user["id"])]


def _view(k: Any, user: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    answers = k.store.query("SELECT user_id, kind, value FROM feed_answers WHERE post_id=?", (row["id"],))
    mine, detail, tables = {a["kind"]: a["value"] for a in answers if a["user_id"] == user["id"]}, loads(row["detail"], {}), _pack(k).tables
    votes = [a["value"] for a in answers if a["kind"] == "vote"]
    shown = len(votes) >= tables["show_result_from"]["votes"]
    return {**{f: row[f] for f in ("id", "name", "kind", "text", "at")}, "date": detail.get("date"), "to": row["to_person"] and k.sor.person(row["to_person"])["display_name"],
            "for": tables["values"].get(row["value"]), "only_department": bool(row["department"]), "group": detail.get("group"), "photo": detail.get("says") if detail.get("photo") else None, "mine": row["user_id"] == user["id"],
            "can_remove": row["user_id"] == user["id"] or _can_announce(k, user), "likes": sum(a["kind"] == "like" for a in answers), "liked": "like" in mine, "saved": "save" in mine, "followed": bool(k.store.one("SELECT 1 AS x FROM feed_follows WHERE user_id=? AND follows=?", (user["id"], row["user_id"]))),
            "reported": "report" in mine,
            "pinned": bool(k.store.one("SELECT 1 AS x FROM feed_pins WHERE post_id=?", (row["id"],))), "can_pin": _can_announce(k, user),
            "reports": sorted(tables["report_reasons"][a["value"]] for a in answers if a["kind"] == "report") if _can_announce(k, user) else [],
            "goes_out": detail.get("goes_out") if str(detail.get("goes_out") or "") > k.clock.today() else None,
            "going": sum(a["kind"] == "going" for a in answers), "i_go": "going" in mine, "my_vote": mine.get("vote"), "votes": len(votes), "result_hidden": not shown,
            "choices": [{"label": c, "votes": votes.count(c) if shown else None} for c in detail.get("choices", [])],
            "touched": row["user_id"] == user["id"] or bool(row["to_person"] and row["to_person"] == org.person_for_user(k, user)) or bool({"like", "vote", "going"} & mine.keys()) or bool(
                k.store.one("SELECT 1 AS x FROM feed_comments WHERE post_id=? AND substr(idem_key, 1, ?)=?", (row["id"], len(user["id"]) + 1, f"{user['id']}:"))),
            "comments": k.store.query("SELECT name, text, at FROM feed_comments WHERE post_id=? ORDER BY rowid", (row["id"],))}


def _moments(k: Any) -> list[dict[str, Any]]:
    """Work anniversaries this week, from the joining date. Birthdays are left out: a date of birth is private."""
    today, out = date.fromisoformat(k.clock.today()), []
    for p in k.sor.people("employee"):
        joined = p["attrs"].get("date_of_joining")
        if not joined or p["attrs"].get("status") != "active":
            continue
        day = date.fromisoformat(str(joined))
        this_year = date(today.year, day.month, min(day.day, 28))
        years = today.year - day.year
        if years >= 1 and 0 <= (this_year - today).days < 7:
            out.append({"name": p["display_name"], "years": years, "day": this_year.isoformat()})
    return sorted(out, key=lambda m: m["day"])[:6]


def _joiners(k: Any) -> list[dict[str, Any]]:
    """People who started in the last two weeks, so that colleagues can welcome them."""
    today = date.fromisoformat(k.clock.today())
    new = [{"name": p["display_name"], "day": str(p["attrs"]["date_of_joining"])} for p in k.sor.people("employee")
           if p["attrs"].get("status") == "active" and p["attrs"].get("date_of_joining")
           and 0 <= (today - date.fromisoformat(str(p["attrs"]["date_of_joining"]))).days <= 14]
    return sorted(new, key=lambda p: p["day"], reverse=True)[:6]


def _given(k: Any, user: dict[str, Any]) -> list[str]:
    """Who this person thanked this month. A thank-you they took down still counts."""
    _ready(k)
    return [r["to_person"] for r in k.store.query("SELECT to_person FROM feed_posts WHERE kind='thanks' AND user_id=? AND at LIKE ?", (user["id"], f"{k.clock.today()[:7]}%"))]


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    posts, tables, me = [_view(k, user, r) for r in _visible(k, user)], _pack(k).tables, org.person_for_user(k, user)
    got = k.store.query("SELECT name, text, value, at FROM feed_posts WHERE kind='thanks' AND removed=0 AND to_person=? ORDER BY at DESC", (me,)) if me else []
    return {"policy": _pack(k).ref, "news": [p for p in posts if p["kind"] == "news"][:2], "posts": sorted((p for p in posts if p["kind"] != "news"), key=lambda p: not p["pinned"]), "moments": _moments(k), "joiners": _joiners(k), "groups": _groups(k, user),
            "starters": tables["starters"], "report_reasons": tables["report_reasons"], "can_announce": _can_announce(k, user), "today": k.clock.today(), "values": tables["values"], "thanks_left": tables["limits"]["thanks_a_month"] - len(_given(k, user)), "received": [{**g, "for": tables["values"].get(g["value"])} for g in got],
            "kinds": {i: label for i, label in tables["kinds"].items() if i != "news" or _can_announce(k, user)}, "department": (_department(k, user) or {}).get("name"),
            "people": sorted(({"id": p["id"], "name": p["display_name"]} for p in k.sor.people("employee") if p["id"] != me and p["attrs"].get("status") == "active"), key=lambda p: p["name"])}


def _groups(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    joined = _my_groups(k, user)
    return [{"id": g["id"], "name": g["name"], "about": g["about"], "people": g["people"], "joined": g["id"] in joined} for g in
            k.store.query("SELECT g.*, (SELECT COUNT(*) FROM feed_group_members m WHERE m.group_id=g.id) AS people FROM feed_groups g ORDER BY g.name")]


def start_group(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    name, about = " ".join(str(body.get("name") or "").split())[:80], str(body.get("about") or "").strip()[:200]
    with _lock:
        _ready(k)
        same = k.store.one("SELECT user_id FROM feed_groups WHERE lower(name)=lower(?)", (name,))
        if same and same["user_id"] == user["id"]:            # a retry
            return page(k, user)
        made = k.store.one("SELECT COUNT(*) AS n FROM feed_groups WHERE user_id=?", (user["id"],))["n"]
        ruled = _check(k, user, {"group_name": len(name), "name_taken": bool(same), "groups_made": made}, f"{name} {about}".strip())
        group_id = f"GRP-{k.store.one('SELECT COUNT(*) AS n FROM feed_groups')['n'] + 1}"
        with k.store.tx() as conn:
            conn.execute("INSERT INTO feed_groups VALUES (?,?,?,?,?)", (group_id, name, about, user["id"], k.clock.now_iso()))
            conn.execute("INSERT INTO feed_group_members VALUES (?,?)", (group_id, user["id"]))
        _log(k, user, "group_started", group_id, ruled)
    return page(k, user)


def join_or_leave(k: Any, user: dict[str, Any], group_id: str, join: bool) -> dict[str, Any]:
    with _lock:
        _ready(k)
        if not k.store.one("SELECT 1 AS x FROM feed_groups WHERE id=?", (group_id,)):
            raise TogetherError("There is no group like that.", 404)
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO feed_group_members VALUES (?,?)" if join else "DELETE FROM feed_group_members WHERE group_id=? AND user_id=?", (group_id, user["id"]))
        _log(k, user, "group_joined" if join else "group_left", group_id)
    return page(k, user)


def photo(k: Any, user: dict[str, Any], post_id: str) -> tuple[str, str, bytes]:
    """A post's photo, for anyone who can see the post."""
    row = next((r for r in _visible(k, user) if r["id"] == post_id), None)
    file_id = loads(row["detail"], {}).get("photo") if row else None
    if not file_id:
        raise TogetherError("There is no photo like that for you to see.", 404)
    return files.fetch(k, file_id)


def _photo_of(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Keep the photo sent with a post. Its description is for people who cannot see it."""
    if not body.get("photo"):
        return {}
    says = str(body.get("photo_says") or "").strip()[:160]
    if not says or sounds_private(k, says):
        raise TogetherError("Say in a few words what the photo shows, for people who cannot see it.", 422)
    try:
        return {"photo": files.keep(k, org.person_for_user(k, user) or user["id"], body["photo"], "photo", files.PICTURES)["id"], "says": says}
    except files.FileRefused as exc:
        raise TogetherError(str(exc), exc.status) from None


def _save(k: Any, user: dict[str, Any], key: str, **row: Any) -> None:
    post_id = f"POST-{k.store.one('SELECT COUNT(*) AS n FROM feed_posts')['n'] + 1}"
    with k.store.tx() as conn:
        conn.execute("INSERT INTO feed_posts (id, idem_key, user_id, name, kind, text, detail, department, to_person, value, at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (post_id, key, user["id"], user["name"], row["kind"], row["text"], dumps(row.get("detail") or {}), row.get("department"), row.get("to"), row.get("value"), k.clock.now_iso()))
    _log(k, user, row["kind"], post_id, row["ruled"])


def post(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """A post, poll, event or company news, or (kind `thanks`) a thank-you to a colleague."""
    kind, text, key = (str(body.get(f) or "").strip() for f in ("kind", "text", "idempotency_key"))
    if not key:
        raise TogetherError("Please try that again.", 422)
    key = f"{user['id']}:{key}"
    with _lock:
        _ready(k)
        if k.store.one("SELECT 1 AS x FROM feed_posts WHERE idem_key=?", (key,)):
            return page(k, user)
        if kind == "thanks":
            to, given = str(body.get("to") or ""), _given(k, user)
            person = k.sor.person(to)
            if not person or person["kind"] != "employee" or person["attrs"].get("status") != "active":
                raise TogetherError("Choose a colleague to thank.", 422)
            ruled = _check(k, user, {"value": str(body.get("value") or ""), "to_self": to == org.person_for_user(k, user), "given_this_month": len(given), "given_to_them": given.count(to)}, text)
            _save(k, user, key, kind="thanks", text=text, to=to, value=body["value"], ruled=ruled)
            return page(k, user)
        group = str(body.get("group") or "") if kind != "news" else ""
        choices = list(dict.fromkeys(str(c).strip()[:80] for c in body.get("choices") or [] if str(c).strip())) if kind == "poll" else []
        try:
            ahead = (date.fromisoformat(str(body.get("date"))) - date.fromisoformat(k.clock.today())).days if kind == "event" else None
        except ValueError:
            ahead = None
        ruled = _check(k, user, {"kind": kind, "can_announce": _can_announce(k, user), "choices": len(choices), "days_ahead": ahead,
                                 "in_group": not group or group in _my_groups(k, user)}, " ".join([text, *choices]).strip())
        goes_out = str(body.get("goes_out") or "")
        if goes_out:
            try:
                later = date.fromisoformat(goes_out) > date.fromisoformat(k.clock.today())
            except ValueError:
                later = False
            if not later:
                raise TogetherError("Choose a later day for the post to go out, or leave it empty to post now.", 422)
        department = (_department(k, user) or {}).get("id") if body.get("only_department") and kind != "news" and not group else None
        _save(k, user, key, kind=kind, text=text, department=department, ruled=ruled, detail={
            **({"choices": choices} if choices else {}), **({"date": body["date"]} if kind == "event" else {}), **({"group": group} if group else {}), **({"goes_out": goes_out} if goes_out else {}), **_photo_of(k, user, body)})
    return page(k, user)


def respond(k: Any, user: dict[str, Any], post_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """like, save and going switch on and off. Only the person sees what they saved. A vote is final. comment adds words. remove is for the author or HR."""
    with _lock:
        row, what = next((r for r in _visible(k, user) if r["id"] == post_id), None), str(body.get("what") or "")
        if not row:
            raise TogetherError("That post is not here.", 404)
        if what == "comment":
            text, key = str(body.get("text") or "").strip(), f"{user['id']}:{body.get('idempotency_key')}"
            ruled = _check(k, user, {}, text)
            with k.store.tx() as conn:
                conn.execute("INSERT OR IGNORE INTO feed_comments VALUES (?,?,?,?,?)", (post_id, key, user["name"], text, k.clock.now_iso()))
            _log(k, user, "comment", post_id, ruled)
        elif what == "remove" and (row["user_id"] == user["id"] or _can_announce(k, user)):
            with k.store.tx() as conn:
                conn.execute("UPDATE feed_posts SET removed=1 WHERE id=?", (post_id,))
            _log(k, user, "removed", post_id)
        elif what == "pin" and _can_announce(k, user):
            with k.store.tx() as conn:
                if not conn.execute("DELETE FROM feed_pins WHERE post_id=?", (post_id,)).rowcount:
                    conn.execute("INSERT INTO feed_pins VALUES (?,?)", (post_id, k.clock.now_iso()))
            _log(k, user, "pinned or unpinned", post_id)
        elif what == "follow" and row["user_id"] != user["id"]:
            with k.store.tx() as conn:
                if not conn.execute("DELETE FROM feed_follows WHERE user_id=? AND follows=?", (user["id"], row["user_id"])).rowcount:
                    conn.execute("INSERT INTO feed_follows VALUES (?,?)", (user["id"], row["user_id"]))
        elif what == "keep" and _can_announce(k, user):
            with k.store.tx() as conn:
                conn.execute("DELETE FROM feed_answers WHERE post_id=? AND kind='report'", (post_id,))
            _log(k, user, "kept after a report", post_id)
        elif what == "report" and row["user_id"] != user["id"] and body.get("reason") in _pack(k).tables["report_reasons"]:
            # HR sees how many people reported a post, not who. Nothing is taken down until a person decides.
            with k.store.tx() as conn:
                conn.execute("INSERT OR IGNORE INTO feed_answers VALUES (?,?,'report',?)", (post_id, user["id"], body["reason"]))
        elif what == "vote" and row["kind"] == "poll" and body.get("choice") in loads(row["detail"], {})["choices"]:
            with k.store.tx() as conn:
                conn.execute("INSERT OR IGNORE INTO feed_answers VALUES (?,?,'vote',?)", (post_id, user["id"], body["choice"]))
        elif what in ("like", "save") or what == "going" and row["kind"] == "event":
            with k.store.tx() as conn:
                if not conn.execute("DELETE FROM feed_answers WHERE post_id=? AND user_id=? AND kind=?", (post_id, user["id"], what)).rowcount:
                    conn.execute("INSERT INTO feed_answers VALUES (?,?,?,'yes')", (post_id, user["id"], what))
        else:
            raise TogetherError("You cannot do that with this post.", 403)
    return page(k, user)
