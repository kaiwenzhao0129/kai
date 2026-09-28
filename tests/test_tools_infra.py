"""Module F: infrastructure tools, and arguments enforced to their types."""

from __future__ import annotations

import http.server
import json
import threading
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from kai.backend.agent import tool_schemas
from kai.config import ToolsConfig
from kai.errors import ConfirmationRequiredError, ToolInputError
from kai.nodes.models import Model, Node, NodeStatus, Runtime
from kai.tools.base import Parameter, Permission, Result
from kai.tools.builtin import infra
from kai.tools.builtin.infra import ContainerStatus, GpuStatus
from kai.tools.builtin.infra import NodeStatus as NodeStatusTool
from kai.tools.manager import ToolManager


class Echo:
    """Returns the arguments it was actually given."""

    name = "echo"
    description = "echo"
    permission = Permission.READ
    parameters = (
        Parameter("limit", "a number", required=False, type="integer"),
        Parameter("ratio", "a ratio", required=False, type="number"),
        Parameter("overwrite", "a flag", required=False, type="boolean"),
        Parameter("label", "text", required=False),
        Parameter("mode", "one of", required=False, enum=("fast", "safe")),
    )

    def __init__(self) -> None:
        self.got: dict[str, Any] = {}

    def run(self, arguments: Mapping[str, Any]) -> Result:
        self.got = dict(arguments)
        return Result(tool=self.name, ok=True, output="ok")


@pytest.fixture
def echo(tmp_path: Path):
    tool = Echo()
    manager = ToolManager(ToolsConfig(enabled=True, allowed_paths=(tmp_path,)), (tool,))
    return tool, manager


# -- strict arguments --------------------------------------------------------------


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({"limit": 5}, {"limit": 5}),
        ({"limit": "5"}, {"limit": 5}),
        ({"limit": 5.0}, {"limit": 5}),
        ({"ratio": "0.5"}, {"ratio": 0.5}),
        ({"overwrite": "false"}, {"overwrite": False}),
        ({"overwrite": "True"}, {"overwrite": True}),
        ({"overwrite": 0}, {"overwrite": False}),
        ({"label": 42}, {"label": "42"}),
        ({"mode": "safe"}, {"mode": "safe"}),
        ({"limit": None}, {"limit": None}),
    ],
)
def test_what_models_actually_send_is_converted(echo, arguments, expected) -> None:
    tool, manager = echo
    manager.execute("echo", arguments)
    assert tool.got == expected


@pytest.mark.parametrize(
    ("arguments", "complaint"),
    [
        ({"limit": "five"}, "must be integer"),
        ({"limit": True}, "must be integer"),
        ({"limit": 2.5}, "must be integer"),
        ({"ratio": "lots"}, "must be number"),
        ({"overwrite": "maybe"}, "must be boolean"),
        ({"overwrite": 2}, "must be boolean"),
        ({"label": ["a"]}, "must be string"),
        ({"mode": "reckless"}, "must be one of fast, safe"),
        ({"surprise": 1}, "unexpected arguments"),
    ],
)
def test_anything_else_is_refused_before_the_tool_runs(
    echo, arguments, complaint
) -> None:
    tool, manager = echo
    with pytest.raises(ToolInputError, match=complaint):
        manager.execute("echo", arguments)
    assert tool.got == {}


def test_write_file_no_longer_reads_the_string_false_as_true(tmp_path: Path) -> None:
    """The bug strict types closed: `"false"` is a non-empty string."""
    from kai.tools.builtin.files import WriteFile

    target = tmp_path / "note.txt"
    target.write_text("keep me")
    manager = ToolManager(
        ToolsConfig(enabled=True, allowed_paths=(tmp_path,)),
        (WriteFile((tmp_path,)),),
    )
    arguments = {"path": str(target), "content": "new", "overwrite": "false"}
    with pytest.raises(ConfirmationRequiredError) as asked:
        manager.execute("write_file", arguments)
    with pytest.raises(ToolInputError, match="exists"):
        manager.execute("write_file", arguments, confirmation=asked.value.token)
    assert target.read_text() == "keep me"


def test_the_schema_offers_the_allowed_values(echo) -> None:
    _, manager = echo
    schema = tool_schemas(manager)[0]["function"]["parameters"]["properties"]
    assert schema["mode"]["enum"] == ["fast", "safe"]
    assert "enum" not in schema["limit"]


# -- container_status -----------------------------------------------------------------

DOCKER_PS = "\n".join(
    json.dumps(row)
    for row in (
        {"Names": "ollama", "State": "running", "Status": "Up 7 days", "Image": "o"},
        {
            "Names": "gpt-sovits",
            "State": "exited",
            "Status": "Exited (0)",
            "Image": "g",
        },
    )
)


