"""Application factory."""

from __future__ import annotations

import mimetypes
import os
import stat
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.responses import FileResponse, Response

from kai import __version__
from kai.backend import adult, nightly
from kai.backend.actions import BUILTIN as BUILTIN_ACTIONS
from kai.backend.actions import Registry as ActionRegistry
from kai.backend.auth import install_auth
from kai.backend.camera import CameraCapture
from kai.backend.camera_monitor import CameraMonitor
from kai.backend.device import Device, Touches
from kai.backend.errors import install_handlers
from kai.backend.fleet import FleetMonitor
from kai.backend.habit_sync import install_habit_sync
from kai.backend.interface import Interface
from kai.backend.memory_worker import ConsolidationStatus
from kai.backend.personas import PersonaService
from kai.backend.routes import canvas as canvas_routes
from kai.backend.routes import chat, pending, system
from kai.backend.routes import companion as companion_routes
from kai.backend.routes import console as console_routes
from kai.backend.routes import deep_think as deep_think_routes
from kai.backend.routes import device as device_routes
from kai.backend.routes import diary as diary_routes
from kai.backend.routes import events as event_routes
from kai.backend.routes import followups as followup_routes
from kai.backend.routes import governance as governance_routes
from kai.backend.routes import knowledge as knowledge_routes
from kai.backend.routes import login as login_routes
from kai.backend.routes import memory as memory_routes
from kai.backend.routes import nodes as node_routes
from kai.backend.routes import observability as observability_routes
from kai.backend.routes import outbound as outbound_routes
from kai.backend.routes import personality as personality_routes
from kai.backend.routes import personas as persona_routes
from kai.backend.routes import plans as plan_routes
from kai.backend.routes import route as route_routes
from kai.backend.routes import runs as run_routes
from kai.backend.routes import skills as skill_routes
from kai.backend.routes import speech as speech_routes
from kai.backend.routes import tasks as task_routes
from kai.backend.routes import tools as tool_routes
from kai.backend.routes import vision as vision_routes
from kai.backend.routes import wardrobe as wardrobe_routes
from kai.backend.routine_agent import BriefingBus, DailyRoutineAgent
from kai.backend.routing import BrainProvider, Selector
from kai.backend.runtime import Runtime
from kai.backend.runtime_state import load_device_state, save_runtime_state
from kai.backend.scheduler import (
    Scheduler,
    build_context,
    ensure_consolidation,
    ensure_self_check,
)
from kai.backend.speakup import Said
from kai.backend.speech_interrupt import SpeechInterruptState
from kai.backend.wardrobe_presets import WardrobePresets
from kai.brain import Brain
from kai.canvas import Canvas
from kai.config import Config, load_config
from kai.diary import Diary
from kai.errors import KaiError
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
from kai.personality.mood import Mood
from kai.personas import Personas
from kai.planner import Planner
from kai.router import Router, TaskKind
from kai.skills import Skills
from kai.speech import Speech
from kai.speech.models import VoiceState
from kai.speech.moods import MoodClips
from kai.speech.voice import EVENT_PRODUCER as VOICE_EVENT_PRODUCER
from kai.speech.voice import Voice
from kai.tasks import Tasks
from kai.tools import ToolManager, build_manager
from kai.tools.builtin import (
    builtin_tools,
    calendar_tools,
    canvas_tools,
    condition_tools,
    conversation_tools,
    diary_tools,
    domain_tools,
    gmail_tools,
    infra_tools,
    plan_tools,
    site_tools,
    vision_tools,
)
from kai.tools.builtin.plans import DRAFT_PROMPT as PLAN_DRAFT_PROMPT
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
            fallback_base_url=config.vision.fallback_base_url,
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


class _RevalidatedStaticFiles(StaticFiles):
    """The avatar's JS/HTML, marked ``no-cache``: use it, but ask first.

    Without a Cache-Control header browsers cache these heuristically - for a
    fraction of the time since the file last changed - and ES modules in
    particular survive a plain reload. Found 2026-09-27: a page kept running
    last hour's outfits.js after the new one was on disk, so a fix looked like
    it did nothing. Revalidating costs a 304 per module; these are small.
    """

    async def get_response(self, path: str, scope: Any) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


