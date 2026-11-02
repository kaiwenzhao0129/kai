"""Configuration loading.

Configuration comes from environment variables, optionally seeded by a `.env`
file at the project root. Real values never live in code, and `.env` is
gitignored — commit `.env.example` with empty values instead.

Precedence, highest first:

1. the actual process environment
2. `.env` at the project root
3. the defaults in `Config`
"""

from __future__ import annotations

import os
import re
import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from typing import Final

from kai.errors import ConfigError

PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
ENV_FILE: Final[Path] = PROJECT_ROOT / ".env"

VALID_ENVS: Final[frozenset[str]] = frozenset({"development", "production"})
VALID_LOG_LEVELS: Final[frozenset[str]] = frozenset(
    {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
)

DEFAULT_BRAIN_PROVIDER: Final[str] = "ollama"
DEFAULT_BRAIN_MODEL: Final[str] = "qwen3:14b"
DEFAULT_BRAIN_BASE_URL: Final[str] = "http://127.0.0.1:11434"
DEFAULT_BRAIN_TIMEOUT: Final[float] = 120.0

# Thinking models emit a long internal monologue before answering. Measured on
# qwen3:14b: 398 tokens / 5.9 s with thinking versus 22 tokens / 0.3 s without,
# for the same answer. Off by default because Kai is conversational; set
# KAI_BRAIN_THINK=true for reasoning-heavy work.
DEFAULT_BRAIN_THINK: Final[str] = "false"

# The context window Kai asks for, in tokens.
#
# Set explicitly because the default is not neutral. Ollama falls back to a
# small window (4096 in current versions, 2048 in older ones) and silently
# discards whatever does not fit, front first - which is where the system
# prompt and recalled memories live. A personality prompt, five memories,
# twenty turns of history and a few tool results clear 4096 easily, so the
# default quietly costs Kai its personality in exactly the long conversations
# where personality matters most.
#
# 16384 depends on the server running a quantized KV cache. Measured on this
# host (RTX 3080, 12 GB, qwen3:14b Q4_K_M), generating 230 tokens:
#
#                  fp16 KV cache          q8_0 KV cache + flash attention
#   num_ctx=8192   68.5 tok/s  10142 MiB  65.3 tok/s   9544 MiB
#   num_ctx=16384  15.1 tok/s  10918 MiB  65.7 tok/s  10232 MiB
#   num_ctx=32768  -                      10.2 tok/s  10898 MiB
#
# The collapse to 15 tok/s is not gradual degradation, it is the card running
# out of room and spilling to the host - and across an external link, spilling is
# ruinous. So the window is bounded by VRAM rather than by the model, which
# handles 40960. Quantizing the cache roughly halves its cost (157 KB/token
# measured at fp16, 86 KB/token at q8_0) and is what moves 16384 from
# unusable to free. 32768 does not fit at either setting.
#
# Run the server with OLLAMA_FLASH_ATTENTION=1 and OLLAMA_KV_CACHE_TYPE=q8_0
# before raising this. Without them, 16384 is a 4x slowdown rather than a
# larger window, and the failure is silent - a Kai that is simply slow.
DEFAULT_BRAIN_CONTEXT: Final[int] = 16384

# Held back from the window for the answer. The window holds the prompt and the
# completion together, so a prompt allowed to fill it leaves no room to reply.
DEFAULT_BRAIN_RESERVE: Final[int] = 1024

# How long the backend keeps the model in VRAM after a request.
#
# The eGPU is on a PCIe 4.0 x2 link, so loading 9.5 GB of weights takes about
# 7 seconds while generation once loaded is unaffected at 65.7 tok/s. Residency
# is therefore worth more than every sampling knob in this file combined.
#
# Sending it per request as well as on the server means the guarantee survives
# someone restarting the container without it - but note the override runs the
# other way too. A per-request value wins, so this constant, not the server's
# OLLAMA_KEEP_ALIVE, is what actually decides. The two must agree; they are
# both -1.
#
# -1 rather than a duration because Kai is meant to be ambient. An hour's lease
# is fine for a tool you open, and wrong for something you speak to: it expires
# overnight, so the first question of the morning - the one most likely to be
# asked out loud, to a device with no screen to explain itself - is the one
# that waits. Nothing else uses this GPU, and measured on the host the whole
# resident set (model at 16384, plus embeddings, plus Whisper) leaves about
# 1.1 GB of the card free. There is nothing to make room for.
DEFAULT_BRAIN_KEEP_ALIVE: Final[str] = "-1"

# Load the model at startup rather than on the first question. The 7 seconds is
# paid either way - this decides whether Kai waits through it or the user
# does.
DEFAULT_BRAIN_PRELOAD: Final[str] = "true"

# The embedding model, for semantic memory recall. Empty turns it off.
#
# On by default, which it was not before, because the two objections both
# answered. VRAM: measured on the host, `embeddinggemma` costs 291 MiB resident
# beside qwen3:14b at 16384 context - 10230 MiB becomes 10521 of 12288 - and
# language model throughput is unchanged at 66.7 tok/s. It is close to free.
#
# The download: the model has to be pulled before the name means anything, and
# a default that assumes one is wrong on a machine that has not. But the
# failure is soft rather than fatal - Memory._vectors_for never raises, so a
# missing model logs a warning and recall falls back to exactly the keyword
# search it did before. Weighed against that, leaving it off costs every
# deployment the feature in order to spare a hypothetical one a warning.
#
# The prerequisite, on a new host:
#
#     ollama pull embeddinggemma
#
# What it buys: "what graphics card do I have" finds "RTX 3080 eGPU on PCIe
# x2". Those share no word, so no amount of BM25 tuning reaches it - see
# docs/memory.md.
DEFAULT_BRAIN_EMBED_MODEL: Final[str] = "embeddinggemma"

# Loopback by default. The backend has no authentication, so binding it to a
# routable address would expose an unauthenticated path to the model and, later,
# to the tool system. Changing this is a deliberate act.
DEFAULT_BACKEND_HOST: Final[str] = "127.0.0.1"
DEFAULT_BACKEND_PORT: Final[int] = 8765

# One file, so "back it up" is a single cp - and `deploy/kai-backup.sh` still
# does not, because a live WAL database copied with cp restores as corrupt.
#
# This comment used to end "backups are declined for this deployment". They
# were reinstated on 2026-09-05: `kai-backup.timer` runs nightly and
# `backup-recent` now says so on the dashboard. Being one file is still the
# reason recovering by hand is trivial, which is the part worth keeping.
DEFAULT_MEMORY_FILENAME: Final[str] = "memory.db"

# TOML rather than JSON: this file is meant to be opened and edited by a person,
# and it is the one file in Kai whose whole purpose is being changed by hand.
DEFAULT_PERSONALITY_FILENAME: Final[str] = "personality.toml"

# Measured on this host, 2.1s of speech, with qwen3:14b resident:
#
#   base  cuda   0.11s   19.0x realtime   +373 MB VRAM
#   small cuda   0.14s   15.1x realtime   +597 MB VRAM
#   base  cpu    1.64s    1.3x realtime   (8 threads; 0.6x with the default 1)
#
# The GPU is more than ten times better and small fits in the ~2.4 GB left
# beside the language model, so "auto" prefers CUDA and falls back to CPU.
# small over base because the accuracy is better for 200 MB more.
DEFAULT_SPEECH_MODEL: Final[str] = "small"
DEFAULT_SPEECH_DEVICE: Final[str] = "auto"
DEFAULT_SPEECH_CPU_THREADS: Final[int] = 8
DEFAULT_SPEECH_COMPUTE: Final[str] = "auto"

# Kai's speaking voice. Measured on Venus's CPU, 2026-09-27, one 8-9 s line:
# every Piper *medium* female voice tried ran 25-32x realtime and spoke a short
# sentence in 20-46 ms, so the choice is taste, not speed. jenny_dioco is
# British and even-tempered, which is the Poised Confidante's register.
DEFAULT_VOICE: Final[str] = "en_GB-jenny_dioco-medium"
DEFAULT_VOICE_DIR: Final[str] = "~/kai/voices"

# The other engine: GPT-SoVITS, a cloned voice served by its own container
# (`~/kai/sovits` on Venus, api.py on :9880). Off by default - it runs on the
# CPU at ~1.1-1.3x realtime, so a sentence takes about as long to make as to
# say, where Piper takes 30 ms. Piper stays loaded behind it as the fallback.
VALID_VOICE_ENGINES: Final[frozenset[str]] = frozenset({"piper", "sovits"})
DEFAULT_VOICE_ENGINE: Final[str] = "piper"
DEFAULT_SOVITS_URL: Final[str] = "http://127.0.0.1:9880"
# The language of what Kai says, not of the reference clip: the clip's is set
# in the container (REF_LANG), which is how a Japanese voice speaks English.
DEFAULT_SOVITS_LANGUAGE: Final[str] = "en"
# Generous on purpose: the container makes one sentence at a time, so the
# fourth sentence of a reply waits for the three before it.
DEFAULT_SOVITS_TIMEOUT_S: Final[str] = "90"
# Sampling for the GPT stage: api.py's own POST defaults, because they measured
# steadiest (2026-09-28, 28 lines each: 23 good at t1.0/p1.0/k15, 18 at the
# WebUI's t0.6/p0.6, 21 at t0.4/k5). Cooler sampling falls into loops - "How
# can I assist you today? How can I as..." Nearly every failure was a one- or
# two-word line, which the page now merges into the next; see docs/speech.md.
DEFAULT_SOVITS_TEMPERATURE: Final[str] = "1.0"
DEFAULT_SOVITS_TOP_P: Final[str] = "1.0"
DEFAULT_SOVITS_TOP_K: Final[str] = "15"

# The diary writes one entry per finished day; see specs/10-diary.md.
#
# On by default, because a diary nobody switched on is not a feature. The two
# usual objections do not apply here: it costs one generation a day against a
# resident model, which is free at 65 tok/s, and it cannot fail loudly - the
# writer catches its own errors and the day stays owed, so a host with no model
# running simply has no diary rather than a broken backend.
DEFAULT_MEMORY_DISTIL_ENABLED: Final[str] = "true"
"""On by default, like the diary: an assistant that only remembers what it was
explicitly told to remember is the thing this setting exists to stop being."""

DEFAULT_MEMORY_DISTIL_IDLE_MINUTES: Final[int] = 60
"""An hour of silence. Long enough that a coffee break does not end a
conversation, short enough that everything from today is settled by the
nightly run."""

DEFAULT_MEMORY_DISTIL_MAX: Final[int] = 5

DEFAULT_DIARY_ENABLED: Final[str] = "true"

# Local time, just after midnight, so the day being written about has actually
# finished. The scheduler never writes today - see Diary.catch_up.
DEFAULT_DIARY_WRITE_AT: Final[str] = "00:30"

# The ceiling stated in the prompt, not a truncation. Roughly a page.
DEFAULT_DIARY_MAX_WORDS: Final[int] = 400

# Ask the model to mark each reply with a mood, so the device has an expression
# to render.
#
# Off by default, and the reason is not doubt about whether it works - measured
# on this host it is 12/12 (kai/backend/mood.py). It is that turning it on adds
# an instruction to *every* system prompt, telling the model to lead each reply
# with a judgement about its own tone. Twelve samples say that is harmless;
# twelve samples is not many, and the thing being risked is the quality of every
# answer Kai gives.
#
# Against that, the benefit today is a field on a debug page. Nothing renders an
# expression yet. Turn this on with the avatar, when there is a face for it to
# move, and judge the two together.
DEFAULT_BACKEND_MOOD: Final[str] = "false"

# Tools are OFF by default, and that is not timidity. The backend has no
# authentication, so an enabled tool system on a reachable port is an
# unauthenticated path to the user's machine. Turning it on must be a
# deliberate act by a human who has read what it does.
DEFAULT_TOOLS_ENABLED: Final[str] = "false"

DEFAULT_CONFIRMATION_TTL: Final[float] = 3600.0
"""One hour. See `ToolsConfig.confirmation_ttl_seconds`."""

LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset(
    {"127.0.0.1", "localhost", "::1", "0:0:0:0:0:0:0:1"}
)

MIN_TOKEN_LENGTH: Final[int] = 16
"""Short enough to type, long enough that guessing is not a strategy."""


def _minutes(name: str, raw: str) -> float:
    """A non-negative length of time, fractions allowed: `0.5` is half a minute."""
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if value < 0:
        raise ConfigError(f"{name} must not be negative, got {raw!r}")
    return value


def _calendar(get: Callable[[str, str], str]) -> CalendarConfig | None:
    found = CalendarConfig(
        calendar_id=get("KAI_GCAL_CALENDAR_ID", "").strip() or "primary",
        api_key=get("KAI_GCAL_API_KEY", "").strip(),
        client_id=get("KAI_GCAL_CLIENT_ID", "").strip(),
        client_secret=get("KAI_GCAL_CLIENT_SECRET", "").strip(),
        refresh_token=get("KAI_GCAL_REFRESH_TOKEN", "").strip(),
    )
    return found if found.can_read else None


def _gmail(get: Callable[[str, str], str]) -> GmailConfig | None:
    accounts = []
    for part in (p.strip() for p in get("KAI_GMAIL_ACCOUNTS", "").split(",")):
        if not part:
            continue
        name, _, token = part.partition("=")
        name, token = name.strip(), token.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", name) or not token:
            # Nothing from the entry is echoed: without its "=" the whole
            # entry is the token, and this message can end up in a log.
            raise ConfigError(
                "KAI_GMAIL_ACCOUNTS entries look like name=refresh_token, "
                "with a short name of letters, digits, - or _"
            )
        accounts.append((name, token))
    client_id = get("KAI_GCAL_CLIENT_ID", "").strip()
    client_secret = get("KAI_GCAL_CLIENT_SECRET", "").strip()
    if not accounts:
        return None
    if not (client_id and client_secret):
        raise ConfigError(
            "KAI_GMAIL_ACCOUNTS needs the OAuth client too: "
            "KAI_GCAL_CLIENT_ID and KAI_GCAL_CLIENT_SECRET"
        )
    return GmailConfig(client_id, client_secret, tuple(accounts))


def _cloudflare(get: Callable[[str, str], str]) -> CloudflareConfig | None:
    token = get("KAI_CLOUDFLARE_TOKEN", "").strip()
    zone_id = get("KAI_CLOUDFLARE_ZONE_ID", "").strip()
    zone_name = get("KAI_CLOUDFLARE_ZONE", "").strip().lower().rstrip(".")
    if not (token or zone_id or zone_name):
        return None
    if not (token and zone_id and zone_name):
        raise ConfigError(
            "the DNS tools need KAI_CLOUDFLARE_TOKEN, KAI_CLOUDFLARE_ZONE_ID and "
            "KAI_CLOUDFLARE_ZONE (the zone's name) together"
        )
    return CloudflareConfig(token=token, zone_id=zone_id, zone_name=zone_name)


def parse_env_file(path: Path | None = None) -> dict[str, str]:
    """Parse a minimal `KEY=value` file. Missing file yields an empty mapping.

    `None` means `ENV_FILE`, resolved **now** rather than bound as a default
    argument. A default argument is evaluated once at import, which makes the
    module constant impossible to redirect afterwards - and redirecting it is
    the only way the test suite can guarantee it is not reading somebody's real
    `.env`. See `tests/conftest.py`.

    Deliberately not `python-dotenv`: this is a dozen lines of stdlib, and the
    foundation carries no runtime dependencies. Blank lines and `#` comments are
    skipped; surrounding quotes are stripped.
    """
    path = ENV_FILE if path is None else path
    values: dict[str, str] = {}
    if not path.is_file():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator:
            continue
        key = key.strip()
        if key:
            values[key] = value.strip().strip('"').strip("'")
    return values


def _int(key: str, raw: str, *, minimum: int) -> int:
    """Parse an integer setting, or explain what was wrong with it."""
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{key} must be at least {minimum}, got {value}")
    return value


def _optional_int(key: str, raw: str, *, minimum: int) -> int | None:
    """Same, but an empty or `unset` value means "send nothing"."""
    if not raw or raw.lower() in ("unset", "none", "default"):
        return None
    return _int(key, raw, minimum=minimum)


def _optional_float(key: str, raw: str, *, low: float, high: float) -> float | None:
    """A float within a range, or None to leave the model's own default."""
    if not raw or raw.lower() in ("unset", "none", "default"):
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} must be a number, got {raw!r}") from exc
    if not low <= value <= high:
        raise ConfigError(f"{key} must be between {low} and {high}, got {value}")
    return value


