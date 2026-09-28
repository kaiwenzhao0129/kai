"""What language a piece of text is in - by script, not by guess.

Three are in scope (`specs/language-canvas-persona.md`): English, Japanese and
Chinese. Telling those apart needs no model: kana is Japanese, Han without kana
is Chinese, anything else is treated as the caller's default. It is wrong about
Korean and about a Japanese sentence written entirely in kanji, both of which
are rare enough here to accept - and it costs microseconds on every sentence,
where a detector would cost a model.

Used wherever language decides something: which phonemes GPT-SoVITS reads a
sentence with, whether the backup voice can say it at all, what Whisper should
expect from a clip too short to detect, and whether a reply answered in the
language it was asked in.
"""

from __future__ import annotations

import re
from typing import Final

__all__ = [
    "LANGUAGES",
    "NAMES",
    "ambiguous_cjk",
    "has_script",
    "script_language",
    "voice_language",
]

LANGUAGES: Final[frozenset[str]] = frozenset({"en", "ja", "zh"})
NAMES: Final[dict[str, str]] = {"en": "English", "ja": "Japanese", "zh": "Chinese"}

_KANA = re.compile("[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")
_HAN = re.compile("[\u3400-\u4dbf\u4e00-\u9fff]")
_LATIN = re.compile("[A-Za-z]")


def script_language(text: str, default: str = "en") -> str:
    """`ja` if there is kana, `zh` if there is Han and no kana, else `default`."""
    if _KANA.search(text):
        return "ja"
    if _HAN.search(text):
        return "zh"
    return default


def ambiguous_cjk(text: str) -> bool:
    """Han with no kana: Chinese, or Japanese written only in kanji. 「元気？」
    and 「本当？」 are Japanese and look exactly like Chinese."""
    return bool(_HAN.search(text)) and not _KANA.search(text)


def has_script(text: str) -> bool:
    """Whether `text` says anything about its language at all. "123" and "?"
    do not, and must not count as English."""
    return bool(_KANA.search(text) or _HAN.search(text) or _LATIN.search(text))


def voice_language(voice_name: str) -> str | None:
    """A Piper voice's language, from its name: `en_GB-jenny_dioco-medium` is
    `en`. None when the name does not say."""
    match = re.match(r"^([a-z]{2})_[A-Z]{2}-", voice_name)
    return match.group(1) if match else None
