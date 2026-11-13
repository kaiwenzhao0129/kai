"""Local companion controls and shared-history behavior; no machine probes."""

import shutil
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from kai.backend.camera_monitor import CameraMonitor
from kai.backend.home_page import _BODY, _JS
from kai.backend.routes.chat import _assemble, _record
from kai.backend.routes.followups import _activity
from kai.backend.schemas import ChatRequest
from kai.config import CameraConfig, NodesConfig, VisionConfig
from kai.memory import Memory
from kai.tasks import Tasks, followup_eligible
from kai.tasks.store import Store
from kai.vision import Vision


def test_server_daily_pointer_and_explicit_new_chat(client):
    first = client.post("/memory/conversations/active", json={}).json()
    second = client.post("/memory/conversations/active", json={}).json()
    assert first["id"] == second["id"]
    assert client.get("/memory/conversations/active").json()["id"] == first["id"]
    new = client.post("/memory/conversations/active", json={"new_chat": True}).json()
    assert new["id"] != first["id"]
    assert client.get("/memory/conversations/active").json()["id"] == new["id"]
    assert client.get(f"/memory/conversations/{first['id']}/turns").json() == []


def test_pointer_is_shared_by_store_reopen_and_device_attribution(tmp_path):
    path = tmp_path / "memory.db"
    from kai.memory.store import Store as MemoryStore

    first = Memory(MemoryStore(path))
    day = datetime.now().date().isoformat()
    conversation = first.active_conversation(day)
    request = ChatRequest(
        prompt="hello", conversation_id=conversation.id, device_id="gaming-pc"
    )
    assert _record(first, request, "hi") == []
    first.close()
    second = Memory(MemoryStore(path))
    assert second.active_conversation(day).id == conversation.id
    assert [turn.device_id for turn in second.history(conversation.id)] == [
        "gaming-pc",
        "gaming-pc",
    ]
    second.close()


def test_two_browsers_claim_one_daily_conversation(tmp_path):
    from kai.memory.store import Store as MemoryStore

    path = tmp_path / "memory.db"
    stores = [Memory(MemoryStore(path)), Memory(MemoryStore(path))]
    day = datetime.now().date().isoformat()
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda memory: memory.active_conversation(day).id, stores))
    assert ids[0] == ids[1]
    for memory in stores:
        memory.close()


def test_existing_memory_database_gains_device_column(tmp_path):
    from kai.memory.store import Store as MemoryStore

    path = tmp_path / "memory.db"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE conversations (id INTEGER PRIMARY KEY, "
            "title TEXT, started_at TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE turns (id INTEGER PRIMARY KEY, "
            "conversation_id INTEGER NOT NULL, role TEXT NOT NULL, "
            "content TEXT NOT NULL, created_at TEXT NOT NULL, "
            "persona_id TEXT)"
        )
        db.execute("PRAGMA user_version=8")
    memory = Memory(MemoryStore(path))
    conversation = memory.active_conversation(datetime.now().date().isoformat())
    memory.add_turn(conversation.id, "user", "hello", device_id="venus")
    assert memory.history(conversation.id)[0].device_id == "venus"
    memory.close()


def test_current_status_hints_are_attributed_and_not_memory():
    memory = Memory.in_memory()
    request = ChatRequest(
        prompt="What's my current status?",
        recall=False,
        device_id="venus",
        presence_hint="present",
        presence_source="manual",
        activity_hint="studying",
    )
    assembled = _assemble(request, memory)
    assert "user-selected label" in assembled.context
    assert "presence present from manual" in assembled.context
    assert "activity studying" in assembled.context
    assert memory.count() == 0
    memory.close()


