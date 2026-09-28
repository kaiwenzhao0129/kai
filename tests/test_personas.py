"""Persona packages: loading, switching, and where a switch may come from."""

from __future__ import annotations

import io
import json
import wave
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.personas import PersonaService
from kai.brain import Brain
from kai.errors import ConfigError
from kai.memory import Memory
from kai.personality import Personality
from kai.personality.models import INVARIANTS, Profile
from kai.personas import BUILTIN, Personas, load_package, switch_target
from kai.speech.voice import SoVITSSynthesizer

RIN = """
id = "rin"
display_name = "Rin"
description = "A mage with opinions"

[language]
default = "ja"
short_clip_hint = "ja"

[voice]
ref_text = "地道な積み重ねが、最後にはみんなを助けるんだからね。"
language = "ja"

[prompt]
system = "You are Rin, sharp and proud, fond of the user despite yourself."
greeting = "Hmph. You called?"
"""


def _wav(seconds: float) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\0\0" * int(seconds * 16000))
    return buffer.getvalue()


def package(root: Path, name: str = "rin", manifest: str = RIN) -> Path:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "persona.toml").write_text(manifest, encoding="utf-8")
    return directory


@pytest.fixture
def root(tmp_path: Path) -> Path:
    path = tmp_path / "personas"
    path.mkdir()
    return path


# -- loading ---------------------------------------------------------------------


def test_a_package_loads_with_its_files(root: Path) -> None:
    directory = package(root)
    (directory / "voice_ref.wav").write_bytes(_wav(4))
    (directory / "avatar.vrm").write_bytes(b"glTF")
    loaded = load_package(directory)
    assert (loaded.id, loaded.display_name, loaded.language) == ("rin", "Rin", "ja")
    assert loaded.greeting == "Hmph. You called?"
    assert loaded.has_voice and loaded.has_avatar and not loaded.has_preview


@pytest.mark.parametrize(
    ("manifest", "complaint"),
    [
        (RIN.replace('id = "rin"', 'id = "other"'), "must match its directory"),
        (RIN.replace('default = "ja"', 'default = "fr"'), "language.default"),
        (RIN.replace('system = "You are Rin', 'nothing = "x'), "system is required"),
        ("id = [", "persona.toml"),
    ],
)
def test_a_broken_package_says_why(root: Path, manifest: str, complaint: str) -> None:
    with pytest.raises(ConfigError, match=complaint):
        load_package(package(root, manifest=manifest))


def test_a_voice_clip_needs_its_transcript(root: Path) -> None:
    directory = package(root, manifest=RIN.replace("ref_text", "unused"))
    (directory / "voice_ref.wav").write_bytes(_wav(4))
    with pytest.raises(ConfigError, match="ref_text"):
        load_package(directory)


def test_one_broken_package_does_not_hide_the_others(root: Path, tmp_path) -> None:
    package(root)
    package(root, "bad", manifest="id = [")
    personas = Personas(root, tmp_path / "active")
    assert [p.id for p in personas.list()] == ["rin"]
    assert "bad" in personas.broken


def test_the_active_persona_survives_a_restart(root: Path, tmp_path) -> None:
    package(root)
    state = tmp_path / "active"
    Personas(root, state).set_active("rin")
    assert Personas(root, state).active_id == "rin"


def test_a_removed_package_falls_back_to_kai(root: Path, tmp_path) -> None:
    state = tmp_path / "active"
    state.write_text("gone\n")
    assert Personas(root, state).active_id == BUILTIN


# -- "switch to Rin" -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("switch to Rin", "Rin"),
        ("Kai, switch to Rin.", "Rin"),
        ("hey kai, switch over to Rin please", "Rin"),
        ("Switch persona to Rin", "Rin"),
        ("change character to rin!", "Rin".lower()),
        ("switch back", "back"),
        ("Rinに切り替えて", "Rin"),
    ],
)
def test_a_switch_is_recognised(said: str, name: str) -> None:
    assert switch_target(said) == name


@pytest.mark.parametrize(
    "said",
    [
        "can you tell me how to switch to Linux?",
        "I want to switch to decaf because I sleep badly and it keeps me up at night",
        "switching to Rin would be fun",
        "what is Rin like?",
    ],
)
def test_ordinary_sentences_are_not_switches(said: str) -> None:
    assert switch_target(said) is None


