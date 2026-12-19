"""Pay review demo data. SYNTHETIC. Arjun's review is waiting for the HR Head; Rohan's is still to be written."""
from __future__ import annotations

from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _pay_review_service as svc

    arjun = next(u for u in kernel.users() if u["id"] == "USR-102")
    team = [t for t in svc.page(kernel, arjun)["team"] if t["eligible"]][:4]
    svc.send(kernel, arjun, [{"person_id": t["person_id"], "raise_pct": t["low"]} for t in team])
    return {"people": len(team)}
