"""The node registry.

The happy path is the boring one. What matters is that a node being absent is
ordinary rather than exceptional, because `docs/network.md` measured the second
machine serving nothing - which is the state Kai will find it in most days. It
was at another site behind a relay when that was written; since 2026-09-14 it is
on the same LAN and still serving nothing, which changes the reason and not the
test.
"""

from __future__ import annotations

import logging

import pytest

from kai.config import ConfigError, parse_nodes
from kai.errors import NodeNotFoundError
from kai.nodes import Model, Node, Probe, Registry, Runtime
from kai.nodes.models import NodeStatus


def test_node_registration_log_redacts_url_credentials_and_query(caplog) -> None:
    node = _node(
        url="https://kai:credential-secret@runtime.example:11434/v1?api_key=query-secret"
    )
    with caplog.at_level(logging.INFO, logger="kai.nodes"):
        Registry().register(node)

    assert "https://runtime.example:11434" in caplog.text
    assert "credential-secret" not in caplog.text
    assert "query-secret" not in caplog.text


def test_unexpected_probe_failure_does_not_echo_exception_or_url_secrets(
    monkeypatch, caplog
) -> None:
    from kai.nodes import probes

    def fail(_url, _timeout):
        raise RuntimeError("body included query-secret")

    monkeypatch.setitem(probes.PROBES, Runtime.OLLAMA, fail)
    with caplog.at_level(logging.WARNING, logger="kai.nodes.probes"):
        result = probes.probe(
            Runtime.OLLAMA,
            "https://kai:credential-secret@runtime.example:11434?api_key=query-secret",
        )

    assert result.error == "probe failed (RuntimeError)"
    assert "runtime.example:11434" in caplog.text
    assert "credential-secret" not in caplog.text
    assert "query-secret" not in caplog.text
    assert "body included" not in caplog.text


def test_expected_network_errors_do_not_echo_url_or_reason_secrets(monkeypatch) -> None:
    from urllib.error import URLError

    from kai.nodes import probes

    def fail(_url, _timeout):
        raise URLError("query-secret")

    monkeypatch.setattr(probes, "_get_json", fail)
    result = probes.probe_ollama(
        "https://kai:credential-secret@runtime.example:11434?api_key=query-secret"
    )

    assert result.error == "unreachable"
    assert "credential-secret" not in result.error
    assert "query-secret" not in result.error


def test_residency_debug_log_redacts_configured_url(monkeypatch, caplog) -> None:
    from urllib.error import URLError

    from kai.nodes import probes

    def answer(url, _timeout):
        if url.endswith("/api/tags"):
            return {"models": [{"name": "test-model"}]}
        raise URLError("private-reason")

    monkeypatch.setattr(probes, "_get_json", answer)
    with caplog.at_level(logging.DEBUG, logger="kai.nodes.probes"):
        result = probes.probe_ollama(
            "https://kai:credential-secret@runtime.example:11434/token-path?api_key=query-secret"
        )

    assert result.ok and result.models[0].loaded is None
    assert "runtime.example:11434" in caplog.text
    for secret in ("credential-secret", "query-secret", "token-path", "private-reason"):
        assert secret not in caplog.text


def _node(name="venus", runtime=Runtime.OLLAMA, url="http://x:11434") -> Node:
    return Node(name=name, base_url=url, runtime=runtime)


def _prober(**by_name):
    """A prober returning a prepared answer per node url, recording calls."""
    calls: list[str] = []

    def probe(runtime, base_url, timeout):
        calls.append(base_url)
        return by_name.get(base_url, Probe(ok=False, error="not configured"))

    probe.calls = calls
    return probe


def _up(*models, latency=10.0) -> Probe:
    return Probe(
        ok=True,
        models=tuple(
            m if isinstance(m, Model) else Model(name=m, capabilities=("completion",))
            for m in models
        ),
        latency_ms=latency,
    )


# -- residency ---------------------------------------------------------------


def test_what_is_installed_and_what_is_loaded_are_different_questions(monkeypatch):
    """`/api/tags` answers the first, `/api/ps` the second, and only the second
    one predicts whether a call waits 7.7 s for a model to load."""
    from kai.nodes import probes

    def fake(url, timeout):
        if url.endswith("/api/tags"):
            return {"models": [{"name": "qwen3:14b"}, {"name": "moondream:latest"}]}
        assert url.endswith("/api/ps")
        return {"models": [{"name": "qwen3:14b"}]}

    monkeypatch.setattr(probes, "_get_json", fake)

    result = probes.probe_ollama("http://x:11434")
    assert {m.name: m.loaded for m in result.models} == {
        "qwen3:14b": True,
        "moondream:latest": False,
    }


