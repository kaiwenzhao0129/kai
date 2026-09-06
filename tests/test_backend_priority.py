"""Module 29: letting work leave this machine, when nobody is waiting.

`Priority.QUALITY` has existed since Module 12, documented as *"the flag that
lets work leave the local machine"*, and was unreachable: `classify()` hardcoded
`LATENCY` on every request, and the only caller that ever passed a priority was
the endpoint that exists to ask the router what it would do.

So the test that matters is the last one here - given a near model and a better
far one, `LATENCY` stays and `QUALITY` goes. Before this module that could not
be made to happen at all.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from kai.backend.interface import Interface, Question
from kai.backend.routing import BrainProvider, Selector, classify
from kai.brain import Brain
from kai.brain.adapters.echo import EchoAdapter
from kai.nodes import Model, Node, Probe, Registry, Runtime
from kai.router import Priority, Router, TaskKind

NEAR = Model(
    name="qwen3:14b", capabilities=("completion", "tools"), context_tokens=40960
)
FAR = Model(
    name="qwen3:72b", capabilities=("completion", "tools"), context_tokens=131072
)


def _registry(**nodes) -> Registry:
    def prober(runtime, base_url, timeout):
        latency, models = nodes[base_url]
        if latency is None:
            return Probe(ok=False, error="unreachable")
        return Probe(ok=True, latency_ms=latency, models=tuple(models))

    registry = Registry(
        [Node(name=name, base_url=name, runtime=Runtime.OLLAMA) for name in nodes],
        prober=prober,
    )
    registry.refresh()
    return registry


# -- the default is unchanged ------------------------------------------------


def test_a_request_still_defaults_to_latency():
    """Most callers do have somebody waiting, so the default has to be that."""
    assert classify("what is a mini PC?").priority is Priority.LATENCY
    assert Question(prompt="hello").task().priority is Priority.LATENCY


def test_it_is_still_never_inferred_from_the_prompt():
    """Module 12 refuses this and Module 29 keeps the refusal. A prompt that
    begs for the best model still gets the nearest one."""
    task = classify("take your time and use the very best model you have")

    assert task.priority is Priority.LATENCY


# -- a caller may state it ---------------------------------------------------


def test_a_caller_may_say_nobody_is_waiting():
    assert classify("anything", priority=Priority.QUALITY).priority is Priority.QUALITY


def test_a_stated_kind_still_carries_the_priority():
    """The branch that does not go through `classify` has to carry it too, and
    is exactly the branch an internal caller uses."""
    question = Question(
        prompt="summarise this", kind=TaskKind.CLASSIFICATION, priority=Priority.QUALITY
    )

    assert question.task().priority is Priority.QUALITY


def test_a_chat_request_defaults_to_latency(client):
    body = client.post("/chat", json={"prompt": "hello"}).json()
    assert body["route"] is not None  # unchanged shape


def test_a_chat_request_may_ask_for_quality(client):
    """The person who does not mind waiting is the one who knows that."""
    response = client.post("/chat", json={"prompt": "hello", "priority": "quality"})
    assert response.status_code == 200


def test_a_chat_request_rejects_a_priority_that_is_not_one(client):
    response = client.post("/chat", json={"prompt": "hello", "priority": "urgent"})
    assert response.status_code == 422


# -- the nightly pass is the caller that honestly has nobody waiting ---------


def test_the_nightly_writer_asks_for_quality(config, monkeypatch):
    from kai.backend import nightly

    asked: list[Priority] = []

    def record(self, prompt, *, kind, system=None, priority=Priority.LATENCY):
        asked.append(priority)
        return "an entry"

    monkeypatch.setattr(Interface, "text", record)
    brain = Brain(EchoAdapter(model="m"))
    interface = Interface(Selector(None, BrainProvider(config, brain)))

    nightly.writer_from(brain, interface)("a voice", "a prompt")

    assert asked == [Priority.QUALITY]


def test_the_nightly_distiller_asks_for_quality(config, monkeypatch):
    from kai.backend import nightly

    asked: list[Priority] = []

    def record(self, prompt, *, kind, system=None, priority=Priority.LATENCY):
        asked.append(priority)
        return "a summary"

    monkeypatch.setattr(Interface, "text", record)
    brain = Brain(EchoAdapter(model="m"))
    interface = Interface(Selector(None, BrainProvider(config, brain)))

    nightly.summariser_from(brain, interface)("a transcript")

    assert asked == [Priority.QUALITY]


# -- the property that was unreachable ---------------------------------------


def test_latency_stays_near_and_quality_goes_far(config):
    """The whole module, in one assertion.

    A near machine with an adequate model and a far one with a better model.
    Under `LATENCY` the near node wins because somebody is waiting; under
    `QUALITY` suitability leads and distance is only a tiebreak, which is the
    only way work ever leaves this machine. Before Module 29 nothing on any real
    path could ask for the second one.
    """
    registry = _registry(local=(5.0, [NEAR]), gaming=(90.0, [FAR]))
    brain = Brain(EchoAdapter(model="configured"))
    selector = Selector(Router(registry), BrainProvider(config, brain))

    near = selector.select(classify("write a summary"))
    far = selector.select(classify("write a summary", priority=Priority.QUALITY))

    assert near.node == "local"
    assert far.node == "gaming"


def test_with_no_second_machine_both_stay_here(config):
    """The honest state of this deployment: `KAI_NODES` is unset, so `QUALITY`
    and `LATENCY` choose the same model and the difference is only that one of
    them *could* choose otherwise."""
    registry = _registry(local=(5.0, [NEAR]))
    brain = Brain(EchoAdapter(model="configured"))
    selector = Selector(Router(registry), BrainProvider(config, brain))

    near = selector.select(classify("write a summary"))
    far = selector.select(classify("write a summary", priority=Priority.QUALITY))

    assert near.node == far.node == "local"


@pytest.mark.parametrize("priority", [Priority.LATENCY, Priority.QUALITY])
def test_an_unreachable_far_machine_never_wins(config, priority):
    """`QUALITY` permits distance; it does not permit guessing. A node that did
    not answer its probe is not present, so it is not a candidate."""
    registry = _registry(local=(5.0, [NEAR]), gaming=(None, []))
    brain = Brain(EchoAdapter(model="configured"))
    selector = Selector(Router(registry), BrainProvider(config, brain))

    chosen = selector.select(replace(classify("write a summary"), priority=priority))

    assert chosen.node == "local"
