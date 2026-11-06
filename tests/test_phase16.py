"""Cross-day recall and opt-in follow-ups, with no remote services."""

from datetime import UTC, datetime, timedelta

import pytest

from kai.config import load_config
from kai.memory import Kind
from kai.tasks import Tasks, followup_eligible


def test_recall_correction_forget_and_export(client):
    memory = client.app.state.memory
    conversation = memory.start_conversation("Day one")
    memory.add_turn(conversation.id, "user", "The camera needs checking tomorrow")
    record = memory.store(
        "The camera needs checking tomorrow",
        kind=Kind.FACT,
        source=f"conversation:{conversation.id}",
        inferred=True,
    )
    day_two = memory.start_conversation("Day two")
    assert day_two.id != conversation.id
    assert record.id in [item.id for item in memory.context_for("camera")]
    exported = client.get("/memory/export")
    assert exported.status_code == 200
    assert exported.json()["memories"][0]["source"] == f"conversation:{conversation.id}"
    assert exported.json()["memories"][0]["origin"] == "inferred"
    linked = client.post(
        "/followups",
        json={
            "topic": "check camera",
            "reason": "You asked Kai",
            "opener": "Want to check the camera?",
            "due_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
            "conversation_id": conversation.id,
        },
    )
    assert linked.status_code == 201
    corrected = client.put(
        f"/memory/{record.id}", json={"content": "Check the front camera"}
    )
    assert corrected.status_code == 200
    assert corrected.json()["content"] == "Check the front camera"
    assert corrected.json()["source"].startswith("user:correction:")
    assert datetime.now().astimezone().date() in memory.forgotten_turn_dates()
    assert client.get("/followups").json()["followups"][0]["state"] == "disabled"
    assert client.get("/memory/export").json()["memories"][0]["origin"] == (
        "explicit correction"
    )
    assert client.post("/memory/search", json={"query": "front"}).json()
    assert client.post("/memory/search", json={"query": "tomorrow"}).json() == []
    assert memory.search_turns("camera") == []
    with pytest.raises(ValueError, match="forgotten"):
        memory.summarize(conversation.id, lambda _: "The camera needs checking")
    assert client.delete(f"/memory/{record.id}").status_code == 204
    assert client.post("/memory/search", json={"query": "front"}).json() == []
    assert client.get("/memory/export").json()["memories"] == []


def test_followup_gates_and_persistent_choices(tmp_path):
    path = tmp_path / "memory.db"
    tasks = Tasks.from_config(load_config(environ={"KAI_MEMORY_PATH": str(path)}))
    now = datetime.now(UTC).replace(microsecond=0)
    settings = tasks.followup_settings()
    assert not followup_eligible(
        settings, now=now, last_activity=None, device_activity="idle", last_offer=None
    )
    settings = tasks.configure_followups(
        enabled=True,
        quiet_start="00:00",
        quiet_end="00:01",
        min_hours=12,
        activity="available",
    )
    assert not followup_eligible(
        settings, now=now, last_activity=now, device_activity="idle", last_offer=None
    )
    assert not followup_eligible(
        settings, now=now, last_activity=None, device_activity="gaming", last_offer=None
    )
    assert not followup_eligible(
        settings, now=now, last_activity=None, device_activity="idle", last_offer=now
    )
    quiet = {**settings, "quiet_start": "00:00", "quiet_end": "23:59"}
    assert not followup_eligible(
        quiet,
        now=now.replace(hour=12),
        last_activity=None,
        device_activity="idle",
        last_offer=None,
    )
    due = now + timedelta(hours=1)
    first = tasks.create_followup(
        "check camera", "You asked yesterday", "Ready to check the camera?", due
    )
    assert (
        tasks.create_followup(
            "check camera", "You asked yesterday", "Ready to check the camera?", due
        )["id"]
        == first["id"]
    )
    tasks.ready_followup(first["id"])
    offered = tasks._store.followup_claim(due)
    assert offered and offered["id"] == first["id"]
    assert tasks._store.followup_claim(due) is None
    tasks.choose_followup(first["id"], "snooze", snooze_until=due + timedelta(hours=1))
    assert tasks.followup(first["id"])["state"] == "scheduled"
    tasks.ready_followup(first["id"])
    tasks._store.followup_claim(due + timedelta(hours=1))
    tasks.choose_followup(first["id"], "disable")
    tasks.close()
    reopened = Tasks.from_config(load_config(environ={"KAI_MEMORY_PATH": str(path)}))
    assert reopened.followup(first["id"])["state"] == "disabled"
    assert reopened.followup_settings()["enabled"] == 1
    second = reopened.create_followup(
        "review footage",
        "You requested it",
        "Want to review footage?",
        due + timedelta(days=1),
    )
    reopened.ready_followup(second["id"])
    reopened._store.followup_claim(due + timedelta(days=1))
    assert reopened.choose_followup(second["id"], "dismiss")["state"] == "dismissed"
    reopened.close()


