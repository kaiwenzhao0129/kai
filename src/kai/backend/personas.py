"""Switching persona: the one place that touches everything a persona changes.

A switch is five things, in this order, and nothing else (plus the scene behind
the avatar, `[canvas] scene`, when there is a canvas):

1. **Remember** which package is active (`Personas.set_active`), so a restart
   comes back as the same character.
2. **Prompt**: `Personality.use_persona` - the system prompt the next turn gets.
3. **Voice**: the package's `voice_ref.wav` becomes the reference for every
   sentence from now on. It is per request to GPT-SoVITS, so no model reloads
   and nothing touches the 3080.
4. **Conversation**: a fresh one, opened with the greeting as its first turn.
   The old one is left as it was. Two characters' turns in one history window
   give the model two voices to imitate; the new conversation still sees the
   old one through the recent-summaries block (Module E).
5. **Device**: the `persona` field changes, and every connected page loads the
   new body from the SSE stream it already holds. No socket is dropped.

No restart, no container touched, no confirmation. The owner decided that on
2026-09-28: a switch is a conversational act, and a confirmation prompt in the
middle of "let me talk to Rin" breaks the thing it is guarding. What keeps it
safe is where the request may come from, not a prompt - see `switch_from`.
"""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass
from typing import Any

from kai.canvas import Canvas
from kai.logging import get_logger
from kai.memory import Memory
from kai.personality import Personality
from kai.personality.models import PersonaPrompt
from kai.personas import (
    AVATAR,
    BUILTIN,
    PREVIEW,
    VOICE,
    Package,
    Personas,
    switch_target,
)
from kai.speech.language import has_script, script_language
from kai.speech.models import VoiceReference
from kai.speech.voice import Voice

log = get_logger(__name__)

SHORT_CLIP_S = 2.0
"""Below this, Whisper's language detection is a guess ("はい", "OK"), so the
active persona's `short_clip_hint` is passed instead. Longer clips detect."""

BACK_GREETING = "It's me again."
"""What Kai says when switched back to herself. Her profile has no greeting of
its own, and silence after "switch back" sounds like nothing happened."""


@dataclass(frozen=True, slots=True)
class Swap:
    """What a switch produced - enough for the page to follow it."""

    persona_id: str
    display_name: str
    greeting: str
    conversation_id: int
    avatar_url: str | None
    language: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "persona_id": self.persona_id,
            "display_name": self.display_name,
            "greeting": self.greeting,
            "conversation_id": self.conversation_id,
            "avatar_url": self.avatar_url,
            "language": self.language,
        }


def asset_url(package: Package, name: str) -> str | None:
    present = {AVATAR: package.has_avatar, PREVIEW: package.has_preview}
    if not present.get(name):
        return None
    return f"/avatar/personas/{package.id}/{name}?v={package.version}"


class PersonaService:
    """Holds the parts a switch touches, so a route needs one dependency."""

    def __init__(
        self,
        personas: Personas,
        personality: Personality,
        voice: Voice | None,
        device: Any,
        memory: Memory,
        sovits_root: str,
        *,
        canvas: Canvas | None = None,
    ) -> None:
        self.personas = personas
        self._canvas = canvas
        self._personality = personality
        self._voice = voice
        self._device = device
        self._memory = memory
        self._sovits_root = sovits_root.rstrip("/")

    # -- state -----------------------------------------------------------

    @property
    def active_id(self) -> str:
        return self.personas.active_id

    @property
    def attributed(self) -> str | None:
        """What a turn is tagged with: the package id, or None for Kai herself
        - so every turn written before personas existed means the same thing."""
        return None if self.active_id == BUILTIN else self.active_id

    def apply(self) -> None:
        """Make the prompt and voice match the active package. Run at startup,
        so a restart comes back as whoever was speaking."""
        package = self.personas.active
        self._personality.use_persona(
            PersonaPrompt(
                id=package.id,
                name=package.display_name,
                system=package.system,
                language=package.language,
                fixed=package.fixed,
            )
            if package
            else None
        )
        if self._voice is not None:
            self._voice.use_reference(self._reference(package))
        if self._canvas is not None:
            # Kai has her main room; packages without a scene keep the studio.
            # The board's
            # notes and timers stay: a timer does not stop because someone
            # else is talking.
            self._canvas.set_scene(
                (package.scene or "plain") if package else "indoor"
            )
        if self._device is not None:
            self._device.update(persona=self.active_id)

    def _reference(self, package: Package | None) -> VoiceReference | None:
        if package is None or not package.has_voice or not package.voice_text:
            return None
        # The path GPT-SoVITS sees, not the one Kai does: the package root is
        # mounted into the container read-only at `sovits_root`.
        return VoiceReference(
            path=f"{self._sovits_root}/{package.id}/{VOICE}",
            text=package.voice_text,
            language=package.voice_language,
        )

    # -- switching ------------------------------------------------------------

    def activate(self, persona_id: str) -> Swap:
        """Switch now. Raises `KeyError` for a persona that does not exist."""
        self.personas.scan()  # an edited or newly copied package counts
        package = self.personas.set_active(persona_id)
        self.apply()
        name = package.display_name if package else self._personality.profile.name
        greeting = (package.greeting if package else BACK_GREETING).strip()
        conversation = self._memory.start_conversation(f"With {name}")
        if greeting:
            self._memory.add_turn(
                conversation.id, "assistant", greeting, persona_id=self.attributed
            )
        log.info("persona is now %s (conversation %s)", persona_id, conversation.id)
        return Swap(
            persona_id=persona_id,
            display_name=name,
            greeting=greeting,
            conversation_id=conversation.id,
            avatar_url=asset_url(package, AVATAR) if package else None,
            language=package.language if package else None,
        )

    def switch_from(self, prompt: str) -> Swap | None:
        """Switch if `prompt` asks to, by a name that exists; else None.

        **Only ever called with what the person typed or said.** The chat
        routes pass `request.prompt` - never the model's answer, a tool result
        or an event body - so text written by a stranger cannot change who is
        talking. A name that matches no package is not a switch at all: "switch
        to decaf" is a sentence for the model, not a failed command.
        """
        name = switch_target(prompt)
        if name is None:
            return None
        target = self.personas.resolve(name)
        if target is None:
            self.personas.scan()
            target = self.personas.resolve(name)
        if target is None:
            return None
        return self.activate(target)

    def asr_hint(self, audio: bytes, previous: str | None = None) -> str | None:
        """The language to tell Whisper for a clip too short to detect, or None.

        Longer clips always detect. For a short one, the conversation's own last
        language (`previous`, the person's last line) is the best guess - someone
        speaking Japanese to an English-default persona says "はい" in Japanese -
        then the active persona's `short_clip_hint`. Kai herself with no history
        detects, as before.
        """
        try:
            with wave.open(io.BytesIO(audio)) as clip:
                seconds = clip.getnframes() / clip.getframerate()
        except (wave.Error, EOFError, ZeroDivisionError):
            return None  # not a WAV: let Whisper detect
        if seconds >= SHORT_CLIP_S:
            return None
        if previous and has_script(previous):
            return script_language(previous)
        package = self.personas.active
        return package.short_clip_hint if package else None
