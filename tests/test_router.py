"""The router.

Two properties carry the module. It must prefer the machine that can answer
soonest when both can do the job at all, and it must return nothing rather than
something wrong.

"Soonest" stopped meaning "nearest" on 2026-09-14, when the second machine moved
onto the same LAN: both now probe within noise of each other, so the tests below
pin residency above distance and distance below it, rather than pinning a rule
that a house move quietly invalidated.
"""

from __future__ import annotations

import pytest

from kai.nodes import Model, Node, Probe, Registry, Runtime
from kai.router import Priority, Router, Task, TaskKind
from kai.router.rules import RULES, preference_index, rule_for


def _model(name, *caps, context=None, size=None, loaded=None, vram=None) -> Model:
    return Model(
        name=name,
        capabilities=tuple(caps),
        context_tokens=context,
        size_bytes=size,
        loaded=loaded,
        vram_bytes=vram,
    )


def _registry(**nodes) -> Registry:
    """Build a registry already probed. `nodes` maps name -> (latency, models)."""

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


QWEN = _model("qwen3:14b", "completion", "tools", "thinking", context=40960)
EMBED = _model("embeddinggemma:latest", "embedding", context=2048)


# -- residency outranks distance ---------------------------------------------

HOT = _model("qwen3:14b", "completion", "tools", context=40960, loaded=True)
COLD = _model("qwen3:14b", "completion", "tools", context=40960, loaded=False)


def test_a_loaded_model_beats_a_nearer_cold_one():
    """The 2 ms saved by going local does not pay for the 7.7 s spent loading."""
    router = Router(_registry(local=(2.0, [COLD]), remote=(4.0, [HOT])))

    route = router.route(TaskKind.CHAT)
    assert route.node.name == "remote"
    assert "already holding it" in route.reason


def test_when_neither_is_loaded_the_nearer_machine_still_wins():
    """Residency ranks above distance; it does not replace it."""
    router = Router(_registry(local=(2.0, [COLD]), remote=(4.0, [COLD])))
    assert router.route(TaskKind.CHAT).node.name == "local"


def test_a_runtime_that_did_not_say_is_not_treated_as_cold():
    """`None` means nobody asked. Ranking it with a known-cold model would
    penalise a runtime for its reporting rather than for its state."""
    silent = _model("qwen3:14b", "completion", "tools", context=40960)
    router = Router(_registry(local=(4.0, [silent]), remote=(2.0, [COLD])))
    assert router.route(TaskKind.CHAT).node.name == "local"


def test_quality_still_leads_with_the_model_rather_than_the_machine():
    """`Priority.QUALITY` is the one way work leaves this machine on purpose,
    and residency must not quietly override it."""
    bigger = _model("qwen3:32b", "completion", "tools", context=131072, loaded=False)
    registry = _registry(local=(2.0, [HOT]), remote=(4.0, [bigger]))

    assert Router(registry).route(TaskKind.CHAT).node.name == "local"
    quality = Router(registry).route(
        Task(kind=TaskKind.CHAT, priority=Priority.QUALITY)
    )
    assert quality.node.name == "remote"
    assert "would load it first" in quality.reason


# -- displacement: what a load would evict -----------------------------------

VL_COLD = _model("qwen2.5vl:7b", "completion", "vision", context=128000, loaded=False)
CHAT_HOT = _model(
    "qwen3:14b", "completion", "tools", context=40960, loaded=True, vram=10_413_995_457
)


def test_vision_avoids_the_card_that_is_holding_the_chat_model():
    """The fault this term was added for, measured on 2026-09-14.

    Both machines have the vision model installed and cold, so residency ties
    and distance used to decide - sending it to the nearer card, which is the
    one holding `qwen3:14b`. Loading 6 GB there evicts the chat model and
    charges the next typed question 9.1 s, which is the exact trade
    `docs/vision.md` exists to avoid.
    """
    router = Router(
        _registry(local=(2.0, [CHAT_HOT, VL_COLD]), remote=(4.0, [VL_COLD])),
    )

    route = router.route(TaskKind.VISION)
    assert route.node.name == "remote"
    assert route.model.name == "qwen2.5vl:7b"


def test_already_having_it_beats_having_room_for_it():
    """Displacement ranks below residency, and must not overturn it. A loaded
    model on a busy card still answers sooner than a cold one on an empty one."""
    here = _model("qwen2.5vl:7b", "completion", "vision", context=128000, loaded=True)
    router = Router(
        _registry(local=(2.0, [CHAT_HOT, here]), remote=(2.0, [VL_COLD])),
    )
    assert router.route(TaskKind.VISION).node.name == "local"


