"""Module 22: the router deciding something.

Module 12 has been tested since it was written, and every one of those tests
asks it a question directly. None of them proves that anything *else* asks it,
which was exactly the defect: a subsystem that worked perfectly and was wired to
nothing. So most of what follows is about the join rather than about routing -
that a chat request reaches the model the router named, and that every way of
failing to reach it ends in an answer rather than an error page.
"""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest

from kai.backend.routing import BrainProvider, Selector, classify
from kai.brain import Brain
from kai.brain.adapters.echo import EchoAdapter
from kai.errors import BrainError
from kai.nodes import Model, Node, Probe, Registry, Runtime
from kai.observability import Recorder
from kai.router import Priority, Router, TaskKind

QWEN = Model(
    name="qwen3:14b",
    capabilities=("completion", "tools", "thinking"),
    context_tokens=40960,
)
CODER = Model(
    name="qwen2.5-coder:7b", capabilities=("completion", "tools"), context_tokens=32768
)
EMBED = Model(name="embeddinggemma:latest", capabilities=("embedding",))


def _registry(runtime=Runtime.OLLAMA, **nodes) -> Registry:
    """A registry already probed. `nodes` maps name -> (latency, models)."""

    def prober(_runtime, base_url, timeout):
        latency, models = nodes[base_url]
        if latency is None:
            return Probe(ok=False, error="unreachable")
        return Probe(ok=True, latency_ms=latency, models=tuple(models))

    registry = Registry(
        [Node(name=name, base_url=name, runtime=runtime) for name in nodes],
        prober=prober,
    )
    registry.refresh()
    return registry


@pytest.fixture
def default_brain() -> Brain:
    return Brain(EchoAdapter(model="configured-model"), system_prompt="SYS")


@pytest.fixture
def routed_config(config):
    """Config naming the local node and the configured model, as production does."""
    return replace(config, brain=replace(config.brain, model="configured-model"))


def _selector(registry, routed_config, default_brain, **kwargs) -> Selector:
    provider = BrainProvider(routed_config, default_brain, **kwargs)
    return Selector(Router(registry) if registry is not None else None, provider)


# -- classification ----------------------------------------------------------


def test_ordinary_conversation_is_chat():
    assert classify("what is a mini PC?").kind is TaskKind.CHAT


def test_a_fenced_block_is_coding():
    assert classify("why does this fail?\n```py\nx=1\n```").kind is TaskKind.CODING


def test_asking_for_a_function_is_coding():
    assert classify("write a function that reverses a list").kind is TaskKind.CODING


def test_reasoning_is_never_inferred():
    """Module 12 defines REASONING as the caller saying so.

    Guessing it from the prompt is the router guessing from the prompt, which is
    the one thing that module refuses to do. A prompt begging for it still comes
    back as chat.
    """
    task = classify("think very carefully and reason step by step about this")
    assert task.kind is TaskKind.CHAT


def test_a_person_is_always_waiting():
    """`QUALITY` is what lets work leave the machine, so it is never inferred."""
    assert classify("anything").priority is Priority.LATENCY


def test_tools_are_carried_into_the_task():
    assert classify("x", use_tools=True).needs_tools is True


# -- the brain provider ------------------------------------------------------


def test_one_brain_per_address_reused(routed_config, default_brain):
    """Construction builds an adapter and an HTTP client. Once per address."""
    provider = BrainProvider(routed_config, default_brain)
    route = Router(_registry(venus=(10.0, [QWEN]))).route(TaskKind.CHAT)

    first = provider.for_route(route)
    second = provider.for_route(route)

    assert first is second
    assert provider.count == 1
    assert first.model == "qwen3:14b"


def test_the_configured_model_is_not_built_twice(routed_config, default_brain):
    """Routing to the model config already named returns the brain that exists.

    Otherwise the default would have a twin with its own observer and budget,
    and which of the two answered would depend on whether a route was found.
    """
    registry = _registry(
        local=(10.0, [Model(name="configured-model", capabilities=("completion",))])
    )
    provider = BrainProvider(routed_config, default_brain)
    route = Router(registry).route(TaskKind.CHAT)

    assert provider.for_route(route) is default_brain
    assert provider.count == 0


