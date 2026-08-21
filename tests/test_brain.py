import pytest

from kai.brain import Brain, prompts
from kai.brain.adapters import EchoAdapter, build_adapter
from kai.brain.messages import Message
from kai.config import BrainConfig, load_config
from kai.errors import BrainError


def _brain() -> Brain:
    return Brain(EchoAdapter(model="test-model"))


def test_ask_returns_text() -> None:
    assert _brain().ask("hello") == "echo: hello"


def test_ask_is_stateless() -> None:
    """The brain must not remember anything — that is memory's job."""
    brain = _brain()
    brain.ask("first")
    messages = brain.build_messages("second")
    assert [m.content for m in messages if m.role == "user"] == ["second"]


def test_history_is_caller_supplied() -> None:
    brain = _brain()
    history = [
        Message(role="user", content="first"),
        Message(role="assistant", content="reply"),
    ]
    messages = brain.build_messages("second", history=history)
    assert [m.role for m in messages] == [
        "system",
        "user",
        "assistant",
        "user",
    ]


def test_system_prompt_defaults_from_file() -> None:
    messages = _brain().build_messages("hi")
    assert messages[0].role == "system"
    assert "Kai" in messages[0].content


def test_system_prompt_can_be_overridden() -> None:
    messages = _brain().build_messages("hi", system="be terse")
    assert messages[0].content == "be terse"


def test_empty_system_prompt_is_omitted() -> None:
    brain = Brain(EchoAdapter(), system_prompt="")
    assert [m.role for m in brain.build_messages("hi")] == ["user"]


def test_from_config_selects_provider() -> None:
    config = load_config(environ={"KAI_BRAIN_PROVIDER": "echo"})
    brain = Brain.from_config(config)
    assert brain.provider == "echo"


def test_from_config_accepts_brain_section_directly() -> None:
    section = BrainConfig(provider="echo", model="m", base_url="http://x", timeout=1.0)
    assert Brain.from_config(section).provider == "echo"


def test_unknown_provider_is_rejected() -> None:
    section = BrainConfig(
        provider="telepathy", model="m", base_url="http://x", timeout=1.0
    )
    with pytest.raises(BrainError, match="unknown brain provider"):
        build_adapter(section)


def test_ollama_is_the_default_provider() -> None:
    assert load_config(environ={}).brain.provider == "ollama"


def test_prompts_load_and_list() -> None:
    assert "Kai" in prompts.load()
    assert prompts.DEFAULT_SYSTEM in prompts.available()


def test_unknown_prompt_raises() -> None:
    with pytest.raises(FileNotFoundError):
        prompts.load("nope.md")


def test_think_defaults_to_false_for_responsiveness() -> None:
    """Measured: 398 tokens/5.9s thinking vs 22/0.3s not, same answer."""
    assert load_config(environ={}).brain.think is False


def test_think_can_be_unset_to_leave_model_default() -> None:
    assert load_config(environ={"KAI_BRAIN_THINK": "unset"}).brain.think is None


def test_invalid_think_is_rejected() -> None:
    from kai.errors import ConfigError

    with pytest.raises(ConfigError, match="KAI_BRAIN_THINK"):
        load_config(environ={"KAI_BRAIN_THINK": "maybe"})
