"""Company policies demo data. SYNTHETIC text, not legal advice. Sorts after the org chart."""
from __future__ import annotations

from typing import Any

POLICIES = [
    ("Respect at work", "everyone", "Everyone here works free from harassment, bullying and discrimination.\n\nIf something happens to you, or you see it happen, use Speak up. It goes straight to a trained person, not to your manager. "
     "You can stay anonymous. Nobody may treat you worse for speaking up.\n\nComplaints of sexual harassment go to the internal committee the law requires."),
    ("Looking after customer data", "everyone", "We hold travellers' names, documents and plans. Open only what your work needs, and never copy it to a personal device or an outside tool.\n\n"
     "If you think data has been lost or seen by the wrong person, tell the data protection officer the same day. Early is always better than certain."),
    ("Before your first day", "joiners", "Bring one photo identity document on your first morning. Your laptop and access card will be ready at the front desk.\n\n"
     "What you learn about our customers and plans stays inside the company, during your time here and after it."),
]


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _handbook_service as svc

    users = {u["id"]: u for u in kernel.users()}
    for title, audience, text in POLICIES:
        svc.publish(kernel, users["USR-103"], {"title": title, "audience": audience, "text": text})
    for user_id in ("USR-101", "USR-111", "USR-104"):
        for p in svc.page(kernel, users[user_id])["policies"]:
            if p["must_sign"]:
                svc.sign(kernel, users[user_id], p["id"], {"read_to_end": True, "fingerprint": p["fingerprint"]})
    return {"policies": len(POLICIES)}
