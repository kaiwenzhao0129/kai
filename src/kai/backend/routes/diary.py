"""Diary endpoints, and the page.

Traffic control, with one piece of real composition: writing an entry needs
memory for the material, the brain to write it and personality for the voice,
and none of those three may import the others. Joining them is what this layer
is for - `kai.backend.nightly` holds the wiring so the scheduler and this
router use the same one.

There is no endpoint that puts an entry back in front of the model, and that is
deliberate. See the module docstring in `kai.diary`.
"""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, Response

from kai.backend import nightly
from kai.backend.auth import COOKIE_NAME
from kai.backend.deps import (
    BrainDep,
    ConfigDep,
    DiaryDep,
    MemoryDep,
    PersonalityDep,
)
from kai.backend.schemas import DiaryEntry, WriteDiaryRequest
from kai.diary import Entry
from kai.diary.page import render
from kai.errors import DiaryNotFoundError

router = APIRouter(prefix="/diary", tags=["diary"])

PAGE_SIZE = 20
"""Entries per screen. Reading is the point, so this is a reading length
rather than a transfer size."""


def _to_schema(entry: Entry) -> DiaryEntry:
    return DiaryEntry(
        id=entry.id,
        date=entry.entry_date.isoformat(),
        title=entry.title,
        body=entry.body,
        mood=entry.mood,
        model=entry.model,
        personality_hash=entry.personality_hash,
        created_at=entry.created_at.isoformat(),
        words=entry.words,
    )


@router.get("", response_class=HTMLResponse, summary="The diary, to read")
def page(
    request: Request,
    config: ConfigDep,
    diary: DiaryDep,
    personality: PersonalityDep,
    before: date | None = Query(default=None),
) -> HTMLResponse:
    """A page of writing, not a dashboard.

    Served as HTML from the backend rather than by a separate application: the
    point of a diary is reading it from a phone in another room, and a second
    deploy target with its own auth story would be a great deal of machinery
    for a list of paragraphs.
    """
    entries = diary.entries(limit=PAGE_SIZE + 1, before=before)
    more = len(entries) > PAGE_SIZE
    entries = entries[:PAGE_SIZE]
    return HTMLResponse(
        render(
            entries,
            name=personality.profile.name,
            total=diary.count(),
            older=entries[-1].entry_date if more and entries else None,
            # A sign-out control only where there is something to sign out of.
            # Header-authenticated callers hold the token itself and there is
            # nothing for a button to revoke.
            signed_in=config.backend.requires_auth and COOKIE_NAME in request.cookies,
        )
    )


@router.get(
    "/entries", response_model=list[DiaryEntry], summary="Entries, newest first"
)
def entries(
    diary: DiaryDep,
    limit: int = Query(default=30, ge=1, le=365),
    before: date | None = Query(default=None),
) -> list[DiaryEntry]:
    return [_to_schema(entry) for entry in diary.entries(limit=limit, before=before)]


@router.get(
    "/entries/{day}",
    response_model=DiaryEntry,
    summary="One day",
)
def entry(day: date, diary: DiaryDep) -> DiaryEntry:
    found = diary.entry(day)
    if found is None:
        raise DiaryNotFoundError(f"nothing was written for {day}")
    return _to_schema(found)


@router.post(
    "/entries",
    response_model=DiaryEntry,
    responses={204: {"description": "Nothing happened that day; no entry written"}},
    summary="Write a day now",
)
def write(
    request: WriteDiaryRequest,
    diary: DiaryDep,
    memory: MemoryDep,
    brain: BrainDep,
    personality: PersonalityDep,
) -> DiaryEntry | Response:
    """Manual write and backfill. Replaces any existing entry for the day.

    Defaults to yesterday rather than today, matching the scheduler: today is
    still happening, and an account of a morning presented as an account of a
    day is the kind of small untruth this module exists to prevent. Asking for
    today explicitly is still allowed - it is an experiment someone chose to
    run, and tonight's run will overwrite it.
    """
    day = (
        date.fromisoformat(request.date)
        if request.date
        else date.today() - timedelta(days=1)
    )
    written = nightly.write_day(
        day, diary=diary, memory=memory, brain=brain, personality=personality
    )
    if written is None:
        return Response(status_code=204)
    return _to_schema(written)


@router.delete("/entries/{day}", status_code=204, summary="Forget a day")
def delete(day: date, diary: DiaryDep) -> None:
    """No edit endpoint exists. An edited diary is not hers."""
    if not diary.delete(day):
        raise DiaryNotFoundError(f"nothing was written for {day}")
