"""Single-owner presentation preferences. Separate from conversations and facts."""

import json
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

PATH = "/companion/habits/sync"
SIZE = 30  # pats, conversations, then four periods x seven activity choices


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    op: Literal["join", "sync", "reset"]
    epoch: str = Field(default="", pattern="^([a-f0-9]{32})?$")
    writer: str = Field(default="", pattern="^([a-f0-9]{32})?$")
    days: list[list[int]] = Field(default_factory=list, max_length=2)


def exchange(path: Path, batch: Batch, minute: int) -> dict:
    today = minute // 1440
    if batch.op == "join":
        if batch.epoch or batch.writer or batch.days:
            raise HTTPException(400)
    elif not batch.epoch or not batch.writer or (batch.op == "reset" and batch.days):
        raise HTTPException(400)
    for row in batch.days:
        if len(row) != SIZE + 1 or any(v < 0 or v > 4 for v in row[1:]):
            raise HTTPException(400)
    with closing(sqlite3.connect(path, timeout=3)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS profile (id INTEGER PRIMARY KEY, epoch TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS totals (day INTEGER, writer TEXT, counts TEXT,"
            " PRIMARY KEY(day,writer))"
        )
        db.execute(
            "INSERT OR IGNORE INTO profile VALUES(1,?)", (secrets.token_hex(16),)
        )
        epoch = db.execute("SELECT epoch FROM profile WHERE id=1").fetchone()[0]
        if batch.op != "join" and batch.epoch != epoch:
            return {"disconnected": True}
        # A reset supersedes a queued upload even when the client's clock is wrong.
        if any(row[0] not in (today - 1, today) for row in batch.days):
            raise HTTPException(400)
        if batch.op == "reset":
            db.execute("DELETE FROM totals")
            db.execute(
                "UPDATE profile SET epoch=? WHERE id=1", (secrets.token_hex(16),)
            )
            return {"disconnected": True}
        db.execute("DELETE FROM totals WHERE day<? OR day>?", (today - 13, today))
        for day, *incoming in batch.days:
            if not any(incoming):
                continue
            old = db.execute(
                "SELECT counts FROM totals WHERE day=? AND writer=?",
                (day, batch.writer),
            ).fetchone()
            if old:
                prior = json.loads(old[0])
                incoming = [max(a, b) for a, b in zip(incoming, prior, strict=True)]
                if incoming == prior:
                    continue
            elif (
                db.execute(
                    "SELECT count(*) FROM totals WHERE day=?", (day,)
                ).fetchone()[0]
                >= 32
            ):
                raise HTTPException(429)
            db.execute(
                "INSERT OR REPLACE INTO totals VALUES(?,?,?)",
                (day, batch.writer, json.dumps(incoming)),
            )
        scores = [0] * SIZE
        previous = today - 13
        for day, counts in db.execute("SELECT day,counts FROM totals ORDER BY day"):
            scores = [
                min(12, max(0, v - (day - previous)) + 3 * n)
                for v, n in zip(scores, json.loads(counts), strict=True)
            ]
            previous = day
        return {
            "epoch": epoch,
            "day": today,
            "scores": [max(0, v - (today - previous)) for v in scores],
        }


def install_habit_sync(app: FastAPI, config) -> None:
    # Never expose preferences on an unauthenticated development server.
    if not config.backend.requires_auth or not config.backend.auth_token:
        return
    path = config.data_dir / "presentation-habits.sqlite"

    @app.post(PATH)
    async def sync(request: Request) -> JSONResponse:
        # AuthMiddleware validates the normal browser cookie or bridge Bearer.
        # Only same-origin JSON is accepted from a browser, including reset.
        if (
            "cookie" in request.headers
            or "origin" in request.headers
            or "sec-fetch-site" in request.headers
            or not request.headers.get("authorization", "").startswith("Bearer ")
        ):
            try:
                origin = urlsplit(request.headers.get("origin", ""))
                match = origin.scheme in {
                    "http",
                    "https",
                } and origin.netloc == request.headers.get("host")
            except ValueError:
                match = False
            if (
                not match
                or request.headers.get("sec-fetch-site") != "same-origin"
                or request.headers.get("x-kai-habits") != "1"
            ):
                raise HTTPException(403)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 1536:
                raise HTTPException(413)
            body.extend(chunk)
        try:
            batch = Batch.model_validate_json(bytes(body))
        except ValidationError:
            raise HTTPException(400, "Invalid habit counters") from None
        result = await run_in_threadpool(exchange, path, batch, int(time.time() // 60))
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