class _AvatarStaticFiles(StaticFiles):
    """StaticFiles for the VRM models: pre-compressed transport + a long max-age.

    Two load-time wins, both lossless and both leaving the model file untouched -
    which matters because the VRM extensions cannot survive a generic mesh
    optimizer (verified: gltf-transform drops `VRM`). So instead of rewriting the
    model:

    * **Pre-compressed transport.** A VRM this size is mostly facial morph-target
      deltas, which are largely zero and so compress ~4x with plain gzip (Manuka:
      165 MB -> 38 MB). If a sibling ``<file>.gz`` exists and the client accepts
      gzip, serve those bytes with ``Content-Encoding: gzip``; the browser inflates
      them back to the exact original the loader expects. Generate the ``.gz`` with
      ``gzip -9 -k`` next to each model (deploy/README); without it, the raw file
      is served, so this is a pure speed-up with no correctness dependency.
    * **A week's max-age**, so a returning device (a phone, the kiosk after a
      browser restart) takes the model from cache rather than re-fetching it. The
      JS/HTML use a plain StaticFiles so a deploy is never pinned. Replace a model
      under a new filename in the catalog so a stale cache never serves old bytes.

    Range requests bypass the pre-compressed path (a ranged read of a whole-file
    gzip would be wrong); the loader fetches the whole file, so this does not bite.
    """

    def __init__(self, *, directory: str | os.PathLike[str], max_age: int) -> None:
        self.max_age = max_age
        super().__init__(directory=directory)

    async def get_response(self, path: str, scope: Any) -> Response:
        headers = Headers(scope=scope)
        method = scope.get("method", "GET")
        wants_gzip = "gzip" in headers.get("accept-encoding", "")
        ranged = "range" in headers
        # GET only: HEAD falls through to super() so it does not send a body, and a
        # ranged read is served raw (a range into a whole-file gzip is meaningless).
        if wants_gzip and not ranged and method == "GET":
            full, stat_result = self.lookup_path(path + ".gz")
            if stat_result is not None and stat.S_ISREG(stat_result.st_mode):
                media_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
                response: Response = FileResponse(
                    full, stat_result=stat_result, media_type=media_type
                )
                response.headers["Content-Encoding"] = "gzip"
                response.headers["Vary"] = "Accept-Encoding"
                response.headers["Cache-Control"] = f"public, max-age={self.max_age}"
                return response
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = f"public, max-age={self.max_age}"
        return response


