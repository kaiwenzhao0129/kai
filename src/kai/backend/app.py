"""Application factory."""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from kai import __version__
from kai.backend.auth import install_auth
from kai.backend.errors import install_handlers
from kai.backend.routes import chat, pending, system
from kai.backend.routes import memory as memory_routes
from kai.backend.routes import personality as personality_routes
from kai.backend.routes import plans as plan_routes
from kai.backend.routes import speech as speech_routes
from kai.backend.routes import tools as tool_routes
from kai.brain import Brain
from kai.config import Config, load_config
from kai.logging import get_logger
from kai.memory import Memory
from kai.personality import Personality
from kai.planner import Planner
from kai.speech import Speech
from kai.tools import ToolManager, build_manager

log = get_logger(__name__)

DESCRIPTION = """
Kai's communication layer: the traffic controller between the frontend and
Kai's modules.

This service contains **no AI logic**. It validates requests, routes them to the
module that owns the work, and normalises the result. Endpoints for modules that
are not built yet return **501**, not 404, along with the spec that defines them.
"""


def _preload(brain: Brain) -> None:
    """Start loading the model, without making startup wait for it.

    On this host that load is about 50 seconds of PCIe x2 transfer, and there
    is no version of paying it that is fast. There is only a choice about who
    waits: a background thread here, or the person who asks Kai the first
    question. Doing it in the lifespan directly would also hold the health
    endpoint down for the whole minute, which would make a supervisor think
    the service had failed to start.

    Daemon, so a shutdown during a load does not hang on the join. `warm()`
    never raises, so nothing here can take the backend down with it.
    """
    threading.Thread(target=brain.warm, name="kai-preload", daemon=True).start()


def create_app(
    config: Config | None = None,
    brain: Brain | None = None,
    memory: Memory | None = None,
    tools: ToolManager | None = None,
    personality: Personality | None = None,
    planner: Planner | None = None,
    speech: Speech | None = None,
) -> FastAPI:
    """Build the application.

    Both dependencies are injectable so tests can supply a fake brain and never
    touch a model. Nothing is constructed at import time.
    """
    resolved_config = config if config is not None else load_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.config = resolved_config
        app.state.brain = (
            brain if brain is not None else Brain.from_config(resolved_config)
        )
        app.state.memory = (
            memory if memory is not None else Memory.from_config(resolved_config)
        )
        app.state.tools = tools if tools is not None else build_manager(resolved_config)
        app.state.personality = (
            personality
            if personality is not None
            else Personality.from_config(resolved_config)
        )
        app.state.planner = (
            planner if planner is not None else Planner.from_config(resolved_config)
        )
        app.state.speech = (
            speech if speech is not None else Speech.from_config(resolved_config)
        )
        if resolved_config.tools.enabled:
            log.warning(
                "tools are ENABLED: %s can act on this machine within %s",
                resolved_config.backend.url,
                ", ".join(str(p) for p in resolved_config.tools.allowed_paths),
            )
        log.info(
            "backend ready on %s (brain: %s via %s)",
            resolved_config.backend.url,
            resolved_config.brain.model,
            resolved_config.brain.provider,
        )
        # Only preload a brain we built. An injected one belongs to the
        # caller - and in tests that caller is a fake with no model to load.
        if brain is None and resolved_config.brain.generation.preload:
            _preload(app.state.brain)
        yield
        log.info("backend shutting down")
        # Only close what we created; an injected memory belongs to the caller.
        if memory is None:
            app.state.memory.close()
        if planner is None:
            app.state.planner.close()

    app = FastAPI(
        title="Kai",
        description=DESCRIPTION,
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    install_auth(app, resolved_config.backend)
    install_handlers(app)
    app.include_router(system.router)
    app.include_router(chat.router)
    app.include_router(memory_routes.router)
    app.include_router(tool_routes.router)
    app.include_router(personality_routes.router)
    app.include_router(plan_routes.router)
    app.include_router(speech_routes.router)
    app.include_router(pending.router)
    return app
