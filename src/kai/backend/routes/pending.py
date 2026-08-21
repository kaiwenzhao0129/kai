"""Endpoints for modules that do not exist yet.

They return 501 with the spec that defines them rather than 404. A 404 would say
"no such thing"; 501 says "specified, not built", which is the truth and lets the
frontend code against a stable shape today.
"""

from __future__ import annotations

from fastapi import APIRouter

from kai.errors import ModuleNotReadyError

router = APIRouter(tags=["pending"])

_PENDING = {
    "/memory/search": ("memory", "specs/05-memory.md"),
    "/memory/store": ("memory", "specs/05-memory.md"),
    "/tools/execute": ("tools", "specs/06-tools.md"),
    "/tools": ("tools", "specs/06-tools.md"),
    "/plan": ("planner", "specs/07-planner.md"),
}


def _register(path: str, module: str, spec: str) -> None:
    method = router.get if path == "/tools" else router.post

    @method(  # type: ignore[misc]
        path,
        summary=f"[not implemented] {module}",
        responses={501: {"description": f"{module} is not built yet"}},
    )
    def _endpoint() -> None:
        raise ModuleNotReadyError(
            f"The {module!r} module is not implemented yet. See {spec}."
        )


for _path, (_module, _spec) in _PENDING.items():
    _register(_path, _module, _spec)
