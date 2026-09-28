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

## 4. Built: persona packages (2026-09-28)

The owner's review of this spec settled the open questions and chose a shape:
**self-contained persona packages**, portable directories in a wardrobe.
**Built in this PR.** This section describes what exists; §1-3 are the
reasoning it followed.

**Decisions**

- **Switching by voice is allowed, with no confirmation.** "Kai, switch to Rin"
  switches at once. That is safe because of *where* a switch may come from,
  not because of a prompt: only the person's own words, never model output,
  tool results or event bodies.
- **One diary.** It stays in Kai's own voice and is attributed, not
  partitioned.

### A package

```
~/kai/personas/<id>/          (KAI_PERSONAS_DIR)
├── persona.toml   required
├── avatar.vrm     optional - else the body on screen stays
├── voice_ref.wav  optional - else the container's default voice
└── preview.png    optional - else the card shows an initial
```

**`~/kai/personas`, not `data/personas`.** `kai-backup.timer` archives every
non-database file under `~/kai/data` each night and keeps fourteen. A VRM is
tens of MB, so a package there would be copied fourteen times. Large binaries
already live beside the data dir for that reason (`~/kai/voices`,
`~/kai/avatar`). `KAI_PERSONAS_DIR` puts packages anywhere, `data` included.

```toml
id = "rin"                      # must match the directory
display_name = "Rin"
description = "Shown on the wardrobe card"

[language]
default = "en"                  # en | ja | zh
reply = "follow_user"           # or "fixed": always `default`, whatever is asked
short_clip_hint = "en"          # Whisper's language for clips under 2 s

[voice]
ref_text = "Exactly what voice_ref.wav says"   # required with a voice_ref.wav
language = "ja"                 # the clip's language

[prompt]
system = """The persona's whole system prompt."""
greeting = "Said the moment she is switched to."
```

A package that fails to load (bad TOML, id mismatch, unknown language, a clip
without its transcript) is skipped, and the reason is reported under `broken`
in `GET /personas`. It never takes the others down.

### The built-in persona is Kai

Id `kai`, always present, never a directory. It is `personality.toml`
rendered as before. A persona's prompt is *worn over* the profile
(`Personality.use_persona`) and never written into it, so switching back is
the same Kai. The invariants apply to every persona.

### Contracts

| | |
|---|---|
| `GET /personas` | rescans; returns `active`, `personas` (Kai first: `id`, `display_name`, `description`, `preview_url`, `avatar_url`, `default_language`, `greeting`) and `broken` |
| `PUT /personas/{id}/activate` | switches now; returns `PersonaSwap` (`persona_id`, `display_name`, `greeting`, `conversation_id`, `avatar_url`, `language`). A `{"persona_id": ...}` body is accepted; the path wins. |
| `GET /avatar/personas/{id}/avatar.vrm`, `…/preview.png` | only those two files. Never `persona.toml` or the voice sample. Versioned URLs (`?v=<mtime>`) with a week's max-age. |
| `POST /chat`, `/chat/stream`, `/chat/voice` | "switch to Rin" is answered without the model: `ChatResponse.persona`, or a `persona` SSE frame before the greeting's `token` |

**A switch** (`backend/personas.py`), in this order:
1. **Remember** the id in `{data_dir}/active_persona`.
2. **Prompt:** `Personality.use_persona`.
3. **Voice:** `Voice.use_reference`. GPT-SoVITS gets `refer_wav_path`,
   `prompt_text` and `prompt_language` per request, from `/workspace/personas`
   (the package root, mounted read-only into the container). Nothing reloads,
   and the 3080 is never touched.
4. **Conversation:** a fresh one, opened with the greeting as its first turn.
5. **Device:** the `persona` field on the device state changes.

The page follows that field over the SSE stream it already holds, so a switch
made by voice or in another tab reaches every screen. No restart, no socket
dropped.

**The page.**
- The wardrobe HUD has a *Persona* card grid (`avatar/wardrobe/personas.js`).
- A package's `avatar.vrm` is registered as wardrobe character
  `persona:<id>` and loaded through the existing `Wardrobe.loadCharacter`
  (disposal, fade, expression re-binding).