def test_followup_talk_now_and_reconnect(client):
    tasks = client.app.state.tasks
    due = datetime.now(UTC) + timedelta(hours=1)
    row = client.post(
        "/followups",
        json={
            "topic": "check camera",
            "reason": "You asked Kai yesterday",
            "opener": "Want to check the camera?",
            "due_at": due.isoformat(),
        },
    ).json()
    tasks.ready_followup(row["id"])
    tasks._store.followup_claim(due)
    accepted = client.post(f"/followups/{row['id']}/choice", json={"choice": "talk"})
    assert accepted.status_code == 200
    conversation_id = accepted.json()["conversation_id"]
    assert conversation_id
    repeat = client.post(f"/followups/{row['id']}/choice", json={"choice": "talk"})
    assert repeat.json()["conversation_id"] == conversation_id
    turns = client.get(f"/memory/conversations/{conversation_id}/turns").json()
    assert turns[0]["content"] == "Want to check the camera?"
    reply = client.post(
        "/chat",
        json={"prompt": "Yes, let's do that", "conversation_id": conversation_id},
    )
    assert reply.status_code == 200
    assert len(client.get(f"/memory/conversations/{conversation_id}/turns").json()) == 3


def test_forgetting_request_source_disables_its_followup(client):
    memory = client.app.state.memory
    conversation = memory.start_conversation("Camera request")
    memory.add_turn(conversation.id, "user", "Remind me tomorrow to check the camera")
    record = memory.store(
        "Check the camera tomorrow",
        kind=Kind.FACT,
        source=f"conversation:{conversation.id}",
        inferred=True,
    )
    due = datetime.now(UTC) + timedelta(days=1)
    created = client.post(
        "/followups",
        json={
            "topic": "check the camera",
            "reason": "You asked yesterday",
            "opener": "Want to check it now?",
            "conversation_id": conversation.id,
            "due_at": due.isoformat(),
        },
    )
    assert created.status_code == 201
    assert client.delete(f"/memory/{record.id}").status_code == 204
    rows = client.get("/followups").json()["followups"]
    assert rows[0]["state"] == "disabled"
    assert client.get("/followups/current").json() is None


def test_confirmed_note_requires_reviewed_schedule_and_forget_suppresses(client):
    memory = client.app.state.memory
    tasks = client.app.state.tasks
    conversation = memory.start_conversation("Synthetic routine")
    record = memory.store(
        "The test person checks a fictional plant each Friday",
        kind=Kind.PREFERENCE,
        source=f"conversation:{conversation.id}",
        inferred=True,
    )
    due = datetime.now(UTC) + timedelta(days=1)
    proposal = {
        "topic": "Check the fictional plant",
        "reason": "You confirmed this saved note and approved a check-in",
        "opener": "Want to check the fictional plant together?",
        "due_at": due.isoformat(),
        "memory_id": record.id,
    }
    assert client.post("/followups", json=proposal).status_code == 409
    assert tasks.followups() == []

    assert client.post(f"/memory/{record.id}/confirm").status_code == 200
    created = client.post("/followups", json=proposal)
    assert created.status_code == 201
    row = created.json()
    assert row["source"].startswith(f"memory:{record.id}:")
    assert client.post("/followups", json=proposal).json()["id"] == row["id"]

    tasks.ready_followup(row["id"])
    tasks._store.followup_claim(due)
    assert client.delete(f"/memory/{record.id}").status_code == 204
    assert (
        client.post(
            f"/followups/{row['id']}/choice", json={"choice": "talk"}
        ).status_code
        == 409
    )
    assert tasks.followup(row["id"])["state"] == "disabled"


def test_corrected_note_disables_old_checkin_and_new_text_can_be_scheduled(client):
    memory = client.app.state.memory
    record = memory.store(
        "The test person checks a fictional plant each Friday",
        kind=Kind.FACT,
        source="user",
    )
    due = datetime.now(UTC) + timedelta(days=1)
    proposal = {
        "topic": "Check the fictional plant",
        "reason": "You approved this check-in",
        "opener": "Ready to check the fictional plant?",
        "due_at": due.isoformat(),
        "memory_id": record.id,
    }
    first = client.post("/followups", json=proposal)
    assert first.status_code == 201
    assert (
        client.put(
            f"/memory/{record.id}",
            json={"content": "The test person checks a fictional plant on Mondays"},
        ).status_code
        == 200
    )
    rows = client.get("/followups").json()["followups"]
    assert rows[0]["state"] == "disabled"
    second = client.post("/followups", json=proposal)
    assert second.status_code == 201
    assert second.json()["id"] != first.json()["id"]