def test_a_node_that_will_not_say_what_is_loaded_is_still_up(monkeypatch):
    """Residency is extra information, not a health check.

    An older runtime with no `/api/ps` is a node that works and does not say;
    turning that into an outage would be the probe inventing one. `loaded` stays
    `None` rather than becoming `False`, because the router ranks those
    differently and guessing here would be a lie with a knock-on.
    """
    from kai.nodes import probes

    def fake(url, timeout):
        if url.endswith("/api/tags"):
            return {"models": [{"name": "qwen3:14b"}]}
        raise OSError("no such endpoint")

    monkeypatch.setattr(probes, "_get_json", fake)

    result = probes.probe_ollama("http://x:11434")
    assert result.ok
    assert result.models[0].loaded is None


def test_the_node_already_holding_the_model_wins_over_the_nearer_one():
    """Measured on 2026-09-14: the two machines answered 2 ms apart and a cold
    start cost 7.7 s. Preferring the nearer cold node trades three orders of
    magnitude for one."""
    loaded = Model(name="qwen3:14b", capabilities=("completion",), loaded=True)
    cold = Model(name="qwen3:14b", capabilities=("completion",), loaded=False)
    registry = Registry(
        [_node("local", url="near"), _node("gaming-pc", url="far")],
        prober=_prober(near=_up(cold, latency=2.0), far=_up(loaded, latency=4.0)),
    )
    registry.refresh()

    assert registry.best_for(model="qwen3:14b").name == "gaming-pc"


def test_being_present_still_outranks_holding_the_model():
    """A model in VRAM on a machine that is swapping is not a bargain."""
    loaded = Model(name="qwen3:14b", capabilities=("completion",), loaded=True)
    cold = Model(name="qwen3:14b", capabilities=("completion",), loaded=False)
    registry = Registry(
        [_node("local", url="near"), _node("gaming-pc", url="far")],
        prober=_prober(near=_up(cold, latency=2.0), far=_up(loaded, latency=900.0)),
    )
    registry.refresh()

    assert registry.get("gaming-pc").status is NodeStatus.DEGRADED
    assert registry.best_for(model="qwen3:14b").name == "local"


# -- status ------------------------------------------------------------------


def test_a_registered_node_starts_unknown_not_offline():
    """Nobody has looked. That is not the same as having looked and failed."""
    registry = Registry([_node()])
    assert registry.get("venus").status is NodeStatus.UNKNOWN
    assert registry.present() == []


def test_a_node_that_answers_is_online():
    registry = Registry(
        [_node()], prober=_prober(**{"http://x:11434": _up("qwen3:14b")})
    )
    node = registry.refresh()[0]
    assert node.status is NodeStatus.ONLINE
    assert node.latency_ms == 10.0
    assert node.last_seen is not None
    assert node.error is None


def test_a_node_that_does_not_answer_is_offline_with_a_reason():
    registry = Registry(
        [_node()],
        prober=_prober(**{"http://x:11434": Probe(ok=False, error="timed out")}),
    )
    node = registry.refresh()[0]
    assert node.status is NodeStatus.OFFLINE
    assert node.error == "timed out"
    assert node.latency_ms is None


def test_a_node_serving_nothing_is_degraded_not_online():
    """It answered, so it is not offline. It cannot do work, so it is not online."""
    registry = Registry([_node()], prober=_prober(**{"http://x:11434": _up()}))
    node = registry.refresh()[0]
    assert node.status is NodeStatus.DEGRADED
    assert node.error == "serving no models"


def test_a_slow_node_is_degraded():
    registry = Registry(
        [_node()],
        prober=_prober(**{"http://x:11434": _up("qwen3:14b", latency=5000.0)}),
        degraded_above_ms=750.0,
    )
    assert registry.refresh()[0].status is NodeStatus.DEGRADED