def test_a_name_that_is_no_persona_is_not_a_switch(root: Path, tmp_path) -> None:
    package(root)
    personas = Personas(root, tmp_path / "active")
    assert personas.resolve("decaf") is None
    assert personas.resolve("RIN") == "rin"
    assert personas.resolve("back") == BUILTIN


# -- the prompt ------------------------------------------------------------------------


def test_a_persona_is_worn_over_the_profile_not_written_into_it(root: Path) -> None:
    from kai.personality.models import PersonaPrompt

    personality = Personality(Profile(name="Kai", role="a companion"))
    before = personality.system_prompt()
    personality.use_persona(PersonaPrompt("rin", "Rin", "You are Rin.", "ja"))
    prompt = personality.system_prompt()
    assert prompt.startswith("You are Rin.")
    assert "Speak Japanese by default" in prompt
    assert all(rule in prompt for rule in INVARIANTS)
    assert "You are Kai" not in prompt
    assert personality.profile_prompt() == before
    personality.use_persona(None)
    assert personality.system_prompt() == before


# -- the service -------------------------------------------------------------------


class _Device:
    def __init__(self) -> None:
        self.persona = BUILTIN

    def update(self, *, persona=None, **_):
        if persona is not None:
            self.persona = persona


class _Voice:
    def __init__(self) -> None:
        self.reference = "unset"

    def use_reference(self, reference) -> None:
        self.reference = reference


@pytest.fixture
def service(root: Path, tmp_path):
    directory = package(root)
    (directory / "voice_ref.wav").write_bytes(_wav(4))
    memory = Memory.in_memory()
    personality = Personality(Profile(name="Kai", role="a companion"))
    built = PersonaService(
        Personas(root, tmp_path / "active"),
        personality,
        _Voice(),
        _Device(),
        memory,
        "/workspace/personas",
    )
    yield built, personality, memory
    memory.close()


def test_a_switch_changes_prompt_voice_device_and_conversation(service) -> None:
    svc, personality, memory = service
    swap = svc.activate("rin")

    assert personality.persona is not None and personality.persona.id == "rin"
    assert svc._voice.reference.path == "/workspace/personas/rin/voice_ref.wav"
    assert svc._voice.reference.language == "ja"
    assert svc._device.persona == "rin"
    turns = memory.history(swap.conversation_id)
    assert [(t.role, t.content, t.persona_id) for t in turns] == [
        ("assistant", "Hmph. You called?", "rin")
    ]


def test_switching_back_is_kai_again(service) -> None:
    svc, personality, _ = service
    svc.activate("rin")
    back = svc.switch_from("switch back")
    assert back is not None and back.persona_id == BUILTIN
    assert personality.persona is None
    assert svc._voice.reference is None
    assert svc._device.persona == BUILTIN


def test_only_a_known_name_switches(service) -> None:
    svc, personality, _ = service
    assert svc.switch_from("switch to decaf") is None
    assert personality.persona is None


def test_a_short_clip_is_heard_in_the_personas_language(service) -> None:
    svc, _, _ = service
    assert svc.asr_hint(_wav(1.0)) is None  # Kai herself: detect
    svc.activate("rin")
    assert svc.asr_hint(_wav(1.0)) == "ja"
    assert svc.asr_hint(_wav(4.0)) is None
    assert svc.asr_hint(b"not a wav") is None


# -- the voice sends the reference -------------------------------------------------


def test_sovits_is_asked_in_the_personas_voice() -> None:
    import http.server
    import threading

    from kai.speech.models import VoiceReference

    asked: list[dict] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            asked.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            self.send_response(200)
            self.send_header("Content-Length", "4")
            self.end_headers()
            self.wfile.write(b"RIFF")

        def log_message(self, *args) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        synth = SoVITSSynthesizer(f"http://127.0.0.1:{server.server_address[1]}")
        synth.synthesize("Morning.")
        synth.use_reference(
            VoiceReference("/workspace/personas/rin/voice_ref.wav", "x", "ja")
        )
        synth.synthesize("Morning.")
    finally:
        server.shutdown()
        server.server_close()
    assert "refer_wav_path" not in asked[0]
    assert asked[1]["refer_wav_path"] == "/workspace/personas/rin/voice_ref.wav"
    assert asked[1]["prompt_language"] == "ja"


# -- over HTTP ---------------------------------------------------------------------


