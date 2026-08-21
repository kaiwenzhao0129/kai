# Module 1 — Brain System

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Needs build-order step 9 (local AI services) for a real model, but the adapter and a stub/mock backend can be written earlier.

---

You are building the intelligence layer of Kai.

The brain module is responsible **only** for communicating with AI language models.

## Restrictions

This module must **not** contain memory, user interface, speech, or computer
control logic. The goal is a model-independent AI interface.

## The system should support

- Local models through Ollama or similar systems.
- Future replacement with different models.
- Consistent input/output formatting.

Design the module so other parts of Kai can simply call `brain.ask()` without
knowing what model is running.

## Requirements

- Create a model adapter system.
- Separate prompts from code.
- Support configurable models.
- Include error handling.
- Add logging.
- Document how to replace models.

## After completion

- Explain how to switch models in the future.
- Recommend suitable local models for different hardware.
- Suggest improvements for future versions.