def test_going_down_keeps_when_it_was_last_seen():
    """ "Down, and it was fine an hour ago" is a different situation from
    "down, and never once answered"."""
    prober = _prober(**{"http://x:11434": _up("qwen3:14b")})
    registry = Registry([_node()], prober=prober)
    registry.refresh()
    seen = registry.get("venus").last_seen
    assert seen is not None

    registry._prober = _prober(**{"http://x:11434": Probe(ok=False, error="gone")})
    node = registry.refresh()[0]
    assert node.status is NodeStatus.OFFLINE
    assert node.last_seen == seen


def test_a_node_forgotten_mid_probe_is_not_resurrected():
    def probe(runtime, base_url, timeout):
        registry.forget("venus")
        return _up("qwen3:14b")

    registry = Registry([_node()], prober=probe)
    registry.refresh()
    with pytest.raises(NodeNotFoundError):
        registry.get("venus")


# -- capabilities and models -------------------------------------------------


def test_capabilities_come_from_the_node():
    probe = _prober(
        **{
            "http://x:11434": Probe(
                ok=True,
                latency_ms=5.0,
                models=(
                    Model(name="qwen3:14b", capabilities=("completion", "tools")),
                    Model(name="embeddinggemma:latest", capabilities=("embedding",)),
                ),
            )
        }
    )
    node = Registry([_node()], prober=probe).refresh()[0]
    assert node.can("tools")
    assert node.can("embedding")
    assert not node.can("vision")


def test_a_bare_name_matches_a_tagged_model():
    node = Registry(
        [_node()], prober=_prober(**{"http://x:11434": _up("qwen3:14b")})
    ).refresh()[0]
    assert node.serves("qwen3")
    assert node.serves("qwen3:14b")


def test_asking_for_a_specific_tag_does_not_match_another():
    """Tag-insensitive one way only. `qwen3:8b` must not be served by `qwen3:14b`."""
    node = Registry(
        [_node()], prober=_prober(**{"http://x:11434": _up("qwen3:14b")})
    ).refresh()[0]
    assert not node.serves("qwen3:8b")


# -- choosing ----------------------------------------------------------------


@pytest.fixture
def two_nodes():
    """One local node up, one remote node down - the measured normal case."""
    registry = Registry(
        [
            _node("venus", url="http://venus:11434"),
            _node("gaming-pc", Runtime.LM_STUDIO, "http://gaming:1234"),
        ],
        prober=_prober(
            **{
                "http://venus:11434": _up("qwen3:14b", latency=1.0),
                "http://gaming:1234": Probe(ok=False, error="unreachable"),
            }
        ),
    )
    registry.refresh()
    return registry


def test_the_offline_node_is_simply_not_chosen(two_nodes):
    assert [n.name for n in two_nodes.present()] == ["venus"]
    assert two_nodes.best_for(capability="completion").name == "venus"


def test_kai_keeps_working_when_a_node_disappears(two_nodes):
    """The behaviour the module exists for."""
    assert two_nodes.get("gaming-pc").status is NodeStatus.OFFLINE
    assert two_nodes.best_for() is not None


def test_an_unservable_request_returns_none_not_a_guess(two_nodes):
    """A registry that names a node which then fails is worse than none."""
    assert two_nodes.best_for(model="llama4:70b") is None
    assert two_nodes.best_for(capability="vision") is None


def test_there_is_no_fallback_when_the_only_node_dies(two_nodes):
    assert two_nodes.fallback_for("venus") is None


def test_an_online_node_beats_a_degraded_one():
    registry = Registry(
        [
            _node("slow", url="http://slow:11434"),
            _node("quick", url="http://quick:11434"),
        ],
        prober=_prober(
            **{
                "http://slow:11434": _up("qwen3:14b", latency=9000.0),
                "http://quick:11434": _up("qwen3:14b", latency=2.0),
            }
        ),
    )
    registry.refresh()
    assert registry.best_for().name == "quick"
    assert registry.fallback_for("quick").name == "slow"


def test_the_closer_of_two_online_nodes_wins():
    registry = Registry(
        [_node("near", url="http://near:11434"), _node("far", url="http://far:11434")],
        prober=_prober(
            **{
                "http://near:11434": _up("qwen3:14b", latency=1.0),
                "http://far:11434": _up("qwen3:14b", latency=90.0),
            }
        ),
    )
    registry.refresh()
    assert registry.best_for().name == "near"


# -- registration and config -------------------------------------------------


