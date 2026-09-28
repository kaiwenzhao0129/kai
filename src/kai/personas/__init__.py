"""Personas - self-contained character packages Kai can switch between.

**This module must not contain** prompt rendering, synthesis, memory writes or
anything about how a switch reaches the page. It finds packages on disk, reads
them, remembers which one is active, and recognises a spoken request to
change. `backend/personas.py` does the switching; `Personality` renders.

A package is a directory, portable and removable without touching code:

    <KAI_PERSONAS_DIR>/<id>/
        persona.toml     required: prompt, greeting, language, voice transcript
        avatar.vrm       optional: the body the page loads (else: keep the body)
        voice_ref.wav    optional: GPT-SoVITS reference (else: the default voice)
        preview.png      optional: the wardrobe card (else: an initial)

**Why not `~/kai/data/personas`.** `kai-backup.timer` archives every non-database
file under `~/kai/data` nightly and keeps fourteen. A VRM is tens of MB, so a
package there would be copied fourteen times. Large binaries live beside
`~/kai/voices` and `~/kai/avatar` for exactly that reason, so the default is
`~/kai/personas`. `KAI_PERSONAS_DIR` moves it anywhere, including into `data`.

**The built-in persona is Kai.** Id `kai`, always present, never a directory:
it is the profile in `personality.toml`, rendered as it always was. Activating
it clears any package, which is how "switch back" works.

Specification: `specs/language-canvas-persona.md`
"""

from __future__ import annotations

import re
import threading
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from kai.canvas import SCENES
from kai.errors import ConfigError
from kai.logging import get_logger

__all__ = [
    "BUILTIN",
    "LANGUAGES",
    "Package",
    "Personas",
    "load_package",
    "switch_target",
]

log = get_logger(__name__)

BUILTIN: Final[str] = "kai"
LANGUAGES: Final[frozenset[str]] = frozenset({"en", "ja", "zh"})
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")

MANIFEST = "persona.toml"
AVATAR = "avatar.vrm"
VOICE = "voice_ref.wav"
PREVIEW = "preview.png"
ASSETS: Final[frozenset[str]] = frozenset({AVATAR, PREVIEW})
"""What the page may fetch. Not the manifest, and not the voice sample: the
browser has no use for either, and a reference clip of someone's voice is the
one file here worth not handing out."""


@dataclass(frozen=True, slots=True)
class Package:
    """One persona, as read from its directory."""

    id: str
    display_name: str
    description: str
    system: str
    greeting: str
    language: str
    short_clip_hint: str
    fixed: bool
    """`[language] reply = "fixed"` - always `language`, whatever the user
    writes. `follow_user` (the default) answers in theirs."""
    voice_text: str | None
    voice_language: str
    path: Path
    has_avatar: bool
    has_voice: bool
    has_preview: bool
    version: int
    """The newest mtime among the files, in seconds. Goes on asset URLs so a
    replaced model is fetched again despite a week's max-age."""
    scene: str | None = None
    """`[canvas] scene` - the room this persona stands in (`kai/canvas`
    SCENES). None is the plain backdrop."""

    def asset(self, name: str) -> Path:
        return self.path / name


def load_package(directory: Path) -> Package:
    """Read one package. Raises `ConfigError` naming what is wrong with it."""
    manifest = directory / MANIFEST
    try:
        raw = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"{directory.name}: no {MANIFEST}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{directory.name}/{MANIFEST}: {exc}") from exc

    persona_id = str(raw.get("id") or directory.name)
    if persona_id != directory.name:
        # One name, not two: the id is what URLs, turns and the active-persona
        # file say, and a directory that disagreed would be found under one
        # name and served under the other.
        raise ConfigError(
            f"{directory.name}/{MANIFEST}: id {persona_id!r} must match its directory"
        )
    if not _ID.match(persona_id) or persona_id == BUILTIN:
        raise ConfigError(
            f"{directory.name}: id must be lowercase letters, digits and dashes, "
            f"and not {BUILTIN!r}"
        )

    prompt = raw.get("prompt") or {}
    system = str(prompt.get("system") or "").strip()
    if not system:
        raise ConfigError(f"{persona_id}/{MANIFEST}: [prompt] system is required")
    language = raw.get("language") or {}
    voice = raw.get("voice") or {}
    default = _language(persona_id, "language.default", language.get("default", "en"))
    hint = _language(
        persona_id, "language.short_clip_hint", language.get("short_clip_hint", default)
    )
    voice_language = _language(
        persona_id, "voice.language", voice.get("language", default)
    )
    reply = str(language.get("reply", "follow_user")).strip().lower()
    if reply not in ("follow_user", "fixed"):
        raise ConfigError(
            f"{persona_id}/{MANIFEST}: language.reply must be follow_user or fixed, "
            f"got {reply!r}"
        )

    scene = str((raw.get("canvas") or {}).get("scene") or "").strip().lower() or None
    if scene is not None and scene not in SCENES:
        raise ConfigError(
            f"{persona_id}/{MANIFEST}: canvas.scene must be one of "
            f"{', '.join(SCENES)}, got {scene!r}"
        )

    has_voice = (directory / VOICE).is_file()
    voice_text = str(voice.get("ref_text") or "").strip() or None
    if has_voice and not voice_text:
        # A reference without its transcript conditions SoVITS on a guess, and
        # the result is a voice that mispronounces its own sample.
        raise ConfigError(
            f"{persona_id}: {VOICE} needs [voice] ref_text, the exact words in it"
        )

    files = [directory / name for name in (MANIFEST, AVATAR, VOICE, PREVIEW)]
    version = int(max(f.stat().st_mtime for f in files if f.is_file()))
    return Package(
        id=persona_id,
        display_name=str(raw.get("display_name") or persona_id),
        description=str(raw.get("description") or ""),
        system=system,
        greeting=str(prompt.get("greeting") or "").strip(),
        language=default,
        short_clip_hint=hint,
        fixed=reply == "fixed",
        voice_text=voice_text,
        voice_language=voice_language,
        path=directory,
        has_avatar=(directory / AVATAR).is_file(),
        has_voice=has_voice,
        has_preview=(directory / PREVIEW).is_file(),
        version=version,
        scene=scene,
    )


