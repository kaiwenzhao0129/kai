"""The console's compute strip (Phase 6, track 1): what is loaded where, how
full the card is, and whether a model is loading - asked live."""

from __future__ import annotations

from kai.backend.routes import nodes as nodes_route
from kai.brain.adapters import ollama
from kai.config import load_config
from kai.nodes import Node, Runtime

LOCAL = Node(name="local", base_url="http://127.0.0.1:11434", runtime=Runtime.OLLAMA)
CARD = {
    "name": "NVIDIA GeForce RTX 3080",
    "memory_used_mib": 10500,
    "memory_total_mib": 12288,
    "utilization_percent": 3,
    "temperature_c": 50,
}


def _local_only(client, monkeypatch, held: list[dict]) -> None:
    monkeypatch.setattr(client.app.state.nodes, "list", lambda: [LOCAL])
    monkeypatch.setattr(nodes_route, "loaded_models", lambda runtime, base_url: held)


def test_a_request_is_in_flight_only_while_it_is_open() -> None:
    assert ollama.in_flight() == []
    with ollama._in_flight("http://x:11434", "m") as entry:
        open_now = ollama.in_flight()
        assert [(c["model"], c["answering"]) for c in open_now] == [("m", False)]
        entry["answering"] = True
        assert ollama.in_flight()[0]["answering"] is True
    assert ollama.in_flight() == []


def test_labels_come_from_the_owner() -> None:
    labels = "local=Venus RTX 3080, gaming-pc=Gaming PC RX 9070 XT"
    config = load_config(environ={"KAI_NODE_LABELS": labels})
    assert dict(config.backend.node_labels) == {
        "local": "Venus RTX 3080",
        "gaming-pc": "Gaming PC RX 9070 XT",
    }


def test_the_strip_reports_the_card_the_models_and_the_routes(
    client, monkeypatch
) -> None:
    held = {
        "name": "qwen3:14b",
        "size_bytes": 10 * 2**30,
        "vram_bytes": 7 * 2**30,
        "context_tokens": 16384,
    }
    _local_only(client, monkeypatch, [held])
    monkeypatch.setattr(nodes_route, "gpus", lambda: ([CARD], None))
    body = client.get("/nodes/compute").json()
    assert body["gpus"] == [CARD]
    model = body["nodes"][0]["models"][0]
    assert model["name"] == "qwen3:14b" and model["spilled"] is True
    assert model["on_gpu"] == 0.7
    assert body["routes"]["chat"]["model"]
    assert body["busy"] == []


def test_a_call_to_a_model_that_is_not_resident_is_loading(client, monkeypatch) -> None:
    problem = "nvidia-smi is not installed here"
    _local_only(client, monkeypatch, [])
    monkeypatch.setattr(nodes_route, "gpus", lambda: ([], problem))
    with ollama._in_flight(LOCAL.base_url, "uncensored-model") as call:
        loading = client.get("/nodes/compute").json()
        call["answering"] = True
        answering = client.get("/nodes/compute").json()
    assert [(c["model"], c["state"]) for c in loading["busy"]] == [
        ("uncensored-model", "loading")
    ]
    assert answering["busy"][0]["state"] == "answering"
    assert loading["gpu_problem"] == problem


def test_the_console_carries_the_strip(client) -> None:
    page = client.get("/console").text
    assert 'id="compute"' in page and "/nodes/compute" in page