@pytest.fixture
def app_client(config, adapter, memory, personality, planner, speech, diary, root):
    directory = package(root)
    (directory / "avatar.vrm").write_bytes(b"glTF-model")
    (directory / "preview.png").write_bytes(b"\x89PNG")
    (directory / "voice_ref.wav").write_bytes(_wav(4))
    configured = replace(
        config, personality=replace(config.personality, personas_dir=root)
    )
    app = create_app(
        config=configured,
        brain=Brain(adapter, system_prompt=""),
        memory=memory,
        personality=personality,
        planner=planner,
        speech=speech,
        diary=diary,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, memory, adapter


def test_the_wardrobe_lists_kai_and_the_packages(app_client) -> None:
    client, _, _ = app_client
    body = client.get("/personas").json()
    assert body["active"] == BUILTIN
    ids = [p["id"] for p in body["personas"]]
    assert ids == [BUILTIN, "rin"]
    rin = body["personas"][1]
    assert rin["avatar_url"].startswith("/avatar/personas/rin/avatar.vrm?v=")
    assert rin["preview_url"].startswith("/avatar/personas/rin/preview.png?v=")


def test_activate_switches_and_opens_a_conversation(app_client) -> None:
    client, memory, _ = app_client
    swap = client.put("/personas/rin/activate").json()
    assert swap["persona_id"] == "rin"
    assert swap["greeting"] == "Hmph. You called?"
    assert memory.history(swap["conversation_id"])[0].persona_id == "rin"
    assert client.get("/personas").json()["active"] == "rin"
    assert client.app.state.device.state.persona == "rin"
    assert client.put("/personas/nobody/activate").status_code == 404


def test_only_the_avatar_and_preview_are_served(app_client) -> None:
    client, _, _ = app_client
    assert client.get("/avatar/personas/rin/avatar.vrm").content == b"glTF-model"
    assert client.get("/avatar/personas/rin/preview.png").status_code == 200
    assert client.get("/avatar/personas/rin/persona.toml").status_code == 404
    assert client.get("/avatar/personas/rin/voice_ref.wav").status_code == 404
    assert client.get("/avatar/personas/nobody/avatar.vrm").status_code == 404


def test_saying_switch_to_rin_switches_without_asking_the_model(app_client) -> None:
    client, memory, adapter = app_client
    conversation = memory.start_conversation().id
    reply = client.post(
        "/chat", json={"prompt": "Kai, switch to Rin", "conversation_id": conversation}
    ).json()
    assert reply["text"] == "Hmph. You called?"
    assert reply["persona"]["persona_id"] == "rin"
    assert reply["conversation_id"] != conversation
    assert reply["provider"] == "persona"  # answered here, not by the model
    # The next turn in the new conversation is attributed to her.
    client.post(
        "/chat", json={"prompt": "hello", "conversation_id": reply["conversation_id"]}
    )
    turns = memory.history(reply["conversation_id"])
    assert [t.persona_id for t in turns] == ["rin", "rin", "rin"]


def test_the_stream_announces_the_switch_first(app_client) -> None:
    client, _, _ = app_client
    with client.stream("POST", "/chat/stream", json={"prompt": "switch to Rin"}) as r:
        text = "".join(r.iter_text())
    events = [line[7:] for line in text.splitlines() if line.startswith("event: ")]
    assert events[:3] == ["persona", "token", "done"]


def test_an_ordinary_message_is_not_a_switch(app_client) -> None:
    client, _, _ = app_client
    reply = client.post("/chat", json={"prompt": "switch to decaf"}).json()
    assert reply.get("persona") is None


# -- one diary, attributed ---------------------------------------------------------


def test_the_diary_records_which_personas_spoke(diary) -> None:
    from kai.diary.models import Source

    at = datetime(2026, 9, 28, 12, tzinfo=UTC)
    entry = diary.write(
        date(2026, 9, 28),
        sources=lambda start, end: [
            Source(
                at=at,
                kind="turn",
                who="assistant",
                text="(speaking as rin) Hmph.",
                persona="rin",
            ),
            Source(at=at, kind="turn", who="user", text="hi"),
        ],
        writer=lambda system, prompt: "TITLE: A day\nMOOD: calm\n\nIt was a day.",
        voice="You are Kai.",
        model="fake",
    )
    assert entry is not None
    assert entry.personas == ("rin",)
