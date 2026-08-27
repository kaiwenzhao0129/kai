"""Skill endpoints. Read-only.

There is deliberately no route that enables, loads or reloads a skill. Enabling
one means running its code, and the whole design rests on that requiring a
person editing configuration and restarting — a route that did it would be the
hole this module exists to avoid, reachable by anything that can reach the API.

Reloading is absent for a duller reason too: re-importing a module that has
already registered tools leaves the old ones in place, and a half-swapped skill
is harder to reason about than a restart.
"""

from __future__ import annotations

from fastapi import APIRouter

from kai.backend.deps import SkillsDep
from kai.backend.schemas import SkillResponse, SkillSetting

router = APIRouter(prefix="/skills", tags=["skills"])


def _to_schema(status) -> SkillResponse:
    manifest = status.manifest
    return SkillResponse(
        name=status.name,
        state=status.state,
        enabled=status.enabled,
        loaded=status.loaded,
        error=status.error,
        description=manifest.description if manifest else "",
        version=manifest.version if manifest else "",
        max_permission=manifest.max_permission.value if manifest else "",
        provides=list(manifest.provides) if manifest else [],
        requires=list(manifest.requires) if manifest else [],
        missing_requirements=(
            list(manifest.missing_requirements()) if manifest else []
        ),
        settings=[
            SkillSetting(
                name=setting.name,
                description=setting.description,
                required=setting.required,
                env_key=f"KAI_SKILL_{status.name.upper()}_{setting.env_key}",
            )
            for setting in (manifest.settings if manifest else ())
        ],
        tools=list(status.tools),
        actions=list(status.actions),
    )


@router.get("", response_model=list[SkillResponse], summary="What skills exist")
def index(skills: SkillsDep) -> list[SkillResponse]:
    """Every skill found or configured, whether or not it is running.

    A skill on the path but not in `KAI_SKILLS` shows as `available`: present,
    inspectable, and inert. That is the point — you can read what something
    claims to do before deciding to run it.
    """
    return [_to_schema(status) for status in skills.list()]


@router.get(
    "/problems",
    response_model=list[str],
    summary="Directories that would not read",
)
def problems(skills: SkillsDep) -> list[str]:
    """Skill directories whose manifest could not be parsed at all."""
    return skills.problems


@router.get("/{name}", response_model=SkillResponse)
def show(name: str, skills: SkillsDep) -> SkillResponse:
    return _to_schema(skills.get(name))