- Outfit sets are fitted to Manuka's body, so they are hidden while another
  body is on.
- The name under the face follows the persona.

### SQLite: attribution, not partitions

```sql
ALTER TABLE turns ADD COLUMN persona_id TEXT;       -- NULL = Kai herself
ALTER TABLE diary_entries ADD COLUMN personas TEXT; -- JSON list of ids
```

Both are added on open when missing, and NULL means what every existing row
already meant. Memories, conversations and the knowledge graph gain nothing:
**what Kai knows about the user is shared across personas.**

`diary_entries.personas` is a list rather than a `persona_id` because a day
can hold several. The entry stays one objective account, written from
`Personality.profile_prompt()` (Kai's own voice, whatever was active), and the
day's record marks the lines a persona said, as `(speaking as rin)`.

### Pydantic

```python
class PersonaSummary(BaseModel):  # one card in the wardrobe
    id: str
    display_name: str
    description: str = ""
    preview_url: str | None = None
    avatar_url: str | None = None
    default_language: str | None = None
    greeting: str = ""
    builtin: bool = False


class PersonaSwap(BaseModel):  # a switch that happened
    persona_id: str
    display_name: str
    greeting: str
    conversation_id: int  # send the next turn here
    avatar_url: str | None = None
    language: str | None = None
```

The loader (`kai/personas`) returns frozen `Package` dataclasses. The prompt
crosses into personality as a `PersonaPrompt(id, name, system, language)`,
and the voice as a `VoiceReference(path, text, language)`. No module learns
another's shape.

## 5. Built: the language policy, Track A (2026-09-28)

- **One detector.** `kai/speech/language.py` decides by script: kana is `ja`,
  Han without kana is `zh`, anything else is the default. It is used by the
  voice, the backup voice, the Whisper hint and the check.
  - **Kanji-only lines are ambiguous.** 「元気？」 and 「本当？」 are Japanese
    that looks like Chinese.
  - SoVITS reads such a line in the language the reply was already speaking.
  - `language-holds` accepts either language for such a line.
- **The prompt.** Every prompt (Kai's profile, and every persona) carries one
  stable line, so the KV cache survives: follow the user, or `reply = "fixed"`
  for a persona that always answers in its own language. It adds: *keep a
  reply in one language; do not switch partway through unless quoting.*
- **The short-clip hint.** A clip under 2 s is transcribed in the language of
  the person's previous line in that conversation, else the active persona's
  `short_clip_hint`. Longer clips, and Kai with no history, detect as before.
- **The backup voice speaks only its language.** Piper voices know theirs from
  their name (`en_GB-...`). When SoVITS is down, a Japanese or Chinese sentence
  is refused (501) rather than read as English noise: the page shows it as
  text only. English sentences still fall back to Piper.
- **`language-holds`** is a self-check read from recorded exchanges, not a
  synthetic prompt.
  - It passes when the replies over the last 24 h come back in the user's
    language (or a fixed persona's). It fails on two misses in a row.
  - On Venus's real history: 13 of 14 over the last day, 80 of 81 over 30
    days. The one miss was "in japanese?", answered correctly in Japanese.

## 6. Built: the canvas, Track B (2026-09-28)

§2 deferred a spatial canvas "until a conversation needs to *show* something".
This is that use: **a board of three places beside the avatar, and a scene
behind it.** Kai puts a note, a timer or a 3D shape on it with a tool, and the
page draws it in the same three.js scene as the avatar.

- **The board** (`kai/canvas/`) is in memory, like the device state. Nothing is
  persisted, and a restart is a clean board.
  - Three named places: `left`, `right`, `top`. Names, not coordinates, for the
    reason attention is `user` and not an angle.
  - A fourth thing replaces the oldest. **A running timer is never replaced
    for being in the way**: `qwen3:14b` named the timer's slot for "a red cube"
    and the timer vanished mid-count.
  - A note or shape leaves after 15 minutes. A timer stays 2 minutes after it
    rings.
  - Times go out *relative* (`remaining_s`, `expires_in_s`), so the phone's clock
    and Venus's can disagree without a timer lying.
- **The bus carries a number, not the board.** The device state gains
  `canvas`, the board's revision. Face tracking pushes frames at 30 fps, and
  three notes on every one of them would be the canvas taxing the face. A page
  that sees the number move does one `GET /canvas`.
  - Nothing on the chat or voice path waits on it: a tool call writes memory
    and the device update fans out fire-and-forget, as pose and mood do.
- **Three READ tools**: `show`, `clear_canvas`, `set_scene`.
  - They touch nothing but Kai's own screen, so they run in the agent loop,
    which runs READ tools only, with no confirmation (the `propose_plan`
    argument).
  - They need "Let Kai use tools" ticked, like every tool.
  - The tool's reply tells the model *not* to read the note aloud as well: the
    gentler wording got all seven coffee steps spoken on the first try.
- **Scenes**: `plain` (the page as before), `room` (a wall, a shelf, and a
  window whose sky follows the local time of day) and `night` (stars, the moon,
  hills).
  - Built from primitives with unlit materials, so nothing is downloaded and
    nothing can fail to arrive.
  - A persona package may name its own, `[canvas] scene = "night"`. A switch
    changes the scene and keeps the board: a timer does not stop because
    someone else is talking.
- **The page** (`avatar/canvas/`) is imported lazily, so a failure there costs
  the board, not the face. `?canvas=off` leaves it out.
  - Places are resolved against the camera every frame and pulled in until the
    whole panel is on screen. On a wide stage they sit either side of the face;
    on a phone, below it.
  - The stage widens while the board holds something.
  - Panels draw over the avatar (no depth test), because a note half inside
    someone's hair cannot be read.
  - She glances at what she has just put up. Tap a panel to take it down. A
    finished timer beeps three times.
- **Auth.** The cookie may read the board and tidy it (dismiss, clear, pick a
  scene), which is less than it can already ask Kai to do. Writing on it
  (`POST /canvas/items`) stays token-only.
- **Measured** on the real model (a throwaway instance with a temp data dir):
  - Timer, list, scene, shape and clear requests each picked the right tool, in
    0.7-3 s per turn.
  - "What is the capital of France?" picked none.

## 7. Built: persona-scoped preferences, Track C (2026-09-28)

§3's rule stands: **memories are shared, because they are about the user.** This
adds the one exception §3 named, a persona's own arrangement with the user.

- **`memories.persona_id`**, NULL meaning shared. Every memory that already
  existed is NULL, so the migration is one `ALTER` and no backfill.
- **Only preferences can be scoped.** A fact, decision or project is about the
  user and stays shared whatever the caller asks.
- **Recall is scoped by who is speaking.** The chat route passes the active
  persona, and the context builder shows the shared memories plus that
  persona's own.
  - Kai herself sees the shared ones only, so a nickname Rin was given never
    turns up in Kai's mouth.
  - Keyword search filters in SQL. The vector scan has no WHERE clause, so it
    drops another persona's memories before they take a place in the ranking.
  - Readers with no scope (the API, the diary, the checks) see everything.
- **Distilling a persona's conversation**:
  - **Attribution.** The character's lines are labelled `assistant (Rin)`, and
    the prompt says that what Rin said is Rin's, never the user's: "Rin teased
    the user" must not become "the user likes being teased".
  - **Scope.** For a preference the model adds `"only_with": true` when it is
    about how that character treats the user (a name only she uses, a game
    between them). Anything else stays shared.
  - Kai's own conversations are distilled exactly as before.
- **Two personas means shared.** The same preference reached under a second
  persona, or with none, is widened to shared, whether by an identical string
  or a near-duplicate vector. Said to two characters, it is about the user.
- **Still gated.** A distilled preference is stored unconfirmed as before, so a
  scoped one acts only after `POST /memory/{id}/confirm`, like any other.
- **API.** `persona_id` is on every memory record, and `POST /memory/store`
  accepts one.

### Still open, from §1-3
- **Canvas:** images, a model from a library, and Kai *speaking* when a timer
  rings are not built. The board can only show what Kai can write or draw from
  primitives.