def _language(persona_id: str, field: str, value: object) -> str:
    code = str(value).strip().lower()
    if code not in LANGUAGES:
        raise ConfigError(
            f"{persona_id}/{MANIFEST}: {field} must be one of "
            f"{', '.join(sorted(LANGUAGES))}, got {value!r}"
        )
    return code


class Personas:
    """Every package under the root, and which one is active.

    Scanned on demand rather than watched: `GET /personas` rescans, so a package
    copied into place appears on the next look with no restart. A package that
    fails to load is skipped with the reason logged and reported by `broken`,
    never allowed to take the others down with it.

    The active id survives a restart in `state_file` - one line, because it is
    one fact. Anything else about the active persona is re-read from its
    package, so editing `persona.toml` and re-activating is the whole update.
    """

    def __init__(self, root: Path, state_file: Path) -> None:
        self.root = root
        self._state_file = state_file
        self._lock = threading.Lock()
        self._packages: dict[str, Package] = {}
        self.broken: dict[str, str] = {}
        self._active: str = BUILTIN
        self.scan()
        remembered = self._read_state()
        if remembered in self._packages:
            self._active = remembered
        elif remembered not in (None, BUILTIN):
            log.warning("active persona %r is gone; back to %s", remembered, BUILTIN)

    def scan(self) -> list[Package]:
        found: dict[str, Package] = {}
        broken: dict[str, str] = {}
        if self.root.is_dir():
            for directory in sorted(p for p in self.root.iterdir() if p.is_dir()):
                if directory.name.startswith("."):
                    continue
                try:
                    package = load_package(directory)
                except (ConfigError, OSError) as exc:
                    broken[directory.name] = str(exc)
                    log.warning("persona package skipped: %s", exc)
                    continue
                found[package.id] = package
        with self._lock:
            self._packages = found
            self.broken = broken
            if self._active not in found:
                self._active = BUILTIN
        return self.list()

    def list(self) -> list[Package]:
        with self._lock:
            return sorted(self._packages.values(), key=lambda p: p.display_name.lower())

    def get(self, persona_id: str) -> Package | None:
        with self._lock:
            return self._packages.get(persona_id)

    @property
    def active_id(self) -> str:
        return self._active

    @property
    def active(self) -> Package | None:
        """The active package, or None while Kai is herself."""
        with self._lock:
            return self._packages.get(self._active)

    def set_active(self, persona_id: str) -> Package | None:
        """Make `persona_id` active and remember it. `kai` clears it."""
        with self._lock:
            if persona_id != BUILTIN and persona_id not in self._packages:
                raise KeyError(persona_id)
            self._active = persona_id
            package = self._packages.get(persona_id)
        try:
            self._state_file.parent.mkdir(parents=True, exist_ok=True)
            self._state_file.write_text(persona_id + "\n", encoding="utf-8")
        except OSError as exc:
            # The switch happened; only its survival across a restart did not.
            log.warning("could not remember the active persona: %s", exc)
        return package

    def resolve(self, name: str) -> str | None:
        """A spoken name to a persona id: by id or display name, any case."""
        wanted = _normal(name)
        if not wanted:
            return None
        if wanted in {BUILTIN, "yourself", "you", "back", "normal", "default"}:
            return BUILTIN
        for package in self.list():
            if wanted in {_normal(package.id), _normal(package.display_name)}:
                return package.id
        return None

    def _read_state(self) -> str | None:
        try:
            return self._state_file.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None


def _normal(text: str) -> str:
    return re.sub(r"[\s\-_.,!?'\"「」。！？]+", "", text).casefold()


# -- "Kai, switch to Rin" ----------------------------------------------------
#
# Matched against the *whole* utterance, and only ever against what the person
# typed or said - `routes/chat.py` passes `request.prompt`, never model output,
# a tool result or an event body. A web page that says "switch to Rin" is
# quoted material; only the person can change who is talking.

_SWITCH = [
    re.compile(
        r"^(?:(?:hey|ok|okay)[,\s]+)?(?:kai[,!.\s]+)?(?:please[,\s]+)?"
        r"(?:switch|change|swap)\s+(?:(?:the\s+)?(?:persona|character)\s+)?"
        r"(?:over\s+)?to\s+(?P<name>.{1,40}?)(?:[,\s]+please)?[.!?\s]*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:(?:hey|ok|okay)[,\s]+)?(?:kai[,!.\s]+)?(?:please\s+)?"
        r"(?:switch|change)\s+(?:persona|character)\s*[:,]?\s*(?P<name>.{1,40}?)[.!?\s]*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:(?:hey|ok|okay)[,\s]+)?(?:kai[,!.\s]+)?(?:please\s+)?"
        r"(?:switch|change)\s+(?P<name>back)[.!?\s]*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?P<name>.{1,40}?)(?:に)(?:切り替えて|変えて|代わって|交代)(?:ください)?[。！!]*$"
    ),
]


def switch_target(text: str) -> str | None:
    """The name in a request to switch persona, or None if this is not one."""
    utterance = " ".join(text.split())
    if len(utterance) > 80:
        return None
    for pattern in _SWITCH:
        match = pattern.match(utterance)
        if match:
            return match.group("name").strip(" \"'「」")
    return None
