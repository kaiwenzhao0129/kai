# The Raspberry Pi companion

A voice device that talks to Kai over the network. **Not built yet** — this is
the design and the parts, written down before ordering anything.

## What runs where

```
Raspberry Pi 5                     Desktop (RTX 3080)
──────────────                     ──────────────────
mic capture                        Ollama + qwen3:14b   GPU, 9.5 GB
wake word          ──audio──►      Whisper small        GPU, 0.6 GB
voice activity                     Kai backend
                   ◄──text───      memory / tools / planner
Piper TTS
speaker
```

**Whisper on the desktop, Piper on the Pi.** Transcription wants the GPU —
15× realtime there against roughly 1× on a Pi. Synthesis wants to be local, so
audio starts playing without a round trip. Only a short audio clip goes up and
text comes back.

Latency budget, from measured numbers where they exist:

| stage | time |
|---|---|
| upload (~4 s of 16 kHz mono, ~128 KB) | ~50 ms |
| Whisper small on the 3080 | **~150 ms** |
| first token from qwen3:14b | **~60 ms** |
| Piper starts speaking | ~300 ms |

**Under a second to first audio.** That is the threshold where it feels like
conversation rather than a transaction.

## Parts

| Part | Why |
|---|---|
| **Raspberry Pi 5, 4 GB** | 8 GB is unnecessary — nothing large runs here. Piper is small |
| **Active cooler** | The Pi 5 throttles without one. Not optional |
| **27 W USB-C PSU** | The official one. Underpowering a Pi 5 causes confusing faults |
| **ReSpeaker 2-Mic HAT** *or* a decent USB mic | The HAT gives a mic array, an LED ring for state, and a button for push-to-talk |
| **Powered USB speaker** *or* I²S DAC + speaker | **The Pi 5 has no 3.5 mm jack** — it was removed from the Pi 4. This catches people out |
| microSD, A2, 32 GB+ | Or boot from USB SSD if you want it quiet and durable |

The LED ring matters more than it sounds: a voice device with no visible state
is unusable, because you cannot tell whether it is listening, thinking, or
broken.

## Software on the Pi

- `piper-tts` — synthesis, runs comfortably realtime
- `openWakeWord` — "Hey Kai", runs on the Pi, custom wake words, open source
- `sounddevice` / `pyaudio` — capture
- `webrtcvad` — endpointing, so it knows when you stopped talking

No Ollama, no Whisper, no Qt. It installs a `[voice]` extra, not `[desktop]`.

## What has to change on the desktop

The backend is loopback-only today. For the Pi to reach it:

```bash
KAI_BACKEND_HOST=100.68.170.10      # the Tailscale address
KAI_AUTH_TOKEN=<generated>
```

The fail-closed config **refuses to start** on a non-loopback bind without a
token, so this cannot be got wrong silently. Put the Pi on the tailnet and the
traffic is encrypted without any further work.

## Build order

1. **Server-side transcription** — done, see `docs/speech.md`.
2. **Voice client** — capture, wake word, VAD, upload, playback. Buildable
   before the hardware arrives; testable only with it.
3. **Wake word tuning** — needs the real room, the real mic, and real
   background noise. Nobody gets this right remotely.

## Open questions

- **Barge-in.** Can you interrupt Kai mid-sentence? It needs the mic live while
  the speaker is active, and echo cancellation, and it is the difference between
  a demo and something you would use.
- **What it does when the network is down.** A companion device that is a brick
  without the desktop is a poor companion. Some local fallback response is worth
  having.
- **Conversation scope.** Does each wake-word activation start a new
  conversation, or continue one? Memory supports either; the device has to
  decide.
