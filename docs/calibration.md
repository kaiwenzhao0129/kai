# Venus peripheral calibration and bring-up

This guide assumes the microphone and monitor are connected to Venus, and the
Gaming PC runs Ollama on the direct 2.5 GbE link. Run host audio/display
commands in the Venus graphical user session, where PipeWire and the display
server are available.

For live logs and telemetry while bringing devices up, open a second terminal
on Venus and run `python3 deploy/kai-live-monitor.py`. It combines the backend
journal, Compose logs/health, backend HTTP health, and WebSocket device events;
press `q` to exit. Use `--journal-scope system` if Kai is installed as a system
unit, or `--journal-scope off` when only container logs are relevant.

## 1. Confirm the system path

From the repository root on Venus, set the microphone node to the PipeWire
default or use the node ID shown by `wpctl status -n`:

```bash
wpctl status -n
python3 deploy/validate_system_bringup.py --source-node 84
```

The script reads `KAI_AUTH_TOKEN` and link URLs from `.env`, accepts an optional
`KAI_HOST_DATA_DIR`, and checks backend health, direct Gaming PC Ollama access,
a short microphone recording, one complete `/device/ws` telemetry packet, and
the read-only hybrid memory database schema/integrity. It emits one PASS/FAIL
line per check and returns nonzero if a required check fails. Audio is stored
only in a temporary directory and removed when the check exits. A working
Tailscale fallback is reported, but does not count as a healthy direct link.

For a node that changes after reboot, rerun `wpctl status -n` and pass its new
ID. You can also set `KAI_AUDIO_SOURCE_NODE` in the process environment.

## 2. Set microphone input gain

1. Find the source name and ID with `wpctl status -n`. Inspect it with
   `wpctl inspect <ID>` and confirm it is the USB microphone rather than a
   webcam or monitor input.
2. Select it as the default source and start at unity gain:

   ```bash
   wpctl set-default <ID>
   wpctl set-volume <ID> 1.0
   ```

3. Speak at the usual distance and run the system check. Its capture reports
   peak and RMS values in signed 16-bit PCM units (0–32767). Aim for ordinary
   speech peaks around 8,000–20,000, with loud speech below roughly 29,000.
   Repeated peaks close to 32,767 indicate clipping; lower gain. If the peak is
   consistently below 2,000, raise gain in small steps (for example 1.0, 1.15,
   1.3) and repeat the capture.
4. Listen through the actual Kai page and verify speech is clear without
   feedback. Set the speaker output separately with
   `wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.5`.
5. Make the choice survive login by setting `KAI_AUDIO_SOURCE_MATCH` in
   `~/kai/kiosk.env` and restarting `kai-audio-route.service`. Keep the
   `KAI_AUDIO_SOURCE_NODE` override for diagnostics only if the numeric node
   stays stable; a name match is usually more reliable across USB reconnects.

The macro bridge can set output volume with
`python3 deploy/kai-peripheral-trigger.py volume 35`, and the authenticated
device state mapper applies signed volume/mute and display controls on Venus.

## 3. Tune voice activity and barge-in behavior

The current home page uses a normalized RMS speech threshold of `0.012`, a
1,100 ms silence window, and a 400 ms minimum recording. The threshold affects
when an already-started microphone recording is considered to have speech and
when silence ends that recording. The actual barge-in cancellation remains
immediate on a new message or microphone action; the threshold does not delay
that cancellation.

To calibrate the automatic speech stop for this kiosk browser:

1. Open the Kai page on Venus and use its microphone control in a quiet room.
2. Open that browser's developer console and set a threshold, then reload:

   ```javascript
   localStorage.setItem("kai-vad-speak", "0.010");
   location.reload();
   ```

3. Lower values (for example `0.008`) detect quieter speech but may react to
   fan noise or speaker bleed. Raise values (for example `0.018`) to reject
   noise, while checking that a normal voice still starts and ends reliably.
   The accepted range is clamped to `0.003`–`0.05`; the default is `0.012`.
4. Repeat a short phrase several times at the expected mic distance. If the
   recording keeps running after the phrase, first lower the threshold or
   reduce room noise. If it cuts off quiet words, raise mic gain before making
   the detector much more sensitive. The silence window can be adjusted in
   `src/kai/backend/home_page.py` (`SILENCE_MS`); use longer values for pauses
   between words and shorter values only if the end-of-turn delay is annoying.
5. Confirm the test in a real conversation: start Kai speaking, then send a
   new message or tap the mic. Her current audio should stop immediately and
   the telemetry bridge should emit a `speech_interrupt` event.

To clear the per-browser override and restore the default:

```javascript
localStorage.removeItem("kai-vad-speak");
location.reload();
```

## 4. Verify VRM mouth shapes on the physical display

The live home page analyzes the audio being played: loudness controls mouth
opening and spectral centroid cross-fades the five VRM vowel shapes. This is
audio-driven viseme estimation, not phoneme timing from the text transcript.

1. Open `https://<Venus-host>/avatar/` on the monitor and confirm the intended
   VRM model has loaded. In its diagnostics panel, trigger `A`, `I`, `U`, `E`,
   and `O` one at a time. Each should open a different mouth shape and return
   to rest after the test pulse.
2. If a shape does not move, check that the VRM includes the standard `aa`,
   `ih`, `ou`, `ee`, and `oh` expression presets. The renderer ignores a
   preset the loaded model does not expose.
3. On the browser console, `window.KaiAvatar.vrm` should be the loaded VRM and
   `window.updateMouthSync("A", 0.5)` should produce a half-weight `aa` target.
   Use `window.updateMouthSync(null)` to release it after inspection. Do not
   leave a manual target active while judging live audio.
4. Return to the Kai home page, enable its speak-aloud control, and play a
   sentence containing varied vowels. Watch the physical panel at normal
   viewing distance: mouth opening should track syllable loudness, and shapes
   should transition smoothly rather than stick on one vowel. Check a pause
   and cancellation too; both should close the mouth.
5. If the face moves but one vowel is weak, test the VRM diagnostics pulse at
   a fixed weight. A weak pulse is a model shape/weight issue; a good pulse but
   poor live animation points to the audio analyser or speaker routing.

The model applies smoothing during its render loop. Fix a bad underlying VRM
expression preset before increasing global weights; otherwise other characters
and emotional expressions can become exaggerated.

## 5. Check saved state after a controlled stop

Stop Kai through the normal macro/container path, for example:

```bash
docker compose -f deploy/docker-compose.yml stop kai-backend
```

The container has a 30-second stop window. Uvicorn drains open requests, the
backend stops scheduler/nightly writers, waits briefly for active consolidation,
atomically writes `runtime-state.json`, checkpoints the memory SQLite WAL, and
then closes its stores. Confirm the state file exists under the configured data
directory with mode `0600`, then start the service and check `/device` plus the
recent turns in the memory UI. Listening/speaking activity returns to `idle`;
committed turns, memory worker status snapshot, mood/persona, audio controls,
and display profile are preserved. Process-local gaze, motion, and canvas state
start fresh. An abrupt power loss or SIGKILL cannot run a shutdown
hook, so SQLite transactions remain the durable source for chat and memory.
