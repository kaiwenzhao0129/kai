# Module 3 — Desktop Interface (PySide6)

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Depends on Module 2. Note the host runs GNOME Wayland — verify PySide6 rendering there, not only in the dev VM.

---

You are building the desktop interface of Kai.

The frontend is responsible **only** for user interaction.

## It should not contain

- AI logic
- Memory logic
- Database access
- Tool execution

The frontend communicates only with the backend API.

## Initial features

- Chat window
- Message history display
- User input
- Settings panel
- Connection status

## Design for future features

Voice visualization, camera display, avatar, notifications.

## Requirements

- Use PySide6.
- Keep UI code organized.
- Separate UI components.
- Create a clean user experience.

## After completion

- Explain the UI architecture.
- Suggest future improvements.
- Recommend design changes for a companion-style interface.
