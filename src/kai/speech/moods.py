"""Her voice by mood: a reference clip per emotion, when one has been recorded.

Item 5 of the owner's v1.1 brief (2026-09-29). GPT-SoVITS clones the *manner*
of its reference clip as well as the voice - a tired line gives a tired
voice - so the way to make her sound sad is a sad reference, not a parameter.

Drop a clip and its exact transcript into the moods directory, named for the
emotion (`device.EMOTIONS`):

    ~/kai/sovits/sovits_data/moods/sad.wav     3-10 s of her voice, sad
    ~/kai/sovits/sovits_data/moods/sad.txt     exactly what is said in it
    ~/kai/sovits/sovits_data/moods/sad.lang    optional; default "ja", as the
                                               default reference is

and while she feels that, she speaks from it. A mood with no clip - every mood,
until someone records them - uses the default reference, so nothing changes
until a file appears. Checked per sentence (two `stat`s), so a new clip needs
no restart.

Only for Kai herself: a persona package brings its own reference
(`backend/personas.py`), and her moods must not replace it.
"""

from __future__ import annotations

from pathlib import Path

from kai.speech.models import VoiceReference

DEFAULT_LANGUAGE = "ja"
"""The default reference (`sovits_data/ref`) is Japanese; so is start-api.sh's
REF_LANG. A clip in another language says so in `<emotion>.lang`."""


class MoodClips:
    """Which reference clip a mood speaks from, if any."""

    def __init__(
        self,
        host_dir: Path | None,
        container_root: str,
        language: str = DEFAULT_LANGUAGE,
    ) -> None:
        self._dir = host_dir
        self._root = container_root.rstrip("/")
        self._language = language

    def reference_for(self, emotion: str | None) -> VoiceReference | None:
        if self._dir is None or not emotion or not emotion.isalpha():
            return None
        wav = self._dir / f"{emotion}.wav"
        txt = self._dir / f"{emotion}.txt"
        try:
            if not wav.is_file() or not txt.is_file():
                return None
            text = txt.read_text(encoding="utf-8").strip()
            lang_file = self._dir / f"{emotion}.lang"
            language = (
                lang_file.read_text(encoding="utf-8").strip()
                if lang_file.is_file()
                else ""
            ) or self._language
        except (OSError, UnicodeError):
            return None
        if not text:
            return None
        return VoiceReference(
            path=f"{self._root}/{emotion}.wav", text=text, language=language
        )

    def available(self) -> list[str]:
        """The moods that have a clip, for status and the docs' own check."""
        if self._dir is None or not self._dir.is_dir():
            return []
        return sorted(
            p.stem
            for p in self._dir.glob("*.wav")
            if self.reference_for(p.stem) is not None
        )
