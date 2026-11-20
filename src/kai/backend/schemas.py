"""Request and response shapes.

Declared as Pydantic models so FastAPI validates input and generates the OpenAPI
document from the same definitions. That is the whole reason the dependency
earns its place: no hand-written validation, and docs that cannot drift from the
code.

These are *transport* types. They are deliberately separate from
`kai.brain.messages`, so changing the wire format never forces a change inside
the brain, and vice versa.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from kai.router.models import Priority, TaskKind

Role = Literal["system", "user", "assistant"]


class Turn(BaseModel):
    """One prior message supplied by the caller."""

    role: Role
    content: Annotated[str, Field(min_length=1, max_length=100_000)]


class ChatRequest(BaseModel):
    prompt: Annotated[str, Field(min_length=1, max_length=100_000)]
    system: Annotated[str | None, Field(default=None, max_length=100_000)]
    history: Annotated[list[Turn], Field(default_factory=list, max_length=200)]

    conversation_id: int | None = None
    """When set, history comes from memory and both turns are recorded there.
    The client then holds no conversation state at all."""
    device_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    presence_hint: Literal["present", "absent", "unknown"] = "unknown"
    presence_source: Literal["manual", "camera", "unknown"] = "unknown"
    activity_hint: Literal[
        "gaming", "editing", "studying", "call", "busy", "unknown"
    ] = "unknown"
    recall: bool = True
    """Whether to put relevant long-term memories in front of the model."""

    use_tools: bool = False
    adult: bool = False
    """The owner's uncensored mode, for this turn (`POST /chat/stream` only).
    Ignored unless the host sets `KAI_BRAIN_ADULT_MODEL`; the hard limits are
    checked before the uncensored model sees the message."""
    """Let the model request read-only tools before answering. Opt-in, and
    ignored entirely when the tool system is disabled."""

    priority: Literal["latency", "quality"] = "latency"
    """Whether you are waiting for this.

    `latency` is the default and answers from the nearest capable model.
    `quality` says nobody is waiting, which is the only thing that lets the work
    go to a better model on another machine - see `docs/network.md` for what
    that costs, which today is a 90 ms relay to a machine that is usually
    asleep. Never inferred from what you wrote; you are the one who knows."""

    model_config = {
        "json_schema_extra": {
            "examples": [{"prompt": "what is a mini PC?", "history": []}]
        }
    }


class StreamChatRequest(ChatRequest):
    """Streaming-only options for an explicit one-frame camera turn."""

    look_once: bool = False
    """Capture one camera frame for this explicit chat turn; never enable monitoring."""


class ChatResponse(BaseModel):
    text: str
    model: str
    provider: str
    conversation_id: int | None = None
    recalled: int = 0
    """How many long-term memories were supplied as context."""
    memory_context: list[dict[str, object]] = []
    """Saved records available to this turn; inclusion does not prove use."""
    tools_used: list[dict[str, object]] = []
    """Read-only tools that ran, with their output."""
    pending_tool: dict[str, object] | None = None
    """A tool the model asked for that needs your approval. Nothing ran."""
    stopped: str | None = None
    tokens: int | None = None
    duration_s: float | None = None
    tokens_per_second: float | None = None

    heard: dict[str, object] | None = None
    persona: PersonaSwap | None = None
    """Set when the message was a request to switch persona. `text` is then the
    new persona's greeting and `conversation_id` the fresh conversation."""
    """What Kai heard, when the turn arrived as audio.

    Not a convenience. A mis-heard word produces a confident answer to a
    question nobody asked, and without this a person cannot tell whether Kai
    misunderstood them or is simply wrong - one is fixed by repeating yourself
    and the other is not."""

    degraded: list[str] = []
    """What Kai could not reach this turn, and answered without.

    Empty is the healthy answer. A name here means that source was unavailable -
    memory, knowledge, unfinished work, inbound events, the conversation
    history, or recording the exchange - and the reply was produced without it.
    Reported rather than silent: an answer quietly missing its memory looks
    exactly like an answer from a system with nothing to remember."""

    saw: dict[str, object] | None = None
    """What Kai saw, when the turn came with an image.

    The same reason `heard` exists. A model that misread a screenshot and
    answered confidently is indistinguishable from one that read it correctly
    and is wrong, unless you can see what it thought it was looking at."""

    proposed_plan: dict[str, object] | None = None
    """A plan Kai drafted for a request that needs several steps, and did not
    start. Plan id, goal and steps, so a client can show them and offer to run
    it - starting it is `POST /runs`, by a person. Nothing has happened."""

    route: dict[str, object] | None = None
    """Which model answered and why that one - node, model, reason, and whether
    it was a fallback.

    Module 12 built `reason` for the question "why did it use the small model".
    That question is asked of a reply, not of a routing endpoint, so the answer
    has to arrive with the reply."""