def _embed_model(raw: str) -> str | None:
    """Which model embeds memories, or None for keyword-only recall.

    Needs its own reader rather than `... or None`, because `get()` treats an
    empty value as absent and falls through to the default - which is now a
    real model name. So an empty string cannot mean "off" any more, and
    without a spelling that does, a default that is on could not be turned off
    at all. `unset` follows KAI_BRAIN_THINK and KAI_BRAIN_KEEP_ALIVE.
    """
    if not raw:
        return DEFAULT_BRAIN_EMBED_MODEL or None
    if raw.lower() in ("unset", "none", "default"):
        return None
    return raw


def _time(key: str, raw: str) -> time:
    """Parse `HH:MM` into a local time of day."""
    try:
        hour, _, minute = raw.strip().partition(":")
        return time(hour=int(hour), minute=int(minute or 0))
    except ValueError as exc:
        raise ConfigError(f"{key} must look like HH:MM, got {raw!r}") from exc


def _bool(key: str, raw: str) -> bool:
    lowered = raw.lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{key} must be true or false, got {raw!r}")


@dataclass(frozen=True, slots=True)
class GenerationConfig:
    """How the model is asked to generate, and how much room it is given.

    Names here are deliberately provider-neutral: `context_tokens`, not
    `num_ctx`. Ollama's spelling belongs to Ollama's adapter, and a config
    object that knew it would make the next backend a rename instead of a new
    file.

    Every sampling field is tri-state, `None` meaning "send nothing and leave
    the model's own default alone". Qwen ships sensible sampling settings in
    its Modelfile, and overriding them by accident - which is what a
    non-None default here would do - is a quiet way to make a model worse.
    The two fields that are not None are the two where the backend's default
    is actively wrong for Kai: the context window and residency.
    """

    context_tokens: int = DEFAULT_BRAIN_CONTEXT
    reserve_tokens: int = DEFAULT_BRAIN_RESERVE
    """Part of `context_tokens`, held back for the answer rather than the
    prompt. Not sent to the backend - the brain enforces it when trimming."""

    keep_alive: str | None = DEFAULT_BRAIN_KEEP_ALIVE
    """Ollama duration string, `0` to unload immediately, None to say nothing
    and inherit the server's OLLAMA_KEEP_ALIVE."""

    preload: bool = True
    """Load the model at startup instead of on the first question."""

    max_output_tokens: int | None = None
    temperature: float | None = None
    top_p: float | None = None
    repeat_penalty: float | None = None
    repeat_window: int | None = None
    """How many recent tokens the repeat penalty looks back over. Ollama's
    default is 64 - one sentence - so a model could repeat its whole previous
    reply unpenalised."""
    seed: int | None = None
    """Fix for reproducible output. Only useful for testing and benchmarking -
    a companion that answers identically every time is a worse companion."""

    @property
    def prompt_budget(self) -> int:
        """Tokens available to the prompt once the answer is provided for."""
        return max(1, self.context_tokens - self.reserve_tokens)