def test_a_routed_brain_records_against_the_node_that_served_it(
    routed_config, default_brain
):
    """The `node` column is a constant until something sets it per route."""
    recorder = Recorder.in_memory(node="local")
    provider = BrainProvider(
        routed_config,
        default_brain,
        observer_for=lambda node: recorder.for_node(node).observe,
    )
    route = Router(_registry(venus=(10.0, [QWEN]))).route(TaskKind.CHAT)

    brain = provider.for_route(route)
    brain._observer(type("C", (), {"model": "qwen3:14b", "tokens": 3})())

    assert [g.node for g in recorder.generations()] == ["venus"]


# -- selection ---------------------------------------------------------------


def test_a_route_reaches_the_model_it_names(routed_config, default_brain):
    """The defect this module exists for: the router deciding something."""
    selector = _selector(_registry(venus=(10.0, [QWEN])), routed_config, default_brain)

    answered, selection = selector.call(classify("hello"), lambda brain: brain.model)

    assert answered == "qwen3:14b"
    assert selection.fell_back is False
    assert selection.node == "venus"


def test_coding_and_chat_can_land_on_different_models(routed_config, default_brain):
    """Routing that cannot change the answer is routing that decides nothing."""
    registry = _registry(venus=(10.0, [QWEN, CODER]))
    selector = _selector(registry, routed_config, default_brain)

    chat, _ = selector.call(classify("how are you?"), lambda brain: brain.model)
    code, _ = selector.call(
        classify("fix the bug in this function"), lambda brain: brain.model
    )

    assert chat == "qwen3:14b"
    assert code == "qwen2.5-coder:7b"


def test_no_route_falls_back_to_the_configured_brain(
    routed_config, default_brain, caplog
):
    """`None` from Module 12 must not become an error page."""
    registry = _registry(venus=(10.0, [EMBED]))  # nothing that can hold a conversation
    selector = _selector(registry, routed_config, default_brain)

    with caplog.at_level(logging.INFO):
        answered, selection = selector.call(
            classify("hello"), lambda brain: brain.model
        )

    assert answered == "configured-model"
    assert selection.fell_back is True
    assert "no route" in selection.reason
    assert any("configured model" in record.message for record in caplog.records)


def test_no_router_at_all_still_answers(routed_config, default_brain):
    selector = _selector(None, routed_config, default_brain)
    answered, selection = selector.call(classify("hello"), lambda brain: brain.model)
    assert answered == "configured-model"
    assert selection.fell_back is True


def test_an_unreachable_node_falls_back_rather_than_failing(
    routed_config, default_brain
):
    """A registry is a snapshot, not a promise.

    The node answered a probe seconds ago. It can still be gone by the time
    something tries to use it, and that must cost a slower answer rather than
    the answer.
    """
    selector = _selector(_registry(venus=(10.0, [QWEN])), routed_config, default_brain)
    tried: list[str] = []

    def work(brain: Brain) -> str:
        tried.append(brain.model)
        if brain.model == "qwen3:14b":
            raise BrainError("connection refused")
        return brain.model

    answered, selection = selector.call(classify("hello"), work)

    assert tried == ["qwen3:14b", "configured-model"]
    assert answered == "configured-model"
    assert selection.fell_back is True
    assert "failed mid-request" in selection.reason


def test_the_fallback_is_not_retried_forever(routed_config, default_brain):
    """One retry. A second attempt at what just raised takes twice as long to
    return the same error."""
    selector = _selector(None, routed_config, default_brain)
    attempts: list[str] = []

    def work(brain: Brain) -> str:
        attempts.append(brain.model)
        raise BrainError("still broken")

    with pytest.raises(BrainError):
        selector.call(classify("hello"), work)

    assert attempts == ["configured-model"]


