import pytest

from kai.errors import (
    AdapterUnavailableError,
    BrainError,
    BrainTimeoutError,
    ModelNotFoundError,
)


def test_health_is_ok(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_health_does_not_touch_the_model(client, adapter) -> None:
    """A supervisor polling /health must not wake the GPU."""
    client.get("/health")
    assert adapter.seen == []


def test_status_reports_reality(client) -> None:
    body = client.get("/status").json()
    assert body["brain_provider"] == "fake"
    assert body["brain_model"] == "fake-model"
    assert body["brain_available"] is True
    names = {m["name"]: m["implemented"] for m in body["modules"]}
    assert names["brain"] is True
    assert names["backend"] is True
    assert names["memory"] is True
    assert names["tools"] is True
    assert names["planner"] is True
    assert names["speech"] is True
    assert names["vision"] is True, "vision stopped being a stub in Module 8"


def test_chat_returns_the_completion(client) -> None:
    response = client.post("/chat", json={"prompt": "hello"})
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "a reply"
    assert body["model"] == "fake-model"
    assert body["tokens"] == 7
    assert body["tokens_per_second"] == 14.0


def test_chat_passes_history_and_system_through(client, adapter) -> None:
    client.post(
        "/chat",
        json={
            "prompt": "second",
            "system": "be terse",
            "history": [
                {"role": "user", "content": "first"},
                {"role": "assistant", "content": "reply"},
            ],
        },
    )
    roles = [(m.role, m.content) for m in adapter.seen[0]]
    assert roles == [
        ("system", "be terse"),
        ("user", "first"),
        ("assistant", "reply"),
        ("user", "second"),
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"prompt": ""},
        {"prompt": "x", "history": [{"role": "wizard", "content": "hi"}]},
        {"prompt": "x", "history": [{"role": "user"}]},
        {"prompt": "x" * 100_001},
    ],
)
def test_invalid_requests_are_rejected_with_422(client, payload) -> None:
    assert client.post("/chat", json=payload).status_code == 422


def test_validation_happens_before_the_brain_is_called(client, adapter) -> None:
    client.post("/chat", json={"prompt": ""})
    assert adapter.seen == []


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (BrainTimeoutError("slow"), 504),
        (ModelNotFoundError("missing"), 503),
        (AdapterUnavailableError("down"), 503),
        (BrainError("boom"), 502),
    ],
)
def test_domain_errors_map_to_http_status(
    config, adapter, memory, error, expected_status
) -> None:
    from fastapi.testclient import TestClient

    from kai.backend import create_app
    from kai.brain import Brain

    adapter.raises = error
    app = create_app(
        config=config, brain=Brain(adapter, system_prompt=""), memory=memory
    )
    with TestClient(app, raise_server_exceptions=False) as test_client:
        response = test_client.post("/chat", json={"prompt": "hi"})
    assert response.status_code == expected_status
    body = response.json()
    assert body["error"] == type(error).__name__
    assert body["detail"]


def test_timeout_error_carries_a_hint(config, adapter, memory) -> None:
    from fastapi.testclient import TestClient

    from kai.backend import create_app
    from kai.brain import Brain

    adapter.raises = BrainTimeoutError("slow")
    app = create_app(
        config=config, brain=Brain(adapter, system_prompt=""), memory=memory
    )
    with TestClient(app, raise_server_exceptions=False) as test_client:
        body = test_client.post("/chat", json={"prompt": "hi"}).json()
    assert "model-load" in body["hint"]


def test_no_endpoints_are_pending_now() -> None:
    """Every specified module is built. Kept so a future stub is deliberate."""
    from kai.backend.routes.pending import _PENDING

    assert _PENDING == {}


def test_openapi_document_is_generated(client) -> None:
    schema = client.get("/openapi.json").json()
    assert schema["info"]["title"] == "Kai"
    for path in ("/health", "/status", "/chat", "/memory/search"):
        assert path in schema["paths"]


def test_docs_page_served(client) -> None:
    assert client.get("/docs").status_code == 200