@dataclass(frozen=True, slots=True)
class BrainConfig:
    """Settings for the brain module only.

    Nested rather than flat: each module gets its own section so `Config` does
    not become one growing bag of unrelated keys.
    """

    provider: str
    model: str
    base_url: str
    timeout: float
    think: bool | None = False
    """Tri-state. None means "do not send the field", leaving the model's
    default alone — the safe choice for backends that reject it."""

    generation: GenerationConfig = GenerationConfig()
    """Context window, residency and sampling. A frozen dataclass, so sharing
    one instance as the default is safe."""

    adult_model: str = ""
    """The uncensored model for the owner's opt-in mode (`KAI_BRAIN_ADULT_MODEL`),
    or empty for no such mode. See `kai.backend.adult` for what keeps the hard
    limits when this model answers."""

    adult_judge: str = ""
    """The model that runs the hard-limit check (`KAI_BRAIN_ADULT_JUDGE`), or
    empty for the uncensored model itself. A roleplay model answers "OK" to
    nearly anything, so it cannot be its own judge (2026-09-30)."""

    adult_temperature: float = 0.95
    """`KAI_BRAIN_ADULT_TEMPERATURE`. 0.95 suited the abliterated Qwen; the
    Mistral Nemo roleplay models lose the thread above about 0.7."""

    adult_repeat_penalty: float = 1.2
    """`KAI_BRAIN_ADULT_REPEAT_PENALTY`."""

    embed_model: str | None = None
    """Model used to turn text into vectors, or None for no embeddings at all.
    A separate model from `model`: embedding and answering are different jobs
    and the model that is good at one is not the model that is good at the
    other."""


@dataclass(frozen=True, slots=True)
class BackendConfig:
    """Settings for the HTTP backend only."""

    host: str
    port: int
    auth_token: str | None = None
    """Shared secret. When set, every endpoint except /health requires it."""

    device_webhook_secret: str | None = None
    """Dedicated HMAC key for trusted local hardware commands."""

    gaming_pc_direct_host: str = "10.10.10.2"
    gaming_pc_tailscale_host: str = "100.114.70.81"
    """Gaming PC addresses used to label the active vision path."""

    mood: bool = False
    """Whether replies carry a mood marker for the device to render."""

    motion: bool = False
    """Whether replies may carry a movement marker - `<walk>`, `<sit>` - for
    the avatar's body (`KAI_BACKEND_MOTION`). Only with `mood` on: the marker
    rides beside the mood marker."""

    prefer_ipv4: bool = True
    """Outbound connections try IPv4 first (`KAI_PREFER_IPV4`); see `kai.net`."""

    location: str = ""
    """Where Kai is ("San Diego, CA"), told to her with the time on every turn.
    Empty leaves the place out; the clock is always there."""

    node_labels: tuple[tuple[str, str], ...] = ()
    """What to call each machine on the console's compute strip -
    `KAI_NODE_LABELS="local=Venus RTX 3080,gaming-pc=Gaming PC RX 9070 XT"`. A
    node reports its models, never its graphics card, so the name is the
    owner's. Unlabelled nodes show their registry name."""

    pinned: tuple[str, ...] = ()
    """Knowledge entities told to her on every turn, not only when named - the
    owner above all. `KAI_KNOWLEDGE_PINNED`, comma-separated names."""

    client_base_url: str | None = None
    """Where a *client* connects, when that is not where the server binds.

    `host` answers two questions that had the same answer until the backend
    stopped binding loopback: which interface to listen on, and where
    `kai-desktop` should look. Binding to a tailnet address to reach Kai from a
    phone silently broke the desktop client, which went on asking
    `127.0.0.1:8765` - a port that no longer existed.

    Setting `KAI_BACKEND_HOST` in the client's environment is not the fix: a
    routable host without a token is a hard `ConfigError`, deliberately, so
    that combination cannot be arrived at by accident. This separates the two
    questions instead. `KAI_CLIENT_BASE_URL`, and unset means "wherever the
    server binds", which is right whenever they are the same machine and the
    same interface.
    """

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def client_url(self) -> str:
        """Where to connect. What `url` used to be relied on for."""
        return self.client_base_url or self.url

    @property
    def is_loopback(self) -> bool:
        return self.host in LOOPBACK_HOSTS

    @property
    def requires_auth(self) -> bool:
        return self.auth_token is not None


@dataclass(frozen=True, slots=True)
class MemoryConfig:
    """Settings for the memory module only."""

    path: Path
    """SQLite file. Everything Kai remembers lives here and nowhere else."""

    distil_enabled: bool
    """Whether the nightly run reads finished conversations and keeps what was
    worth keeping. Off means memory returns to what it was: a store that only
    holds what someone deliberately wrote to it."""

    distil_idle_minutes: int
    """How long a conversation must be silent before it counts as finished.
    Nothing declares a conversation over, so this is the only signal there is,
    and setting it too low means distilling a conversation someone is still
    having."""

    distil_max: int
    """Ceiling on memories kept per conversation, applied after sorting by the
    importance the model claimed. The point of memory is that it is small."""

    distil_idle_seconds: float | None = None
    """The same threshold in seconds, when set - `KAI_MEMORY_DISTIL_IDLE_SECONDS`.
    Phase 6 wants Kai up to date within the minute, and a whole number of
    minutes cannot say thirty seconds."""

    distil_on_close: bool = False
    """Whether starting a new conversation distils the ones before it at once -
    the nearest thing there is to a conversation being closed. Off by default:
    it spends the GPU the moment a page is opened."""

    consolidate_every_minutes: float = 15.0
    """How often the scheduler looks for finished conversations to distil, as
    well as the nightly pass. Zero leaves it to the night. Before this, a
    conversation from the morning was not summarised until after midnight, so
    that afternoon Kai could not recall it."""

    consolidate_quiet_minutes: float = 10.0
    """Kai must have been silent - no turn in any conversation - this long
    before consolidating. Distilling uses the same GPU as a reply, and someone
    mid-conversation should never wait behind Kai summarising an earlier one."""


