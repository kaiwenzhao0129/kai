# Speech

Audio in, text out — and, since 2026-09-27, text in, audio out. Listening is
below; speaking is under [*Speaking*](#speaking), and the old reason it was not
here is kept, struck through, under *Why speaking was not here*.

```bash
pip install -e ".[speech-gpu]"      # this host, NVIDIA
pip install -e ".[speech]"          # anywhere else
```

```
POST /speech/transcribe   multipart: audio=@clip.wav, language=en (optional)
  -> {"text": "...", "language": "en", "duration_s": 2.1,
      "latency_s": 0.16, "speedup": 13.4}
```

Any container ffmpeg reads works. A client should send wav.

## The number that matters is `speedup`

Times faster than realtime. **Below 1.0 means transcription takes longer than
the speech did**, and no amount of tuning elsewhere rescues that on a live
device. It is reported on every response because it is not visible from latency
alone — 2 seconds is fine for a 20-second dictation and unusable for a
2-second question.

Measured on this host, 2.1 s of speech, with `qwen3:14b` resident:

| model | device | latency | speed | VRAM added |
|---|---|---|---|---|
| base | cuda | 0.11 s | **19.0×** | +373 MB |
| **small** | **cuda** | **0.14 s** | **15.1×** | **+597 MB** |
| medium | cuda | 0.26 s | 8.0× | +1205 MB |
| base | cpu, 8 threads | 1.64 s | 1.3× | — |
| base | cpu, 1 thread | 3.24 s | **0.6×** | — |

Two things came out of measuring rather than assuming.

**`faster-whisper` defaults `cpu_threads` to 1.** That last row is what the
first working transcription actually did — correct text at 0.9× realtime. Eight
threads nearly triples it; sixteen is *worse* than eight, because the CPU is
shared with everything else on the box.

**The GPU wins by more than ten times and still fits.** The earlier reasoning
here — "there is only 2.4 GB free, keep Whisper off the GPU" — was wrong about
the headroom. `small` needs 597 MB and leaves 1.8 GB spare beside the language
model.

## Device selection

`KAI_SPEECH_DEVICE` defaults to `auto`: try CUDA, fall back to CPU with a
warning. A host with no NVIDIA libraries still works, just slower.

| Variable | Default | Notes |
|---|---|---|
| `KAI_SPEECH_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3` |
| `KAI_SPEECH_DEVICE` | `auto` | or `cuda`, `cpu` |
| `KAI_SPEECH_COMPUTE` | `auto` | `int8_float16` on CUDA, `int8` on CPU |
| `KAI_SPEECH_CPU_THREADS` | `8` | CPU only. Do not leave at the library's 1 |
| `KAI_SPEECH_LANGUAGE` | *(detect)* | forcing `en` saves a little latency |

### The CUDA library problem

`ctranslate2` dlopens `libcublas` and `libcudnn` **by name**, and pip installs
them under `site-packages/nvidia/*/lib` where the loader does not look. The
documented fix is exporting `LD_LIBRARY_PATH` before starting the process,
which is a bad thing to require of whoever runs `kai-backend`.

`_preload_cuda()` loads them explicitly with `ctypes` instead, so the GPU path
works with no environment setup. If it finds nothing, `auto` falls back to CPU
and says so.

## Speaking

```bash
pip install -e ".[voice]"           # piper-tts, CPU onnxruntime
```

```
POST /speech/say   {"text": "Morning."}
  -> 200 audio/wav (16-bit mono, 22.05 kHz)     501 if no voice    422 if nothing speakable
```

**Piper, on Venus's CPU.** Measured 2026-09-27 with `qwen3:14b` resident, one
8-9 s line per voice:

| voice | synth | realtime | short sentence |
|---|---|---|---|
| **en_GB-jenny_dioco-medium** (default) | 0.26 s | **32x** | 20 ms |
| en_GB-cori-medium | 0.34 s | 25x | 28 ms |
| en_US-kristin-medium | 0.28 s | 32x | 46 ms |
| en_US-amy-medium | 0.33 s | 31x | 31 ms |
| en_US-hfc_female-medium | 0.31 s | 27x | 30 ms |
| en_US-lessac-medium | 0.28 s | 31x | 27 ms |

So the choice is taste, not speed, and **the 3080 is never touched** —
`use_cuda=False` is explicit, because a voice that evicted the chat model would
make every reply slower to buy nothing. Through the page, warm: ~70 ms per
sentence, and her mouth starts moving ~150 ms after Send (echo brain; a real
model adds the time to write its first sentence). The first sentence after a
restart pays ~0.9 s to load the voice, which `deploy.sh` now absorbs.

**Voices are files, not packages.** An `.onnx` and its `.onnx.json` from
[`rhasspy/piper-voices`](https://huggingface.co/rhasspy/piper-voices), kept in
`~/kai/voices` — beside `~/kai/avatar`, out of git, and out of `~/kai/data` so
the nightly backup does not snapshot 60 MB per voice. All six above are there.

| Variable | Default | Notes |
|---|---|---|
| `KAI_VOICE` | `en_GB-jenny_dioco-medium` | a name in `KAI_VOICE_DIR`, or a path ending `.onnx` |
| `KAI_VOICE_DIR` | `~/kai/voices` | |

Missing Piper or a missing voice file is not an error: `/status` reports
`voice_available: false`, the page hides its "Kai speaks aloud" box, and
`/speech/say` answers 501 with what to install.

### GPT-SoVITS: a cloned voice (optional)

Since 2026-09-28, Kai can speak in a voice cloned from a reference clip. The
engine is GPT-SoVITS, served headless by its own container on Venus
(`~/kai/sovits`, api.py on `127.0.0.1:9880`; that folder's README covers setup).
Kai sends it the text and the text's language. The container holds the
reference clip, its transcript and its language, which is how a Japanese voice
speaks English.

```
KAI_VOICE_ENGINE=sovits     # in ~/kai/app/.env, then restart kai-backend
```

**Piper stays behind it.** If the container is stopped, still warming up past
the timeout, or refuses (for example, no reference clip in place yet), that
sentence is said by Piper. SoVITS is then left alone for 30 s, so a dead
container costs one refused connection instead of one per sentence. She sounds
different, never silent. `/status` shows both:
`sovits (127.0.0.1:9880, falls back to piper (en_GB-jenny_dioco-medium))`.

**It is slow.** It runs on the CPU because it does not fit on the 3080 beside
`qwen3:14b`. Measured through `Voice.say` on 2026-09-28, in fp32, warm:

| line | audio | time | realtime |
|---|---|---|---|
| "Hello, I am Kai." (first call after start) | 1.4 s | 11.8 s | warm-up |
| "System running optimally." | 1.6 s | 1.7 s | 0.96× |
| "Morning. Coffee first, then … deadline …" | 5.7 s | 4.4 s | 1.32× |

So her first sentence starts ~1-2 s after it is written, against Piper's
~70 ms. The rest keep up, because the page fetches ahead while she talks.
Requests are made one at a time, in order, and each may take up to
`KAI_SOVITS_TIMEOUT_S`.

**fp32, not fp16.** Through the nvidia runtime, api.py can see the 3080, and
it switches to half precision even with `-d cpu`. fp16 on a CPU took 45 s for a
1.7 s line. `start-api.sh` passes `-fp` whenever `DEVICE=cpu`.

| Variable | Default | Notes |
|---|---|---|
| `KAI_VOICE_ENGINE` | `piper` | `piper`, or `sovits` for the container with Piper as fallback |
| `KAI_SOVITS_URL` | `http://127.0.0.1:9880` | api.py's address |
| `KAI_SOVITS_LANGUAGE` | `en` | the language of what she says: `en`, `ja`, `zh`, `auto`… |
| `KAI_SOVITS_TIMEOUT_S` | `90` | per sentence; a long reply queues behind its earlier sentences |
| `KAI_SOVITS_TEMPERATURE` / `_TOP_P` / `_TOP_K` | `1.0` / `1.0` / `15` | GPT sampling; see below before lowering |

**Each sentence is read in its own language.** `KAI_SOVITS_LANGUAGE` is the
fallback. A sentence with kana is sent as `ja`, which is api.py's
Japanese-with-English mode. Han characters with no kana are sent as `zh`.
Before this, a Japanese reply was read with English phonemes and came out as
noise. The page also splits on 。！？. Those have no space after them, so a
Japanese reply used to be one "sentence" that could only be spoken after its
last token arrived.

**It garbles now and then, and short lines are the worst.** SoVITS samples,
and cloning across languages (a Japanese reference speaking English) is
fragile. Measured 2026-09-28: each line said 4 times, then transcribed back
with Whisper.

| sampling | lines as the page sent them | with short lines merged |
|---|---|---|
| **t1.0 / p1.0 / k15** (api.py's, default) | 23/28 | **25/28** (one real miss) |
| t0.6 / p0.6 / k15 (the WebUI's) | 18/28 | |
| t0.4 / p0.6 / k5 | 21/28 | |

Nearly every failure was one or two words: "Hello again!" came back as
"Haraoge!", "Sure." as "So". **Cooler sampling is worse, not better**: it falls
into loops ("How can I assist you today? How can I as…"). So the page holds a
line of one to three words and says it with the next one. Letting api.py
guess the language (`auto`) was also worse: 21/28 against 23/28.

### Her first word, and knowing when the voice is not hers (2026-09-28)

**The first chunk of a reply breaks at a clause.** Her first word waits for the
whole first chunk to be made. SoVITS makes ~0.7 s of work per second of speech,
so an opening sentence of fifteen words kept her silent for about 3 s. For the
**first chunk only**, the page's splitter breaks at `,` `;` `—` (or 、，；),
once four words come before it. A comma needs a space after it, so `1,250`
never splits. Nothing breaks inside a `code span`. A held one- to three-word
line counts towards the four words. After the first chunk it goes back to
sentences, because clause-sized pieces all the way through would make her
phrasing choppy for no gain. The cases are in `tests/test_home_splitter.py`,
run in Node, both whole and streamed a character at a time.

This is the active-dialogue chunk-buffer policy used by GPT-SoVITS as well as
Piper: a completed speech chunk is submitted immediately while later text is
still arriving, its audio is fetched in parallel with current playback, and
the playback queue preserves order. The measured first-clause boundary stays
in place for SoVITS because 1–3 word utterances were prone to garbling; the
early clause split reduces first-audio wait without feeding it those short
fragments.

**Which voice is speaking is visible.**
- **`/status` → `voice_health`:** `engine` (`sovits`/`piper`/`unavailable`),
  `degraded`, `reason`, `since`, and `realtime_factor` from the last check.
  A stopped container counts as degraded before any sentence has failed on it.
- **`/speech/say`:** every response carries `X-Kai-Voice: <engine>`.
- **The `voice-keeps-up` self-check:** runs with the others every half hour
  and says a fixed line through the same path as a reply. It fails when Piper
  is speaking in SoVITS's place, or when the voice runs below 1.0x realtime.

**A fallback is announced once.** When SoVITS starts failing, the next
`/speech/say` response carries `X-Kai-Voice-Notice`. The page says the notice
first, then the sentence that sounds different.
- **Handed out once, ever:** whoever asks first gets it. It isn't repeated on
  later sentences, turns, or other open pages.
- **The self-check doesn't claim it:** one found by the check at 3 a.m. is said
  to the next person who hears her.
- **A quiet recovery cancels it:** a recovery before anyone heard the voice
  change cancels the notice.

**Fallback and recovery are events** (`voice.degraded`, `voice.recovered`,
producer `kai-voice`). They can wake a task. Like any producer, `kai-voice`
must be in `KAI_EVENT_PRODUCERS`. Without it, the event is refused with a log
line and the voice carries on.

### The 3080, re-measured (2026-09-28)

`deploy/gpu-bench.sh` measures the chat model's speed and placement, VRAM and
the voice. `--reload` adds the case that decides whether anything else may live
on the card: the chat model loading *after* it, as on a reboot.

| | chat | voice |
|---|---|---|
| **as deployed**: SoVITS on the CPU | **74.5 tok/s**, 100% GPU | 1.5× |
| SoVITS on the 3080, `qwen3:14b` already resident | 74.5 tok/s | **7.2×** |
| …then the embedder loads | **`qwen3:14b` evicted** | — |
| …embedder pinned to the CPU, then `qwen3:14b` reloads | **26.7 tok/s**, 9.0 of 10.4 GB on GPU | 7.3× |

The flash-attention and q8_0 KV-cache settings the plan proposed were
already live (`deploy/ollama.yml`), so there was no second saving to find. The
voice fits on the card only while the chat model is already loaded. After any
reload it doesn't, and chat silently runs at a third of its speed. That rules
it out. CPU-pinned embeddings are cheap, though (44 ms warm), if that ever
matters.

Note that `brain-answers-quickly` would **not** catch that state: its floor is
10 tok/s, so a model split onto the CPU at 26.7 tok/s passes it. The bench
flags any split placement.

### What the page does with it

The home page (`/`) splits the streaming reply into sentences and asks for each
the moment it is complete, playing them strictly in order — so she starts
talking after the first sentence, not the last. Text is cleaned first
(`speech.voice.speakable`): markdown, links, code blocks, emoji and
`*stage directions*` are what a screen shows and not what a voice says.

**Lip-sync is driven by the audio itself.** Playback goes through a WebAudio
analyser; each frame, loudness sets how open the mouth is and the spectral
centroid picks the VRM vowel shape (`U < 550 Hz < O < 750 < A < 1300 < E < 2000
< I`). Those bands come from measuring Piper's own output — speech runs
~0.06-0.44 RMS with the centroid spread ~400 Hz-2.3 kHz — so the shapes share
the speech roughly evenly instead of one vowel sticking. It is not phoneme
alignment, and does not need to be: it cannot drift out of sync, because it
*is* the sound, and a pause is a closed mouth.

A new message or a mic tap **interrupts her** (barge-in), and the queued rest
of the old reply is dropped. The box is per browser (`localStorage`); off, the
mouth falls back to the procedural movement it had before.

## Why speaking was not here

~~The server never synthesises audio. On the Raspberry Pi companion, **Piper
runs on the Pi**, so speech starts playing without a round trip.~~

**Reversed 2026-09-27.** The reasoning was right for the device it described,
and that device was cancelled on 2026-09-17 when Venus took the companion role.
The speaker is now a browser — Venus's kiosk or a phone on the tailnet — and a
browser has no Piper. The round trip it was avoiding is ~70 ms on a machine
that is also the one producing the words, and the kiosk's round trip is
loopback.

## Verified end to end

Piper generated the utterance, Whisper transcribed it, the model chose a tool,
and the tool answered:

```
spoken : "Hey Kai, how much free disk space do I have?"
heard  : "Hey Kai, how much free disk space do I have?"
tools  : ['disk_usage']
      -> /: 766.0 GB free of 914.8 GB (11.2% used)
Kai    : "You have 766.0 GB free out of 914.8 GB total on the root
          filesystem. That's 11.2% used."
```

Using Piper for the test audio is deliberate: it is the exact synthesiser the Pi
will run, so the test exercises the real pairing rather than a curated sample.

## Known gaps

- **No streaming transcription.** The whole clip is uploaded and transcribed at
  once, so latency scales with utterance length. Fine for a question, wrong for
  dictation.
- **No diarisation, no speaker ID.** Kai cannot tell who is talking.
- **The first request pays model load** (~0.2 s here, but more for larger
  models). The Pi should send a warm-up clip at boot.
- **No wake word server-side** — that belongs on the Pi, and is not built.

## Her voice by mood (2026-09-29)

GPT-SoVITS copies the *manner* of its reference clip as well as the voice, so
a sad reference gives a sad voice - there is no emotion parameter to turn. So
her voice follows her mood by switching reference clips, **when someone has
recorded them**:

```
~/kai/sovits/sovits_data/moods/sad.wav    3-10 s of her voice, sounding sad
~/kai/sovits/sovits_data/moods/sad.txt    exactly what is said in it
~/kai/sovits/sovits_data/moods/sad.lang   optional; default ja, like the default reference
```

Named for any emotion in `device.EMOTIONS`. On every `/speech/say`, while Kai
herself is speaking (not a persona package, which brings its own reference),
the clip for her current emotion is used if both files exist; any mood without
one - all of them, until they are recorded - uses the default reference, so
nothing changes until a clip appears, and a new one needs no restart.
`KAI_VOICE_MOODS_DIR` moves the directory; the container sees it at
`/workspace/data/moods` (`KAI_SOVITS_MOODS_ROOT`).

Checked on a dev copy with the real container: a clip at `moods/sad.wav`
answered `200` from `sovits` (a rejected reference falls back to Piper), and
neutral went back to the default.

**Local review, 2026-10-09:** the prior machine session generated valid SoVITS
audio but found no happy, sad, or angry references in the mood directory. The
earlier successful sad-clip experiment above is historical evidence, not proof
that the clip is installed now. This session made no machine probes or changes.

Still needed: owner-provided recordings `happy.wav`, `sad.wav`, and `angry.wav`,
each 3–10 seconds of the intended voice expressing that mood, with a matching
UTF-8 `.txt` containing the exact transcript. Add a matching `.lang` when the
recording language differs from the default `ja` (for example `en`). Do not
invent or synthesize these personal reference recordings. Confirm the host
directory and container mount in a later authorized machine session before
installing anything. Missing, empty, or unreadable transcripts keep the default
reference; persona packages retain their own reference. SoVITS errors fall back
to Piper for supported languages, otherwise the reply remains text only.

# Barge-in and avatar lip sync

Starting a new chat turn or microphone recording interrupts browser playback,
aborts outstanding `/speech/say` fetches, and calls `/speech/cancel`. The server
closes the active GPT-SoVITS HTTP connection and publishes a cancellation event
on `/device/ws`; the avatar page uses it to stop playback immediately. The
audio analyser sends soft, per-frame vowel viseme weights to the VRM expression
manager, which cross-fades the `aa`, `ih`, `ou`, `ee`, and `oh` blendshapes.

## Phase 15 local timing and interruption review (2026-10-11)

`/speech/say` still returns one **complete WAV** per request. The browser waits
for `arrayBuffer()` and `decodeAudioData()` before starting it. Fetching several
sentences while earlier ones play is sentence-level pipelining, not incremental
audio within a synthesis request. Voice input through `/chat/voice` also waits
for the full text answer before it can submit a sentence for synthesis. No local
code reading or mocked test establishes actual speaker output timing.

The existing page now keeps up to 100 timing records in memory. In the browser
console, `window.KaiVoiceTimings.export()` returns each turn without recording
its text or audio. `firstPlaybackMs` and `finalPlaybackMs` start at the user's
text submission or the recorder stop signal. They end at Web Audio source start
and end, respectively, so they are **playback proxies**, not first/last audible
samples at the physical speaker. `interruptionStopCallMs` ends after outstanding
fetches are aborted and `source.stop()` is called if playback exists; hardware
output latency and buffered sound still require an
audio loopback measurement. Voice-input records include Whisper's reported
`recognitionMs`, the model's reported `modelGenerationMs`, and the total
`chatRoundTripMs`. Each synthesis entry has browser `requestMs` and the
server's `X-Kai-Synthesis-Ms` duration. Missing fields mean unmeasured, not zero.

For later live acceptance, capture at least 20 comparable cold and 20 warm
voice turns, plus 20 interruptions during synthesis and 20 during playback.
Export records immediately after each set, label the run with revision,
configuration, engine, microphone/speaker, and utterance list, and compute
p50/p95 separately for end-of-speech to first audible, end-of-speech to final
audible, and interruption to silence. Use a loopback recorder at the physical
output for the three *audible* endpoints; compare its timestamps with the page
proxies. A first turn after a known service/model cold start is only "cold"
when the actual service state is verified. This local session had no such
hardware or machine access, so it has **zero audible samples** and no valid
warm/cold p50 or p95.

The browser now waits for `/speech/cancel` to acknowledge an active old turn
before submitting new synthesis. This closes the race where a delayed cancel
could stop the new turn. A mocked browser test covers interruption during
synthesis and playback, dropped queued audio, and normal next-turn speech.
Text remains visible when voice is unavailable. Any optimization of synthesis
chunking or the voice-input route needs live before/after samples; a mock delay
would not justify a latency claim.
