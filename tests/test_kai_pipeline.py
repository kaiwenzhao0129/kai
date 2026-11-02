"""End-to-end mood telemetry and background-memory pipeline check."""

from __future__ import annotations

import dataclasses
import json
import queue
import threading

from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.brain import Brain
from kai.memory import Kind


def test_text_turn_mood_reaches_websocket_and_worker_consolidates(
    config, adapter, memory, tools, personality, planner, speech, diary
) -> None:
    """Exercise a text turn, the live bus, and the scheduled worker together."""
    config = dataclasses.replace(
        config,
        backend=dataclasses.replace(config.backend, mood=True),
        memory=dataclasses.replace(
            config.memory,
            consolidate_quiet_minutes=0,
            distil_idle_seconds=0,
        ),
    )
    adapter.reply = "<happy>Good to see you."
    app = create_app(
        config=config,
        brain=Brain(adapter, system_prompt="SYS"),
        memory=memory,
        tools=tools,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    )

    with TestClient(app) as client:
        conversation = client.post("/memory/conversations").json()["id"]
        response = client.post(
            "/chat/stream",
            json={"prompt": "Hi Kai", "conversation_id": conversation},
        )
        assert response.status_code == 200
        assert client.get("/device").json()["emotion"] == "happy"

        # One deterministic, structured memory makes the worker complete both
        # its distillation and summary writes through the real SQLite store.
        adapter.reply = json.dumps(
            [
                {
                    "kind": "fact",
                    "content": "Kai pipeline integration checks use a fake model",
                    "importance": 3,
                }
            ]
        )
        task = client.app.state.tasks.by_name("consolidate-memory")
        assert task is not None
        worker = threading.Thread(
            target=client.app.state.scheduler.run,
            args=(task,),
            name="kai-pipeline-integration-worker",
        )
        frames: queue.Queue[dict] = queue.Queue()
        finished = threading.Event()
        with client.websocket_connect("/device/ws") as websocket:
            initial = websocket.receive_json()
            assert initial["type"] == "telemetry"
            assert initial["device"]["emotion"] == "happy"
            assert initial["device"]["expression"] == "happy"
            assert "memory_consolidation" in initial

            def read_until_worker_finishes() -> None:
                try:
                    while True:
                        frame = websocket.receive_json()
                        frames.put(frame)
                        snapshot = frame.get("memory_consolidation", {})
                        if snapshot.get("finished_at") is not None:
                            finished.set()
                            return
                except Exception:
                    finished.set()

            reader = threading.Thread(
                target=read_until_worker_finishes,
                name="kai-pipeline-telemetry-reader",
                daemon=True,
            )
            reader.start()
            worker.start()
            assert finished.wait(timeout=10), (
                client.app.state.consolidation_status.snapshot()
            )
            worker.join(timeout=5)
            reader.join(timeout=2)
            assert not worker.is_alive()
            status = frames.get_nowait()
            while not frames.empty():
                status = frames.get_nowait()
            assert status["memory_consolidation"]["active"] is False
            assert status["memory_consolidation"]["phase"] == "complete"
            assert status["memory_consolidation"]["conversations"] == 1

        summaries = memory.recall(kind=Kind.SUMMARY)
        assert summaries
        assert summaries[0].source == f"conversation:{conversation}"