@dataclass(frozen=True, slots=True)
class VoiceConfig:
    """Text-to-speech: which engine and voice Kai speaks with.

    Server-side since 2026-09-27. The device that was going to own the speaker -
    the Raspberry Pi companion - was cancelled on 2026-09-17, and the speaker is
    now a browser: Venus's own kiosk, or a phone on the tailnet. Piper runs on
    Venus's CPU at 25-32x realtime (a short sentence in ~30 ms), so it costs the
    3080 nothing. See `docs/speech.md`, *Speaking*.
    """

    model: Path | None = None
    """The `.onnx` voice file; its `.onnx.json` must sit beside it. None means
    Kai has no voice, and `/speech/say` refuses with 501 rather than failing."""
    engine: str = DEFAULT_VOICE_ENGINE
    """`piper`, or `sovits` for the GPT-SoVITS container - with Piper behind it,
    so a stopped container makes her sound different, never silent."""
    sovits_url: str = DEFAULT_SOVITS_URL
    sovits_language: str = DEFAULT_SOVITS_LANGUAGE
    sovits_timeout_s: float = float(DEFAULT_SOVITS_TIMEOUT_S)
    sovits_temperature: float = float(DEFAULT_SOVITS_TEMPERATURE)
    sovits_top_p: float = float(DEFAULT_SOVITS_TOP_P)
    sovits_top_k: int = int(DEFAULT_SOVITS_TOP_K)
    mood_clips_dir: Path | None = None
    """Reference clips per mood, on this host (`kai/speech/moods.py`):
    `<emotion>.wav` + `<emotion>.txt`. Missing or empty: one voice for all."""
    sovits_mood_root: str = "/workspace/data/moods"
    """The same directory as the GPT-SoVITS container sees it (`sovits_data`
    is mounted at /workspace/data)."""


@dataclass(frozen=True, slots=True)
class SpeechConfig:
    """Speech-to-text settings. Speaking is `VoiceConfig`."""

    model: str
    device: str
    """`auto` prefers CUDA and falls back to CPU. `cuda` or `cpu` force it."""
    compute_type: str
    """`auto` picks int8_float16 on CUDA and int8 on CPU."""
    cpu_threads: int
    """Only used on CPU. The library defaults to 1, which measured 0.6x
    realtime here - slower than the speech itself."""
    language: str | None
    """Force a language, or None to detect. Detection costs a little latency
    and occasionally guesses wrong on short utterances."""


@dataclass(frozen=True, slots=True)
class PersonalityConfig:
    """Where the personality profile lives, and the persona packages."""

    path: Path
    personas_dir: Path | None = None
    """Persona packages, one directory each (`kai/personas`). Not under
    `data_dir` by default: the nightly backup archives every file there, and a
    VRM is tens of MB. None means no packages - Kai is only herself."""
    active_file: Path | None = None
    """One line: the active persona id, so a restart comes back as her."""
    sovits_personas_root: str = "/workspace/personas"
    """Where `personas_dir` is mounted inside the GPT-SoVITS container, which
    reads each package's `voice_ref.wav` from there."""


@dataclass(frozen=True, slots=True)
class VisionConfig:
    """Which model describes images, if any.

    Empty is the default and means Kai cannot see. That is a deployment choice,
    not a fault: a vision model does not fit in 12 GB alongside `qwen3:14b`, so
    turning this on means accepting a model swap - about 7 s each way - on any
    request that involves a picture. Background camera observations are a
    separate opt-in and are gated to the idle Gaming PC.
    """

    model: str = ""
    base_url: str = ""
    """Defaults to the brain's backend, which is where the model already is."""

    fallback_base_url: str = ""
    """Optional Tailscale Ollama URL used only when the primary link is down."""

    keep_alive: str = "5m"
    """How long the vision model stays loaded after a call.

    Not `0`. Unloading immediately costs a reload on every call - measured at
    3.1 s against `moondream` - and does not prevent the eviction it was meant
    to, because that happens when the vision model loads rather than when it
    lingers. See `kai/vision/ollama.py`."""


@dataclass(frozen=True, slots=True)
class CameraConfig:
    """Host camera settings and the PC workload gate for one-shot capture."""

    device: Path = Path("/dev/video0")
    width: int = 1280
    height: int = 720
    timeout_s: float = 8.0
    workload_url: str = ""
    """Gaming-PC foreground workload status; unavailable means camera is off."""
    live_enabled: bool = False
    interval_s: int = 60


@dataclass(frozen=True, slots=True)
class DeepThinkConfig:
    """Explicitly invoked reasoning on the shared Gaming PC GPU."""

    enabled: bool = False
    model: str = ""
    base_url: str = ""
    timeout_s: float = 120.0
    context_tokens: int = 8192


@dataclass(frozen=True, slots=True)
class OutboundConfig:
    """How Kai reaches the user, if it can.

    `channels` defaults to **empty**, which means Kai says nothing unprompted.
    That is the same default as `KAI_EVENT_PRODUCERS` and for the same reason:
    the inbound door is shut until somebody opens it, and so is the outbound
    one. A channel named here that cannot actually send raises at startup
    rather than being skipped - see `kai/outbound/channels.py`.
    """

    channels: frozenset[str] = frozenset()
    ntfy_server: str = "https://ntfy.sh"
    """Point this at a self-hosted ntfy to keep notification text off a third
    party's machine. The default is the public one, which is convenient and
    means every alert's title and body cross somebody else's server."""

    ntfy_topic: str = ""
    """A topic is a password in the shape of a URL: anybody who knows it can
    both read and publish. Choose one nobody would guess."""

    ntfy_token: str = ""
    """Optional bearer token for a server with access control."""

    webhook_url: str = ""
    """Where the `webhook` channel POSTs (an n8n or Home Assistant webhook, a
    desktop listener). Required when `webhook` is named."""

    webhook_secret: str = ""
    """Signs each body (`X-Kai-Signature: sha256=<hmac>`) so the receiver can
    tell Kai from anybody else who learns the URL. Optional, and advised."""

    per_hour: int = 20
    """The failure mode of an alerting system is being ignored, and the way it
    gets there is volume."""

    dedup_minutes: float = 60.0
    """How long the same notification stays suppressed. Zero disables it, which
    on a check that runs every thirty minutes means forty-eight messages a day
    saying the same thing."""


@dataclass(frozen=True, slots=True)
class EventsConfig:
    """Who may tell Kai things, and how often.

    `producers` defaults to **empty**, which means nothing is accepted. The
    endpoint exists and refuses everything until a person names what may speak,
    exactly as `KAI_SKILLS` gates a skill sitting right there on the path. An
    inbound door that is open by default is not a door.
    """

    producers: frozenset[str] = frozenset()
    per_minute: int = 120
    """A desktop produces thousands of notifications a day, and the failure mode
    of a chatty producer is a context window full of Steam."""


@dataclass(frozen=True, slots=True)
class TasksConfig:
    """Whether this process executes scheduled work.

    On by default and separable from having tasks at all, so a second backend
    can serve the API without two of them racing to run the same task - and so a
    test suite is not sharing its process with a worker that fires whatever
    happens to be due.
    """

    enabled: bool = True


@dataclass(frozen=True, slots=True)
class SelfCheckConfig:
    """How often Kai asks itself whether it still works.

    Exists because the checks and the scheduler were both built and never
    introduced. Kai's model server was down for twenty-five hours after a
    reboot and the only reason anybody found out was somebody logging in for an
    unrelated reason - while `brain-answers` sat there, able to detect it in
    under a second, with nothing ever calling it.
    """

    every_minutes: float = 30.0
    """Zero disables it. Thirty is chosen against what a failure costs: the
    checks take a couple of seconds and one model generation, and the thing
    they catch is Kai being silently useless."""

    min_tokens_per_second: float = 10.0
    """The floor `brain-answers-quickly` holds generation to. Zero disables it.

    Set from measurement, not taste: this host serves `qwen3:14b` at 65-75
    tok/s on the GPU and single digits on the CPU, so ten sits in the empty
    space between. Raise it on faster hardware; a machine that is legitimately
    slow should lower it rather than learn to ignore a red check."""

    backup_dir: Path | None = None
    """Where `deploy/kai-backup.sh` files its archives, or `None` to watch none.

    Read from `KAI_BACKUP_DEST` - the same variable the script itself reads, so
    the two cannot come to disagree about where backups go.

    Opt-in rather than defaulted to the script's own `/srv/ai/backups`, because
    the check treats a missing directory as a FAIL and that is only the right
    answer once somebody has said backups are expected. Defaulting it would
    paint a permanent red on every host that has never had any, which is how
    people learn to ignore red. The cost of opting in is one line in `.env`,
    and it is worth saying out loud that until that line exists, nothing
    notices when the backups stop."""

    max_backup_age_hours: float = 48.0
    """How stale the newest archive may get before it is a failure.

    The timer runs nightly, so this is two missed nights rather than one. One
    is a machine that was off; two is a pattern, and the gap between them is
    the room a daily job needs to not cry wolf about a weekend."""


@dataclass(frozen=True, slots=True)
class SkillsConfig:
    """Where skills live, and which of them may actually run.

    Two settings rather than one, because they answer different questions.
    `path` is where to look; `enabled` is what may execute. A skill on the path
    and not in `enabled` is visible and inert, which is the property that makes
    it safe to point Kai at a directory it does not own.
    """

    path: Path | None = None
    enabled: frozenset[str] = frozenset()
    settings: dict[str, dict[str, str]] = field(default_factory=dict)
    """Per-skill values, read from KAI_SKILL_<NAME>_<KEY>."""


@dataclass(frozen=True, slots=True)
class NodeSpec:
    """One remote machine Kai may use, as declared in configuration."""

    name: str
    runtime: str
    base_url: str
    role: str = ""


