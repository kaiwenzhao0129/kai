# Module 27 — Voice System

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Modules 4 and 24, both built. It needs
something that can hear and one door to hand the words to.

---

## Half of this pipeline is not the server's

[`phase-3.md`](phase-3.md) draws it as one chain:

```
Microphone -> VAD -> STT -> Kai Brain -> Response -> TTS -> Speaker
```

> **Amended 2026-09-27: TTS moved to the server.** The Pi this reasoning was
> written for was cancelled on 2026-09-17; the speaker is a browser now, and a
> browser has no Piper. `POST /speech/say` synthesises one sentence at a time
> on Venus's CPU (~70 ms, never the 3080) and the home page plays it and
> lip-syncs to it — see `docs/speech.md`, *Speaking*. What still holds below:
> `/chat/voice` returns words, not audio, and the device still owns
> `speaking` - the page plays the sound; the server only renders it.

Module 4 already decided where that chain is cut, and the decision stood until
the amendment above:

> *"Only the listening half lives here. Speaking runs on whichever device has
> the speaker — for the Raspberry Pi companion that is Piper, on the Pi, so
> audio starts playing without a network round trip. **The server never
> synthesises anything.**"*

`device.py` says the same thing from the other side: the device owns `speaking`,
because it owns the speaker. So three of the six boxes — microphone, VAD, TTS —
belong to the device, and this module must not build any of them. A server that
synthesised audio would send a wav over the network for something the Pi can
start playing immediately, and would take ownership of a state the device is
documented as owning.

**What is left for the server is one box: turn a recording into an answer.**

## The gap, which Module 24 left

Module 24 built `Interface.from_audio` — audio arrives at the one door, becomes
words through Module 4, and follows the identical path as typed text. Its pull
request said voice had stopped being a utility and become a way in.

**That was half true, and the half that was missing is this module.** The
capability exists and nothing exposes it: `grep` finds no caller of `from_audio`
outside the file that defines it. Over HTTP, a voice device still has to do what
it always did —

1. `POST /speech/transcribe`, get text back
2. `POST /chat` with that text

— which is exactly the stitching Module 24 set out to remove. The door was
built; nobody put a handle on it.

## What this module builds

**One endpoint that takes a recording and returns an answer.**

`POST /chat/voice`. Audio in, one round trip, and out comes everything
`POST /chat` returns plus one thing it cannot: **what Kai heard**.

### Returning the transcript is not a convenience

It is the characteristic failure of every voice interface. A mis-heard word
produces a confident answer to a question nobody asked, and without the
transcript the person cannot tell whether Kai misunderstood them or is simply
wrong. One is fixed by repeating yourself; the other is not. A device that has
the transcript can show it, and a person reading it knows immediately which
kind of failure they are looking at.

### What it does not do

- **No synthesis.** Words come back; the device says them. Module 4's decision.
- **No VAD.** Deciding when someone started and stopped speaking needs the
  microphone. Streaming continuous audio to a server so it can work out whether
  anybody is talking is the wrong shape and the wrong machine.
- **No wake word, no audio capture, no playback.** All device-side.

## Barge-in, and why it needs nothing here

`phase-3.md` wants interruption *"so nobody has to wait for Kai to finish
talking."*

For the device that already exists, this is available today and needs no server
change. `POST /chat/stream` yields fragments as they are generated, and
`device.busy()` is explicitly written so that a client hanging up mid-stream
releases the activity rather than leaving the light stuck on `thinking` — that
release runs on `GeneratorExit`, which is precisely what a client disconnecting
raises. A device that stops playing and drops the connection has barged in, and
the backend already tidies up correctly.

What is genuinely missing is a *streaming* voice entry — audio in, fragments
out — and it is deliberately not built here. It needs a decision about chunked
audio upload that no existing client can be tested against, and building a
protocol for a device nobody has written yet is how you get a protocol that does
not fit the device. The non-streaming endpoint is what the Pi companion needs
first; streaming is a follow-up with a real client to shape it.

## Requirements

- `POST /chat/voice`: multipart audio upload plus the fields `POST /chat`
  accepts — `conversation_id`, `use_tools`, `recall` — and an optional
  `language` hint for the transcriber.
- The reply carries everything `ChatResponse` carries, plus `heard`: the
  transcript, its language, and how long the audio was.
- It goes through the same door as typed text — same context assembly, same
  routing, same tools, same conversation attribution — so a plan proposed by
  voice belongs to the conversation exactly as one proposed by typing does.
- A host with no speech backend refuses with the reason Module 24 already
  writes, and keeps serving text. It must not 500.
- The same size limit as `/speech/transcribe`, enforced the same way. One limit,
  not two that can disagree.
- `POST /speech/transcribe` is unchanged. A device that wants only the words —
  a dictation client, say — should not be forced through a model.

## Non-goals

- **No synthesis, no VAD, no capture, no playback.** Device-side, above.
- **No streaming voice.** Deferred with the reason above.
- **No new dependency.** Module 4 already brings the transcriber.
- **No change to `/chat`, `/chat/stream`, or `/speech/transcribe`.**

## Tests

- Audio in produces an answer, in one request.
- The transcript comes back with the answer.
- A voice turn with a `conversation_id` is recorded in that conversation, and a
  plan proposed during it belongs to that conversation.
- A host with no speech backend refuses with a clear reason rather than a 500.
- Audio over the limit is refused, by the same limit `/speech/transcribe` uses.
- `POST /speech/transcribe` still returns only a transcript.
