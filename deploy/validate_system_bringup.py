#!/usr/bin/env python3
"""Check Venus, direct Gaming PC link, PipeWire capture, telemetry, and SQLite."""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import json
import os
import secrets
import socket
import sqlite3
import ssl
import struct
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any


def load_env() -> None:
    path = Path(__file__).resolve().parents[1] / ".env"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def check_api(base: str, token: str) -> dict[str, Any]:
    request = urllib.request.Request(
        base.rstrip("/") + "/health",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        if response.status != 200:
            raise RuntimeError(f"health returned HTTP {response.status}")
        value = json.loads(response.read().decode("utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError("health endpoint returned non-object JSON")
    return value


def ollama_tags(url: str, timeout: float) -> tuple[bool, float, str]:
    started = time.perf_counter()
    try:
        request = urllib.request.Request(url.rstrip("/") + "/api/tags")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            value = json.loads(response.read().decode("utf-8"))
        if not isinstance(value, dict) or not isinstance(value.get("models"), list):
            raise RuntimeError("unexpected Ollama tags response")
        return True, (time.perf_counter() - started) * 1000, "Ollama reachable"
    except Exception as exc:
        return False, (time.perf_counter() - started) * 1000, str(exc)


def check_direct_link(timeout: float) -> dict[str, Any]:
    # KAI_VISION_BASE_URL is the active Ollama route and may intentionally be
    # Tailscale while the dedicated Ethernet cable is down. Probe the physical
    # link address independently so it cannot report a false direct-link pass.
    host = os.environ.get("KAI_GAMING_PC_DIRECT_HOST", "10.10.10.2")
    direct = f"http://{host}:11434"
    ok, latency, detail = ollama_tags(direct, timeout)
    fallback = os.environ.get("KAI_VISION_FALLBACK_BASE_URL", "").strip()
    if not fallback:
        tailscale_host = os.environ.get("KAI_GAMING_PC_TAILSCALE_HOST", "").strip()
        if tailscale_host:
            fallback = f"http://{tailscale_host}:11434"
    if not fallback:
        active = os.environ.get("KAI_VISION_BASE_URL", "").strip()
        if active and (urllib.parse.urlsplit(active).hostname or "") != host:
            fallback = active
    fallback_result = ollama_tags(fallback, timeout) if fallback else None
    return {
        "direct_url": direct,
        "direct_ok": ok,
        "direct_latency_ms": round(latency, 1),
        "detail": detail,
        "tailscale_fallback_url": fallback or None,
        "fallback_ok": fallback_result[0] if fallback_result else None,
        "fallback_latency_ms": round(fallback_result[1], 1)
        if fallback_result
        else None,
    }


def check_audio(node: str, seconds: float) -> dict[str, Any]:
    audio_env = os.environ.copy()
    runtime_dir = Path(f"/run/user/{os.getuid()}")
    if not audio_env.get("XDG_RUNTIME_DIR") and runtime_dir.is_dir():
        audio_env["XDG_RUNTIME_DIR"] = str(runtime_dir)
    inspected = subprocess.run(
        ["wpctl", "inspect", "@DEFAULT_AUDIO_SOURCE@"],
        capture_output=True,
        text=True,
        timeout=5,
        env=audio_env,
    )
    if inspected.returncode:
        raise RuntimeError(
            (inspected.stderr or inspected.stdout or "no default audio source").strip()
        )
    target = "default" if node == "@DEFAULT_AUDIO_SOURCE@" else node
    with tempfile.TemporaryDirectory(prefix="kai-bringup-") as folder:
        path = Path(folder) / "mic.wav"
        proc = subprocess.Popen(
            [
                "pw-record",
                "--target",
                target,
                "--rate",
                "48000",
                "--channels",
                "1",
                "--format",
                "s16",
                str(path),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=audio_env,
        )
        try:
            time.sleep(seconds)
        finally:
            proc.terminate()
            try:
                _, err = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                _, err = proc.communicate()
        if not path.is_file() or path.stat().st_size < 44:
            raise RuntimeError(
                "PipeWire capture failed: " + (err or b"").decode("utf-8", "replace")
            )
        with wave.open(str(path), "rb") as capture:
            frames, rate, width = (
                capture.getnframes(),
                capture.getframerate(),
                capture.getsampwidth(),
            )
            raw = capture.readframes(frames)
        if frames <= 0 or width != 2:
            raise RuntimeError("capture must contain 16-bit PCM frames")
        count = len(raw) // 2
        samples = struct.iter_unpack("<h", raw[: count * 2])
        square_sum, peak = 0, 0
        for (sample,) in samples:
            square_sum += sample * sample
            peak = max(peak, abs(sample))
        rms = (square_sum / max(1, count)) ** 0.5
        if rms == 0:
            raise RuntimeError("capture is silent; check microphone selection and gain")
        return {
            "node": node,
            "duration_s": round(frames / rate, 2),
            "sample_rate": rate,
            "rms": round(rms, 1),
            "peak": peak,
            "default_source": inspected.stdout.strip().splitlines()[:8],
        }


def recv_exact(sock: socket.socket, size: int) -> bytes:
    result = bytearray()
    while len(result) < size:
        data = sock.recv(size - len(result))
        if not data:
            raise RuntimeError("WebSocket closed before telemetry arrived")
        result.extend(data)
    return bytes(result)


def send_control(sock: socket.socket, opcode: int, payload: bytes = b"") -> None:
    mask = secrets.token_bytes(4)
    data = bytes(value ^ mask[i % 4] for i, value in enumerate(payload))
    sock.sendall(bytes((0x80 | opcode, 0x80 | len(payload))) + mask + data)


def recv_frame(sock: socket.socket) -> tuple[int, bytes]:
    first, second = recv_exact(sock, 2)
    opcode, size = first & 0x0F, second & 0x7F
    if size == 126:
        size = struct.unpack("!H", recv_exact(sock, 2))[0]
    elif size == 127:
        size = struct.unpack("!Q", recv_exact(sock, 8))[0]
    mask = recv_exact(sock, 4) if second & 0x80 else b""
    if size > 2_000_000:
        raise RuntimeError("telemetry frame exceeds 2 MB")
    data = recv_exact(sock, size)
    if mask:
        data = bytes(value ^ mask[i % 4] for i, value in enumerate(data))
    return opcode, data


def check_websocket(base: str, token: str, timeout: float) -> dict[str, Any]:
    parsed = urllib.parse.urlsplit(base)
    secure = parsed.scheme == "https"
    host, port = parsed.hostname or "127.0.0.1", parsed.port or (443 if secure else 80)
    path = parsed.path.rstrip("/") + "/device/ws"
    if parsed.query:
        path += "?" + parsed.query
    sock = socket.create_connection((host, port), timeout=timeout)
    if secure:
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    sock.settimeout(timeout)
    key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
    origin = f"{'https' if secure else 'http'}://{parsed.netloc}"
    request = (
        f"GET {path} HTTP/1.1\r\nHost: {parsed.netloc}\r\nUpgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
        f"Origin: {origin}\r\nAuthorization: Bearer {token}\r\n\r\n"
    )
    started = time.perf_counter()
    try:
        sock.sendall(request.encode("ascii"))
        header = bytearray()
        while not header.endswith(b"\r\n\r\n"):
            byte = sock.recv(1)
            if not byte or len(header) > 16384:
                raise RuntimeError("invalid WebSocket upgrade response")
            header.extend(byte)
        lines = header.decode("latin-1").split("\r\n")
        if " 101 " not in lines[0]:
            raise RuntimeError("WebSocket upgrade rejected: " + lines[0])
        response_headers = {
            row.split(":", 1)[0].lower(): row.split(":", 1)[1].strip()
            for row in lines[1:]
            if ":" in row
        }
        accept = base64.b64encode(
            hashlib.sha1(
                (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")
            ).digest()
        ).decode("ascii")
        if response_headers.get("sec-websocket-accept") != accept:
            raise RuntimeError("WebSocket accept key mismatch")
        while time.perf_counter() - started < timeout:
            opcode, payload = recv_frame(sock)
            if opcode == 9:
                send_control(sock, 10, payload)
                continue
            if opcode == 8:
                raise RuntimeError("WebSocket closed before a telemetry packet")
            if opcode not in (1, 0):
                continue
            packet = json.loads(payload.decode("utf-8"))
            if packet.get("type") == "telemetry":
                if not all(
                    isinstance(packet.get(key), dict)
                    for key in ("device", "memory_consolidation", "fleet")
                ):
                    raise RuntimeError(
                        "telemetry packet is missing a device, memory, "
                        "or fleet snapshot"
                    )
                return {
                    "packet_ms": round((time.perf_counter() - started) * 1000, 1),
                    "device": isinstance(packet.get("device"), dict),
                    "memory_consolidation": isinstance(
                        packet.get("memory_consolidation"), dict
                    ),
                    "fleet": isinstance(packet.get("fleet"), dict),
                    "link_mode": packet.get("fleet", {}).get("link_mode"),
                }
        raise RuntimeError("timed out waiting for telemetry packet")
    finally:
        with contextlib.suppress(OSError):
            send_control(sock, 8)
        sock.close()


def check_memory(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise RuntimeError(f"SQLite memory store not found: {path}")
    connection = sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro", uri=True, timeout=4
    )
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
            )
        }
        required = {
            "conversations",
            "turns",
            "memories",
            "turn_vectors",
            "memory_vectors",
            "turns_fts",
            "memories_fts",
        }
        if required - tables:
            raise RuntimeError(
                "hybrid schema missing: " + ", ".join(sorted(required - tables))
            )
        integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError("SQLite quick_check: " + str(integrity))
        counts = {
            "conversations": connection.execute(
                "SELECT COUNT(*) FROM conversations"
            ).fetchone()[0],
            "episodic_turns": connection.execute(
                "SELECT COUNT(*) FROM turns"
            ).fetchone()[0],
            "long_term_memories": connection.execute(
                "SELECT COUNT(*) FROM memories"
            ).fetchone()[0],
            "embedded_turns": connection.execute(
                "SELECT COUNT(*) FROM turn_vectors"
            ).fetchone()[0],
            "embedded_memories": connection.execute(
                "SELECT COUNT(*) FROM memory_vectors"
            ).fetchone()[0],
            "lexical_turn_index": connection.execute(
                "SELECT COUNT(*) FROM turns_fts"
            ).fetchone()[0],
            "lexical_memory_index": connection.execute(
                "SELECT COUNT(*) FROM memories_fts"
            ).fetchone()[0],
        }
        return {"db": str(path), "integrity": integrity, **counts}
    finally:
        connection.close()


def main() -> int:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api-url", default=os.environ.get("KAI_API_URL", "http://127.0.0.1:8765")
    )
    parser.add_argument(
        "--source-node",
        default=os.environ.get("KAI_AUDIO_SOURCE_NODE", "@DEFAULT_AUDIO_SOURCE@"),
    )
    parser.add_argument("--capture-seconds", type=float, default=2.0)
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--memory-db", type=Path)
    args = parser.parse_args()
    if not 0.5 <= args.capture_seconds <= 10 or not 2 <= args.timeout <= 60:
        parser.error("capture duration must be 0.5–10s and timeout 2–60s")
    token = os.environ.get("KAI_AUTH_TOKEN", "")
    if len(token) < 32:
        parser.error("set KAI_AUTH_TOKEN in .env or the process environment")
    if args.memory_db:
        db_path = args.memory_db
    elif os.environ.get("KAI_MEMORY_DB"):
        db_path = Path(os.environ["KAI_MEMORY_DB"]).expanduser()
    else:
        data_dir = os.environ.get("KAI_HOST_DATA_DIR") or "~/kai/data"
        db_path = Path(data_dir).expanduser() / "memory.db"

    checks = [
        ("Backend API", lambda: check_api(args.api_url, token)),
        ("Gaming PC direct 2.5 GbE", lambda: check_direct_link(min(args.timeout, 5))),
        (
            "PipeWire microphone capture",
            lambda: check_audio(args.source_node, args.capture_seconds),
        ),
        (
            "WebSocket telemetry",
            lambda: check_websocket(args.api_url, token, args.timeout),
        ),
        ("Hybrid memory SQLite", lambda: check_memory(db_path)),
    ]
    results = []
    for name, check in checks:
        try:
            value = check()
            ok = (
                value.get("direct_ok", True)
                if name == "Gaming PC direct 2.5 GbE"
                else True
            )
        except Exception as exc:
            ok, value = False, str(exc)
        results.append((name, ok, value))
    for name, ok, value in results:
        print(
            f"{'PASS' if ok else 'FAIL'}  {name}: "
            f"{json.dumps(value, ensure_ascii=False, default=str)}"
        )
    passed = sum(ok for _, ok, _ in results)
    print(f"\nSystem bring-up: {passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