@dataclass(frozen=True, slots=True)
class NodesConfig:
    """Which machines exist besides this one.

    The local node is not listed here - it is derived from the brain settings,
    so Kai knowing about itself cannot drift from the model it is actually
    using.
    """

    local_name: str = "local"
    remote: tuple[NodeSpec, ...] = ()


@dataclass(frozen=True, slots=True)
class SiteConfig:
    """One of the owner's own sites that `read_site` may GET (2026-09-29).

    `headers` carry its credentials, resolved here from
    `KAI_SITE_<NAME>_TOKEN` / `_HEADER` - never shown to the model."""

    name: str
    base_url: str
    headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class CalendarConfig:
    """The owner's Google Calendar (Phase 6). See `tools/builtin/gcal.py`.

    An API key reads a *public* calendar and nothing else. Reading a private
    one, or writing, takes the three OAuth values together."""

    calendar_id: str = "primary"
    api_key: str = ""
    client_id: str = ""
    client_secret: str = ""
    refresh_token: str = ""

    @property
    def can_write(self) -> bool:
        return bool(self.client_id and self.client_secret and self.refresh_token)

    @property
    def can_read(self) -> bool:
        return self.can_write or bool(self.api_key)


@dataclass(frozen=True, slots=True)
class GmailConfig:
    """The owner's Gmail accounts, read-only. See `tools/builtin/gmail.py`.

    The OAuth client is the calendar's (`KAI_GCAL_CLIENT_ID`/`_SECRET`); each
    account brings its own refresh token, granted `gmail.readonly`."""

    client_id: str
    client_secret: str
    accounts: tuple[tuple[str, str], ...]
    """(name, refresh token) - `KAI_GMAIL_ACCOUNTS="personal=1//...,school=..."`."""


@dataclass(frozen=True, slots=True)
class CloudflareConfig:
    """One Cloudflare zone the DNS tools may read, and - allow-listed and
    confirmed - write. See `tools/builtin/domains.py`."""

    token: str
    zone_id: str
    zone_name: str


def parse_sites(raw: str, get: Callable[[str, str], str]) -> tuple[SiteConfig, ...]:
    """`KAI_SITES`: `name=https://host[/base]` pairs, comma-separated.

    Raises rather than dropping a bad entry: a site silently left out is a tool
    that says "no such site" when the owner is sure they configured it.
    """
    sites = []
    for part in (p.strip() for p in raw.split(",")):
        if not part:
            continue
        name, _, url = part.partition("=")
        name, url = name.strip().lower(), url.strip()
        parsed = urllib.parse.urlsplit(url)
        if not re.fullmatch(r"[a-z0-9_-]{1,32}", name):
            raise ConfigError(f"KAI_SITES: bad site name {name!r}")
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ConfigError(f"KAI_SITES: {name} needs an http(s) URL, got {url!r}")
        key = name.upper().replace("-", "_")
        headers: list[tuple[str, str]] = []
        token = get(f"KAI_SITE_{key}_TOKEN", "").strip()
        if token:
            headers.append(("Authorization", f"Bearer {token}"))
        header = get(f"KAI_SITE_{key}_HEADER", "").strip()
        if header:
            field_name, _, value = header.partition(":")
            if not field_name.strip() or not value.strip():
                raise ConfigError(f"KAI_SITE_{key}_HEADER must be 'Name: value'")
            headers.append((field_name.strip(), value.strip()))
        sites.append(SiteConfig(name=name, base_url=url, headers=tuple(headers)))
    return tuple(sites)


@dataclass(frozen=True, slots=True)
class ToolsConfig:
    """Settings for the tool system only."""

    enabled: bool
    """Master switch. Off by default; see the note above."""

    allowed_paths: tuple[Path, ...]
    """Roots that file-reading tools may look inside. Everything else is
    refused, including via symlink or `..`."""

    sites: tuple[SiteConfig, ...] = ()
    """The owner's own sites `read_site` may GET. Empty: no such tool."""

    calendar: CalendarConfig | None = None
    """Google Calendar credentials, or None for no calendar tools."""

    domains: tuple[str, ...] = ()
    """The owner's domains `domain_status` may check - `KAI_DOMAINS`."""

    cloudflare: CloudflareConfig | None = None
    """The zone the DNS tools work in, or None for no DNS tools."""

    gmail: GmailConfig | None = None
    """The owner's Gmail accounts, read-only, or None for no Gmail tools."""

    dangerous: frozenset[str] = frozenset()
    """Names of DANGEROUS tools the owner has allowed to run at all -
    `KAI_TOOLS_DANGEROUS`. Each call still stops for confirmation. Empty by
    default: a destructive tool exists without being usable."""

    confirmation_ttl_seconds: float = DEFAULT_CONFIRMATION_TTL
    """How long a person has to answer a proposed write.

    Five minutes was the original value and it is right for an interactive
    question - Kai asks, somebody says yes, done. It is wrong for a batch, and
    a batch is what `docs/planner.md` argues for: fourteen deletions cost one
    decision, and a person deciding needs to see all fourteen at once to notice
    that the thirteenth is wrong. Reading fourteen file changes takes longer
    than five minutes, and in production on 2026-09-07 an approval expired
    while somebody was still reading the proposals - the refusals landed, the
    approval silently did not, and the run closed as done with the decision
    recorded and not carried out.

    An hour covers a real review, including being interrupted and coming back.
    It is still bounded, because a token that never expires is one that can be
    spent long after whatever made it reasonable has changed.
    """


@dataclass(frozen=True, slots=True)
class DiaryConfig:
    """Settings for the diary module only. Its rows live in the memory file."""

    enabled: bool
    """Whether the backend writes an entry each night. Reading an existing
    diary does not depend on this - turning it off stops new writing, it does
    not hide what is already there."""

    write_at: time
    """Local time of the nightly run."""

    max_words: int
    """Stated to the model as a ceiling for one entry."""


@dataclass(frozen=True, slots=True)
class Config:
    """Resolved settings. Immutable — load once, pass it down."""

    env: str
    log_level: str
    log_file: Path | None
    data_dir: Path
    brain: BrainConfig
    backend: BackendConfig
    memory: MemoryConfig
    tools: ToolsConfig
    personality: PersonalityConfig
    speech: SpeechConfig
    diary: DiaryConfig
    nodes: NodesConfig = NodesConfig()
    """Defaulted, because a Kai with no nodes declared still has one: the
    machine it is running on, derived from the brain settings."""

    skills: SkillsConfig = SkillsConfig()
    self_check: SelfCheckConfig = SelfCheckConfig()
    tasks: TasksConfig = TasksConfig()
    events: EventsConfig = EventsConfig()
    vision: VisionConfig = VisionConfig()
    camera: CameraConfig = CameraConfig()
    deep_think: DeepThinkConfig = DeepThinkConfig()
    outbound: OutboundConfig = OutboundConfig()
    voice: VoiceConfig = VoiceConfig()

    @property
    def is_development(self) -> bool:
        return self.env == "development"


VALID_RUNTIMES: Final[frozenset[str]] = frozenset({"ollama", "lm-studio"})


def parse_nodes(raw: str) -> tuple[NodeSpec, ...]:
    """Read `KAI_NODES` into node specs.

    The format is one node per comma-separated entry:

        name=runtime@url

    as in `gaming-pc=lm-studio@http://100.114.70.81:1234` or
    `gaming-pc[vision-only]=ollama@http://100.114.70.81:11434`. A role scope
    can keep a machine available for vision while excluding it from chat.
    Deliberately plain
    text rather than JSON in an environment variable, which is a thing nobody
    types correctly twice.

    A malformed entry raises rather than being skipped. A node silently dropped
    because of a typo is a node that is mysteriously never used, and the whole
    point of the registry is to make absence visible.
    """
    specs: list[NodeSpec] = []
    seen: set[str] = set()
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry:
            continue
        if "=" not in entry or "@" not in entry:
            raise ConfigError(
                f"KAI_NODES entry {entry!r} is malformed; expected name=runtime@url"
            )
        name, _, rest = entry.partition("=")
        name = name.strip()
        role = ""
        if name.endswith("]") and "[" in name:
            name, _, role = name.rpartition("[")
            role = role[:-1].strip().lower()
            if role not in {"vision-only", "vision-deep"}:
                raise ConfigError(
                    f"KAI_NODES role {role!r} is unsupported; expected "
                    "'vision-only' or 'vision-deep'"
                )
        if "[" in name or "]" in name:
            raise ConfigError("KAI_NODES has malformed role brackets")
        runtime, _, url = rest.partition("@")
        name, runtime, url = name.strip(), runtime.strip(), url.strip()
        if not name or not url:
            raise ConfigError(f"KAI_NODES entry {entry!r} needs both a name and a url")
        if runtime not in VALID_RUNTIMES:
            raise ConfigError(
                f"KAI_NODES entry {entry!r} has runtime {runtime!r}; expected "
                f"one of {sorted(VALID_RUNTIMES)}"
            )
        if not url.startswith(("http://", "https://")):
            raise ConfigError(
                f"KAI_NODES url {url!r} must start with http:// or https://"
            )
        if name in seen:
            raise ConfigError(f"KAI_NODES lists {name!r} twice")
        seen.add(name)
        specs.append(
            NodeSpec(name=name, runtime=runtime, base_url=url.rstrip("/"), role=role)
        )
    return tuple(specs)


