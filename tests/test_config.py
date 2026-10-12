from pathlib import Path

import pytest

from kai import config as config_module
from kai.config import Config, load_config, parse_env_file
from kai.errors import ConfigError


def test_defaults_when_environment_is_empty(tmp_path: Path) -> None:
    config = load_config(environ={}, env_file=tmp_path / "missing.env")
    assert config.env == "development"
    assert config.log_level == "INFO"
    assert config.log_file is None
    assert config.is_development


def test_environment_overrides_defaults(tmp_path: Path) -> None:
    config = load_config(
        environ={"KAI_ENV": "production", "KAI_LOG_LEVEL": "debug"},
        env_file=tmp_path / "missing.env",
    )
    assert config.env == "production"
    assert config.log_level == "DEBUG"
    assert not config.is_development


def test_environment_wins_over_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("KAI_LOG_LEVEL=ERROR\n", encoding="utf-8")
    config = load_config(environ={"KAI_LOG_LEVEL": "WARNING"}, env_file=env_file)
    assert config.log_level == "WARNING"


def test_env_file_used_when_environment_is_absent(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("KAI_LOG_LEVEL=ERROR\n", encoding="utf-8")
    config = load_config(environ={}, env_file=env_file)
    assert config.log_level == "ERROR"


def test_empty_value_is_treated_as_absent(tmp_path: Path) -> None:
    """.env.example ships keys with empty values; they must not win."""
    env_file = tmp_path / ".env"
    env_file.write_text("KAI_LOG_LEVEL=\n", encoding="utf-8")
    config = load_config(environ={}, env_file=env_file)
    assert config.log_level == "INFO"


@pytest.mark.parametrize(
    ("environ", "fragment"),
    [
        ({"KAI_ENV": "staging"}, "KAI_ENV"),
        ({"KAI_LOG_LEVEL": "LOUD"}, "KAI_LOG_LEVEL"),
    ],
)
def test_invalid_values_raise(
    tmp_path: Path, environ: dict[str, str], fragment: str
) -> None:
    with pytest.raises(ConfigError, match=fragment):
        load_config(environ=environ, env_file=tmp_path / "missing.env")


def test_live_camera_refuses_a_local_or_unlisted_vision_backend(tmp_path: Path) -> None:
    env = {
        "KAI_CAMERA_LIVE_ENABLED": "true",
        "KAI_CAMERA_WORKLOAD_URL": "http://100.114.70.81:11435/status",
        "KAI_VISION_MODEL": "qwen2.5vl:7b",
        "KAI_VISION_BASE_URL": "http://127.0.0.1:11434",
        "KAI_NODES": "gaming-pc=ollama@http://10.10.10.2:11434",
    }
    with pytest.raises(ConfigError, match="local fallback is forbidden"):
        load_config(environ=env, env_file=tmp_path / "missing.env")


def test_live_camera_accepts_only_the_named_gaming_pc(tmp_path: Path) -> None:
    config = load_config(
        environ={
            "KAI_CAMERA_LIVE_ENABLED": "true",
            "KAI_CAMERA_WORKLOAD_URL": "http://100.114.70.81:11435/status",
            "KAI_VISION_MODEL": "qwen2.5vl:7b",
            "KAI_VISION_BASE_URL": "http://10.10.10.2:11434/",
            "KAI_NODES": "gaming-pc[vision-only]=ollama@http://10.10.10.2:11434",
        },
        env_file=tmp_path / "missing.env",
    )

    assert config.camera.live_enabled
    assert config.camera.interval_s == 60


def test_a_remote_node_can_be_scoped_to_vision_only(tmp_path: Path) -> None:
    config = load_config(
        environ={
            "KAI_NODES": "gaming-pc[vision-only]=ollama@http://10.10.10.2:11434",
        },
        env_file=tmp_path / "missing.env",
    )

    assert config.nodes.remote[0].name == "gaming-pc"
    assert config.nodes.remote[0].role == "vision-only"


@pytest.mark.parametrize("node", ["gaming-pc=ollama", "gaming-pc[vision-only]=echo"])
def test_live_camera_rejects_unscoped_or_wrong_runtime(node):
    with pytest.raises(ConfigError, match="vision-only"):
        load_config(
            environ={
                "KAI_CAMERA_LIVE_ENABLED": "true",
                "KAI_CAMERA_WORKLOAD_URL": "http://pc:11435/status",
                "KAI_VISION_MODEL": "qwen2.5vl:7b",
                "KAI_VISION_BASE_URL": "http://pc:11434",
                "KAI_NODES": f"{node}@http://pc:11434",
            }
        )


@pytest.mark.parametrize(
    "name", ["gaming-pc[vision-only", "gaming-pc]", "gaming-pc[chat]"]
)
def test_malformed_or_unknown_node_scopes_are_rejected(name):
    from kai.config import parse_nodes

    with pytest.raises(ConfigError):
        parse_nodes(f"{name}=ollama@http://pc:11434")


def test_config_is_immutable(tmp_path: Path) -> None:
    config = load_config(environ={}, env_file=tmp_path / "missing.env")
    with pytest.raises(AttributeError):
        config.env = "production"  # type: ignore[misc]


def test_parse_env_file_handles_comments_quotes_and_junk(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n# a comment\nA=1\nB=\"quoted\"\nC='single'\nnot-a-pair\n",
        encoding="utf-8",
    )
    assert parse_env_file(env_file) == {"A": "1", "B": "quoted", "C": "single"}


def test_parse_env_file_missing_returns_empty(tmp_path: Path) -> None:
    assert parse_env_file(tmp_path / "nope.env") == {}


def test_config_type() -> None:
    assert Config.__dataclass_fields__.keys() >= {"env", "log_level", "data_dir"}


# --- generation settings -----------------------------------------------------


def _generation(**environ):
    return load_config(environ=environ, env_file=Path("/nonexistent")).brain.generation


def test_the_context_window_has_a_deliberate_default() -> None:
    """Not Ollama's, which is small enough to silently drop the system prompt
    once memory and history are spliced in.

    16384 is bounded by VRAM rather than by the model, which handles 40960, and
    it only holds with a quantized KV cache on the server - measured on the
    host, 16384 runs at 65.7 tok/s with q8_0 and 15.1 tok/s without, because
    the card runs out of room and spills across the eGPU link. That the link
    loads a model at 2.4 GB/s does not save it: bulk transfer and per-token
    random access are different problems. See the comment on
    DEFAULT_BRAIN_CONTEXT before changing this number."""
    assert _generation().context_tokens == 16384


def test_residency_is_requested_by_default() -> None:
    """Reloading costs ~7 s, measured - not the ~50 s this once claimed.

    Still worth avoiding. Seven seconds of silence before the first word is the
    difference between a conversation and a form submission."""
    assert _generation().keep_alive == "-1"


def test_sampling_is_left_to_the_model_by_default() -> None:
    """Qwen ships sensible settings; overriding them by accident is a quiet
    way to make the model worse."""
    generation = _generation()
    assert generation.temperature is None
    assert generation.top_p is None
    assert generation.repeat_penalty is None
    assert generation.seed is None
    assert generation.max_output_tokens is None


def test_the_context_window_is_configurable() -> None:
    assert _generation(KAI_BRAIN_CONTEXT="16384").context_tokens == 16384


def test_sampling_settings_are_configurable() -> None:
    generation = _generation(
        KAI_BRAIN_TEMPERATURE="0.4",
        KAI_BRAIN_TOP_P="0.9",
        KAI_BRAIN_MAX_TOKENS="512",
        KAI_BRAIN_SEED="7",
    )
    assert generation.temperature == 0.4
    assert generation.top_p == 0.9
    assert generation.max_output_tokens == 512
    assert generation.seed == 7


def test_semantic_recall_can_be_switched_off() -> None:
    """`unset`, not empty.

    `get()` treats an empty value as absent and falls through to the default,
    which is a real model name now - so empty means on, and the off switch has
    to be a word. Regression guard: a default that cannot be turned off is
    worse than one that is merely wrong.
    """
    for word in ("unset", "none", "default", "UNSET"):
        brain = load_config(
            environ={"KAI_BRAIN_EMBED_MODEL": word}, env_file=Path("/nonexistent")
        ).brain
        assert brain.embed_model is None, word

    empty = load_config(
        environ={"KAI_BRAIN_EMBED_MODEL": ""}, env_file=Path("/nonexistent")
    ).brain
    assert empty.embed_model == "embeddinggemma"

    named = load_config(
        environ={"KAI_BRAIN_EMBED_MODEL": "mxbai-embed-large"},
        env_file=Path("/nonexistent"),
    ).brain
    assert named.embed_model == "mxbai-embed-large"


def test_keep_alive_can_be_left_to_the_server() -> None:
    assert _generation(KAI_BRAIN_KEEP_ALIVE="unset").keep_alive is None


def test_preload_can_be_turned_off() -> None:
    assert _generation(KAI_BRAIN_PRELOAD="false").preload is False


def test_the_prompt_budget_is_the_window_less_the_reserve() -> None:
    generation = _generation(KAI_BRAIN_CONTEXT="4096", KAI_BRAIN_RESERVE="1024")
    assert generation.prompt_budget == 3072


def test_a_reserve_larger_than_the_window_is_refused() -> None:
    """It comes out of the window; it is not added to it."""
    with pytest.raises(ConfigError, match="must be smaller than"):
        _generation(KAI_BRAIN_CONTEXT="1024", KAI_BRAIN_RESERVE="2048")


def test_an_absurdly_small_window_is_refused() -> None:
    """Catches a typo before it becomes a mystifying quality regression."""
    with pytest.raises(ConfigError, match="at least 512"):
        _generation(KAI_BRAIN_CONTEXT="64")


def test_a_non_numeric_window_is_refused() -> None:
    with pytest.raises(ConfigError, match="must be an integer"):
        _generation(KAI_BRAIN_CONTEXT="lots")


def test_an_out_of_range_temperature_is_refused() -> None:
    with pytest.raises(ConfigError, match="between"):
        _generation(KAI_BRAIN_TEMPERATURE="11")


def test_a_non_numeric_temperature_is_refused() -> None:
    with pytest.raises(ConfigError, match="must be a number"):
        _generation(KAI_BRAIN_TEMPERATURE="hot")


def test_a_non_boolean_preload_is_refused() -> None:
    with pytest.raises(ConfigError, match="must be true or false"):
        _generation(KAI_BRAIN_PRELOAD="maybe")


def test_embeddings_are_on_by_default() -> None:
    """Assumes `ollama pull embeddinggemma` on the host, which is safe to
    assume because the failure is soft: a model that is not there logs a
    warning and recall falls back to the keyword search it used before."""
    config = load_config(environ={}, env_file=Path("/nonexistent"))
    assert config.brain.embed_model == "embeddinggemma"


def test_the_embedding_model_is_configurable() -> None:
    config = load_config(
        environ={"KAI_BRAIN_EMBED_MODEL": "embeddinggemma"},
        env_file=Path("/nonexistent"),
    )
    assert config.brain.embed_model == "embeddinggemma"


def test_the_embedding_model_reaches_the_adapter() -> None:
    from kai.brain.adapters import build_adapter

    config = load_config(
        environ={"KAI_BRAIN_EMBED_MODEL": "embeddinggemma"},
        env_file=Path("/nonexistent"),
    )
    assert build_adapter(config.brain).embed_model == "embeddinggemma"


# -- outbound ----------------------------------------------------------------


def test_outbound_is_silent_by_default() -> None:
    """Kai says nothing unprompted until somebody names a channel."""
    config = load_config(environ={})
    assert config.outbound.channels == frozenset()
    assert config.outbound.ntfy_topic == ""


def test_outbound_channels_are_read_as_a_list() -> None:
    config = load_config(environ={"KAI_OUTBOUND_CHANNELS": "log, NTFY"})
    assert config.outbound.channels == frozenset({"log", "ntfy"})


def test_ntfy_settings_are_read() -> None:
    config = load_config(
        environ={
            "KAI_NTFY_SERVER": "https://ntfy.internal/",
            "KAI_NTFY_TOPIC": "kai-alerts",
            "KAI_NTFY_TOKEN": "tk_secret",
        }
    )
    assert config.outbound.ntfy_server == "https://ntfy.internal/"
    assert config.outbound.ntfy_topic == "kai-alerts"
    assert config.outbound.ntfy_token == "tk_secret"


def test_outbound_limits_are_read() -> None:
    config = load_config(
        environ={"KAI_OUTBOUND_PER_HOUR": "5", "KAI_OUTBOUND_DEDUP_MINUTES": "0"}
    )
    assert config.outbound.per_hour == 5
    assert config.outbound.dedup_minutes == 0


# -- isolation from the machine ----------------------------------------------


def test_the_suite_cannot_read_a_real_env_file(tmp_path, monkeypatch) -> None:
    """The bug that broke a deploy.

    `load_config` merges an env file underneath whatever `environ` a caller
    passes, and its `env_file` argument used to default to the real `ENV_FILE`
    bound at import. So a test passing only `environ` read whatever `.env` sat
    next to the checkout, and "empty by default" was an assertion about the
    machine rather than about Kai.

    A production host with `KAI_OUTBOUND_CHANNELS` set failed exactly two tests
    and no others - inside `deploy.sh`, which gates on the suite, so a
    correctly configured host was the only kind that could not deploy.

    `conftest.py` now redirects `ENV_FILE` for every test. This proves the
    redirect is what makes that work, by pointing it at a file with real
    content and checking none of it arrives.
    """
    planted = tmp_path / ".env"
    planted.write_text(
        "KAI_OUTBOUND_CHANNELS=ntfy,log\nKAI_NTFY_TOPIC=should-not-be-read\n"
    )
    monkeypatch.setattr(config_module, "ENV_FILE", planted)

    assert load_config(environ={}).outbound.channels == frozenset({"ntfy", "log"})

    # ...and with the autouse fixture's redirect in place, nothing leaks.
    monkeypatch.setattr(config_module, "ENV_FILE", tmp_path / "absent.env")
    assert load_config(environ={}).outbound.channels == frozenset()


def test_an_explicit_env_file_still_wins(tmp_path) -> None:
    """The redirect isolates; it does not take the argument away."""
    planted = tmp_path / "custom.env"
    planted.write_text("KAI_LOG_LEVEL=DEBUG\n")
    assert load_config(environ={}, env_file=planted).log_level == "DEBUG"


def test_parse_env_file_resolves_env_file_at_call_time(tmp_path, monkeypatch) -> None:
    """A default argument is bound once at import, which is what made the
    module constant impossible to redirect."""
    planted = tmp_path / ".env"
    planted.write_text("KAI_ENV=production\n")
    monkeypatch.setattr(config_module, "ENV_FILE", planted)
    assert parse_env_file() == {"KAI_ENV": "production"}


# -- where a client connects --------------------------------------------------


def test_a_client_follows_the_bind_by_default() -> None:
    """Same machine, same interface: one answer serves both questions."""
    config = load_config(environ={})
    assert config.backend.client_url == config.backend.url


def test_a_client_can_be_pointed_somewhere_else() -> None:
    """`host` answered two questions - where to listen and where to look - and
    they stopped having the same answer when the backend bound a tailnet
    address to be reachable from a phone. That silently broke `kai-desktop`,
    which went on asking 127.0.0.1:8765."""
    config = load_config(environ={"KAI_CLIENT_BASE_URL": "http://100.68.170.10:8765/"})
    assert config.backend.client_url == "http://100.68.170.10:8765"
    # The bind is untouched: this is not a way to move the server.
    assert config.backend.host == "127.0.0.1"


def test_pointing_a_client_elsewhere_needs_no_token() -> None:
    """The fail-closed guard is about *binding* to a routable address without
    a token. Connecting to one is not that, and must not trip it."""
    config = load_config(environ={"KAI_CLIENT_BASE_URL": "http://10.0.0.9:8765"})
    assert config.backend.is_loopback is True
    assert config.backend.requires_auth is False