class ModuleStatus(BaseModel):
    name: str
    implemented: bool
    spec: str


VoiceEngine = Literal["sovits", "piper", "unavailable"]


class VoiceHealth(BaseModel):
    """Which engine is speaking, and whether it is the one configured."""

    engine: VoiceEngine
    degraded: bool
    """The configured engine is failing; the fallback is speaking."""
    reason: str | None = None
    realtime_factor: float | None = None
    """Seconds of audio per second of work, as the last `voice-keeps-up`
    check measured it. None until that check has run."""
    since: datetime | None = None


class PersonaSummary(BaseModel):
    """One package, as the wardrobe shows it."""

    id: str
    display_name: str
    description: str = ""
    preview_url: str | None = None
    avatar_url: str | None = None
    default_language: str | None = None
    greeting: str = ""
    builtin: bool = False


class PersonaList(BaseModel):
    active: str
    personas: list[PersonaSummary]
    broken: dict[str, str] = {}
    """Packages that failed to load, and why - so a typo is visible."""


class PersonaActivateRequest(BaseModel):
    persona_id: str | None = None


class PersonaSwap(BaseModel):
    """A switch that happened: who is speaking now, and where to continue."""

    persona_id: str
    display_name: str
    greeting: str
    conversation_id: int
    """The fresh conversation the switch opened. Send the next turn here."""
    avatar_url: str | None = None
    language: str | None = None


class StatusResponse(BaseModel):
    version: str
    environment: str
    brain_provider: str
    brain_model: str
    brain_available: bool
    brain_streaming: bool
    memories: int
    stopped: bool = False
    """Whether the emergency stop is engaged. First thing worth knowing."""

    checks_failing: int = 0
    """Behavioural checks currently failing. The second thing worth knowing:
    Kai can be running perfectly and still be useless if the model went away."""

    calls_last_minute: int = 0
    nodes: int = 0
    nodes_present: int = 0
    tools_enabled: bool
    personality: str
    active_plans: int
    speech_backend: str
    speech_available: bool
    voice_backend: str = "unavailable"
    voice_available: bool = False
    adult_available: bool = False
    """Whether this host offers the uncensored mode. The home page shows its
    switch only when it does."""
    voice_health: VoiceHealth | None = None
    """None for a synthesizer this schema has no name for."""
    """Whether Kai can speak. The home page reads this to decide whether to
    offer her voice at all, rather than offering one that returns 501."""

    modules: list[ModuleStatus]


class HealthResponse(BaseModel):
    checks_state: Literal[
        "unknown", "passing", "failing", "skipped", "stale", "unavailable"
    ] = "unknown"
    """Evidence state, separate from liveness. Skipped is never a pass."""
    checks_skipped: int = 0
    checks_last_run: datetime | None = None
    checks_error: str | None = None

    status: Literal["ok", "degraded"]
    """`degraded` means a component the runtime holds is not working.

    It used to be `Literal["ok"]` - a type that admitted one value, returned
    without consulting anything, so a supervisor polling this learned only that
    HTTP was answering. A green light wired to nothing is worse than no light,
    because it is believed."""

    version: str
    failing: list[str] = []
    """Which runtime components are not working - the background threads,
    mostly, which can die without anybody finding out."""

    checks_failing: list[str] = []
    """Which behavioural checks last came back failing.

    A separate list because it answers a separate question. A component can be
    perfectly alive with nothing to run against: during the eGPU outage of
    2026-09-12 every thread was healthy and Kai could not answer anything for
    thirty hours, while this endpoint said `ok` throughout. Both lists feed
    `status`, so a supervisor watching only that flips either way."""

    failing_since: datetime | None = None
    """When the oldest current failure started.

    The datum that turns a red light into a diagnosis: something is wrong says
    little, and *wrong since yesterday morning* says the reboot did it."""

    stale: str | None = None
    """Set when the self-checks have themselves stopped running.

    A check that has not run is not a check that passed, and frozen results
    would report yesterday's health forever - so the watcher is watched."""


