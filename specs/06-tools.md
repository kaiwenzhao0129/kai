# Module 6 — Tool System

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Highest-risk module. The confirmation gate for destructive actions is not optional — see the repo's infrastructure change policy.

---

You are building Kai's action system.

The tool system allows Kai to perform real-world tasks.

## Critical

The AI model must **never** directly control the computer. Instead:

```
AI
 |
Tool Manager
 |
Approved Functions
```

## Examples

Open applications, manage files, control Docker, check system status, manage
calendar.

## Requirements

- Every tool must have clear permissions.
- Tools must be modular.
- Dangerous actions require confirmation.
- Provide logging.

## After completion

- Explain security considerations.
- Suggest future tools.
- Recommend permission management.