def test_refreshing_one_node_leaves_the_others_alone():
    prober = _prober(
        **{
            "http://venus:11434": _up("qwen3:14b"),
            "http://gaming:1234": _up("qwen3-coder"),
        }
    )
    registry = Registry(
        [
            _node("venus", url="http://venus:11434"),
            _node("gaming-pc", Runtime.LM_STUDIO, "http://gaming:1234"),
        ],
        prober=prober,
    )
    registry.refresh("venus")
    assert prober.calls == ["http://venus:11434"]
    assert registry.get("gaming-pc").status is NodeStatus.UNKNOWN


def test_an_unknown_node_is_an_error():
    with pytest.raises(NodeNotFoundError):
        Registry().get("nope")


def test_the_local_node_is_derived_from_the_brain():
    """Kai knowing about itself must not depend on writing it down twice."""
    from kai.config import load_config

    config = load_config(environ={"KAI_BRAIN_PROVIDER": "ollama"})
    registry = Registry.from_config(config)
    local = registry.get(config.nodes.local_name)
    assert local.base_url == config.brain.base_url
    assert local.runtime is Runtime.OLLAMA


def test_an_in_process_brain_produces_no_local_node(config):
    """`echo` is a stub with no endpoint. A node it cannot reach is worse than
    no node, and crashing is worse than either."""
    assert config.brain.provider == "echo"
    assert Registry.from_config(config).list() == []


def test_a_remote_node_may_not_shadow_the_local_one():
    """Configuration that renames the machine Kai runs on is a mistake, and the
    machine wins."""
    from dataclasses import replace

    from kai.config import NodesConfig, NodeSpec, load_config

    config = load_config(environ={"KAI_BRAIN_PROVIDER": "ollama"})
    clashing = replace(
        config,
        nodes=NodesConfig(
            local_name="local",
            remote=(NodeSpec(name="local", runtime="ollama", base_url="http://other"),),
        ),
    )
    registry = Registry.from_config(clashing)
    assert len(registry.list()) == 1
    assert registry.get("local").base_url == config.brain.base_url


def test_with_no_local_node_the_name_is_free(config):
    """Nothing is being shadowed when there is nothing to shadow."""
    from dataclasses import replace

    from kai.config import NodesConfig, NodeSpec

    echoing = replace(
        config,
        nodes=NodesConfig(
            local_name="local",
            remote=(NodeSpec(name="local", runtime="ollama", base_url="http://other"),),
        ),
    )
    registry = Registry.from_config(echoing)
    assert [n.name for n in registry.list()] == ["local"]
    assert registry.get("local").base_url == "http://other"


def test_nodes_are_configured_as_plain_text():
    specs = parse_nodes("gaming-pc=lm-studio@http://100.114.70.81:1234")
    assert specs[0].name == "gaming-pc"
    assert specs[0].runtime == "lm-studio"
    assert specs[0].base_url == "http://100.114.70.81:1234"


@pytest.mark.parametrize(
    "raw",
    [
        "broken",
        "a=weird@http://x",
        "a=ollama@ftp://x",
        "a=ollama@http://x,a=ollama@http://y",
        "=ollama@http://x",
    ],
)
def test_a_malformed_node_is_refused_not_skipped(raw):
    """A node silently dropped for a typo is a node mysteriously never used."""
    with pytest.raises(ConfigError):
        parse_nodes(raw)


def test_no_nodes_configured_is_fine():
    assert parse_nodes("") == ()
    assert parse_nodes("  ,  ") == ()


def test_the_context_a_model_is_loaded_with_is_recorded(monkeypatch):
    """Ollama reloads a model when asked for a different `num_ctx`, so using
    what is resident without a reload means knowing the size it was loaded at."""
    from kai.nodes import probes

    def fake(url, timeout):
        if url.endswith("/api/tags"):
            return {"models": [{"name": "qwen3:14b"}, {"name": "moondream:latest"}]}
        return {
            "models": [{"name": "qwen3:14b", "size_vram": 9, "context_length": 16384}]
        }

    monkeypatch.setattr(probes, "_get_json", fake)

    models = {m.name: m for m in probes.probe_ollama("http://x:11434").models}
    assert models["qwen3:14b"].loaded_context == 16384
    assert models["qwen3:14b"].vram_bytes == 9
    assert models["moondream:latest"].loaded_context is None
