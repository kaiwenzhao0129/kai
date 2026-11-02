#!/usr/bin/env python3
"""Run an opt-in Venus audio-path diagnostic (PipeWire, barge-in, voice RTT).

Example: python3 test_audio_pipeline.py --source-node 84
The script records only to a temporary WAV and deletes it on exit.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path


def validate_capture(path: str | Path) -> dict[str, float | int]:
    """Validate a captured WAV and return duration and RMS for mockable QA."""
    with wave.open(str(path), "rb") as audio:
        frames = audio.getnframes()
        rate = audio.getframerate()
        if frames <= 0 or rate <= 0:
            raise RuntimeError("PipeWire returned an empty or invalid capture")
        raw = audio.readframes(frames)
        width = audio.getsampwidth()
    if width != 2:
        raise RuntimeError(f"expected 16-bit PCM capture, got {width * 8}-bit")
    samples = [
        int.from_bytes(raw[i : i + 2], "little", signed=True)
        for i in range(0, len(raw) - 1, 2)
    ]
    rms = (sum(sample * sample for sample in samples) / max(1, len(samples))) ** 0.5
    if not samples or rms == 0:
        raise RuntimeError(
            "capture contains only silence; check the selected microphone"
        )
    return {"duration_s": frames / rate, "rms": rms, "sample_rate": rate}


def _request(
    base: str, path: str, *, token: str, body: dict | None = None
) -> tuple[bytes, float]:
    payload = json.dumps(body or {}).encode()
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=payload if body is not None else None,
        method="POST" if body is not None else "GET",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as response:
        data = response.read()
    return data, (time.perf_counter() - start) * 1000


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-node", required=True, help="PipeWire node ID or name")
    parser.add_argument("--record-seconds", type=float, default=3.0)
    parser.add_argument(
        "--base-url", default=os.environ.get("KAI_API_URL", "http://127.0.0.1:8765")
    )
    parser.add_argument("--text", default="Audio latency check.")
    args = parser.parse_args()
    token = os.environ.get("KAI_AUTH_TOKEN", "")
    if len(token) < 32:
        parser.error("set KAI_AUTH_TOKEN in the environment (at least 32 characters)")
    if args.record_seconds <= 0 or args.record_seconds > 30:
        parser.error("--record-seconds must be greater than 0 and at most 30")

    with tempfile.TemporaryDirectory(prefix="kai-audio-check-") as directory:
        capture = Path(directory) / "mic.wav"
        process = subprocess.Popen(
            [
                "pw-record",
                "--target",
                str(args.source_node),
                "--rate",
                "48000",
                "--channels",
                "1",
                "--format",
                "s16",
                str(capture),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            time.sleep(args.record_seconds)
        finally:
            process.terminate()
            try:
                _, errors = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                _, errors = process.communicate()
        if not capture.exists() or capture.stat().st_size == 0:
            raise RuntimeError(
                "pw-record produced no audio: " + errors.decode("utf-8", "replace")
            )
        capture_stats = validate_capture(capture)
        print(f"PipeWire capture OK: node={args.source_node}, {capture_stats}")

    # Cancellation endpoint publishes the same interruption event used by the
    # browser's barge-in path. Its response time is the cancellation handoff RTT.
    cancelled, cancel_ms = _request(
        args.base_url, "/speech/cancel", token=token, body={}
    )
    cancel_result = json.loads(cancelled)
    if not cancel_result.get("cancelled"):
        raise RuntimeError(f"speech cancellation was not acknowledged: {cancel_result}")
    print(f"Barge-in cancellation acknowledged in {cancel_ms:.1f} ms")

    # /speech/say is the deployed voice round trip (WAV response, one utterance
    # at a time). This reports complete-response latency, not a streaming TTFB.
    audio, voice_ms = _request(
        args.base_url, "/speech/say", token=token, body={"text": args.text}
    )
    if not audio.startswith(b"RIFF") or len(audio) < 44:
        raise RuntimeError("voice endpoint did not return a WAV stream")
    print(f"Voice synthesis round trip: {voice_ms:.1f} ms, {len(audio)} bytes")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        OSError,
        RuntimeError,
        urllib.error.URLError,
        subprocess.TimeoutExpired,
    ) as exc:
        raise SystemExit(f"audio diagnostic failed: {exc}") from exc