def test_a_route_that_cannot_be_built_falls_back(routed_config, default_brain):
    """A runtime with no adapter is a real route Kai cannot speak to.

    The route is sound - a node that answered, serving a model that fits. What
    is missing is a way to talk to it, and that is a fallback rather than a
    routing failure, so it must not surface as one.
    """
    registry = _registry(runtime=Runtime.LM_STUDIO, venus=(10.0, [QWEN]))
    selector = _selector(registry, routed_config, default_brain)

    answered, selection = selector.call(classify("hello"), lambda brain: brain.model)

    assert answered == "configured-model"
    assert selection.fell_back is True
    assert "cannot reach venus" in selection.reason


# -- streaming ---------------------------------------------------------------


def test_a_runtime_that_is_not_even_an_enum_falls_back(routed_config, default_brain):
    """Nothing in this module may be the thing that raises.

    A registry loaded from somewhere unexpected could hold a bare string where a
    `Runtime` belongs. That is a fallback like any other, not an
    `AttributeError` escaping into the request.
    """
    registry = _registry(runtime="nonesuch", venus=(10.0, [QWEN]))
    selector = _selector(registry, routed_config, default_brain)

    answered, selection = selector.call(classify("hello"), lambda brain: brain.model)

    assert answered == "configured-model"
    assert selection.fell_back is True


def test_a_stream_falls_back_before_the_first_fragment(routed_config, default_brain):
    selector = _selector(_registry(venus=(10.0, [QWEN])), routed_config, default_brain)
    seen: list = []

    def work(brain: Brain):
        if brain.model == "qwen3:14b":
            raise BrainError("connection refused")
        yield from ("one ", "two")

    assert "".join(selector.stream(classify("hi"), work, on_select=seen.append)) == (
        "one two"
    )
    assert [s.fell_back for s in seen] == [False, True]


def test_a_stream_is_not_restarted_once_it_has_spoken(routed_config, default_brain):
    """Two beginnings of two different replies, with no way to tell them apart,
    is worse than the failure it is trying to hide."""
    selector = _selector(_registry(venus=(10.0, [QWEN])), routed_config, default_brain)

    def work(brain: Brain):
        yield "half an answer"
        raise BrainError("died mid-sentence")

    stream = selector.stream(classify("hi"), work)
    assert next(stream) == "half an answer"
    with pytest.raises(BrainError):
        next(stream)


# -- end to end, through HTTP ------------------------------------------------


def _client(config, registry, **kwargs):
    from fastapi.testclient import TestClient

    from kai.backend.app import create_app
    from kai.brain.adapters.echo import EchoAdapter

    app = create_app(
        config=config,
        brain=Brain(EchoAdapter(model=config.brain.model), system_prompt="SYS"),
        nodes=registry,
        **kwargs,
    )
    return TestClient(app)


def test_the_reason_reaches_the_reply(
    config, memory, tools, personality, planner, speech, diary
):
    """Module 12 built `reason` for "why did it use the small model".

    That question is asked of a reply. Until this module it could only be
    answered by the endpoint that exists to ask the router, which is not where
    anybody is standing when they want to know.
    """
    registry = _registry(
        local=(9.0, [Model(name=config.brain.model, capabilities=("completion",))])
    )
    with _client(
        config,
        registry,
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    ) as client:
        body = client.post("/chat", json={"prompt": "hello"}).json()

    assert body["route"]["node"] == "local"
    assert body["route"]["model"] == config.brain.model
    assert body["route"]["fell_back"] is False
    assert "local is online" in body["route"]["reason"]


def test_a_reply_with_nothing_to_route_to_says_so(
    config, memory, tools, personality, planner, speech, diary
):
    """The degraded case is reported, not hidden. An empty registry is the
    ordinary state of a fresh install, and it still has to answer."""
    with _client(
        config,
        _registry(),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    ) as client:
        body = client.post("/chat", json={"prompt": "hello"}).json()

    assert body["text"]
    assert body["route"]["fell_back"] is True
    assert "no route" in body["route"]["reason"]