def test_followup_initiative_migrates_and_respects_quiet_choice(tmp_path):
    path = tmp_path / "tasks.db"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE followup_settings (id INTEGER PRIMARY KEY, "
            "enabled INTEGER, quiet_start TEXT, quiet_end TEXT, "
            "min_hours REAL, activity TEXT)"
        )
        db.execute(
            "INSERT INTO followup_settings VALUES (1,1,'00:00','00:01',0,'available')"
        )
    tasks = Tasks(Store(path))
    assert tasks.followup_settings()["initiative"] == "visual"
    settings = tasks.configure_followups(
        enabled=True,
        quiet_start="00:00",
        quiet_end="00:01",
        min_hours=0,
        activity="available",
        initiative="quiet",
    )
    assert not followup_eligible(
        settings,
        now=datetime.now(UTC),
        last_activity=None,
        device_activity="idle",
        last_offer=None,
    )
    settings = tasks.configure_followups(
        enabled=True,
        quiet_start="00:00",
        quiet_end="00:01",
        min_hours=0,
        activity="available",
        initiative="visual",
    )
    due = datetime.now(UTC) + timedelta(minutes=1)
    row = tasks.create_followup("read together", "you asked", "Ready to read?", due)
    tasks.ready_followup(row["id"])
    tasks._store.followup_claim(due)
    assert tasks.transition_followup(
        row["id"], "offered", "accepted", accepted_choice="together"
    )
    assert tasks.followup(row["id"])["accepted_choice"] == "together"
    tasks.close()


