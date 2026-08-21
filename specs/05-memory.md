# Module 5 — Memory System

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** **Blocked on backups.** Memory is the first module producing irreplaceable state that git does not cover. Build-order item 1 must exist first.

---

You are building the long-term memory system of Kai.

The goal is **not** to store every conversation. Instead, create a human-like
memory system.

## Short-term memory

Current conversation context.

## Long-term memory

Summaries, important facts, preferences, projects, decisions.

The memory system should allow Kai to remember useful information without
becoming overloaded.

## Requirements

- Use a structured database.
- Separate memory types.
- Support searching and retrieval.
- Avoid storing unnecessary information.

Create functions: `memory.store()`, `memory.search()`, `memory.summarize()`.

## After completion

- Explain the memory design.
- Suggest improvements using embeddings or vector databases.
- Explain privacy considerations.