def test_containers_are_listed(monkeypatch) -> None:
    monkeypatch.setattr(infra, "_run", lambda argv: (True, DOCKER_PS))
    result = ContainerStatus().run({})
    assert "ollama: running (Up 7 days)" in result.output
    assert "gpt-sovits: exited" in result.output
    assert len(result.data["containers"]) == 2


def test_a_name_filters_after_the_command_never_into_it(monkeypatch) -> None:
    seen: list[list[str]] = []

    def run(argv):
        seen.append(argv)
        return True, DOCKER_PS

    monkeypatch.setattr(infra, "_run", run)
    assert "gpt-sovits" in ContainerStatus().run({"name": "SOVITS"}).output
    hostile = ContainerStatus().run({"name": "x; rm -rf ~"})
    assert "No container name contains" in hostile.output
    assert all(
        argv == ["docker", "ps", "--all", "--format", "{{json .}}"] for argv in seen
    )


def test_no_docker_is_an_answer_not_a_crash(monkeypatch) -> None:
    monkeypatch.setattr(
        infra, "_run", lambda argv: (False, "docker is not installed here")
    )
    result = ContainerStatus().run({})
    assert result.ok is False
    assert "not installed" in result.output


# -- gpu_status ------------------------------------------------------------------------


class _Ollama:
    def __init__(self, models: list[dict]) -> None:
        body = json.dumps({"models": models}).encode()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


GIB = 2**30


def test_a_model_split_onto_the_cpu_is_called_out(monkeypatch) -> None:
    monkeypatch.setattr(
        infra,
        "_run",
        lambda argv: (True, "NVIDIA GeForce RTX 3080, 10230, 12288, 3, 51\n"),
    )
    ollama = _Ollama(
        [
            {
                "name": "qwen3:14b",
                "size": 10 * GIB,
                "size_vram": 9 * GIB,
                "context_length": 16384,
            },
            {
                "name": "embeddinggemma",
                "size": GIB,
                "size_vram": GIB,
                "context_length": 2048,
            },
        ]
    )
    try:
        result = GpuStatus(ollama.url, "qwen3:14b").run({})
    finally:
        ollama.close()
    assert "RTX 3080: 10.0 of 12.0 GiB used, 3% busy, 51°C" in result.output
    assert "qwen3:14b (context 16384): 10.0 GiB, only 90% on the GPU" in result.output
    assert "this is the chat model" in result.output
    assert "embeddinggemma (context 2048): 1.0 GiB, fully on the GPU" in result.output


def test_no_gpu_is_an_ordinary_answer(monkeypatch) -> None:
    monkeypatch.setattr(
        infra, "_run", lambda argv: (False, "nvidia-smi is not installed here")
    )
    ollama = _Ollama([])
    try:
        result = GpuStatus(ollama.url).run({})
    finally:
        ollama.close()
    assert result.ok is True
    assert "No NVIDIA GPU is visible" in result.output
    assert "No model is loaded" in result.output


# -- node_status -----------------------------------------------------------------------


class _Registry:
    def __init__(self, nodes: list[Node]) -> None:
        self.nodes = nodes

    def list(self) -> list[Node]:
        return self.nodes


def test_nodes_say_whether_they_answer_and_what_they_hold() -> None:
    here = Node(
        name="local",
        base_url="http://127.0.0.1:11434",
        runtime=Runtime.OLLAMA,
        status=NodeStatus.ONLINE,
        models=(Model(name="qwen3:14b", loaded=True), Model(name="qwen2.5vl:7b")),
        latency_ms=2.0,
        last_seen=datetime.now(UTC),
    )
    away = Node(
        name="gaming-pc",
        base_url="http://10.10.10.2:11434",
        runtime=Runtime.OLLAMA,
        status=NodeStatus.OFFLINE,
        error="connection refused",
    )
    result = NodeStatusTool(lambda: _Registry([here, away])).run({})
    assert "local: online (2.0 ms); qwen3:14b" in result.output
    assert (
        "gaming-pc: offline (never answered); nothing loaded - connection refused"
        in (result.output)
    )


def test_no_registry_yet_is_said_plainly() -> None:
    assert "No compute nodes" in NodeStatusTool(lambda: None).run({}).output


def test_only_the_chat_model_split_is_called_slow(monkeypatch) -> None:
    """The embedder lives mostly on the CPU on purpose; that is not a finding."""
    monkeypatch.setattr(infra, "_run", lambda argv: (False, "no gpu"))
    ollama = _Ollama(
        [
            {"name": "qwen3:14b", "size": 10 * GIB, "size_vram": 9 * GIB},
            {"name": "embeddinggemma:latest", "size": GIB, "size_vram": GIB // 10},
        ]
    )
    try:
        output = GpuStatus(ollama.url, "qwen3:14b").run({}).output
    finally:
        ollama.close()
    chat, embedder = output.splitlines()[1:]
    assert "this is the chat model, so replies are several times slower" in chat
    assert "slow" not in embedder
    assert "10% on the GPU, the rest on the CPU" in embedder
