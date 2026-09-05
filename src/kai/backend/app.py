"""Application factory."""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from kai import __version__
from kai.backend import nightly
from kai.backend.actions import BUILTIN as BUILTIN_ACTIONS
from kai.backend.actions import Registry as ActionRegistry
from kai.backend.auth import install_auth
from kai.backend.device import Device
from kai.backend.errors import install_handlers
from kai.backend.routes import chat, pending, system
from kai.backend.routes import device as device_routes
from kai.backend.routes import diary as diary_routes
from kai.backend.routes import events as event_routes
from kai.backend.routes import governance as governance_routes
from kai.backend.routes import knowledge as knowledge_routes
from kai.backend.routes import login as login_routes
from kai.backend.routes import memory as memory_routes
from kai.backend.routes import nodes as node_routes
from kai.backend.routes import observability as observability_routes
from kai.backend.routes import outbound as outbound_routes
from kai.backend.routes import personality as personality_routes
from kai.backend.routes import plans as plan_routes
from kai.backend.routes import route as route_routes
from kai.backend.routes import runs as run_routes
from kai.backend.routes import skills as skill_routes
from kai.backend.routes import speech as speech_routes
from kai.backend.routes import tasks as task_routes
from kai.backend.routes import tools as tool_routes
from kai.backend.routes import vision as vision_routes
from kai.backend.routing import BrainProvider, Selector
from kai.backend.scheduler import (
    Scheduler,
    build_context,
    ensure_self_check,
)
from kai.brain import Brain
from kai.config import Config, load_config
from kai.diary import Diary
from kai.events import Events
from kai.governance import Governor
from kai.knowledge import Knowledge
from kai.logging import get_logger
from kai.memory import Memory
from kai.nodes import Registry
from kai.observability import Recorder
from kai.orchestrator import Runs
from kai.outbound import Outbound
from kai.personality import Personality
from kai.planner import Planner
from kai.router import Router
from kai.skills import Skills
from kai.speech import Speech
from kai.tasks import Tasks
from kai.tools import ToolManager, build_manager
from kai.tools.builtin import builtin_tools, vision_tools
from kai.vision import Vision

log = get_logger(__name__)


def _build_vision(config: Config) -> Vision:
    """A `Vision` that can see, if a model is configured, and one that says so
    plainly if not.

    Composed here rather than in the module because wiring a backend to a model
    is the backend's job - `kai/vision` never learns that Ollama exists, which
    is what the spec means by keeping the model replaceable.
    """
    if not config.vision.model:
        return Vision()

    from kai.vision.ollama import OllamaVision

    return Vision(
        describer=OllamaVision(
            config.vision.model,
            config.vision.base_url or config.brain.base_url,
            keep_alive=config.vision.keep_alive,
        ),
        model=config.vision.model,
    )


DESCRIPTION = """
Kai's communication layer: the traffic controller between the frontend and
Kai's modules.

This service contains **no AI logic**. It validates requests, routes them to the
module that owns the work, and normalises the result. Endpoints for modules that
are not built yet return **501**, not 404, along with the spec that defines them.
"""


def _start_up(brain: Brain, memory: Memory) -> None:
    """Do the slow, optional startup work off the critical path.

    Two jobs, both of which the backend is better off doing before anyone asks
    it anything, and neither of which it should wait for:

    **Loading the model.** About 7 seconds on this host, measured, and there is
    no version of paying it that is free - only a choice about who
    waits, this thread or the person asking the first question. Doing it in the
    lifespan directly would hold `/health` down for the duration, which is long
    enough for a supervisor to conclude the service had failed to start.

    **Backfilling embeddings.** Every memory written before the embedding model
    was switched on has no vector, and would be invisible to semantic recall
    until something embedded it.

    Daemon, so a shutdown mid-load does not hang on the join. Neither call
    raises, so nothing here can take the backend down with it.
    """

    def run() -> None:
        brain.warm()
        memory.index()

    threading.Thread(target=run, name="kai-startup", daemon=True).start()


