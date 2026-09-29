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
    # The per-turn block (the clock, at least) sits between the history and
    # the question; see `Grounding`.
    assert [role for role, _ in roles] == [
        "system",
        "user",
        "assistant",
        "system",
        "user",
    ]
    # The caller's system prompt leads. What follows it is the standing
    # preamble - today's date - which every turn carries; see `today_line`.
    assert roles[0][1].startswith("be terse")
    assert [content for _, content in roles[1:3]] == ["first", "reply"]
    assert roles[3][1].startswith("Right now: ")
    assert roles[4][1] == "second"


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


# -- knowing what day it is ---------------------------------------------------


def test_the_model_is_told_todays_date(client, adapter) -> None:
    """Kai did not know, and it showed where dates are load-bearing.

    Asked on 2026-09-08 what it had written in its diary "on the 6th", it
    answered about *October* 6th and said there was no entry - while the entry
    for 2026-09-06 existed, as the very next question printed in full. Nothing
    anywhere told the model the date, so every relative reference was a guess.
    """
    from datetime import datetime

    client.post("/chat", json={"prompt": "what day is it"})
    system = adapter.seen[-1][0].content
    today = datetime.now().astimezone()

    assert f"{today.day} {today:%B} {today.year}" in system
    assert f"{today:%A}" in system


def test_the_date_is_computed_per_request_not_at_startup(client, adapter) -> None:
    """A backend that has been up for a week must not still say Monday.

    The obvious wrong fix is to bake the date into the brain's system prompt
    when it is constructed, which is once, at startup.
    """
    from datetime import datetime

    from kai.backend.routes.chat import today_line

    assert "3 March 2019" in today_line(datetime(2019, 3, 3, 12, 0))
    assert "Sunday" in today_line(datetime(2019, 3, 3, 12, 0))
    assert today_line(datetime(2019, 3, 3)) != today_line(datetime(2019, 3, 4))


def test_the_date_carries_no_clock(client, adapter) -> None:
    """The granularity is the whole reason this may sit in front of the
    conversation. `Brain.build_messages` reuses the cached prefix only while it
    is unchanged, so a value that varied every turn would cost a full prompt
    evaluation every turn. A date varies once a day."""
    from datetime import datetime

    from kai.backend.routes.chat import today_line

    morning = today_line(datetime(2026, 9, 8, 9, 15))
    evening = today_line(datetime(2026, 9, 8, 23, 45))
    assert morning == evening


def test_the_system_prompt_still_repeats_exactly_within_a_conversation(
    client, adapter
) -> None:
    """The cache guarantee, restated against the thing that could break it."""
    client.post("/chat", json={"prompt": "one", "system": "Be terse."})
    client.post("/chat", json={"prompt": "two", "system": "Be terse."})

    assert adapter.seen[-1][0].content == adapter.seen[-2][0].content
