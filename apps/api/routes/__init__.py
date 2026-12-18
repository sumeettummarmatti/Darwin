"""Module routes: one file per HR module, loaded automatically.

Add a file here (for example `exit_tasks.py`) that defines `router = APIRouter()`.
The server includes it at start-up, ahead of the web console's catch-all route,
so a new module never needs an edit to `apps/api/server.py`.

Inside a route, call `kernel()` to reach the platform (people, workflows,
approvals, history log). Never talk to an outside system directly: actions go
through workflows, which go through the kernel.
"""
from __future__ import annotations

import importlib
import pkgutil
from typing import Any

from fastapi import FastAPI


def kernel() -> Any:
    """The running kernel. Imported lazily so module files can load before the server finishes."""
    from apps.api.server import K

    return K()


def include_module_routers(app: FastAPI) -> list[str]:
    """Include every `router` defined in this package. Returns the module names loaded, in order."""
    loaded: list[str] = []
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        router = getattr(module, "router", None)
        if router is not None:
            app.include_router(router)
            loaded.append(info.name)
    return loaded
