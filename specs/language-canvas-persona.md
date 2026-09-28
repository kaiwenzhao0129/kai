# Language, canvas, persona — what to build, in what order, and what not to do

> Written 2026-09-28, after Modules G, E and F shipped (#173-#176). It answers
> the owner's "Architectural Roadmap Extension" request. Numbers are measured
> on Venus unless marked otherwise. Read with `specs/phase-5.md`: the rule
> there still holds. **Nothing below is a new subsystem.** Each track extends
> something that already runs.

## Two corrections to the brief first

- **The 3080 has 12 GB, not 10.** `qwen3:14b` at 16k context holds 9.7-10.2
  GB of it. What is free is **~1.65 GB**, or ~2 GB with the embedder pinned
  to the CPU. Every track below is judged against that, not against 10 GB.
- **Much of all three tracks already exists.** The table says what is
  built, so the work is the gap and not the track.

| | already running | the actual gap |
|---|---|---|
| **A. Language** | Whisper auto-detects the spoken language per clip (`KAI_SPEECH_LANGUAGE` unset). GPT-SoVITS reads each *sentence* in its own language (#171). The page splits on 。！？ (#171). `Profile.languages` renders "Answer in X or Y". | No per-conversation language policy. No STT lock for short clips. The Piper fallback cannot speak Japanese. |
| **B. 3D canvas** | A VRM companion rendered **client-side** in three.js on `/` (#157-#162). It has audio-driven lip-sync, a wardrobe (#168), and pose and mood from `companion.Controller` over the `/device` SSE stream. | Only a real *spatial* canvas (scenes, objects, a room), which nobody has specified yet. |
| **C. Persona** | One `Profile` in `personality.toml`, which `PUT /personality` hot-swaps with no restart (the Module 33 schema; `deploy/personas/`). | More than one persona. A persona that also names a voice, language policy and avatar. Knowing which persona a conversation belongs to. |

## 1. Feasibility and trade-offs

"VRAM" means the RTX 3080, because the only budget that matters is what is
left beside `qwen3:14b`. TTFA is time to first audio, and today it is ~1-2 s
(SoVITS on the CPU at ~1.5× realtime, with first-clause dispatch from #173).

| Track, done this way | 3080 VRAM | TTFA | Complexity | Verdict |
|---|---|---|---|---|
| **A** Language via policy + per-sentence TTS language (as now) | **0** (STT and TTS both on the CPU) | unchanged | **S** | **build** |
| A: one SoVITS *weights* set per language | 0 on the CPU, but a model reload on every language change | +seconds at each switch | M | **no**: a single zero-shot reference already speaks en/ja/zh |
| A: Whisper `medium` for better Japanese | 0 on the CPU, ~2-3× the STT latency | +0.3-1 s per utterance | S | only if `small` measurably mishears |
| **C** Persona = profile + voice reference + language + avatar | **0** | +prompt re-read once at a switch; SoVITS per-request reference costs the same as the default one (the 2026-09-28 candidate runs were 2.6-4.6 s for a line either way) | **M** | **build** |
| C: persona = a different LLM | +9-10 GB, impossible beside `qwen3:14b` | a 7 s model swap per switch, then 3× slower chat if it splits (measured 26.7 tok/s) | L | **never** |
| C: persona = fine-tuned SoVITS weights | 0 on the CPU | a weight reload per switch, and api.py's weights are global state | M | later, and only one active at a time |
| **B** Avatar follows persona (VRM or outfit set per persona) | **0** (rendered by the browser, on the phone or the iGPU) | 0, as long as the model is preloaded before the switch | S | **build, inside C** |
| B: a spatial scene canvas | 0 on the 3080 | 0 if its events stay off the token path | **L**, and unspecified | **defer** until someone says what it is for |
| B: server-side rendering | contends with chat | — | L | **never**: the phase-4 rule gives the companion the iGPU, not the 3080 |

## 2. Order

1. **A: language policy.** It is the smallest gap and C needs it: a persona
   *has* a language policy, so building C first would invent a stand-in that A
   then replaces. It has two parts.
   - **Reply policy.** `follow_user` (default: answer in the language of the
     last user message) or `fixed`, rendered into the system prompt as one
     stable line.
   - **STT hint.** Pass the previous turn's detected language to Whisper for
     clips under ~2 s, where detection is weakest (see `SpeechConfig.language`).
     A lock is available for a persona that should only ever hear one
     language.
2. **C: personas, with B's avatar binding folded in.** A persona is the
   existing `Profile` plus a `VoiceSpec`, a `LanguagePolicy` and an avatar
   (a VRM set id).
   - **Switching** is a Profile swap (the existing `PUT` path), a reference
     change for the next sentence, and a new `persona` field on the device
     state. `backend/device.py` has one writer per field, and activation owns
     this one. The page sees it change on the SSE stream it already holds.
   - **No restart,** no container touched, and no WebSocket dropped: the page
     keeps its SSE and simply sees the field change.
3. **B: a real canvas,** only once there is a use. The avatar part of B is
   already done by step 2. A "spatial canvas" (objects, a room, a whiteboard)
   has no stated purpose yet. Build it when a conversation needs to *show*
   something, on the same device bus, as another client-side renderer.

**Clean combinations:** A and C share one config object (the language policy
is a persona field), and C absorbs the avatar half of B.

## 3. Guardrails

**VRAM and speed**

- **Nothing new on the 3080.** No second LLM, no GPU TTS, no per-persona
  model. Measured 2026-09-28: SoVITS fits beside a *loaded* `qwen3:14b` (7.2×
  realtime) but a reload after it splits chat onto the CPU at **26.7 tok/s**.
  `deploy/gpu-bench.sh --reload` is the gate for anything that wants the card.
- **Persona is a prompt, not a model.** Swapping `qwen3:14b` for "Rin's model"
  costs a 7 s load and the KV cache every switch. Voice and tone come from
  the reference clip and the profile.
- **Keep the system prompt stable within a conversation.** A persona switch
  invalidates the prompt-prefix cache once, which is fine. Anything that
  varies per turn (mood, recent summaries, language detected this turn) stays
  in the per-question block, as `backend/context.py` already insists.
- **SoVITS weights are global.** api.py's `/set_model` changes the model for
  every caller. Personas share **one** weight set and differ by per-request
  reference (`refer_wav_path`, `prompt_text`, `prompt_language`). Fine-tuned
  weights per persona would need the synth lock held across the swap, and
  one persona speaking at a time.

**Voice and language**

- **The fallback must speak the language.** Piper's `jenny_dioco` cannot read
  Japanese: it would say gibberish in her mouth. When SoVITS is down and the
  sentence is Japanese, the right fallback is *text only* (no audio, subtitle
  shown), not English phonemes. `VoiceSpec.fallback` is per language.
- **Language drift is a prompt problem first.** One line ("Answer in the
  language of the user's last message; do not mix languages within a
  sentence unless quoting") in the system prompt.
  - Check it with the self-check pattern: a `language-holds` check sends a
    Japanese prompt and verifies kana in the answer.
  - Per-sentence TTS language (#171) already tolerates an English word inside
    Japanese. Katakana transliteration is the model's choice, not the TTS's.
- **Short clips mishear their language.** "はい" or "OK" is under a second, and
  Whisper `small` guesses. Hint with the conversation's last language; do not
  lock globally.

**Memory**

- **Memories stay shared, because they are about the user.** "Kaiwen is moving
  to UCSD" is true whoever is speaking.
  - What must not leak is **the persona's voice becoming a fact about the
    user**: a summary like "Rin teased the user about the deadline", distilled
    into "the user likes being teased".
  - The distil prompt already asks for user facts; add the persona's name as
    "the assistant", so its words are attributed, and never store the
    assistant's own claims as user facts.
- **Personas may have their own preferences,** such as "call me Master" for
  one persona only. That is a nullable `persona_id` on `memories`, where NULL
  means shared and is the default.
- **The recent-conversations block labels the persona** ("with Rin, earlier
  today at…"), so one persona does not claim another's conversation as its
  own.
- **A persona switch starts a new conversation.** Mixing two personas' turns in
  one history window gives the model two voices to imitate. The new
  conversation still sees the last one through the recent-summaries block
  (Module E).

**The canvas**

- **Render on the client, always.** Device-state changes fan out fire-and-forget
  and are never awaited by `/chat/stream` or `/speech/say`. That is how pose
  and mood work today.
- **Preload the avatar before announcing the switch.** A VRM is tens of MB
  (gzipped, cached, #161). A switch should `fetch` it, then swap, so the old
  body keeps talking until the new one is ready and no audio waits on a
  download.
- **Kai must work with no canvas at all.** Everything in C works with the page
  closed; the `persona` field simply has no subscriber.

## 4. Schema and contract

**Definitions stay in files. SQLite holds only relationships.** The profile
already lives in TOML so that changing how Kai sounds is editing text
(`personality/__init__.py`). A `personas` *table* would be a second source of
truth for the same thing.

```
{data_dir}/personas/<id>.toml   one file per persona - today's Profile, plus
                                [voice], [language], [avatar] tables
{data_dir}/personality.toml     unchanged; becomes the active persona's profile
```

**SQLite, the only changes.** Both columns are nullable, so existing rows need
no migration and mean what they mean today.

```sql
-- Which persona held this conversation. NULL = before personas existed = "kai".
ALTER TABLE conversations ADD COLUMN persona_id TEXT;

-- NULL = shared (the default and almost always right). Set only for a
-- preference that belongs to one persona ("call me Master").
ALTER TABLE memories ADD COLUMN persona_id TEXT;

CREATE INDEX IF NOT EXISTS conversations_persona ON conversations(persona_id);
```

**Pydantic.** It wraps the existing `Profile` schema rather than re-describing
it.

```python
from typing import Literal
from pydantic import BaseModel, Field

Language = Literal["en", "ja", "zh"]


class VoiceSpec(BaseModel):
    """What a persona sounds like. Zero-shot: a reference clip, never weights."""

    engine: Literal["sovits", "piper"] = "sovits"
    reference: str | None = None
    """Relative to ~/kai/sovits/sovits_data/ref/, e.g. "rin/reference.wav"."""
    reference_text: str | None = None
    reference_language: Language | None = None
    fallback: dict[Language, str | None] = {"en": "en_GB-jenny_dioco-medium"}
    """Piper voice per language when SoVITS is down. A language with no entry
    (Japanese) falls back to text only - never to another language's voice."""


class LanguagePolicy(BaseModel):
    reply: Literal["follow_user", "fixed"] = "follow_user"
    languages: list[Language] = []
    """Allowed reply languages; the first is the default for `fixed`. Empty
    means any the user uses."""
    stt_lock: Language | None = None
    """Force Whisper to one language. None = detect, hinted by the last turn."""


class Persona(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,31}$")
    profile: PersonalityResponse          # the existing Module 33 schema
    voice: VoiceSpec = VoiceSpec()
    language: LanguagePolicy = LanguagePolicy()
    avatar: str | None = None
    """A wardrobe set id (#168), or None to keep whatever the page shows."""
```

**Endpoints** (the same shape as `/personality`):

| | |
|---|---|
| `GET /personas` | every file in `{data_dir}/personas/`, and which is active |
| `PUT /personas/{id}` | write one file, validated by `Persona` |
| `POST /personas/{id}/activate` | the profile becomes `personality.toml` (the existing path), the voice reference applies from the next sentence, and the device state's `persona` field changes. It returns the new conversation id. |

**How it meets what exists**

- **`Voice`:** `SoVITSSynthesizer.synthesize` takes an optional reference
  (`refer_wav_path`, `prompt_text`, `prompt_language`) from the active
  persona. The container's default (`start-api.sh`) stays the fallback.
- **`ContextBuilder`:**
  - The language line comes from `LanguagePolicy`, stable per conversation.
  - `recent()` labels each summary with its conversation's `persona_id`.
  - `_wanted()` includes preferences with `persona_id IS NULL OR = active`.
- **`distil`:** the prompt names the persona as the assistant, so its lines
  are attributed. Memories stay `persona_id = NULL` unless the model
  proposes a persona-scoped preference and a person confirms it (the existing
  confirmation gate).
- **The page:** when the device state's `persona` changes, preload the avatar set, then swap it, and
  start sending to the returned conversation.

## What I would not decide without the owner

- **Whether a persona switch should be possible by voice** ("let me talk to
  Rin"). As a tool, it would be the first tool that changes Kai herself. That
  is **write**, with confirmation, by the Module F rule.
- **Whether personas share the diary.** Today there is one diary, in Kai's
  voice. One diary per persona is simple (a `persona_id` on `diary_entries`)
  but it is a character decision, not a technical one.