def test_a_node_that_reported_no_vram_numbers_is_not_punished_for_it():
    """Zero displacement reads as "nothing known to be at risk". A runtime that
    does not report `size_vram` is treated like an empty one, because the cost
    of being wrong is a reload rather than a wrong answer."""
    silent = _model(
        "qwen2.5vl:7b", "completion", "vision", context=128000, loaded=False
    )
    router = Router(_registry(local=(2.0, [CHAT_HOT, VL_COLD]), remote=(9.0, [silent])))
    assert router.route(TaskKind.VISION).node.name == "remote"


def test_the_route_says_what_it_would_displace():
    """ "Why that machine" is the question the reason exists for."""
    router = Router(
        _registry(local=(2.0, [CHAT_HOT, VL_COLD]), remote=(4.0, [VL_COLD]))
    )
    local_option = [
        r for r in router.alternatives(TaskKind.VISION) if r.node.name == "local"
    ][0]
    assert "would load it over 10.4 GB" in local_option.reason


# -- capability is a hard filter ---------------------------------------------


def test_embedding_work_does_not_go_to_a_chat_model():
    router = Router(_registry(venus=(10.0, [QWEN, EMBED])))
    assert router.route(TaskKind.EMBEDDING).model.name == "embeddinggemma:latest"


def test_chat_does_not_go_to_an_embedding_model():
    router = Router(_registry(venus=(10.0, [QWEN, EMBED])))
    assert router.route(TaskKind.CHAT).model.name == "qwen3:14b"


def test_no_vision_model_means_no_route():
    """Not the nearest plausible model in the hope it copes."""
    router = Router(_registry(venus=(10.0, [QWEN, EMBED])))
    assert router.route(TaskKind.VISION) is None
    assert router.can(TaskKind.VISION) is False


def test_a_model_that_claimed_nothing_is_taken_at_its_word():
    router = Router(_registry(venus=(10.0, [_model("mystery")])))
    assert router.route(TaskKind.CHAT) is None


def test_tool_calling_will_not_go_to_a_model_without_tools():
    router = Router(_registry(venus=(10.0, [_model("plain:7b", "completion"), QWEN])))
    assert router.route(Task(needs_tools=True)).model.name == "qwen3:14b"


def test_no_tool_capable_model_means_no_route():
    router = Router(_registry(venus=(10.0, [_model("plain:7b", "completion")])))
    assert router.route(Task(needs_tools=True)) is None


# -- context -----------------------------------------------------------------


def test_a_request_too_big_for_every_model_is_refused():
    router = Router(_registry(venus=(10.0, [QWEN])))
    assert router.route(Task(context_tokens=200_000)) is None
    assert router.route(Task(context_tokens=8_000)) is not None


def test_an_unknown_context_length_is_not_permission_to_assume_it_fits():
    """The router can only check what it was told. It must not invent a pass."""
    unknown = _model("mystery:7b", "completion")
    router = Router(_registry(venus=(10.0, [unknown])))
    route = router.route(Task(context_tokens=200_000))
    assert route is not None, "unknown is not a failure either"
    assert route.model.context_tokens is None


def test_the_roomier_model_wins_when_both_fit():
    small = _model("small:7b", "completion", context=4096)
    big = _model("big:7b", "completion", context=131072)
    router = Router(_registry(venus=(10.0, [small, big])))
    assert router.route(TaskKind.CHAT).model.name == "big:7b"


# -- distance, which is the point --------------------------------------------


@pytest.fixture
def both_online():
    """The case that cannot be tested live: the second machine actually up.

    Latencies are the ones measured on 2026-08-25 - 17 ms local, 90 ms through
    the relay. Since the move on 2026-09-14 the second machine is 0.35 ms away
    on the LAN (`docs/network.md`), but these numbers are kept: a wide gap is
    what exercises the ordering, and the router reads whatever the probe
    reports rather than either figure.
    """
    return _registry(
        venus=(17.0, [QWEN]),
        gaming=(90.0, [QWEN, _model("qwen3-coder:30b", "completion", context=262144)]),
    )


def test_the_near_node_wins_when_both_can_serve(both_online):
    """`docs/network.md`, as code."""
    assert Router(both_online).route(TaskKind.CHAT).node.name == "venus"


def test_an_adequate_near_model_beats_a_better_far_one(both_online):
    """Coding prefers a coder model, and only the far node has one. Latency
    priority still keeps the work local."""
    route = Router(both_online).route(TaskKind.CODING)
    assert route.node.name == "venus"
    assert route.model.name == "qwen3:14b"


def test_asking_for_quality_is_what_sends_work_away(both_online):
    """The only way work leaves this machine is somebody asking for that."""
    route = Router(both_online).route(
        Task(kind=TaskKind.CODING, priority=Priority.QUALITY)
    )
    assert route.node.name == "gaming"
    assert route.model.name == "qwen3-coder:30b"


