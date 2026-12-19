"""New joiner demo data. SYNTHETIC. Meera has done part of her list before day one."""
from __future__ import annotations

from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _joiner_service as svc

    meera = next(u for u in kernel.users() if u["id"] == "USR-4821")
    svc.answer(kernel, meera, "details", "")
    svc.answer(kernel, meera, "hello", "I enjoy maps, long train rides and tidy data.")
    svc.save_section(kernel, meera, "emergency", {"answers": {"name": "Asha Iyer", "relation": "Parent", "phone": "90000 00001"}})
    return {"answers": 2, "sections": 1}
