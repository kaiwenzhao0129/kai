# Kai on Venus's own screen

`specs/phase-5.md` §22 asks for the companion to be part of Kai rather than a
separate application, and `docs/machines.md` makes Venus the machine that has
the screen, the microphone and the speakers. This is the last step of that: one
window, opened by one icon.

```bash
cp deploy/kai.desktop ~/.local/share/applications/
update-desktop-database ~/.local/share/applications 2>/dev/null || true
```

Then Kai is in the launcher like any other application. The entry starts
`kai-kiosk.service`, so manual and automatic launches share one browser
instance. The service reads `~/kai/kiosk.env`, selects the configured output,
and launches a dedicated hardware-accelerated browser profile. For automatic
startup with the user graphical session, install and enable `kai-kiosk.service` as described in
[`docs/hardware-bringup.md`](../docs/hardware-bringup.md).

## One startup path

Use `kai-kiosk.service` for automatic startup. Do not also copy `kai.desktop`
into `~/.config/autostart/`: that starts a second Firefox instance and can
trigger profile-lock errors.

## Why a browser at all

Because the renderer is a page and the page is one consumer of the bus, not the
architecture. `docs/companion.md` draws the line: the controller emits a pose,
and an SVG, a VRM avatar, an LED ring or a servo are equal ways of showing it.
A kiosk browser is simply the cheapest of them that exists today, and it costs
nothing to replace later - `kai-desktop` already speaks the same HTTP, and a
native shell would read the same `/device/stream`.

Two things a native shell would buy, when it is worth building:

- **No secure-context dance.** A local application is not a browser, so the
  microphone needs no certificate. On Venus itself `http://localhost` is already
  a secure context for the same reason - the only thing stopping that today is
  that the backend binds the tailnet address rather than also binding loopback.
- **Rendering on the iGPU by default**, which is what `docs/machines.md` reserves
  it for, leaving the 3080 to the model.
