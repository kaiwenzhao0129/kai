# Module 4 — Speech System

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Needs step 8 (GPU runtime) for fast local STT. Audio device access on the host is uninspected.

---

You are building Kai's voice communication system.

## Two responsibilities

1. Speech-to-text
2. Text-to-speech

## It should not contain

AI reasoning, memory, or UI logic.

Create interfaces: `speech.listen()` and `speech.speak()`. The system should
support local processing.

## Requirements

- Prioritize low latency.
- Allow replacement of speech engines.
- Handle microphone errors.
- Provide clear logging.

## After completion

- Explain latency optimization.
- Recommend future improvements.
- Suggest wake-word integration.