class MemoryRecord(BaseModel):
    id: int
    persona_id: str | None = None
    """`null` is shared. An id is one persona's own preference."""
    kind: str
    content: str
    subject: str | None = None
    importance: int
    source: str | None = None
    created_at: str
    updated_at: str
    confirmed_at: str | None = None
    """When a person agreed this may act, or `null` if Kai inferred it and
    nobody has.

    Only preferences are gated on it, and without it over HTTP a client could
    not tell a preference that shapes every reply from one that is merely
    stored - including `/memory/observed`, whose entire purpose is to list the
    unconfirmed ones. The field existed in the domain, was tested, gated
    behaviour, and was invisible to every caller."""

    evidence: int = 1
    """How many distinct sources arrived at this memory.

    One means observed once. It climbs when something already remembered is
    arrived at again from somewhere new, and does not climb when the same
    conversation is distilled twice - it counts sources, not occasions. This is
    the "repeated evidence" rung of `specs/phase-4.md` §4, and it is here
    rather than only in the database because the promotion threshold is a
    number a person is asked to act on."""


class Candidate(BaseModel):
    """A confirmed preference observed often enough to be worth becoming part
    of who Kai is."""

    memory: MemoryRecord
    sources: list[str]
    """Which distinct occasions produced it. The count on its own is a number a
    person has to trust; this is what makes it checkable."""


class PromoteTraitRequest(BaseModel):
    """Turn a repeatedly observed preference into a trait.

    The adjective is supplied by a person, not derived. A preference is a
    sentence ("prefers concise technical explanations") and a trait is an
    adjective ("concise"); going from one to the other is a judgement, and
    `memory` is forbidden from containing AI reasoning while `personality` is
    forbidden from importing memory. So it is asked for.
    """

    memory_id: int
    trait: Annotated[str, Field(min_length=1, max_length=60)]
    strength: Annotated[float, Field(ge=0.0, le=1.0)] = 0.7


class StoreMemoryRequest(BaseModel):
    content: Annotated[str, Field(min_length=3, max_length=10_000)]
    kind: Literal["fact", "preference", "project", "decision", "summary"] = "fact"
    subject: Annotated[str | None, Field(default=None, max_length=200)]
    importance: Annotated[int, Field(default=1, ge=1, le=5)]
    persona_id: Annotated[
        str | None,
        Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{0,31}$"),
    ]
    """Keep a preference for one persona only. Ignored for other kinds, which
    are about the user and always shared."""


class CorrectMemoryRequest(BaseModel):
    content: Annotated[str, Field(min_length=3, max_length=10_000)]


class SearchMemoryRequest(BaseModel):
    query: Annotated[str, Field(min_length=1, max_length=1_000)]
    kind: Literal["fact", "preference", "project", "decision", "summary"] | None = None
    limit: Annotated[int, Field(default=10, ge=1, le=100)]


class ConversationResponse(BaseModel):
    id: int
    title: str | None = None
    started_at: str
    turn_count: int


class AddTurnRequest(BaseModel):
    role: Role
    content: Annotated[str, Field(min_length=1, max_length=100_000)]


