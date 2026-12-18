"""Lists the module route files the server loaded. Also the example to copy for a new module."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

router = APIRouter(prefix="/api/modules", tags=["modules"])


@router.get("")
def loaded_modules() -> dict[str, Any]:
    from apps.api.server import LOADED_MODULES

    return {"modules": LOADED_MODULES}