def test_quality_still_will_not_use_an_absent_node():
    registry = _registry(venus=(17.0, [QWEN]), gaming=(None, []))
    route = Router(registry).route(
        Task(kind=TaskKind.CODING, priority=Priority.QUALITY)
    )
    assert route.node.name == "venus"


def test_an_offline_node_is_simply_not_routed_to():
    registry = _registry(venus=(17.0, [QWEN]), gaming=(None, []))
    assert all(r.node.name == "venus" for r in Router(registry).alternatives())


def test_kai_keeps_routing_when_the_far_node_disappears():
    """The behaviour Module 11 exists for, seen from up here."""
    registry = _registry(venus=(17.0, [QWEN]), gaming=(None, []))
    assert Router(registry).route(TaskKind.CHAT) is not None


# -- pinning -----------------------------------------------------------------


def test_a_pinned_model_is_still_checked_for_being_there():
    router = Router(_registry(venus=(10.0, [QWEN])))
    assert router.route(Task(model="qwen3")).model.name == "qwen3:14b"
    assert router.route(Task(model="llama4:70b")) is None


def test_pinning_a_specific_tag_does_not_match_another():
    router = Router(_registry(venus=(10.0, [QWEN])))
    assert router.route(Task(model="qwen3:8b")) is None


# -- failover ----------------------------------------------------------------


def test_alternatives_come_back_in_order(both_online):
    options = Router(both_online).alternatives(TaskKind.CHAT)
    assert [r.node.name for r in options] == ["venus", "gaming", "gaming"]


def test_alternatives_is_empty_rather_than_wrong():
    assert Router(_registry(venus=(10.0, [EMBED]))).alternatives(TaskKind.CHAT) == []


def test_an_empty_registry_routes_nowhere():
    assert Router(Registry()).route() is None


# -- explainability ----------------------------------------------------------


def test_every_route_says_why(both_online):
    for kind in TaskKind:
        route = Router(both_online).route(kind)
        if route is not None:
            assert route.reason, f"{kind} produced a route with no reason"
            assert route.node.name in route.reason


def test_the_reason_names_the_pin_when_pinned():
    route = Router(_registry(venus=(10.0, [QWEN]))).route(Task(model="qwen3"))
    assert "pinned to qwen3" in route.reason


def test_routing_is_deterministic(both_online):
    router = Router(both_online)
    first = [router.route(k) for k in TaskKind]
    second = [router.route(k) for k in TaskKind]
    assert [r.address if r else None for r in first] == [
        r.address if r else None for r in second
    ]


# -- the rules table ---------------------------------------------------------


def test_every_kind_has_a_rule():
    assert set(RULES) == set(TaskKind)


def test_a_preferred_name_outranks_a_plain_one():
    rule = rule_for(TaskKind.CODING)
    assert preference_index("qwen3-coder:30b", rule) < preference_index(
        "qwen3:14b", rule
    )


def test_an_avoided_name_ranks_below_a_plain_one():
    """A general model is a reasonable fallback for a coding question. An
    embedding model is not."""
    rule = rule_for(TaskKind.CODING)
    assert preference_index("qwen3:14b", rule) < preference_index(
        "embeddinggemma", rule
    )


def test_classification_prefers_the_smaller_model():
    small = _model("qwen3:1.7b", "completion", context=40960, size=1_400_000_000)
    big = _model("qwen3:14b", "completion", context=40960, size=9_300_000_000)
    router = Router(_registry(venus=(10.0, [big, small])))
    assert router.route(TaskKind.CLASSIFICATION).model.name == "qwen3:1.7b"
    assert router.route(TaskKind.CHAT).model.name == "qwen3:14b"


def test_a_bare_kind_is_accepted_as_a_task():
    router = Router(_registry(venus=(10.0, [QWEN])))
    assert (
        router.route(TaskKind.CHAT).address
        == router.route(Task(kind=TaskKind.CHAT)).address
    )


def test_a_parameter_count_in_a_name_is_not_a_size_hint():
    """`4b` is a substring of `qwen3:14b`. Matching on it found the large model
    when looking for the small one, which is why sizes come from the node."""
    rule = rule_for(TaskKind.CLASSIFICATION)
    assert preference_index("qwen3:14b", rule) == preference_index("qwen3:1.7b", rule)


def test_with_no_reported_size_classification_does_not_guess():
    """Both unknown, so neither is smaller and the router must not pretend."""
    a = _model("qwen3:14b", "completion", context=40960)
    b = _model("qwen3:1.7b", "completion", context=40960)
    routes = Router(_registry(venus=(10.0, [a, b]))).alternatives(
        TaskKind.CLASSIFICATION
    )
    assert len(routes) == 2