def _float_at_least(key: str, raw: str, *, minimum: float) -> float:
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{key} must be a number, got {raw!r}") from None
    if value < minimum:
        raise ConfigError(f"{key} must be at least {minimum}, got {value}")
    return value


def _skill_settings(
    environ: Mapping[str, str], file_values: Mapping[str, str]
) -> dict[str, dict[str, str]]:
    """Collect KAI_SKILL_<NAME>_<KEY> into {skill: {key: value}}.

    Per-skill rather than one shared bag so a skill cannot read another's
    configuration by guessing a key - which matters because a skill's
    configuration is where its credentials would live.
    """
    collected: dict[str, dict[str, str]] = {}
    for source in (file_values, environ):
        for key, value in source.items():
            if not key.startswith("KAI_SKILL_") or not value:
                continue
            remainder = key[len("KAI_SKILL_") :]
            skill, _, setting = remainder.partition("_")
            if not skill or not setting:
                continue
            collected.setdefault(skill.lower(), {})[setting.lower()] = value
    return collected


def load_config(
    environ: Mapping[str, str] | None = None,
    env_file: Path | None = None,
) -> Config:
    """Build a `Config`, raising `ConfigError` on invalid values.

    Both arguments are injectable so a caller can be isolated from the machine
    it is running on. `env_file=None` means `ENV_FILE`, resolved at call time.

    That resolution is the point. This signature used to read
    `env_file: Path = ENV_FILE`, and its docstring claimed tests never touched
    "the developer's actual `.env`" - which was true only for a caller that
    passed *both* arguments. Fifty-two call sites in the suite passed only
    `environ`, and every one of them was quietly reading whatever `.env`
    happened to be on the machine.

    Nothing noticed until a production host had `KAI_OUTBOUND_CHANNELS` set and
    two tests asserting outbound is empty by default started failing there and
    nowhere else - inside `deploy.sh`, which runs the suite as a deploy gate. A
    correctly configured host could not deploy.
    """
    environ = os.environ if environ is None else environ
    file_values = parse_env_file(env_file)

    def get(key: str, default: str) -> str:
        # An empty value is treated as absent, so `.env.example` can ship keys
        # with empty values without overriding real defaults.
        return environ.get(key) or file_values.get(key) or default

    env = get("KAI_ENV", "development").lower()
    if env not in VALID_ENVS:
        raise ConfigError(f"KAI_ENV must be one of {sorted(VALID_ENVS)}, got {env!r}")

    log_level = get("KAI_LOG_LEVEL", "INFO").upper()
    if log_level not in VALID_LOG_LEVELS:
        raise ConfigError(
            f"KAI_LOG_LEVEL must be one of {sorted(VALID_LOG_LEVELS)}, "
            f"got {log_level!r}"
        )

    raw_log_file = get("KAI_LOG_FILE", "")
    log_file = Path(raw_log_file).expanduser() if raw_log_file else None

    data_dir = Path(get("KAI_DATA_DIR", str(PROJECT_ROOT / "data"))).expanduser()

    raw_timeout = get("KAI_BRAIN_TIMEOUT", str(DEFAULT_BRAIN_TIMEOUT))
    try:
        timeout = float(raw_timeout)
    except ValueError as exc:
        raise ConfigError(
            f"KAI_BRAIN_TIMEOUT must be a number, got {raw_timeout!r}"
        ) from exc
    if timeout <= 0:
        raise ConfigError(f"KAI_BRAIN_TIMEOUT must be positive, got {timeout}")

    raw_think = get("KAI_BRAIN_THINK", DEFAULT_BRAIN_THINK).lower()
    if raw_think in ("unset", "none", "default"):
        think: bool | None = None
    elif raw_think in ("1", "true", "yes", "on"):
        think = True
    elif raw_think in ("0", "false", "no", "off"):
        think = False
    else:
        raise ConfigError(
            f"KAI_BRAIN_THINK must be true, false, or unset; got {raw_think!r}"
        )

    context_tokens = _int(
        "KAI_BRAIN_CONTEXT",
        get("KAI_BRAIN_CONTEXT", str(DEFAULT_BRAIN_CONTEXT)),
        minimum=512,
    )
    reserve_tokens = _int(
        "KAI_BRAIN_RESERVE",
        get("KAI_BRAIN_RESERVE", str(DEFAULT_BRAIN_RESERVE)),
        minimum=1,
    )
    if reserve_tokens >= context_tokens:
        raise ConfigError(
            f"KAI_BRAIN_RESERVE ({reserve_tokens}) must be smaller than "
            f"KAI_BRAIN_CONTEXT ({context_tokens}); the reserve comes out of "
            "the window, it is not added to it"
        )

    raw_keep_alive = get("KAI_BRAIN_KEEP_ALIVE", DEFAULT_BRAIN_KEEP_ALIVE)
    keep_alive = None if raw_keep_alive.lower() in ("unset", "none") else raw_keep_alive

    generation = GenerationConfig(
        context_tokens=context_tokens,
        reserve_tokens=reserve_tokens,
        keep_alive=keep_alive,
        preload=_bool(
            "KAI_BRAIN_PRELOAD", get("KAI_BRAIN_PRELOAD", DEFAULT_BRAIN_PRELOAD)
        ),
        max_output_tokens=_optional_int(
            "KAI_BRAIN_MAX_TOKENS", get("KAI_BRAIN_MAX_TOKENS", ""), minimum=1
        ),
        temperature=_optional_float(
            "KAI_BRAIN_TEMPERATURE",
            get("KAI_BRAIN_TEMPERATURE", ""),
            low=0.0,
            high=2.0,
        ),
        top_p=_optional_float(
            "KAI_BRAIN_TOP_P", get("KAI_BRAIN_TOP_P", ""), low=0.0, high=1.0
        ),
        repeat_penalty=_optional_float(
            "KAI_BRAIN_REPEAT_PENALTY",
            get("KAI_BRAIN_REPEAT_PENALTY", ""),
            low=0.0,
            high=2.0,
        ),
        seed=_optional_int("KAI_BRAIN_SEED", get("KAI_BRAIN_SEED", ""), minimum=0),
    )

    brain = BrainConfig(
        provider=get("KAI_BRAIN_PROVIDER", DEFAULT_BRAIN_PROVIDER).lower(),
        model=get("KAI_BRAIN_MODEL", DEFAULT_BRAIN_MODEL),
        base_url=get("KAI_BRAIN_BASE_URL", DEFAULT_BRAIN_BASE_URL).rstrip("/"),
        timeout=timeout,
        think=think,
        generation=generation,
        embed_model=_embed_model(get("KAI_BRAIN_EMBED_MODEL", "")),
        adult_model=get("KAI_BRAIN_ADULT_MODEL", "").strip(),
        adult_judge=get("KAI_BRAIN_ADULT_JUDGE", "").strip(),
        adult_temperature=_optional_float(
            "KAI_BRAIN_ADULT_TEMPERATURE",
            get("KAI_BRAIN_ADULT_TEMPERATURE", ""),
            low=0.0,
            high=2.0,
        )
        or 0.95,
        adult_repeat_penalty=_optional_float(
            "KAI_BRAIN_ADULT_REPEAT_PENALTY",
            get("KAI_BRAIN_ADULT_REPEAT_PENALTY", ""),
            low=0.0,
            high=2.0,
        )
        or 1.2,
    )

    raw_port = get("KAI_BACKEND_PORT", str(DEFAULT_BACKEND_PORT))
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ConfigError(
            f"KAI_BACKEND_PORT must be an integer, got {raw_port!r}"
        ) from exc
    if not 1 <= port <= 65535:
        raise ConfigError(f"KAI_BACKEND_PORT out of range: {port}")

    auth_token = get("KAI_AUTH_TOKEN", "") or None
    if auth_token is not None and len(auth_token) < MIN_TOKEN_LENGTH:
        raise ConfigError(
            f"KAI_AUTH_TOKEN must be at least {MIN_TOKEN_LENGTH} characters; "
            f"generate one with: python -c "
            f"'import secrets; print(secrets.token_urlsafe(32))'"
        )

    device_webhook_secret = get("KAI_DEVICE_WEBHOOK_SECRET", "").strip() or None
    if device_webhook_secret is not None and len(device_webhook_secret) < 32:
        raise ConfigError("KAI_DEVICE_WEBHOOK_SECRET must be at least 32 characters")

    backend = BackendConfig(
        host=get("KAI_BACKEND_HOST", DEFAULT_BACKEND_HOST),
        port=port,
        auth_token=auth_token,
        device_webhook_secret=device_webhook_secret,
        gaming_pc_direct_host=get("KAI_GAMING_PC_DIRECT_HOST", "10.10.10.2").strip(),
        gaming_pc_tailscale_host=get(
            "KAI_GAMING_PC_TAILSCALE_HOST", "100.114.70.81"
        ).strip(),
        mood=_bool("KAI_BACKEND_MOOD", get("KAI_BACKEND_MOOD", DEFAULT_BACKEND_MOOD)),
        motion=_bool("KAI_BACKEND_MOTION", get("KAI_BACKEND_MOTION", "false")),
        prefer_ipv4=_bool("KAI_PREFER_IPV4", get("KAI_PREFER_IPV4", "true")),
        location=get("KAI_LOCATION", "").strip(),
        node_labels=tuple(
            (name.strip(), label.strip())
            for name, _, label in (
                pair.partition("=") for pair in get("KAI_NODE_LABELS", "").split(",")
            )
            if name.strip() and label.strip()
        ),
        pinned=tuple(
            name.strip()
            for name in get("KAI_KNOWLEDGE_PINNED", "").split(",")
            if name.strip()
        ),
        client_base_url=get("KAI_CLIENT_BASE_URL", "").strip().rstrip("/") or None,
    )

    raw_memory = get("KAI_MEMORY_PATH", "")
    memory = MemoryConfig(
        path=(
            Path(raw_memory).expanduser()
            if raw_memory
            else data_dir / DEFAULT_MEMORY_FILENAME
        ),
        distil_enabled=_bool(
            "KAI_MEMORY_DISTIL_ENABLED",
            get("KAI_MEMORY_DISTIL_ENABLED", DEFAULT_MEMORY_DISTIL_ENABLED),
        ),
        distil_idle_minutes=_int(
            "KAI_MEMORY_DISTIL_IDLE_MINUTES",
            get(
                "KAI_MEMORY_DISTIL_IDLE_MINUTES",
                str(DEFAULT_MEMORY_DISTIL_IDLE_MINUTES),
            ),
            minimum=1,
        ),
        consolidate_every_minutes=_minutes(
            "KAI_MEMORY_CONSOLIDATE_EVERY_MINUTES",
            get("KAI_MEMORY_CONSOLIDATE_EVERY_MINUTES", "15"),
        ),
        consolidate_quiet_minutes=_minutes(
            "KAI_MEMORY_CONSOLIDATE_QUIET_MINUTES",
            get("KAI_MEMORY_CONSOLIDATE_QUIET_MINUTES", "10"),
        ),
        distil_idle_seconds=(
            _minutes(
                "KAI_MEMORY_DISTIL_IDLE_SECONDS",
                get("KAI_MEMORY_DISTIL_IDLE_SECONDS", ""),
            )
            if get("KAI_MEMORY_DISTIL_IDLE_SECONDS", "").strip()
            else None
        ),
        distil_on_close=_bool(
            "KAI_MEMORY_DISTIL_ON_CLOSE", get("KAI_MEMORY_DISTIL_ON_CLOSE", "false")
        ),
        distil_max=_int(
            "KAI_MEMORY_DISTIL_MAX",
            get("KAI_MEMORY_DISTIL_MAX", str(DEFAULT_MEMORY_DISTIL_MAX)),
            minimum=1,
        ),
    )

    raw_personality = get("KAI_PERSONALITY_PATH", "")
    personality = PersonalityConfig(
        path=(
            Path(raw_personality).expanduser()
            if raw_personality
            else data_dir / DEFAULT_PERSONALITY_FILENAME
        ),
        personas_dir=Path(get("KAI_PERSONAS_DIR", "~/kai/personas")).expanduser(),
        active_file=data_dir / "active_persona",
        sovits_personas_root=get(
            "KAI_SOVITS_PERSONAS_ROOT", "/workspace/personas"
        ).rstrip("/"),
    )

    speech = SpeechConfig(
        model=get("KAI_SPEECH_MODEL", DEFAULT_SPEECH_MODEL),
        device=get("KAI_SPEECH_DEVICE", DEFAULT_SPEECH_DEVICE),
        compute_type=get("KAI_SPEECH_COMPUTE", DEFAULT_SPEECH_COMPUTE),
        cpu_threads=int(get("KAI_SPEECH_CPU_THREADS", str(DEFAULT_SPEECH_CPU_THREADS))),
        language=get("KAI_SPEECH_LANGUAGE", "") or None,
    )

    # A voice is a name looked up in a directory, like the avatar's models:
    # large binaries kept out of git and out of `data_dir` (which the nightly
    # backup snapshots). A path ending in .onnx is taken as-is.
    raw_voice = get("KAI_VOICE", DEFAULT_VOICE)
    if raw_voice.endswith(".onnx"):
        voice_model = Path(raw_voice).expanduser()
    else:
        voice_dir = Path(get("KAI_VOICE_DIR", DEFAULT_VOICE_DIR)).expanduser()
        voice_model = voice_dir / f"{raw_voice}.onnx"
    voice_engine = get("KAI_VOICE_ENGINE", DEFAULT_VOICE_ENGINE).lower()
    if voice_engine not in VALID_VOICE_ENGINES:
        raise ConfigError(
            f"KAI_VOICE_ENGINE must be one of {sorted(VALID_VOICE_ENGINES)}, "
            f"got {voice_engine!r}"
        )
    sovits_timeout = _optional_float(
        "KAI_SOVITS_TIMEOUT_S",
        get("KAI_SOVITS_TIMEOUT_S", DEFAULT_SOVITS_TIMEOUT_S),
        low=1.0,
        high=600.0,
    )
    voice = VoiceConfig(
        mood_clips_dir=Path(
            get("KAI_VOICE_MOODS_DIR", "~/kai/sovits/sovits_data/moods")
        ).expanduser(),
        sovits_mood_root=get("KAI_SOVITS_MOODS_ROOT", "/workspace/data/moods"),
        model=voice_model,
        engine=voice_engine,
        sovits_url=get("KAI_SOVITS_URL", DEFAULT_SOVITS_URL).rstrip("/"),
        sovits_language=get("KAI_SOVITS_LANGUAGE", DEFAULT_SOVITS_LANGUAGE),
        sovits_timeout_s=sovits_timeout or float(DEFAULT_SOVITS_TIMEOUT_S),
        sovits_temperature=_optional_float(
            "KAI_SOVITS_TEMPERATURE",
            get("KAI_SOVITS_TEMPERATURE", DEFAULT_SOVITS_TEMPERATURE),
            low=0.05,
            high=2.0,
        )
        or float(DEFAULT_SOVITS_TEMPERATURE),
        sovits_top_p=_optional_float(
            "KAI_SOVITS_TOP_P",
            get("KAI_SOVITS_TOP_P", DEFAULT_SOVITS_TOP_P),
            low=0.05,
            high=1.0,
        )
        or float(DEFAULT_SOVITS_TOP_P),
        sovits_top_k=_int(
            "KAI_SOVITS_TOP_K", get("KAI_SOVITS_TOP_K", DEFAULT_SOVITS_TOP_K), minimum=1
        ),
    )

    diary = DiaryConfig(
        enabled=_bool(
            "KAI_DIARY_ENABLED", get("KAI_DIARY_ENABLED", DEFAULT_DIARY_ENABLED)
        ),
        write_at=_time(
            "KAI_DIARY_WRITE_AT", get("KAI_DIARY_WRITE_AT", DEFAULT_DIARY_WRITE_AT)
        ),
        max_words=_int(
            "KAI_DIARY_MAX_WORDS",
            get("KAI_DIARY_MAX_WORDS", str(DEFAULT_DIARY_MAX_WORDS)),
            minimum=50,
        ),
    )

    tools_enabled = _bool(
        "KAI_TOOLS_ENABLED", get("KAI_TOOLS_ENABLED", DEFAULT_TOOLS_ENABLED)
    )

    raw_paths = get("KAI_TOOLS_ALLOWED_PATHS", str(data_dir))
    allowed_paths = tuple(
        Path(part).expanduser().resolve()
        for part in raw_paths.split(":")
        if part.strip()
    )

    tools = ToolsConfig(
        enabled=tools_enabled,
        allowed_paths=allowed_paths,
        confirmation_ttl_seconds=_float_at_least(
            "KAI_TOOLS_CONFIRMATION_TTL",
            get("KAI_TOOLS_CONFIRMATION_TTL", str(DEFAULT_CONFIRMATION_TTL)),
            # A confirmation that expires in under a minute is one nobody can
            # answer, which is the failure this setting exists to prevent.
            minimum=60.0,
        ),
        sites=parse_sites(get("KAI_SITES", ""), get),
        calendar=_calendar(get),
        domains=tuple(
            name.strip().lower()
            for name in get("KAI_DOMAINS", "").split(",")
            if name.strip()
        ),
        cloudflare=_cloudflare(get),
        gmail=_gmail(get),
        dangerous=frozenset(
            name.strip()
            for name in get("KAI_TOOLS_DANGEROUS", "").split(",")
            if name.strip()
        ),
    )

    vision = VisionConfig(
        model=get("KAI_VISION_MODEL", "").strip(),
        base_url=get("KAI_VISION_BASE_URL", "").strip(),
        fallback_base_url=get("KAI_VISION_FALLBACK_BASE_URL", "").strip(),
        keep_alive=get("KAI_VISION_KEEP_ALIVE", "5m").strip() or "5m",
    )

    camera_width = _int(
        "KAI_CAMERA_WIDTH", get("KAI_CAMERA_WIDTH", "1280"), minimum=160
    )
    camera_height = _int(
        "KAI_CAMERA_HEIGHT", get("KAI_CAMERA_HEIGHT", "720"), minimum=120
    )
    if camera_width > 3840 or camera_height > 2160:
        raise ConfigError("KAI_CAMERA_WIDTH/HEIGHT must not exceed 3840x2160")
    camera_timeout = _optional_float(
        "KAI_CAMERA_TIMEOUT_S",
        get("KAI_CAMERA_TIMEOUT_S", "8"),
        low=0.5,
        high=60.0,
    )
    camera = CameraConfig(
        device=Path(get("KAI_CAMERA_DEVICE", "/dev/video0").strip() or "/dev/video0"),
        width=camera_width,
        height=camera_height,
        timeout_s=camera_timeout if camera_timeout is not None else 8.0,
        workload_url=get("KAI_CAMERA_WORKLOAD_URL", "").strip().rstrip("/"),
        live_enabled=_bool(
            "KAI_CAMERA_LIVE_ENABLED", get("KAI_CAMERA_LIVE_ENABLED", "false")
        ),
        interval_s=_int(
            "KAI_CAMERA_INTERVAL_S", get("KAI_CAMERA_INTERVAL_S", "60"), minimum=30
        ),
    )
    deep_think = DeepThinkConfig(
        enabled=_bool("KAI_DEEP_THINK_ENABLED", get("KAI_DEEP_THINK_ENABLED", "false")),
        model=get("KAI_DEEP_THINK_MODEL", "").strip(),
        base_url=get("KAI_DEEP_THINK_BASE_URL", "").strip().rstrip("/"),
        timeout_s=_optional_float(
            "KAI_DEEP_THINK_TIMEOUT_S",
            get("KAI_DEEP_THINK_TIMEOUT_S", "120"),
            low=5.0,
            high=300.0,
        )
        or 120.0,
        context_tokens=_int(
            "KAI_DEEP_THINK_CONTEXT_TOKENS",
            get("KAI_DEEP_THINK_CONTEXT_TOKENS", "8192"),
            minimum=1024,
        ),
    )

    events = EventsConfig(
        producers=frozenset(
            part.strip().lower()
            for part in get("KAI_EVENT_PRODUCERS", "").split(",")
            if part.strip()
        ),
        per_minute=_int(
            "KAI_EVENTS_PER_MINUTE", get("KAI_EVENTS_PER_MINUTE", "120"), minimum=1
        ),
    )

    outbound = OutboundConfig(
        channels=frozenset(
            part.strip().lower()
            for part in get("KAI_OUTBOUND_CHANNELS", "").split(",")
            if part.strip()
        ),
        ntfy_server=get("KAI_NTFY_SERVER", "https://ntfy.sh").strip()
        or "https://ntfy.sh",
        ntfy_topic=get("KAI_NTFY_TOPIC", "").strip(),
        ntfy_token=get("KAI_NTFY_TOKEN", "").strip(),
        webhook_url=get("KAI_OUTBOUND_WEBHOOK_URL", "").strip(),
        webhook_secret=get("KAI_OUTBOUND_WEBHOOK_SECRET", "").strip(),
        per_hour=_int(
            "KAI_OUTBOUND_PER_HOUR", get("KAI_OUTBOUND_PER_HOUR", "20"), minimum=1
        ),
        dedup_minutes=_float_at_least(
            "KAI_OUTBOUND_DEDUP_MINUTES",
            get("KAI_OUTBOUND_DEDUP_MINUTES", "60"),
            minimum=0,
        ),
    )

    task_settings = TasksConfig(
        enabled=_bool("KAI_TASKS_ENABLED", get("KAI_TASKS_ENABLED", "true"))
    )

    self_check = SelfCheckConfig(
        every_minutes=_float_at_least(
            "KAI_SELF_CHECK_MINUTES", get("KAI_SELF_CHECK_MINUTES", "30"), minimum=0
        ),
        min_tokens_per_second=_float_at_least(
            "KAI_SELF_CHECK_MIN_TOKENS_PER_SECOND",
            get("KAI_SELF_CHECK_MIN_TOKENS_PER_SECOND", "10"),
            minimum=0,
        ),
        backup_dir=(
            Path(raw_backup_dest).expanduser()
            if (raw_backup_dest := get("KAI_BACKUP_DEST", "").strip())
            else None
        ),
        max_backup_age_hours=_float_at_least(
            "KAI_BACKUP_MAX_AGE_HOURS",
            get("KAI_BACKUP_MAX_AGE_HOURS", "48"),
            minimum=1,
        ),
    )

    raw_skills_path = get("KAI_SKILLS_PATH", "")
    skills = SkillsConfig(
        path=Path(raw_skills_path).expanduser() if raw_skills_path else None,
        enabled=frozenset(
            part.strip() for part in get("KAI_SKILLS", "").split(",") if part.strip()
        ),
        settings=_skill_settings(environ, file_values),
    )

    nodes = NodesConfig(
        local_name=get("KAI_NODE_NAME", "local").strip() or "local",
        remote=parse_nodes(get("KAI_NODES", "")),
    )

    if camera.live_enabled:
        if not vision.model or not vision.base_url:
            raise ConfigError(
                "KAI_CAMERA_LIVE_ENABLED requires a configured remote vision model"
            )
        vision_node = next(
            (node for node in nodes.remote if node.name == "gaming-pc"), None
        )
        if (
            vision_node is None
            or vision_node.role not in {"vision-only", "vision-deep"}
            or vision_node.runtime != "ollama"
            or vision_node.base_url.rstrip("/") != vision.base_url.rstrip("/")
        ):
            raise ConfigError(
                "camera vision must use the gaming-pc[vision-only|vision-deep] "
                "Ollama node; "
                "local fallback is forbidden"
            )
        if not camera.workload_url:
            raise ConfigError(
                "KAI_CAMERA_LIVE_ENABLED requires KAI_CAMERA_WORKLOAD_URL; "
                "camera processing fails closed without the PC workload monitor"
            )

    if deep_think.enabled:
        deep_node = next((n for n in nodes.remote if n.name == "gaming-pc"), None)
        if (
            not deep_think.model
            or not deep_think.base_url
            or not camera.workload_url
            or deep_node is None
            or deep_node.role != "vision-deep"
            or deep_node.runtime != "ollama"
            or deep_node.base_url.rstrip("/") != deep_think.base_url
            or vision.base_url.rstrip("/") != deep_think.base_url
        ):
            raise ConfigError(
                "Deep Think requires a gaming-pc[vision-deep] Ollama node matching "
                "the vision URL, a model, and the PC workload endpoint"
            )

    # Fail closed. These combinations are not "unusual" - they are an
    # unauthenticated service on a routable address, and warning about it is
    # not enough because nobody reads warnings in a log they never open.
    if not backend.is_loopback and not backend.requires_auth:
        raise ConfigError(
            f"refusing to start: KAI_BACKEND_HOST={backend.host} is reachable "
            "from the network but KAI_AUTH_TOKEN is not set. Either bind to "
            "127.0.0.1 and reach it over Tailscale, or set a token."
        )
    if tools.enabled and not backend.is_loopback and not backend.requires_auth:
        raise ConfigError(
            "refusing to start: tools are enabled on a non-loopback address "
            "without KAI_AUTH_TOKEN"
        )

    return Config(
        env=env,
        log_level=log_level,
        log_file=log_file,
        data_dir=data_dir,
        brain=brain,
        backend=backend,
        memory=memory,
        tools=tools,
        nodes=nodes,
        skills=skills,
        self_check=self_check,
        tasks=task_settings,
        events=events,
        vision=vision,
        camera=camera,
        deep_think=deep_think,
        outbound=outbound,
        personality=personality,
        speech=speech,
        diary=diary,
        voice=voice,
    )