class TurnResponse(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    created_at: str
    device_id: str | None = None


class SummariseRequest(BaseModel):
    conversation_id: int
    subject: Annotated[str | None, Field(default=None, max_length=200)]


class ToolParameter(BaseModel):
    name: str
    description: str
    required: bool
    type: str


class ToolDescription(BaseModel):
    name: str
    description: str
    permission: Literal["read", "write", "dangerous"]
    parameters: list[ToolParameter]


class ExecuteToolRequest(BaseModel):
    tool: Annotated[str, Field(min_length=1, max_length=100)]
    arguments: dict[str, object] = {}
    confirmation: str | None = None
    """A token from a previous 409. Absent for read-only tools."""


class ToolResult(BaseModel):
    tool: str
    ok: bool
    output: str
    data: dict[str, object] = {}


class CritiqueFinding(BaseModel):
    """One thing Kai noticed about how it has been functioning.

    A finding, never an action. `specs/phase-4.md` §14 is explicit that this
    stage generates findings and changes nothing, so there is nothing here to
    approve, dismiss or acknowledge - and adding one would be the first step of
    the thing that section forbids.
    """

    concern: str
    """A stable slug, so a reader can tell two findings apart without parsing
    English."""

    subject: str
    severity: Literal["serious", "worth-looking", "noted"]
    """Ordering only. Nothing branches on it."""

    summary: str
    evidence: str
    """The numbers behind it. A finding a person cannot check is a finding a
    person has to trust."""

    detail: str = ""
    """What the check last said when it was not passing, verbatim.

    The counting told us *that* something is wrong and threw away *what*.
    "every registered node is offline" is where to look; "62 failures" is only
    a reason to."""


class Recommendation(BaseModel):
    """One thing Kai would suggest considering, and the measurement behind it.

    `specs/phase-4.md` §16 puts this at `recommend -> explain` and stops it
    there: there is no approve, no apply, and no id to act on. It is prose for a
    person, and `because` travels with it so the advice can never be read
    without the measurement that produced it.
    """

    concern: str
    subject: str
    recommendation: str
    because: str


class PersonalityProfile(BaseModel):
    """The three persisted layers, flat, as `personality.toml` holds them.

    Grouped in `PersonalityResponse.layers` rather than nested here, because a
    `PUT` replaces the whole profile and nesting would make the body harder to
    write by hand for no gain.
    """

    # -- identity ------------------------------------------------------------
    name: Annotated[str, Field(min_length=1, max_length=60)] = "Kai"
    role: Annotated[str, Field(min_length=1, max_length=200)] = (
        "a local-first personal assistant"
    )
    purpose: Annotated[str, Field(default="", max_length=500)]
    values: Annotated[list[str], Field(default_factory=list, max_length=8)]
    relationship: Annotated[str, Field(default="", max_length=500)]

    # -- character -----------------------------------------------------------
    traits: Annotated[
        dict[str, Annotated[float, Field(ge=0.0, le=1.0)]] | list[str],
        Field(default_factory=dict, max_length=12),
    ]
    """A mapping of adjective to strength, or the bare list that shipped before
    strengths existed - which still parses, at the default strength, so a
    client written against v1.0 is not broken by this."""

    # -- conduct -------------------------------------------------------------
    formality: Literal["casual", "neutral", "formal"] = "neutral"
    humour: Literal["none", "dry", "playful"] = "dry"
    verbosity: Literal["terse", "balanced", "detailed"] = "balanced"
    proactivity: Literal["quiet", "responsive", "forthcoming"] = "responsive"
    challenge: Literal["defer", "candid", "insistent"] = "candid"
    languages: Annotated[list[str], Field(default_factory=list, max_length=6)]
    # 8000: the owner's voice rules alone ran to 3.9k (2026-09-29), and past
    # the cap GET /personality failed its own response model with a 500.
    custom_instructions: Annotated[str, Field(default="", max_length=8_000)]


class PersonalityResponse(BaseModel):
    profile: PersonalityProfile
    system_prompt: str
    """What the model actually receives. Shown so the effect of a change is
    visible rather than guessed at."""
    layers: dict[str, dict[str, object]] = {}
    """The same fields, grouped as identity / character / conduct.

    Served rather than merely documented, because `specs/phase-4.md` turns on
    the four layers being distinct, and a distinction no caller can see is one
    that quietly stops being true. `dynamic` is here too and is never in
    `profile`: it is not persisted."""
    changed_by: dict[str, str] = {}
    """Who may change each layer. The contract the growth ladder is written
    against, alongside the thing it constrains."""
    acting_traits: list[str] = []
    """The traits actually rendered into the prompt, as rendered.

    A trait below the faint threshold is stored and served and does not act,
    and the difference between "kept" and "acting" is invisible from `traits`
    alone - which is exactly the shape of bug this project keeps finding."""
    path: str | None = None


class PlanStep(BaseModel):
    id: int
    position: int
    description: str
    status: Literal["pending", "done", "skipped", "blocked"]
    notes: str | None = None


class PlanResponse(BaseModel):
    id: int
    goal: str
    status: Literal["active", "done", "abandoned"]
    steps: list[PlanStep]
    done: int
    total: int
    next_step: str | None = None
    summary: str


class CreatePlanRequest(BaseModel):
    goal: Annotated[str, Field(min_length=5, max_length=2_000)]
    steps: Annotated[list[str], Field(default_factory=list, max_length=20)]
    """Supply steps to create a plan directly. Leave empty and the model
    drafts them."""


class UpdateStepRequest(BaseModel):
    status: Literal["pending", "done", "skipped", "blocked"]
    notes: Annotated[str | None, Field(default=None, max_length=2_000)]


class AddStepRequest(BaseModel):
    description: Annotated[str, Field(min_length=1, max_length=500)]


class UpdatePlanRequest(BaseModel):
    status: Literal["active", "done", "abandoned"]


class TranscriptResponse(BaseModel):
    text: str
    language: str | None = None
    duration_s: float | None = None
    latency_s: float | None = None
    speedup: float | None = None
    """Times faster than realtime. Below 1.0 means transcription is slower
    than the speech was, which will feel bad on a live device."""


class SayRequest(BaseModel):
    text: str = Field(min_length=1)
    """A sentence or two. The length limit is enforced by `Voice.say`, so the
    one number lives in one place."""


class DiaryEntry(BaseModel):
    """One day, as Kai told it.

    `model` and `personality_hash` travel with the text on purpose: an entry is
    only interpretable next to the version of Kai that wrote it."""

    id: int
    date: str
    title: str | None = None
    body: str
    mood: str | None = None
    model: str
    personality_hash: str
    created_at: str
    words: int


class WriteDiaryRequest(BaseModel):
    """Write one day now. Omit the date for the day that just finished."""

    date: Annotated[str | None, Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")]


class ErrorResponse(BaseModel):
    """Every failure the API produces has this shape."""

    error: str
    detail: str
    hint: str | None = None


class Gaze(BaseModel):
    """Where the device is looking, in radians."""

    yaw: float
    pitch: float


class DeviceStateResponse(BaseModel):
    """What the device is doing right now."""

    activity: str
    emotion: str
    audio_output_enabled: bool = True
    audio_input_enabled: bool = True
    display_dimming_percent: int = 100
    audio_output_volume_percent: int = 100
    display_power_on: bool = True
    expression: str = "neutral"
    """What the face is doing this instant, as a VRM expression preset.

    Derived from the emotion and the activity, never posted. An emotion changes
    slowly; an expression changes with what Kai is busy with, and a renderer
    given only the first cannot tell neutral-while-idle from
    neutral-while-thinking."""

    attention: str = "ahead"
    """Where Kai is looking, named. `gaze` is the same thing in radians, and
    both are carried because they are for different readers."""

    gaze: Gaze
    persona: str = "kai"
    canvas: int = 0
    """The board's revision. A change means `GET /canvas` has something new."""

    said: int = 0
    motion: str = "stand"
    """What her body was last asked to do: stand, walk, sit, closer, back."""
    moved: int = 0
    """Bumped on every motion asked for, so the page can tell a repeat."""
    """The newest unprompted line's id. A change means `GET /device/said`
    has something new."""

    revision: int
    """Bumped on every accepted change, so a client that reconnects can tell
    whether it missed anything."""


class CanvasItemView(BaseModel):
    """One thing on the board, as a page draws it."""

    id: int
    kind: str
    slot: str
    title: str
    lines: list[str] = Field(default_factory=list)
    shape: str | None = None
    color: str | None = None
    expires_in_s: float
    """Seconds until it leaves the board. Relative, because the phone's clock
    and Venus's disagree and a timer must not inherit the difference."""

    remaining_s: float | None = None
    """A timer's time left, when it is a timer."""
    total_s: float | None = None
    """A timer's whole length, for its progress bar."""


class CanvasView(BaseModel):
    """The whole board: the scene and up to three things on it."""

    scene: str
    revision: int
    items: list[CanvasItemView]


class CanvasShow(BaseModel):
    """Put something on the board - the same thing the `show` tool does."""

    kind: str = Field(description="note, timer or shape")
    title: str = ""
    lines: list[str] | str = Field(default_factory=list)
    slot: str | None = Field(default=None, description="left, right or top")
    minutes: float | None = Field(default=None, gt=0, description="A timer's length")
    shape: str | None = None
    color: str | None = None


class CanvasScene(BaseModel):
    scene: str = Field(
        description="plain, room, night, sunset, sakura, seaside, library or auto"
    )


class DeviceUpdate(BaseModel):
    """A partial change to the device state.

    Every field is optional because the writers are partial: the face tracker
    reports gaze and knows nothing about emotion, the voice loop reports that it
    started listening and knows nothing about gaze. `None` means "leave this
    alone" rather than "clear it" - there is no such thing as looking nowhere.

    Extra fields are **refused** rather than ignored. `expression` is the one
    that will be tried, because it is in every response and looks writable, and
    silently dropping it would leave a caller believing it had set a face it had
    not - which is how two components end up disagreeing about one device, the
    failure this whole bus exists to prevent.
    """

    model_config = ConfigDict(extra="forbid")

    activity: str | None = None
    emotion: str | None = None
    audio_output_enabled: bool | None = None
    audio_input_enabled: bool | None = None
    display_dimming_percent: Annotated[int | None, Field(default=None, ge=0, le=100)]
    audio_output_volume_percent: Annotated[
        int | None, Field(default=None, ge=0, le=100)
    ]
    display_power_on: bool | None = None
    attention: str | None = None
    """Where to look, named. Sets the gaze through the controller, so a caller
    says "the user" rather than writing a renderer's radians.

    There is no `expression` here on purpose: it is derived, and a writer that
    could set it directly would be a second opinion about the same face."""

    yaw: Annotated[float | None, Field(default=None, ge=-3.15, le=3.15)]
    pitch: Annotated[float | None, Field(default=None, ge=-3.15, le=3.15)]
    """Raw angles, still writable and still winning over `attention` in the
    same request. A tracker is reporting a measurement; the controller is
    reasoning about where something probably is."""


class StartRunRequest(BaseModel):
    """A goal to plan and work through."""

    goal: Annotated[str, Field(min_length=5, max_length=500)]
    advance: bool = True
    """Work the plan immediately. Set false to see the steps before anything
    runs - the plan is drafted either way, and drafting changes nothing."""


class ApproveRunRequest(BaseModel):
    """Which of a run's queued writes may go ahead.

    Anything queued and not listed here is rejected. There is no "decide later":
    a batch is answered once, in full, which is the property that makes one
    question stand in for fourteen.
    """

    approved: list[int] = Field(default_factory=list)


class RunProposal(BaseModel):
    """A write the run wants to make. Nothing here has happened."""

    id: int
    tool: str
    arguments: dict[str, Any]
    permission: str
    summary: str
    state: str
    detail: str | None = None
    target: str | None = None
    """What it would change, when the tool declares which argument names it."""

    conflicts_with: list[int] = Field(default_factory=list)
    """Other queued proposals aimed at the same thing.

    Approving several of these runs all of them in order and the last wins.
    Listed rather than resolved, because a person deciding needs to know the
    model changed its mind - and only they can say whether that was intended.
    """


class RunStep(BaseModel):
    """What one step of the plan produced."""

    position: int
    description: str
    answer: str
    tools_used: list[str]
    stopped: str | None = None


class RunResponse(BaseModel):
    id: int
    goal: str
    plan_id: int
    status: str
    trace: str = ""
    """Ask /observability/traces/{trace} for everything this run did."""

    stopped: str | None = None
    steps: list[RunStep]
    proposals: list[RunProposal]
    awaiting: int
    """How many writes are still waiting on a decision."""

    conflicts: list[list[int]] = Field(default_factory=list)
    """Groups of queued writes aimed at the same thing, oldest first."""


class NodeModel(BaseModel):
    """A model a node reported serving."""

    name: str
    capabilities: list[str] = Field(default_factory=list)
    """What the node said it can do. Empty means it did not say, which is not
    the same as cannot."""

    context_tokens: int | None = None
    loaded: bool | None = None
    """Whether it is resident. `None` when the runtime did not say - which the
    router ranks between loaded and cold rather than guessing either way."""

    vram_bytes: int | None = None
    """How much VRAM it is holding now, when the runtime reported it.

    Exposed because Module 12 sorts on it: a cold model on a node holding 10.4 GB
    is a worse destination than the same model on an idle one, and a number the
    router acts on that no caller can see is a decision nobody can check.
    """


class NodeResponse(BaseModel):
    """A machine Kai could use, and how present it was when last probed."""

    name: str
    base_url: str
    runtime: str
    role: str
    status: str
    latency_ms: float | None = None
    last_seen: datetime | None = None
    """When it last *answered*, not when it was last probed."""

    error: str | None = None
    models: list[NodeModel] = Field(default_factory=list)


class RouteRequest(BaseModel):
    """A task described in the terms the router decides on."""

    kind: TaskKind = TaskKind.CHAT
    priority: Priority = Priority.LATENCY
    needs_tools: bool = False
    context_tokens: int | None = Field(default=None, ge=1)
    model: str | None = None
    """Pin a model. The router still checks it is really there."""


class RouteChoice(BaseModel):
    """One destination, and why it was chosen."""

    node: str
    model: str
    runtime: str
    latency_ms: float | None = None
    reason: str


class RouteResponse(BaseModel):
    """Where a task would go. Nothing has been sent."""

    chosen: RouteChoice | None = None
    """`null` when nothing present can serve the task. That is an answer."""

    alternatives: list[RouteChoice] = Field(default_factory=list)
    """Failover order, best first, excluding the chosen one."""


class StopRequest(BaseModel):
    """Why Kai is being halted, and by whom. Both go in the audit log."""

    reason: str = ""
    by: str = "user"


class StopState(BaseModel):
    active: bool
    reason: str | None = None
    at: datetime | None = None
    by: str | None = None


class GovernanceStatus(BaseModel):
    """The ceilings, and how close to them Kai currently is."""

    stop: StopState
    timeout_seconds: float
    per_minute: int
    per_minute_per_tool: int
    calls_last_minute: int


class AuditEvent(BaseModel):
    """One thing Kai did, or was stopped from doing."""

    id: int
    at: datetime
    tool: str
    permission: str
    outcome: str
    ok: bool | None = None
    reason: str | None = None
    duration_ms: float | None = None
    arguments: str


class GenerationRecord(BaseModel):
    """One call to a model, and what it cost."""

    id: int
    at: datetime
    trace: str | None = None
    node: str
    model: str
    duration_ms: float | None = None
    tokens: int | None = None
    prompt_tokens: int | None = None
    ok: bool
    error: str | None = None


class TraceView(BaseModel):
    """Everything that happened for one reason."""

    trace: str
    generations: list[GenerationRecord]
    tools: list[dict[str, Any]]


class CheckOutcome(BaseModel):
    """What one behavioural check found."""

    name: str
    verdict: str
    expected: str
    observed: str
    at: datetime
    duration_ms: float | None = None


class ModelUsage(BaseModel):
    model: str
    calls: int
    avg_ms: float | None = None
    max_ms: float | None = None
    tokens: int = 0
    """Tokens generated in the window. What the model actually produced."""

    prompt_tokens: int = 0
    """Tokens the prompts cost, as counted by the backend rather than
    estimated. Usually much the larger of the two - a long conversation is
    re-sent on every turn - which is the thing a usage figure has to show or it
    reads as though Kai is cheap."""

    failures: int = 0

    model_config = {"protected_namespaces": ()}


class DashboardNode(BaseModel):
    name: str
    status: str
    latency_ms: float | None = None
    models: int = 0


class CheckFailure(BaseModel):
    """A check that is failing, and since when."""

    name: str
    observed: str
    since: datetime | None = None
    """When it *started* failing. "brain-answers is failing" says something is
    wrong; "failing since yesterday morning" says what broke it."""


class Dashboard(BaseModel):
    """The present tense, assembled from the parts that already knew it."""

    stopped: bool
    stop_reason: str | None = None
    checks_failing: int = 0
    checks_unreadable: bool = False
    checks_stale_after_minutes: float = 180
    failures: list[CheckFailure] = Field(default_factory=list)
    checks_last_run: datetime | None = None
    """When the checks last ran at all. A dashboard showing no failures because
    nothing has been checked since Tuesday is worse than one showing none."""

    environment: str
    tools_enabled: bool
    memories: int
    runs_active: int
    runs_awaiting_approval: int
    calls_last_minute: int
    refusals_last_hour: int
    models: list[ModelUsage]
    nodes: list[DashboardNode]
    checks: list[CheckOutcome]


class CreateTaskRequest(BaseModel):
    """Something to do later. Exactly one schedule field applies."""

    name: Annotated[str, Field(min_length=1, max_length=80)]
    action: str
    """Must already be registered - see GET /tasks/actions."""

    arguments: dict[str, Any] = Field(default_factory=dict)
    trigger: Literal["once", "every", "daily", "on_event"]
    at: datetime | None = None
    every_minutes: Annotated[float | None, Field(default=None, ge=1)] = None
    daily_at: str | None = None
    """Local time as HH:MM. Local because "back up at 3am" means 3am here."""

    event: str | None = None
    retry_attempts: Annotated[int, Field(default=3, ge=1, le=10)] = 3
    retry_backoff_seconds: Annotated[float, Field(default=30.0, gt=0)] = 30.0


class TaskAttemptRecord(BaseModel):
    at: datetime
    attempt: int
    outcome: str
    detail: str
    duration_ms: float | None = None
    trace: str | None = None
    """Ask /observability/traces/{trace} what it actually did."""


class TaskResponse(BaseModel):
    id: int
    name: str
    action: str
    arguments: dict[str, Any]
    schedule: str
    trigger: str
    state: str
    next_due: datetime | None = None
    last_run: datetime | None = None
    last_outcome: str | None = None
    retry_attempts: int
    attempts: list[TaskAttemptRecord] = Field(default_factory=list)


class SkillSetting(BaseModel):
    """Something a skill must or may be configured with."""

    name: str
    description: str = ""
    required: bool = False
    env_key: str
    """Where to put the value. Never the value itself."""


class SkillResponse(BaseModel):
    """A skill, whether or not it is running."""

    name: str
    state: str
    """available | loaded | failed | broken."""

    enabled: bool
    loaded: bool
    error: str | None = None
    description: str = ""
    version: str = ""
    max_permission: str = ""
    provides: list[str] = Field(default_factory=list)
    requires: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    settings: list[SkillSetting] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)


class NewEntityRequest(BaseModel):
    """A thing Kai should know about."""

    name: Annotated[str, Field(min_length=1, max_length=200)]
    kind: Literal[
        "person", "place", "project", "machine", "organisation", "document", "concept"
    ] = "concept"
    aliases: list[str] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(default_factory=dict)
    note: str = ""


class RelateRequest(BaseModel):
    """A claim that two things are connected."""

    subject: str
    predicate: Annotated[str, Field(min_length=1, max_length=60)]
    object: str
    subject_kind: str = "concept"
    object_kind: str = "concept"
    detail: str = ""


class LearnRequest(BaseModel):
    text: Annotated[str, Field(min_length=1)]
    memory_id: int | None = None
    """The memory record this text came from, so an edge points back at its
    sentence rather than storing it again."""


class EntityResponse(BaseModel):
    id: int
    name: str
    kind: str
    aliases: list[str] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(default_factory=dict)
    note: str = ""
    source: str


class RelationResponse(BaseModel):
    id: int
    subject: str
    predicate: str
    object: str
    subject_id: int
    object_id: int
    source: str
    detail: str = ""
    memory_id: int | None = None


class NeighbourhoodResponse(BaseModel):
    root: EntityResponse
    depth: int
    entities: list[EntityResponse]
    relations: list[RelationResponse]
    rendered: str
    """The form that goes into a prompt."""


class IncomingEvent(BaseModel):
    """Something a producer is telling Kai.

    Every field is the producer's claim. `source` is deliberately absent: a
    producer does not get to say how trusted it is, and everything through this
    door is `external`.
    """

    producer: Annotated[str, Field(min_length=1, max_length=60)]
    """Which bridge is speaking - `notifications`, not `Discord`."""

    kind: Annotated[str, Field(min_length=1, max_length=60)]
    """The event name. Fires `on_event` tasks that match; unknown names are
    accepted and fire nothing."""

    body: str = ""
    origin: str = ""
    """Who the producer says wrote it. Recorded, never believed."""

    at: datetime | None = None
    """The producer's own clock. A delivered backlog keeps the order it
    happened in rather than collapsing to the moment it arrived."""

    key: str | None = None
    """Idempotency. A message id beats anything Kai could derive."""


class EventRecord(BaseModel):
    id: int
    producer: str
    kind: str
    origin: str = ""
    body: str
    at: datetime
    received_at: datetime
    source: str
    """Always `external`. See docs/events.md."""

    fired: list[str] = Field(default_factory=list)


class EventResponse(BaseModel):
    event: EventRecord
    accepted: bool
    fresh: bool
    """False for a replay: accepted, already recorded, deliberately not
    re-fired."""

    fired: list[str] = Field(default_factory=list)


class DeliveryRecord(BaseModel):
    """One attempt to tell the user one thing."""

    id: int
    key: str
    channel: str = ""
    """Empty when the outcome was decided before a channel was involved."""

    title: str
    body: str = ""
    state: str
    """`sent`, `failed`, `suppressed`, `refused`, or `pending` for a row
    written just before a crash."""

    detail: str = ""
    created_at: datetime
    settled_at: datetime | None = None


class OutboundStatus(BaseModel):
    """Whether Kai can reach the user, and how."""

    available: bool
    """False by default. Kai says nothing unprompted until a channel is
    configured."""

    channels: list[str] = Field(default_factory=list)
    delivered: int = 0


class TestNotification(BaseModel):
    sent: list[str] = Field(default_factory=list)
    """Channels that accepted it. Empty means nobody was told."""

    deliveries: list[DeliveryRecord] = Field(default_factory=list)


class VisionStatus(BaseModel):
    """Whether Kai can see, and with what."""

    available: bool
    model: str = ""


class DescribeImageRequest(BaseModel):
    """An image to look at, base64-encoded."""

    image: str
    detail: Literal["brief", "full", "text"] = "full"
    source: str = ""
    """Where it came from, for the description to name. Never used to reopen
    anything."""

    prompt: str | None = None
    """Ask a specific question instead of getting a general description."""


class DescribePathRequest(BaseModel):
    """An image already on the machine, inside KAI_TOOLS_ALLOWED_PATHS."""

    path: str
    detail: Literal["brief", "full", "text"] = "full"
    prompt: str | None = None


class CameraCaptureRequest(BaseModel):
    """Options for one explicit camera frame and description."""

    detail: Literal["brief", "full", "text"] = "full"
    prompt: Annotated[str | None, Field(default=None, max_length=1_000)] = None


class ImageDescription(BaseModel):
    """What a model said about an image. The image itself is not kept."""

    text: str
    digest: str
    """A short content hash. Enough to notice the same picture twice, not
    enough to reconstruct it."""

    detail: str
    model: str
    at: datetime
    source: str = ""
    duration_ms: float | None = None