def test_the_router_can_name_a_runtime_the_brain_cannot_speak():
    """A gap, pinned deliberately so it is visible rather than surprising.

    `Runtime` includes `lm-studio` because the registry can probe one. The
    brain's adapter registry does not, so a route naming an LM Studio node
    cannot currently be executed. Module 12's spec makes transport a non-goal,
    and this test exists so that whoever closes the gap notices this line and
    deletes it rather than discovering the problem at runtime.
    """
    from kai.brain.adapters import PROVIDERS
    from kai.nodes import Runtime

    routable = {runtime.value for runtime in Runtime}
    speakable = set(PROVIDERS)
    assert routable - speakable == {"lm-studio"}


# -- a vision model is not a chat model --------------------------------------

VL = _model("qwen2.5vl:7b", "vision", "completion", context=128000)


def test_chat_does_not_go_to_a_vision_model():
    """The live regression this test exists for, on 2026-09-06.

    `qwen2.5vl:7b` and `qwen3:14b` tied on preference - neither name matches a
    preferred or avoided fragment - so the tiebreak decided, and the tiebreak is
    context. The vision model reports 128k against 41k, so it won every ordinary
    chat question. Loading it evicted the chat model from a 12 GB card, ran at
    100% CPU, and took the Ollama container down with it.
    """
    router = Router(_registry(venus=(10.0, [QWEN, VL])))

    assert router.route(TaskKind.CHAT).model.name == "qwen3:14b"


def test_a_loaded_vision_model_still_does_not_take_chat():
    """2026-09-27: residency outranked avoidance under LATENCY, so once the
    vision model was loaded it beat the cold chat model on every message - and
    stayed loaded because it kept being used."""
    hot_vl = _model("qwen2.5vl:7b", "vision", "completion", context=128000, loaded=True)
    cold_qwen = _model("qwen3:14b", "completion", "tools", context=40960, loaded=False)
    router = Router(_registry(venus=(10.0, [hot_vl, cold_qwen])))

    assert router.route(TaskKind.CHAT).model.name == "qwen3:14b"


def test_a_cold_chat_model_elsewhere_beats_a_loaded_vision_model_here():
    hot_vl = _model("qwen2.5vl:7b", "vision", "completion", context=128000, loaded=True)
    cold_qwen = _model("qwen3:14b", "completion", "tools", context=40960, loaded=False)
    router = Router(_registry(venus=(1.0, [hot_vl]), satellite=(4.0, [cold_qwen])))

    route = router.route(TaskKind.CHAT)
    assert (route.node.name, route.model.name) == ("satellite", "qwen3:14b")


def test_reasoning_and_coding_avoid_it_too():
    router = Router(_registry(venus=(10.0, [QWEN, VL])))

    assert router.route(TaskKind.REASONING).model.name == "qwen3:14b"
    assert router.route(TaskKind.CODING).model.name == "qwen3:14b"


def test_a_vision_model_is_still_used_when_it_is_all_there_is():
    """Soft, not a hard filter. A vision model can hold a conversation, and a
    deployment that has only one should still get an answer."""
    router = Router(_registry(venus=(10.0, [VL])))

    assert router.route(TaskKind.CHAT).model.name == "qwen2.5vl:7b"


def test_vision_work_still_goes_to_the_vision_model():
    """The avoidance must not have broken the thing it is named after."""
    router = Router(_registry(venus=(10.0, [QWEN, VL])))

    assert router.route(TaskKind.VISION).model.name == "qwen2.5vl:7b"


def test_vision_only_node_is_never_a_chat_candidate():
    from kai.nodes import NodeStatus

    venus = Node(
        name="venus",
        base_url="venus",
        runtime=Runtime.OLLAMA,
        status=NodeStatus.ONLINE,
        models=(QWEN,),
    )
    gaming = Node(
        name="gaming-pc",
        base_url="gaming",
        runtime=Runtime.OLLAMA,
        role="vision-only",
        status=NodeStatus.ONLINE,
        models=(QWEN, _model("qwen2.5vl:7b", "vision", "completion")),
    )
    router = Router(Registry((venus, gaming)))

    assert router.route(TaskKind.CHAT).node.name == "venus"
    assert router.route(TaskKind.VISION).node.name == "gaming-pc"


@pytest.mark.parametrize("kind", [kind for kind in TaskKind if kind != TaskKind.VISION])
@pytest.mark.parametrize("priority", list(Priority))
def test_a_pinned_model_cannot_bypass_the_satellite_scope(kind, priority):
    from kai.nodes import NodeStatus

    gaming = Node(
        name="gaming-pc",
        base_url="gaming",
        runtime=Runtime.OLLAMA,
        role="vision-only",
        status=NodeStatus.ONLINE,
        models=(_model("test", "completion", "vision", "embedding", "tools"),),
    )
    assert Router(Registry((gaming,))).route(Task(kind, priority, model="test")) is None
