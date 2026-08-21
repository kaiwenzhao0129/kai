# Module 2 — Backend API

> Paste [the global prompt](README.md#global-prompt) first, then this file.
> Implement **only** this module.

**Build-order gate:** Needs step 6 (runtime environment) to deploy on the host, but can be developed and tested in the dev VM.

---

You are building the communication layer of Kai.

The backend acts as the central traffic controller between modules. It should
**not** contain AI logic — its responsibility is communication.

Create a FastAPI-based backend that allows:

```
Frontend
   |
Backend
   |
Modules
```

## Endpoints

- Chat requests
- Memory requests
- Tool execution
- System status

## Requirements

- Use clear API design.
- Validate inputs.
- Handle errors gracefully.
- Add API documentation.
- Keep endpoints modular.
- Do not directly implement AI logic inside the backend.

## After completion

- Explain the API structure.
- Explain how future modules should connect.
- Suggest security improvements.
