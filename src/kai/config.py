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
from collections.abc import Mapping
from dataclasses import dataclass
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
# It is not free. The KV cache for qwen3:14b (40 layers, 8 KV heads, head
# dimension 128, fp16) costs about 160 KB per token, so 8192 tokens is roughly
# 1.3 GB of VRAM on top of the model's 9.5 GB - which fits the RTX 3080's
# 11.6 GB, and not much more would. Calculated from the architecture, not
# measured: verify with `nvidia-smi` on the host before raising it.
#
# Halve that cost instead of shortening the window by running the server with
# OLLAMA_KV_CACHE_TYPE=q8_0, which quantizes the cache rather than the
# conversation.
DEFAULT_BRAIN_CONTEXT: Final[int] = 8192

# Held back from the window for the answer. The window holds the prompt and the
# completion together, so a prompt allowed to fill it leaves no room to reply.
DEFAULT_BRAIN_RESERVE: Final[int] = 1024

# How long the backend keeps the model in VRAM after a request.
#
# The single most expensive fact about this machine: the eGPU is on a PCIe 4.0
# x2 link, so loading 9.5 GB of weights takes about 50 seconds, while
# generation once loaded is unaffected at 75.6 tok/s. Residency is therefore
# worth more than every sampling knob in this file combined. The server is
# already started with OLLAMA_KEEP_ALIVE=1h; sending it per request as well
# means the guarantee survives someone restarting the container without it.
DEFAULT_BRAIN_KEEP_ALIVE: Final[str] = "1h"

# Load the model at startup rather than on the first question. The 50 seconds
# is paid either way - this decides whether Kai waits through it or the user
# does.
DEFAULT_BRAIN_PRELOAD: Final[str] = "true"

# The embedding model, for semantic memory recall. Empty means off, and off is
# the default for two reasons: it must be pulled on the host before it exists,
# and it costs VRAM on a card that is already holding 10.8 GB of the 11.6 GB it
# has. Turning it on is therefore a deliberate act with a `ollama pull` in front
# of it - see docs/memory.md. With it unset, recall stays purely lexical, which
# is exactly what it was before.
DEFAULT_BRAIN_EMBED_MODEL: Final[str] = ""

# Loopback by default. The backend has no authentication, so binding it to a
# routable address would expose an unauthenticated path to the model and, later,
# to the tool system. Changing this is a deliberate act.
DEFAULT_BACKEND_HOST: Final[str] = "127.0.0.1"
DEFAULT_BACKEND_PORT: Final[int] = 8765

# One file, so "back it up" is a single cp. Backups are declined for this
# deployment, which makes it more important that recovering by hand is trivial.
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

# The diary writes one entry per finished day; see specs/10-diary.md.
#
# On by default, because a diary nobody switched on is not a feature. The two
# usual objections do not apply here: it costs one generation a day against a
# resident model, which is free at 65 tok/s, and it cannot fail loudly - the
# writer catches its own errors and the day stays owed, so a host with no model
# running simply has no diary rather than a broken backend.
DEFAULT_DIARY_ENABLED: Final[str] = "true"

# Local time, just after midnight, so the day being written about has actually
# finished. The scheduler never writes today - see Diary.catch_up.
DEFAULT_DIARY_WRITE_AT: Final[str] = "00:30"

# The ceiling stated in the prompt, not a truncation. Roughly a page.
DEFAULT_DIARY_MAX_WORDS: Final[int] = 400

# Tools are OFF by default, and that is not timidity. The backend has no
# authentication, so an enabled tool system on a reachable port is an
# unauthenticated path to the user's machine. Turning it on must be a
# deliberate act by a human who has read what it does.
DEFAULT_TOOLS_ENABLED: Final[str] = "false"

LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset(
    {"127.0.0.1", "localhost", "::1", "0:0:0:0:0:0:0:1"}
)

MIN_TOKEN_LENGTH: Final[int] = 16
"""Short enough to type, long enough that guessing is not a strategy."""


def parse_env_file(path: Path = ENV_FILE) -> dict[str, str]:
    """Parse a minimal `KEY=value` file. Missing file yields an empty mapping.

    Deliberately not `python-dotenv`: this is a dozen lines of stdlib, and the
    foundation carries no runtime dependencies. Blank lines and `#` comments are
    skipped; surrounding quotes are stripped.
    """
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

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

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


@dataclass(frozen=True, slots=True)
class SpeechConfig:
    """Speech-to-text settings. Text-to-speech runs on the client device."""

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
    """Where the personality profile lives."""

    path: Path


@dataclass(frozen=True, slots=True)
class ToolsConfig:
    """Settings for the tool system only."""

    enabled: bool
    """Master switch. Off by default; see the note above."""

    allowed_paths: tuple[Path, ...]
    """Roots that file-reading tools may look inside. Everything else is
    refused, including via symlink or `..`."""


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

    @property
    def is_development(self) -> bool:
        return self.env == "development"


def load_config(
    environ: Mapping[str, str] | None = None,
    env_file: Path = ENV_FILE,
) -> Config:
    """Build a `Config`, raising `ConfigError` on invalid values.

    `environ` and `env_file` are injectable so tests never touch the real
    process environment or the developer's actual `.env`.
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
        embed_model=get("KAI_BRAIN_EMBED_MODEL", DEFAULT_BRAIN_EMBED_MODEL) or None,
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

    backend = BackendConfig(
        host=get("KAI_BACKEND_HOST", DEFAULT_BACKEND_HOST),
        port=port,
        auth_token=auth_token,
    )

    raw_memory = get("KAI_MEMORY_PATH", "")
    memory = MemoryConfig(
        path=(
            Path(raw_memory).expanduser()
            if raw_memory
            else data_dir / DEFAULT_MEMORY_FILENAME
        )
    )

    raw_personality = get("KAI_PERSONALITY_PATH", "")
    personality = PersonalityConfig(
        path=(
            Path(raw_personality).expanduser()
            if raw_personality
            else data_dir / DEFAULT_PERSONALITY_FILENAME
        )
    )

    speech = SpeechConfig(
        model=get("KAI_SPEECH_MODEL", DEFAULT_SPEECH_MODEL),
        device=get("KAI_SPEECH_DEVICE", DEFAULT_SPEECH_DEVICE),
        compute_type=get("KAI_SPEECH_COMPUTE", DEFAULT_SPEECH_COMPUTE),
        cpu_threads=int(get("KAI_SPEECH_CPU_THREADS", str(DEFAULT_SPEECH_CPU_THREADS))),
        language=get("KAI_SPEECH_LANGUAGE", "") or None,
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
        personality=personality,
        speech=speech,
        diary=diary,
    )
