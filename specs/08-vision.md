# Module 8 — Vision System

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Built. It competes with the chat model for 12 GB of
VRAM, which is why it is off by default — but the deferral assumed a ~50 s
model swap and the real figure is ~7 s ([model-stack.md](model-stack.md)).
Nothing pays that cost unless an image is sent.

---

> Marked **later** in the original plan, and it was right to be: this needed
> Modules 11 and 12 to have somewhere to route vision work to.

You are building Kai's visual perception system.

## Responsibilities

- Receive images.
- Analyze visual information.
- Return structured descriptions.

## Do not include

Decision making, memory, or actions.

## Future features

Object recognition, screen understanding, document analysis, face recognition.

## Requirements

- Keep the vision model replaceable.
- Optimize for local processing.
- Respect privacy.

## After completion

- Explain hardware requirements.
- Suggest future improvements.