def test_followup_together_uses_the_existing_conversation_path(client):
    settings = client.put(
        "/followups/settings",
        json={
            "enabled": True,
            "quiet_start": "00:00",
            "quiet_end": "00:01",
            "min_hours": 12,
            "activity": "available",
            "initiative": "visual",
        },
    )
    assert settings.status_code == 200
    assert settings.json()["initiative"] == "visual"
    created = client.post(
        "/followups",
        json={
            "topic": "read together",
            "reason": "You asked yesterday",
            "opener": "Want to read together?",
            "due_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        },
    ).json()
    tasks = client.app.state.tasks
    tasks.ready_followup(created["id"])
    tasks._store.followup_claim(datetime.now(UTC) + timedelta(hours=1))
    accepted = client.post(
        f"/followups/{created['id']}/choice", json={"choice": "together"}
    )
    assert accepted.status_code == 200
    assert accepted.json()["accepted_choice"] == "together"
    assert accepted.json()["conversation_id"] > 0
    again = client.post(
        f"/followups/{created['id']}/choice", json={"choice": "together"}
    )
    assert again.json()["conversation_id"] == accepted.json()["conversation_id"]


def test_camera_presence_is_ephemeral_and_stale_is_not_present():
    monitor = CameraMonitor(
        CameraConfig(live_enabled=True, interval_s=30),
        VisionConfig(),
        NodesConfig(),
        camera=object(),
        vision=Vision(),
    )
    monitor.availability = lambda: (True, "idle")
    now = datetime.now(UTC)
    monitor._record_description(
        SimpleNamespace(
            at=now,
            text="A person is visible",
            digest="x",
            model="fake",
            duration_ms=1,
            queue_latency_ms=None,
        )
    )
    assert monitor.snapshot()["presence"] == "present"
    assert monitor.snapshot()["camera_active"] is False
    monitor._record_description(
        SimpleNamespace(
            at=now + timedelta(seconds=1),
            text="a person is visible",
            digest="y",
            model="fake",
            duration_ms=1,
            queue_latency_ms=None,
        )
    )
    assert monitor.snapshot()["repeat_count"] == 1
    assert monitor.snapshot()["last_description"]["digest"] == "x"
    monitor._publish(last_seen=(now - timedelta(minutes=3)).isoformat())
    assert monitor.snapshot()["state"] == "stale"
    assert monitor.snapshot()["presence"] == "unknown"
    monitor.set_paused(True)
    assert monitor.snapshot()["state"] == "paused"
    monitor._record_description(
        SimpleNamespace(
            at=datetime.now(UTC),
            text="A person is visible",
            digest="late",
            model="fake",
            duration_ms=1,
            queue_latency_ms=None,
        )
    )
    assert monitor.snapshot()["last_description"]["digest"] == "x"
    monitor.set_enabled(False)
    assert monitor.snapshot()["state"] == "disabled"
    assert monitor.snapshot()["presence"] == "unknown"
    assert monitor.snapshot()["last_description"] is None


def test_camera_busy_and_unavailable_never_report_presence():
    monitor = CameraMonitor(
        CameraConfig(live_enabled=True),
        VisionConfig(),
        NodesConfig(),
        camera=object(),
        vision=Vision(),
    )
    monitor.availability = lambda: (False, "camera paused for a game: GPU busy")
    assert monitor.snapshot()["state"] == "busy"
    assert monitor.snapshot()["presence"] == "unknown"
    monitor.availability = lambda: (False, "Gaming PC workload status is unavailable")
    assert monitor.snapshot()["state"] == "unavailable"


def test_camera_pause_and_disable_survive_monitor_recreation(tmp_path):
    path = tmp_path / "camera-control.json"
    config = CameraConfig(live_enabled=True)

    def make():
        return CameraMonitor(
            config,
            VisionConfig(),
            NodesConfig(),
            camera=object(),
            vision=Vision(),
            control_path=path,
        )

    first = make()
    first.set_paused(True)
    assert make().snapshot()["state"] == "paused"
    first.set_enabled(False)
    assert make().snapshot()["state"] == "disabled"
    path.write_text("broken", encoding="utf-8")
    assert make().snapshot()["state"] == "disabled"


def test_gaming_workload_requires_definite_signal():
    monitor = CameraMonitor(
        CameraConfig(workload_url="mock://workload"),
        VisionConfig(),
        NodesConfig(),
        camera=object(),
        vision=Vision(),
    )
    timeouts = []

    def response(url, timeout=3.0):
        timeouts.append(timeout)
        return {
            "busy": True,
            "app": "game",
            "reason": "GPU",
            "sampled_at": datetime.now(UTC).isoformat(),
        }

    monitor._request_json = response
    assert monitor.workload_snapshot()["busy"] is True
    assert timeouts == [4.5]
    monitor._request_json = lambda url, timeout=3.0: {"busy": "maybe"}
    assert monitor.workload_snapshot()["state"] == "unknown"


def test_proactive_activity_gate_fails_closed_on_unknown_configured_workload():
    device = SimpleNamespace(state=SimpleNamespace(activity="idle"))
    monitor = SimpleNamespace(
        config=SimpleNamespace(workload_url="mock://pc"),
        workload_snapshot=lambda: {"busy": None},
    )
    assert _activity(device, monitor) == "unknown"
    monitor.workload_snapshot = lambda: {"busy": True}
    assert _activity(device, monitor) == "gaming"
    monitor.workload_snapshot = lambda: {"busy": False}
    assert _activity(device, monitor) == "idle"


def test_camera_disable_during_capture_drops_the_frame():
    class Camera:
        def capture(self):
            monitor.set_enabled(False)
            return b"frame"

    seen = []
    vision = Vision(
        describer=lambda data, fmt, prompt: seen.append(data) or "seen", model="fake"
    )
    monitor = CameraMonitor(
        CameraConfig(live_enabled=True),
        VisionConfig(),
        NodesConfig(),
        camera=Camera(),
        vision=vision,
    )
    monitor.availability = lambda: (True, "idle")
    monitor._observe_once()
    assert seen == []
    assert monitor.snapshot()["state"] == "disabled"


def test_touch_first_controls_and_voice_rate_are_reachable():
    for identifier in (
        "settings-open",
        "settings-panel",
        "chat-toggle",
        "activity-toggle",
        "quiet-toggle",
        "voice-rate",
        "camera-mode",
        "device-id",
        "sync-adopt",
    ):
        assert f'id="{identifier}"' in _BODY
    assert _BODY.index('id="settings-panel"') > _BODY.index('id="log"')
    for rate in ("0.85", "1", "1.25", "1.5"):
        assert f'value="{rate}"' in _BODY
    assert 'localStorage.setItem("kai.voice-rate"' in _JS
    assert "sessionStorage.setItem(DRAFT_KEY, prompt)" in _JS
    assert "if (pendingActiveId)" in _JS
    assert "src.playbackRate.value" in _JS


def test_home_script_parses_in_node():
    if shutil.which("node") is None:
        return
    checked = subprocess.run(
        ["node", "--check", "-"],
        input=_JS,
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=10,
    )
    assert checked.returncode == 0, checked.stderr
