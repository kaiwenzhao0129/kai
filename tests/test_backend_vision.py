"""Vision endpoints."""

from __future__ import annotations

import base64
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.vision import Vision

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmM"
    "IQAAAABJRU5ErkJggg=="
)


@pytest.fixture
def build(config, adapter, memory, personality, planner, speech, diary, tmp_path):
    def make(vision):
        app = create_app(
            config=replace(
                config,
                tools=replace(config.tools, enabled=True, allowed_paths=(tmp_path,)),
            ),
            brain=Brain(adapter, system_prompt="SYS"),
            memory=memory,
            personality=personality,
            planner=planner,
            speech=speech,
            diary=diary,
            vision=vision,
        )
        return TestClient(app, raise_server_exceptions=False)

    return make


def _seeing(answer="a small red square"):
    return Vision(describer=lambda data, fmt, prompt: answer, model="fake-vlm")


def test_a_blind_kai_says_so_rather_than_failing(build):
    """The ordinary state, not a fault."""
    with build(Vision()) as client:
        body = client.get("/vision").json()
    assert body == {"available": False, "model": ""}


def test_describing_without_a_model_is_501(build):
    with build(Vision()) as client:
        response = client.post(
            "/vision/describe",
            json={"image": base64.b64encode(PNG).decode()},
        )
    assert response.status_code == 501
    assert "KAI_VISION_MODEL" in response.json()["hint"]


def test_an_uploaded_image_is_described(build):
    with build(_seeing()) as client:
        body = client.post(
            "/vision/describe",
            json={"image": base64.b64encode(PNG).decode(), "source": "a screenshot"},
        ).json()
    assert body["text"] == "a small red square"
    assert body["model"] == "fake-vlm"
    assert body["source"] == "a screenshot"
    assert len(body["digest"]) == 16


def test_the_response_does_not_carry_the_image_back(build):
    """Nothing keeps it, including the reply."""
    encoded = base64.b64encode(PNG).decode()
    with build(_seeing()) as client:
        response = client.post("/vision/describe", json={"image": encoded})
    assert encoded not in response.text


def test_bad_base64_is_a_422(build):
    with build(_seeing()) as client:
        response = client.post("/vision/describe", json={"image": "not base64 !!"})
    assert response.status_code == 422


def test_something_that_is_not_an_image_is_refused(build):
    with build(_seeing()) as client:
        response = client.post(
            "/vision/describe",
            json={"image": base64.b64encode(b"#!/bin/sh").decode()},
        )
    assert response.status_code == 501
    assert "do not look like" in response.json()["detail"]


def test_a_path_inside_the_allowed_paths_is_described(build, tmp_path):
    image = tmp_path / "shot.png"
    image.write_bytes(PNG)
    with build(_seeing()) as client:
        body = client.post("/vision/describe-path", json={"path": str(image)}).json()
    assert body["text"] == "a small red square"
    assert body["source"] == str(image)


def test_a_path_outside_them_is_refused(build, tmp_path):
    """The same list the file tools use. A second list would be a second thing
    to keep in step."""
    outside = tmp_path.parent / "elsewhere.png"
    outside.write_bytes(PNG)
    with build(_seeing()) as client:
        response = client.post("/vision/describe-path", json={"path": str(outside)})
    assert response.status_code == 422
    assert "outside the allowed paths" in response.json()["detail"]


def test_a_caller_can_ask_its_own_question(build):
    seen: list[str] = []
    vision = Vision(
        describer=lambda data, fmt, prompt: seen.append(prompt) or "the red one",
        model="fake-vlm",
    )
    with build(vision) as client:
        client.post(
            "/vision/describe",
            json={
                "image": base64.b64encode(PNG).decode(),
                "prompt": "which of these is the error?",
            },
        )
    assert seen == ["which of these is the error?"]


def test_the_detail_level_reaches_the_model(build):
    seen: list[str] = []
    vision = Vision(
        describer=lambda data, fmt, prompt: seen.append(prompt) or "x",
        model="fake-vlm",
    )
    with build(vision) as client:
        client.post(
            "/vision/describe",
            json={"image": base64.b64encode(PNG).decode(), "detail": "text"},
        )
    assert "verbatim" in seen[0]
