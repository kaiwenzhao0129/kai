# Speech

Audio in, text out. **Listening only** — see "Why speaking is not here".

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

## Why speaking is not here

The server never synthesises audio. On the Raspberry Pi companion, **Piper runs
on the Pi**, so speech starts playing without a round trip — which is the
latency you actually feel. Only text crosses the network on the way back.

That also means the Pi needs `[speech]` for nothing at all: it uses `piper-tts`
and does its own capture. Transcription happens here, where the GPU is.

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
