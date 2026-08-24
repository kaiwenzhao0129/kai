import pytest

from kai.brain import Brain, Budget, prompts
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


def test_context_sits_between_the_history_and_the_question() -> None:
    """Per-question material goes last, so message[0] stays byte-stable.

    The server's KV cache is reused for the longest common prefix of
    consecutive requests. Anything that varies per turn must therefore sit
    behind everything that does not.
    """
    brain = _brain()
    history = [
        Message(role="user", content="first"),
        Message(role="assistant", content="answer"),
    ]
    messages = brain.build_messages(
        "second", system="be terse", history=history, context="you remember X"
    )
    assert [m.role for m in messages] == [
        "system",
        "user",
        "assistant",
        "system",
        "user",
    ]
    assert messages[0].content == "be terse"
    assert messages[-2].content == "you remember X"
    assert messages[-1].content == "second"


def test_no_context_means_no_extra_message() -> None:
    brain = _brain()
    assert len(brain.build_messages("hi", system="s")) == 2
    assert len(brain.build_messages("hi", system="s", context="")) == 2
    assert len(brain.build_messages("hi", system="s", context=None)) == 2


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


# --- context budget ----------------------------------------------------------


def _budgeted(adapter, context: int = 100, reserve: int = 20) -> Brain:
    return Brain(
        adapter,
        system_prompt="S" * 35,
        budget=Budget(context_tokens=context, reserve_tokens=reserve),
    )


def test_a_brain_without_a_budget_sends_everything(adapter) -> None:
    """Budgeting is opt-in; a hand-built Brain behaves exactly as before."""
    brain = Brain(adapter, system_prompt="S")
    messages = [Message(role="user", content="x" * 5000)]
    brain.complete(messages)
    assert adapter.seen[-1] == messages


def test_an_over_long_conversation_is_trimmed_before_sending(adapter) -> None:
    brain = _budgeted(adapter)
    history = [
        Message(role="user" if i % 2 == 0 else "assistant", content=f"{i}" * 35)
        for i in range(8)
    ]
    brain.complete(brain.build_messages("Q" * 35, history=history))
    sent = adapter.seen[-1]
    assert len(sent) < len(history) + 2
    assert sent[0].role == "system"
    assert sent[-1].content.startswith("Q")


def test_trimming_also_covers_conversations_the_brain_did_not_assemble(
    adapter,
) -> None:
    """The agent loop builds its own message list and appends up to 4000
    characters of tool output per iteration — the largest single source of
    overflow in the codebase. A check in `build_messages()` would miss it."""
    brain = _budgeted(adapter)
    conversation = [
        Message(role="system", content="S" * 35),
        Message(role="user", content="Q" * 35),
        *[
            Message(role="tool", content="t" * 4000, tool_name="read_file")
            for _ in range(3)
        ],
    ]
    brain.complete(conversation)
    assert len(adapter.seen[-1]) < len(conversation)


def test_streaming_is_budgeted_too(adapter) -> None:
    """Otherwise the streaming path is the one that overflows."""
    brain = _budgeted(adapter)
    history = [
        Message(role="user" if i % 2 == 0 else "assistant", content=f"{i}" * 35)
        for i in range(8)
    ]
    list(brain.complete_stream(brain.build_messages("Q" * 35, history=history)))
    assert len(adapter.seen[-1]) < len(history) + 2


def test_the_budget_is_visible_to_callers(adapter) -> None:
    assert _budgeted(adapter).budget.prompt_limit == 80


def test_a_low_estimate_is_reported(adapter, caplog) -> None:
    """The budget runs on an estimate. An estimate nobody checks drifts."""
    adapter.prompt_tokens = 5000
    brain = Brain(adapter, system_prompt="S")
    with caplog.at_level("WARNING"):
        brain.complete([Message(role="user", content="hi")])
    assert "prompt estimate was low" in caplog.text


def test_an_accurate_estimate_is_not_reported(adapter, caplog) -> None:
    adapter.prompt_tokens = 5
    brain = Brain(adapter, system_prompt="S")
    with caplog.at_level("WARNING"):
        brain.complete([Message(role="user", content="hi")])
    assert "prompt estimate was low" not in caplog.text


# --- preloading --------------------------------------------------------------


def test_warm_reports_false_when_there_is_nothing_to_preload(adapter) -> None:
    """An echo backend has no weights to load. Not a failure."""
    assert Brain(adapter, system_prompt="S").warm() is False


def test_warm_delegates_to_a_backend_that_can_preload(adapter) -> None:
    calls: list[int] = []
    adapter.warm = lambda: (calls.append(1), True)[1]
    assert Brain(adapter, system_prompt="S").warm() is True
    assert len(calls) == 1


def test_from_config_gives_the_brain_a_budget() -> None:
    brain = Brain.from_config(
        load_config(environ={"KAI_BRAIN_PROVIDER": "echo", "KAI_BRAIN_CONTEXT": "4096"})
    )
    assert brain.budget.context_tokens == 4096


# --- embeddings --------------------------------------------------------------


def test_a_brain_without_an_embedding_model_says_so(adapter) -> None:
    assert Brain(adapter, system_prompt="S").supports_embedding() is False


def test_embedding_without_a_model_is_a_clear_error(adapter) -> None:
    with pytest.raises(BrainError, match="no embedding model"):
        Brain(adapter, system_prompt="S").embed(["hi"])


def _embedding_adapter(adapter):
    adapter.embed_model = "embed-model"
    adapter.embed = lambda texts: [[0.1, 0.2] for _ in texts]
    return adapter


def test_a_brain_with_an_embedding_model_can_embed(adapter) -> None:
    brain = Brain(_embedding_adapter(adapter), system_prompt="S")
    assert brain.supports_embedding() is True
    assert brain.embed(["one", "two"]) == [[0.1, 0.2], [0.1, 0.2]]


def test_the_embedding_model_is_visible_to_memory(adapter) -> None:
    """Memory records it so it can tell when the model changed and its stored
    vectors are no longer comparable."""
    brain = Brain(_embedding_adapter(adapter), system_prompt="S")
    assert brain.embed_model == "embed-model"


def test_an_adapter_that_can_embed_but_has_no_model_reports_false(adapter) -> None:
    """Two conditions, not one — otherwise every caller discovers the missing
    configuration by exception."""
    adapter.embed = lambda texts: []
    adapter.embed_model = None
    assert Brain(adapter, system_prompt="S").supports_embedding() is False
