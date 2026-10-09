# Venus display, audio and hardware controls

Phase 10 keeps desktop hardware access on Venus. The backend may run in Docker,
so the local helper changes PipeWire or display brightness on the host, then
uses the signed `/device/trigger` endpoint to synchronize Kai's shared state.

## Kiosk display

Copy `deploy/kai-kiosk.env.example` to `~/kai/kiosk.env`. Set the HTTPS kiosk
URL and, if needed, the monitor output and mode. Leave the output blank to use
the desktop's primary output. Find output names with `xrandr --query` on X11 or
`wlr-randr` on Wayland. The launcher uses a dedicated Firefox profile with
WebRender/WebGL acceleration enabled; Chromium is also supported with EGL and
GPU rasterization flags. Keep the desktop session on Venus's Intel iGPU so the
Gaming PC is not involved and the RTX 3080 remains available for models.

Install and enable the user units from a graphical login:

```bash
mkdir -p ~/.config/systemd/user ~/.config/pipewire/pipewire.conf.d ~/kai
cp ~/kai/app/deploy/kai-kiosk.service ~/.config/systemd/user/
cp ~/kai/app/deploy/kai-audio-route.service ~/.config/systemd/user/
cp ~/kai/app/deploy/kai-hardware-map.service ~/.config/systemd/user/
cp ~/kai/app/deploy/kai-kiosk.env.example ~/kai/kiosk.env
cp ~/kai/app/deploy/pipewire/99-kai-low-latency.conf ~/.config/pipewire/pipewire.conf.d/
systemctl --user restart pipewire pipewire-pulse wireplumber
systemctl --user daemon-reload
systemctl --user enable --now kai-audio-route.service kai-hardware-map.service kai-kiosk.service
```

The 48 kHz PipeWire profile uses a 256-frame quantum (~5.3 ms) with a 128-frame
minimum. That keeps browser microphone capture and speech playback responsive
without forcing an unusually aggressive quantum while Venus is busy. The
browser session exports `PIPEWIRE_LATENCY` and `PULSE_LATENCY_MSEC` as hints.

## Microphone and speaker routing

Install the PipeWire ALSA bridge and control tools on Venus if they are not
already present:

```bash
sudo apt install pipewire pipewire-pulse pipewire-alsa wireplumber brightnessctl ddcutil
```

The profile deliberately leaves `KAI_AUDIO_SOURCE_MATCH` and
`KAI_AUDIO_SINK_MATCH` blank until the new devices are connected. After they
arrive, inspect their stable PipeWire names:

```bash
wpctl status -n
```

Set each variable in `~/kai/kiosk.env` to a distinctive substring of the
desired source or sink name, then run:

```bash
systemctl --user restart kai-audio-route.service
```

Kai uses the PipeWire defaults for browser capture and playback. The browser's
microphone VAD feeds the existing barge-in path, and the speaker plays the
sentence audio produced by GPT-SoVITS. `wpctl` is also how the peripheral
handler applies a physical speaker mute; changing the shared output state
stops browser playback and interrupts synthesis.

## Signed macro and system-event controls

Set `KAI_DEVICE_WEBHOOK_SECRET` in the backend `.env` to a random value of at
least 32 characters. Copy `deploy/kai-peripherals.env.example` to
`~/.config/kai/peripherals.env`, set the same webhook secret and backend
`KAI_AUTH_TOKEN`, set the Venus backend URL, and restrict the file:

```bash
mkdir -p ~/.config/kai
chmod 700 ~/.config/kai
chmod 600 ~/.config/kai/peripherals.env
```

Bind these commands from a macro pad, desktop shortcut, or local system event:

```bash
python3 ~/kai/app/deploy/kai-peripheral-trigger.py audio toggle
python3 ~/kai/app/deploy/kai-peripheral-trigger.py mic toggle
python3 ~/kai/app/deploy/kai-peripheral-trigger.py dim 40
python3 ~/kai/app/deploy/kai-peripheral-trigger.py volume 35
python3 ~/kai/app/deploy/kai-peripheral-trigger.py display-power off
python3 ~/kai/app/deploy/kai-peripheral-trigger.py display-power on
python3 ~/kai/app/deploy/kai-peripheral-trigger.py camera off
python3 ~/kai/app/deploy/kai-peripheral-trigger.py memory-dump
```

`audio` uses `wpctl` on Venus and updates the browser's output state through the
signed webhook. `dim` uses `brightnessctl` for a backlight or `ddcutil` for a
DDC/CI monitor, then broadcasts the brightness state. Camera and memory
commands use the existing gated observer and consolidation worker. The helper
creates a fresh nonce and HMAC-SHA256 signature for every request; it never
places the secret in command-line arguments or logs.

`volume` sets the PipeWire default sink with `wpctl` and mirrors the level in
device telemetry. `display-power` uses `wlr-randr` when
`KAI_DISPLAY_BACKEND=wayland` and `KAI_DISPLAY_OUTPUT` is configured; otherwise
the auto profile tries that output and then the X11 `xset dpms` path. Set
`KAI_DISPLAY_BACKEND=x11` for an X11 kiosk. These commands are executed by the
Venus user-session helper, which owns the host audio/display session. The
containerized `/device/trigger` endpoint validates the signature and updates
shared state; it does not receive host device access.

`kai-hardware-map.service` polls authenticated device state and applies new
revisions to Venus's default PipeWire sink/source and display controls. This
also maps a valid signed `/device/trigger` sent by a local macro controller to
the host hardware. It retries after temporary backend or device failures.

## Audio bring-up diagnostic

Once the microphone is connected and its PipeWire node is selected, run the
diagnostic from the Venus graphical session. It captures a short temporary WAV,
checks that it contains non-silent PCM, triggers the same speech cancellation
used by barge-in, and measures the complete `/speech/say` response time:

```bash
wpctl status -n
export KAI_AUTH_TOKEN='(read from the protected local environment)'
python3 ~/kai/app/deploy/test_audio_pipeline.py --source-node 84
```

Replace `84` with the microphone's current PipeWire node ID (or stable node
name). Results report capture RMS and duration, cancellation handoff time, and
voice synthesis round-trip time. The voice number is complete WAV response
latency rather than streaming time-to-first-audio. The capture is removed
automatically when the script exits. A mocked PCM stream and signed macro
validation tests cover the diagnostic format and command/state mapping without
requiring physical peripherals.