def create_app(
    config: Config | None = None,
    brain: Brain | None = None,
    memory: Memory | None = None,
    tools: ToolManager | None = None,
    personality: Personality | None = None,
    planner: Planner | None = None,
    runs: Runs | None = None,
    nodes: Registry | None = None,
    governor: Governor | None = None,
    recorder: Recorder | None = None,
    tasks: Tasks | None = None,
    skills: Skills | None = None,
    knowledge: Knowledge | None = None,
    events: Events | None = None,
    outbound: Outbound | None = None,
    vision: Vision | None = None,
    speech: Speech | None = None,
    diary: Diary | None = None,
) -> FastAPI:
    """Build the application.

    Both dependencies are injectable so tests can supply a fake brain and never
    touch a model. Nothing is constructed at import time.
    """
    resolved_config = config if config is not None else load_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.config = resolved_config
        app.state.recorder = (
            recorder if recorder is not None else Recorder.from_config(resolved_config)
        )
        # The brain takes an observer callable, never the recorder itself:
        # `docs/architecture.md` forbids the brain importing anything that
        # records, for the same reason it must not import memory.
        app.state.brain = (
            brain
            if brain is not None
            else Brain.from_config(resolved_config, observer=app.state.recorder.observe)
        )
        # Memory gets the brain's embedder, not the brain: it must not import
        # it. Exactly the arrangement already used for the summariser.
        built_brain: Brain = app.state.brain
        app.state.memory = (
            memory
            if memory is not None
            else Memory.from_config(
                resolved_config,
                embedder=(
                    built_brain.embed if built_brain.supports_embedding() else None
                ),
                embed_model=built_brain.embed_model,
            )
        )
        # Ephemeral by design: after a restart the honest answer is `idle`,
        # because nothing is listening and nothing is being said.
        app.state.device = Device()
        app.state.governor = (
            governor if governor is not None else Governor.from_config(resolved_config)
        )
        # Before the tool manager: a skill contributes tools, and they must go
        # into the same registry as the built-ins so they meet the same
        # permission gate, the same confirmation tokens and the same audit log.
        # A skill with its own execution path would be a second front door.
        # Before the tool manager: `describe_image` is only registered when
        # something can actually see, so vision has to exist by the time the
        # registry is assembled.
        app.state.vision = (
            vision if vision is not None else _build_vision(resolved_config)
        )
        app.state.skills = (
            skills if skills is not None else Skills.from_config(resolved_config)
        )
        app.state.skills.load_enabled()
        app.state.tools = (
            tools
            if tools is not None
            else build_manager(
                resolved_config,
                tools=(
                    *builtin_tools(resolved_config.tools),
                    *vision_tools(resolved_config.tools, app.state.vision),
                    *app.state.skills.tools(),
                ),
                governor=app.state.governor,
            )
        )
        app.state.personality = (
            personality
            if personality is not None
            else Personality.from_config(resolved_config)
        )
        app.state.planner = (
            planner if planner is not None else Planner.from_config(resolved_config)
        )
        app.state.runs = runs if runs is not None else Runs.from_config(resolved_config)
        app.state.nodes = (
            nodes if nodes is not None else Registry.from_config(resolved_config)
        )
        # Module 22. The router has been built and tested since Module 12 and
        # consulted by exactly one endpoint - the one that exists to ask it -
        # so every request was answered by whatever `Config.brain` named at
        # startup. These three lines are what make it decide anything.
        app.state.router = Router(app.state.nodes)
        app.state.brains = BrainProvider(
            resolved_config,
            app.state.brain,
            # A routed generation is recorded against the machine that served
            # it, not against this one. Same observer contract as the default
            # brain: a callable, never the recorder itself.
            observer_for=lambda node: app.state.recorder.for_node(node).observe,
        )
        app.state.selector = Selector(app.state.router, app.state.brains)
        app.state.speech = (
            speech if speech is not None else Speech.from_config(resolved_config)
        )
        app.state.diary = (
            diary if diary is not None else Diary.from_config(resolved_config)
        )
        app.state.knowledge = (
            knowledge
            if knowledge is not None
            else Knowledge.from_config(resolved_config)
        )
        # After the governor: the stop switch has to refuse ingestion, not
        # only execution. A halt that keeps filling the queue is a pause.
        app.state.events = (
            events
            if events is not None
            else Events.from_config(resolved_config, governor=app.state.governor)
        )
        # After the governor, before the scheduler: the stop switch has to
        # silence Kai as well as stop it, and the scheduler's context needs
        # something for the `notify` action to reach.
        app.state.outbound = (
            outbound
            if outbound is not None
            else Outbound.from_config(resolved_config, governor=app.state.governor)
        )
        app.state.tasks = (
            tasks if tasks is not None else Tasks.from_config(resolved_config)
        )
        # Built after everything it might reach, because its context is a
        # snapshot of the assembled parts.
        app.state.scheduler = Scheduler(
            app.state.tasks,
            ActionRegistry(BUILTIN_ACTIONS | app.state.skills.actions()),
            build_context(app.state),
            governor=app.state.governor,
        )
        if resolved_config.tasks.enabled:
            app.state.scheduler.start()
        else:
            log.info("scheduled tasks are disabled; nothing will run on its own")
        # Wire Kai's own health checks to its own scheduler. Both have
        # existed since Modules 17 and 20 and were never introduced,
        # which is how the model server stayed down for a day.
        ensure_self_check(app.state.tasks, resolved_config.self_check.every_minutes)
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
            _start_up(app.state.brain, app.state.memory)
        # Only run the nightly pass against a brain we built. An injected one
        # belongs to the caller, and in tests it is a fake that must not be
        # woken by a background thread the test did not ask for.
        app.state.diary_stop = (
            nightly.start(
                resolved_config.diary,
                resolved_config.memory,
                diary=app.state.diary,
                memory=app.state.memory,
                brain=app.state.brain,
                personality=app.state.personality,
            )
            if brain is None
            else None
        )
        yield
        log.info("backend shutting down")
        # Before any store is closed: a tick in flight would otherwise be
        # querying a database the next lines are about to shut.
        app.state.scheduler.shutdown()
        if app.state.diary_stop is not None:
            app.state.diary_stop.set()
        # Only close what we created; an injected memory belongs to the caller.
        if memory is None:
            app.state.memory.close()
        if planner is None:
            app.state.planner.close()
        if runs is None:
            app.state.runs.close()
        if governor is None:
            app.state.governor.close()
        if recorder is None:
            app.state.recorder.close()
        if tasks is None:
            app.state.tasks.close()
        if knowledge is None:
            app.state.knowledge.close()
        if events is None:
            app.state.events.close()
        if outbound is None:
            app.state.outbound.close()
        if diary is None:
            app.state.diary.close()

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
    app.include_router(diary_routes.router)
    app.include_router(login_routes.router)
    app.include_router(tool_routes.router)
    app.include_router(personality_routes.router)
    app.include_router(plan_routes.router)
    app.include_router(run_routes.router)
    app.include_router(node_routes.router)
    app.include_router(route_routes.router)
    app.include_router(governance_routes.router)
    app.include_router(observability_routes.router)
    app.include_router(task_routes.router)
    app.include_router(skill_routes.router)
    app.include_router(knowledge_routes.router)
    app.include_router(event_routes.router)
    app.include_router(outbound_routes.router)
    app.include_router(vision_routes.router)
    app.include_router(speech_routes.router)
    app.include_router(device_routes.router)
    app.include_router(pending.router)
    return app