def _mount_avatar(app: FastAPI) -> None:
    """Serve the 3D companion (Module 35) and its models under ``/avatar``.

    The whole reason this is here rather than on a standalone static server is
    origin: the avatar's live ``/device/stream`` feed and the browser microphone
    both need the same secure origin the backend already has, and a separate
    server has neither. Served from Kai, the face finally reacts to the real Kai.

    Two mounts, two homes. The JS/HTML are source and ship in the repo, next to
    this file. The VRM models are large binaries that do not belong in git; they
    live under ``KAI_AVATAR_DIR`` (default ``~/kai/avatar``) and are mounted
    separately. The models mount is registered first so ``/avatar/avatars/...``
    resolves there rather than to the (model-less) package directory.

    Best effort by design: a missing directory skips its mount instead of
    failing startup. A host with no models still serves the page, and the
    wardrobe shows its own "model not found" rather than taking the backend down.
    """
    # Persona packages' avatar.vrm and preview.png, under /avatar so the page's
    # cookie can load them like any other model. A route, not a mount: only
    # those two files, never persona.toml or the voice sample. Registered
    # before the /avatar mount, which would otherwise answer first.
    app.add_api_route(
        "/avatar/personas/{persona_id}/{name}",
        persona_routes.asset,
        methods=["GET", "HEAD"],
        include_in_schema=False,
    )
    models = (
        Path(os.environ.get("KAI_AVATAR_DIR", "~/kai/avatar")).expanduser() / "avatars"
    )
    if models.is_dir():
        # Pre-compressed transport + a week's max-age, so a large model is sent
        # small and only once per device. See _AvatarStaticFiles.
        app.mount(
            "/avatar/avatars",
            _AvatarStaticFiles(directory=models, max_age=7 * 24 * 60 * 60),
            name="avatar-models",
        )
    # Animation clips the owner drops in (`walk.fbx`, `sit.vrma`) with an
    # `index.json` naming which motion each is for. See avatar/body.js.
    clips = models.parent / "clips"
    if clips.is_dir():
        app.mount("/avatar/clips", StaticFiles(directory=clips), name="avatar-clips")
    environments = models.parent / "environments"
    if environments.is_dir():
        app.mount(
            "/avatar/environments",
            _RevalidatedStaticFiles(directory=environments),
            name="avatar-environments",
        )
    package = Path(__file__).parent / "avatar"
    if package.is_dir():
        app.mount(
            "/avatar",
            _RevalidatedStaticFiles(directory=package, html=True),
            name="avatar",
        )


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
    camera: CameraCapture | None = None,
    camera_monitor: CameraMonitor | None = None,
    speech: Speech | None = None,
    diary: Diary | None = None,
    voice: Voice | None = None,
) -> FastAPI:
    """Build the application.

    Both dependencies are injectable so tests can supply a fake brain and never
    touch a model. Nothing is constructed at import time.
    """
    resolved_config = config if config is not None else load_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.config = resolved_config
        # Module 23. Everything below is registered as it is built, so ownership
        # is decided once where the component appears, a failure partway tears
        # down what already exists, and shutdown is one call rather than ten.
        app.state.runtime = runtime = Runtime()
        app.state.recorder = runtime.own(
            "recorder", recorder, lambda: Recorder.from_config(resolved_config)
        )
        # The brain takes an observer callable, never the recorder itself:
        # `docs/architecture.md` forbids the brain importing anything that
        # records, for the same reason it must not import memory.
        app.state.brain = runtime.own(
            "brain",
            brain,
            lambda: Brain.from_config(
                resolved_config, observer=app.state.recorder.observe
            ),
            closer=None,
        )
        # Memory gets the brain's embedder, not the brain: it must not import
        # it. Exactly the arrangement already used for the summariser.
        built_brain: Brain = app.state.brain
        app.state.memory = runtime.own(
            "memory",
            memory,
            lambda: Memory.from_config(
                resolved_config,
                embedder=(
                    built_brain.embed if built_brain.supports_embedding() else None
                ),
                embed_model=built_brain.embed_model,
            ),
        )
        # Ephemeral by design: after a restart the honest answer is `idle`,
        # because nothing is listening and nothing is being said.
        app.state.device = runtime.hold(
            "device",
            Device(load_device_state(resolved_config.data_dir / "runtime-state.json")),
        )
        app.state.touches = Touches()
        # Track B: what Kai is showing beside the avatar. Ephemeral for the
        # same reason, and only its revision rides the device bus - the page
        # fetches the board when that number moves. Before the tool manager,
        # because `show` is a tool.
        device: Device = app.state.device
        app.state.canvas = runtime.hold(
            "canvas", Canvas(on_change=lambda revision: device.update(canvas=revision))
        )
        # Saved looks per outfit set, shared by every page that shows her.
        app.state.wardrobe_presets = WardrobePresets(
            resolved_config.data_dir / "wardrobe_presets.json"
        )
        app.state.governor = runtime.own(
            "governor", governor, lambda: Governor.from_config(resolved_config)
        )
        # Before the tool manager: a skill contributes tools, and they must go
        # into the same registry as the built-ins so they meet the same
        # permission gate, the same confirmation tokens and the same audit log.
        # A skill with its own execution path would be a second front door.
        # Before the tool manager: `describe_image` is only registered when
        # something can actually see, so vision has to exist by the time the
        # registry is assembled.
        # Before the tool manager, with vision and skills: `propose_plan` needs
        # somewhere to store a plan, and a tool cannot be registered after the
        # registry that offers it. The diary joins them for the same reason -
        # `read_diary` is registered only when there is a diary to read, so it
        # has to exist before the registry is assembled. It takes only the
        # config, so moving it earlier costs nothing.
        app.state.diary = runtime.own(
            "diary", diary, lambda: Diary.from_config(resolved_config)
        )
        app.state.planner = runtime.own(
            "planner", planner, lambda: Planner.from_config(resolved_config)
        )
        app.state.vision = runtime.own(
            "vision", vision, lambda: _build_vision(resolved_config), closer=None
        )
        app.state.camera = runtime.hold(
            "camera",
            camera if camera is not None else CameraCapture(resolved_config.camera),
        )
        app.state.camera_monitor = runtime.own(
            "camera-monitor",
            camera_monitor,
            lambda: CameraMonitor(
                resolved_config.camera,
                resolved_config.vision,
                resolved_config.nodes,
                app.state.camera,
                app.state.vision,
                control_path=resolved_config.data_dir / "camera-monitor-control.json",
            ),
        )
        app.state.camera_monitor.start()
        app.state.fleet = runtime.hold(
            "fleet-monitor", FleetMonitor(resolved_config, app.state.camera_monitor)
        )
        app.state.routine_briefings = runtime.hold("routine-briefings", BriefingBus())
        app.state.speech_interrupts = runtime.hold(
            "speech-interrupts", SpeechInterruptState()
        )
        app.state.skills = runtime.own(
            "skills", skills, lambda: Skills.from_config(resolved_config), closer=None
        )
        app.state.skills.load_enabled()
        app.state.tools = runtime.own(
            "tools",
            tools,
            lambda: build_manager(
                resolved_config,
                tools=(
                    *builtin_tools(resolved_config.tools),
                    *vision_tools(resolved_config.tools, app.state.vision),
                    # The drafter is resolved when the tool runs, not when it is
                    # built: the interface is composed after the registry
                    # because it needs the registry, so a tool that needs the
                    # interface has to reach it late.
                    *plan_tools(
                        app.state.planner,
                        lambda goal: app.state.interface.text(
                            PLAN_DRAFT_PROMPT + goal, kind=TaskKind.REASONING
                        ),
                    ),
                    # Kai's own diary. Read-only, and read by the one
                    # participant who could not reach it before.
                    *diary_tools(app.state.diary),
                    # And what was actually said. Memory is already built by
                    # this point - the interface needs it - so no reordering.
                    *conversation_tools(app.state.memory),
                    # And how Kai has been. The recorder is the first thing
                    # this lifespan builds, so there is nothing to reorder
                    # here either - only the same gap to close as the diary:
                    # every other participant could read Kai's checks.
                    *condition_tools(app.state.recorder),
                    # Module F: the card, the containers and the nodes, read
                    # only. The node registry is built after this, so it is
                    # reached when the tool runs.
                    *infra_tools(
                        resolved_config.brain.base_url,
                        lambda: getattr(app.state, "nodes", None),
                        resolved_config.brain.model,
                        lambda: app.state.camera_monitor.workload_snapshot(),
                        lambda: node_routes.compute(app.state.nodes, resolved_config),
                    ),
                    # The owner's own sites, GET only, named in KAI_SITES.
                    *site_tools(resolved_config.tools),
                    # Phase 6: Google Calendar and the owner's domains. Reads
                    # run; writes stop for confirmation; the destructive ones
                    # need KAI_TOOLS_DANGEROUS as well.
                    *calendar_tools(resolved_config.tools.calendar),
                    # The owner's mailboxes, read-only by Google's own scope.
                    *gmail_tools(resolved_config.tools.gmail),
                    *domain_tools(
                        resolved_config.tools.domains,
                        resolved_config.tools.cloudflare,
                    ),
                    # Track B: show a note, a timer or a shape, change the
                    # scene. Kai's own screen only, so READ.
                    *canvas_tools(app.state.canvas),
                    *app.state.skills.tools(),
                ),
                governor=app.state.governor,
            ),
            closer=None,
        )
        # Kai's current feeling. Brain state that the device renders, and
        # deliberately not persisted: a restart is a fresh start, and a mood
        # that survived one would be stranger than one that did not.
        # Written to the data directory since Phase 6: the owner asked for a
        # mood that fades on its own clock across sessions and restarts.
        app.state.mood = Mood(path=resolved_config.data_dir / "mood.json")
        if app.state.mood.current is not None:
            # The face she had when the service stopped, if it has not faded.
            app.state.device.update(emotion=app.state.mood.current)
        # Lines Kai started (`speak_up`), newest served at GET /device/said.
        app.state.said = Said()
        # Her voice by mood, from clips someone recorded (kai/speech/moods.py).
        app.state.mood_clips = MoodClips(
            resolved_config.voice.mood_clips_dir,
            resolved_config.voice.sovits_mood_root,
        )
        app.state.personality = runtime.own(
            "personality",
            personality,
            lambda: Personality.from_config(resolved_config),
            closer=None,
        )
        app.state.runs = runtime.own(
            "runs", runs, lambda: Runs.from_config(resolved_config)
        )
        app.state.nodes = runtime.own(
            "nodes", nodes, lambda: Registry.from_config(resolved_config), closer=None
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
        app.state.selector = Selector(
            app.state.router,
            app.state.brains,
            reserved=frozenset(
                {resolved_config.brain.adult_model, resolved_config.brain.adult_judge}
                - {"", resolved_config.brain.model}
            ),
        )
        app.state.adult = (
            adult.Mode(
                resolved_config.brain.adult_model,
                app.state.brains,
                judge=resolved_config.brain.adult_judge,
            )
            if resolved_config.brain.adult_model
            else None
        )
        if app.state.adult is not None:
            app.state.brains.sampling[resolved_config.brain.adult_model] = (
                adult.sampling(
                    resolved_config.brain.generation,
                    temperature=resolved_config.brain.adult_temperature,
                    repeat_penalty=resolved_config.brain.adult_repeat_penalty,
                )
            )
        app.state.speech = runtime.own(
            "speech", speech, lambda: Speech.from_config(resolved_config), closer=None
        )
        # The speaking half. Not part of the interface: Kai's words are decided
        # before this is involved, and the page asks for them to be spoken one
        # sentence at a time through `/speech/say`.
        app.state.voice = runtime.own(
            "voice", voice, lambda: Voice.from_config(resolved_config), closer=None
        )
        # Persona packages. After the voice, the personality and the device,
        # because a switch changes all three - and applied now, so a restart
        # comes back as whoever was speaking.
        app.state.persona = PersonaService(
            Personas(
                resolved_config.personality.personas_dir or Path("/nonexistent"),
                resolved_config.personality.active_file
                or resolved_config.data_dir / "active_persona",
            ),
            app.state.personality,
            app.state.voice,
            app.state.device,
            app.state.memory,
            resolved_config.personality.sovits_personas_root,
            canvas=app.state.canvas,
        )
        try:
            app.state.persona.apply()
        except Exception:  # noqa: BLE001 - a broken package must not stop Kai
            log.exception("could not apply the active persona; Kai is herself")
        # Module 24. The one door: everything that asks Kai something comes
        # through here, so there is one copy of assemble-route-run and one
        # answer to "which model, and why". Built after speech and vision
        # because audio and images are ways in, not separate endpoints.
        app.state.interface = runtime.hold(
            "interface",
            Interface(
                app.state.selector,
                tools=app.state.tools,
                speech=app.state.speech,
                vision=app.state.vision,
            ),
        )
        app.state.knowledge = runtime.own(
            "knowledge", knowledge, lambda: Knowledge.from_config(resolved_config)
        )
        # After the governor: the stop switch has to refuse ingestion, not
        # only execution. A halt that keeps filling the queue is a pause.
        app.state.events = runtime.own(
            "events",
            events,
            lambda: Events.from_config(resolved_config, governor=app.state.governor),
        )
        # After the governor, before the scheduler: the stop switch has to
        # silence Kai as well as stop it, and the scheduler's context needs
        # something for the `notify` action to reach.
        app.state.outbound = runtime.own(
            "outbound",
            outbound,
            lambda: Outbound.from_config(resolved_config, governor=app.state.governor),
        )
        app.state.tasks = runtime.own(
            "tasks", tasks, lambda: Tasks.from_config(resolved_config)
        )
        app.state.consolidation_status = runtime.hold(
            "consolidation-status", ConsolidationStatus()
        )
        app.state.manual_memory_dump_lock = threading.Lock()
        app.state.manual_memory_dump_pending = False
        # Built after everything it might reach, because its context is a
        # snapshot of the assembled parts - and registered last for the same
        # reason, so it is the first thing stopped. A tick in flight against a
        # store that has already closed is the failure that surfaces as
        # `Cannot operate on a closed database`, from a daemon thread, sometimes.
        scheduler = Scheduler(
            app.state.tasks,
            ActionRegistry(BUILTIN_ACTIONS | app.state.skills.actions()),
            build_context(app.state),
            governor=app.state.governor,
        )
        wanted = resolved_config.tasks.enabled
        app.state.scheduler = runtime.hold(
            "scheduler",
            scheduler,
            close=scheduler.shutdown,
            # A thread can die without anybody finding out. That is the state
            # `/health` exists to make visible, and the only reason a component
            # needs a check at all.
            check=(lambda: scheduler.alive) if wanted else None,
        )
        if wanted:
            app.state.scheduler.start()
        else:
            log.info("scheduled tasks are disabled; nothing will run on its own")

        routine_agent = DailyRoutineAgent(app.state.fleet, app.state.routine_briefings)
        app.state.routine_agent = runtime.hold(
            "daily-routine-agent",
            routine_agent,
            close=routine_agent.close,
            check=lambda: routine_agent.alive,
        )
        routine_agent.start()

        # Her voice falling back to Piper, and coming back, are events: recorded
        # like anything else Kai is told, and able to wake a task that listens
        # for `voice.degraded`. Refused unless KAI_EVENT_PRODUCERS names
        # `kai-voice`, like any producer - which costs a log line, not a turn.
        def _voice_changed(state: VoiceState) -> None:
            body = (
                f"Kai's voice fell back to {state.engine}: {state.reason}"
                if state.degraded
                else f"Kai's voice is back on {state.engine}."
            )
            try:
                app.state.events.receive(
                    producer=VOICE_EVENT_PRODUCER,
                    kind="voice.degraded" if state.degraded else "voice.recovered",
                    body=body,
                    fire=app.state.scheduler.fire,
                )
            except KaiError as exc:
                log.info("voice change not recorded as an event: %s", exc)

        app.state.voice.observe(_voice_changed)
        # Wire Kai's own health checks to its own scheduler. Both have
        # existed since Modules 17 and 20 and were never introduced,
        # which is how the model server stayed down for a day.
        ensure_self_check(app.state.tasks, resolved_config.self_check.every_minutes)
        # Module E: finished conversations are distilled during the day, when
        # Kai is quiet, not only by the nightly pass.
        ensure_consolidation(
            app.state.tasks, resolved_config.memory.consolidate_every_minutes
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
                interface=app.state.interface,
                # What Kai keeps becomes what Kai knows. The graph was wired
                # into every turn and had nothing in it because nothing called
                # `learn` - see nightly.LEARNABLE for which memories qualify.
                knowledge=app.state.knowledge,
            )
            if brain is None
            else None
        )
        if app.state.diary_stop is not None:
            stop_nightly = app.state.diary_stop
            runtime.hold("nightly", stop_nightly, close=stop_nightly.shutdown)

        def shutdown_and_persist() -> None:
            """Stop writers first, then persist device controls and SQLite WAL."""
            scheduler.shutdown(timeout=8.0)
            if app.state.diary_stop is not None:
                app.state.diary_stop.shutdown(timeout=7.0)
            run_lock = getattr(app.state.consolidation_status, "_run_lock", None)
            settled = True
            if run_lock is not None:
                settled = run_lock.acquire(timeout=8.0)
                if settled:
                    run_lock.release()
                else:
                    log.warning("memory consolidation did not settle before shutdown")
            try:
                last = app.state.memory.last_activity()
                save_runtime_state(
                    resolved_config.data_dir / "runtime-state.json",
                    app.state.device.state,
                    app.state.consolidation_status.snapshot(),
                    last_activity=last.isoformat() if last is not None else None,
                )
            except Exception:
                log.exception("could not save runtime state during shutdown")
            try:
                checkpoint = app.state.memory.checkpoint()
                if checkpoint[0]:
                    log.warning("SQLite checkpoint left %d busy page(s)", checkpoint[0])
            except Exception:
                log.exception("could not checkpoint memory database during shutdown")

        # Runtime closes in reverse registration order: this coordinator runs
        # before databases and other stores are closed, including on startup
        # failures after it has been registered.
        runtime.hold("shutdown-persistence", object(), close=shutdown_and_persist)
        yield
        log.info("backend shutting down")
        # Reverse registration order, every teardown attempted even if one
        # raises, and nothing closed that the caller handed in - all three of
        # those live in `runtime.stop()` rather than being re-stated here.
        failures = runtime.stop()
        if failures:
            # Reported, not swallowed. A shutdown where three stores would not
            # close and nothing said so is how a corrupt database gets found a
            # week later by somebody else.
            log.error(
                "%d component(s) failed to close: %s",
                len(failures),
                ", ".join(f"{name} ({exc})" for name, exc in failures),
            )

    app = FastAPI(
        title="Kai",
        description=DESCRIPTION,
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    @app.middleware("http")
    async def interrupt_voice_on_new_turn(request, call_next):
        if request.method == "POST" and request.url.path in {
            "/chat",
            "/chat/stream",
            "/chat/voice",
            "/chat/image",
            "/chat/deep-think",
        }:
            voice_engine = getattr(request.app.state, "voice", None)
            interrupt = getattr(voice_engine, "interrupt", None)
            if callable(interrupt):
                interrupt()
            interrupt_bus = getattr(request.app.state, "speech_interrupts", None)
            if interrupt_bus is not None:
                interrupt_bus.cancel()
        return await call_next(request)

    install_auth(app, resolved_config.backend)
    install_habit_sync(app, resolved_config)
    install_handlers(app)
    app.include_router(system.router)
    app.include_router(chat.router)
    app.include_router(deep_think_routes.router)
    app.include_router(memory_routes.router)
    app.include_router(diary_routes.router)
    app.include_router(login_routes.router)
    app.include_router(tool_routes.router)
    app.include_router(personality_routes.router)
    app.include_router(persona_routes.router)
    app.include_router(plan_routes.router)
    app.include_router(run_routes.router)
    app.include_router(node_routes.router)
    app.include_router(route_routes.router)
    app.include_router(governance_routes.router)
    app.include_router(observability_routes.router)
    app.include_router(task_routes.router)
    app.include_router(followup_routes.router)
    app.include_router(skill_routes.router)
    app.include_router(knowledge_routes.router)
    app.include_router(event_routes.router)
    app.include_router(outbound_routes.router)
    app.include_router(vision_routes.router)
    app.include_router(speech_routes.router)
    app.include_router(companion_routes.router)
    app.include_router(device_routes.router)
    app.include_router(canvas_routes.router)
    app.include_router(wardrobe_routes.router)
    app.include_router(console_routes.router)
    app.include_router(pending.router)
    # After the routers, so no static file can shadow an endpoint. The mounts are
    # guarded by auth like everything else - see auth.py, which lets the cookie
    # read /avatar/ on the same footing as /companion.
    _mount_avatar(app)
    return app
