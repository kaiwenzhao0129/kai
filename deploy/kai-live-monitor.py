#!/usr/bin/env python3
"""Unified live bring-up dashboard for Venus logs, container health, and Kai telemetry.

Run in a Venus terminal:
  python3 deploy/kai-live-monitor.py
Press q to quit. Uses only the Python standard library and local CLI tools.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import curses
import hashlib
import json
import os
import secrets
import socket
import ssl
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any


def load_env() -> None:
    """Load uncomplicated KEY=value settings; never evaluate shell expressions."""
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


class DashboardState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.logs: deque[tuple[str, str]] = deque(maxlen=160)
        self.status: dict[str, str] = {
            "backend": "starting",
            "container": "checking",
            "websocket": "connecting",
            "link": "unknown",
            "gpu": "n/a",
            "vision": "n/a",
            "memory": "idle",
            "updated": "waiting for telemetry",
        }

    def log(self, source: str, message: str) -> None:
        message = clean_terminal(message).strip()
        if not message:
            return
        with self.lock:
            self.logs.append(
                (datetime.now().strftime("%H:%M:%S"), f"[{source}] {message}")
            )

    def set_status(self, **values: object) -> None:
        with self.lock:
            self.status.update({key: str(value) for key, value in values.items()})


def clean_terminal(value: str) -> str:
    """Drop ANSI and terminal control bytes from external process output."""
    result = []
    in_escape = False
    for char in value:
        code = ord(char)
        if in_escape:
            if "@" <= char <= "~":
                in_escape = False
            continue
        if char == "\x1b":
            in_escape = True
        elif char in "\r\n\t" or code >= 32:
            result.append(char)
    return "".join(result)


def tail_process(state: DashboardState, label: str, command: list[str]) -> None:
    """Keep a CLI log stream attached and restart it if the source disappears."""
    delay = 2.0
    while True:
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            state.log(label, "log stream connected")
            delay = 2.0
            assert process.stdout is not None
            for line in process.stdout:
                state.log(label, line)
            code = process.wait()
            state.log(label, f"log stream ended (exit {code}); reconnecting")
        except FileNotFoundError:
            state.log(label, f"{command[0]} is not installed")
        except Exception as exc:
            state.log(label, f"stream error: {exc}")
        time.sleep(delay)
        delay = min(delay * 2, 20.0)


def run_capture(command: list[str], timeout: float = 5) -> str:
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
    )
    return result.stdout.strip()


def health_worker(
    state: DashboardState, api_url: str, token: str, compose_file: Path
) -> None:
    while True:
        try:
            request = urllib.request.Request(
                api_url.rstrip("/") + "/health",
                headers=({"Authorization": f"Bearer {token}"} if token else {}),
            )
            with urllib.request.urlopen(request, timeout=4) as response:
                state.set_status(backend=f"HTTP {response.status}")
        except Exception as exc:
            state.set_status(backend=f"offline: {type(exc).__name__}")

        try:
            compose = run_capture(
                [
                    "docker",
                    "compose",
                    "-f",
                    str(compose_file),
                    "ps",
                    "--format",
                    "json",
                    "kai-backend",
                ]
            )
            try:
                parsed = json.loads(compose)
                rows = parsed if isinstance(parsed, list) else [parsed]
            except json.JSONDecodeError:
                rows = [
                    json.loads(line) for line in compose.splitlines() if line.strip()
                ]
            if rows:
                service = rows[0]
                container_state = service.get("State", "unknown")
                health = service.get("Health", "")
                container_name = service.get("Name", "kai-backend")
                state.set_status(
                    container=f"{container_name}: {container_state} {health}".strip()
                )
            else:
                state.set_status(container="service not running")
        except FileNotFoundError:
            state.set_status(container="docker CLI unavailable")
        except Exception as exc:
            state.set_status(container=f"unavailable: {type(exc).__name__}")
        time.sleep(3)


def recv_exact(sock: socket.socket, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("WebSocket closed")
        data.extend(chunk)
    return bytes(data)


def send_control(sock: socket.socket, opcode: int, payload: bytes = b"") -> None:
    mask = secrets.token_bytes(4)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    sock.sendall(bytes((0x80 | opcode, 0x80 | len(payload))) + mask + masked)


def recv_frame(sock: socket.socket) -> tuple[int, bytes]:
    first, second = recv_exact(sock, 2)
    opcode = first & 0x0F
    size = second & 0x7F
    if size == 126:
        size = struct.unpack("!H", recv_exact(sock, 2))[0]
    elif size == 127:
        size = struct.unpack("!Q", recv_exact(sock, 8))[0]
    mask = recv_exact(sock, 4) if second & 0x80 else b""
    if size > 2_000_000:
        raise ValueError("telemetry frame exceeds 2 MB")
    payload = recv_exact(sock, size)
    if mask:
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return opcode, payload


def telemetry_worker(state: DashboardState, api_url: str, token: str) -> None:
    backoff = 1.0
    while True:
        parsed = urllib.parse.urlsplit(api_url)
        secure = parsed.scheme == "https"
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if secure else 80)
        path = parsed.path.rstrip("/") + "/device/ws"
        if parsed.query:
            path += "?" + parsed.query
        sock: socket.socket | None = None
        try:
            raw = socket.create_connection((host, port), timeout=8)
            sock = (
                ssl.create_default_context().wrap_socket(raw, server_hostname=host)
                if secure
                else raw
            )
            sock.settimeout(20)
            key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
            origin = f"{'https' if secure else 'http'}://{parsed.netloc}"
            request = (
                f"GET {path} HTTP/1.1\r\nHost: {parsed.netloc}\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                f"Origin: {origin}\r\nAuthorization: Bearer {token}\r\n\r\n"
            )
            sock.sendall(request.encode("ascii"))
            header = bytearray()
            while not header.endswith(b"\r\n\r\n"):
                byte = sock.recv(1)
                if not byte or len(header) > 16384:
                    raise ConnectionError("invalid WebSocket handshake")
                header.extend(byte)
            lines = header.decode("latin-1").split("\r\n")
            if " 101 " not in lines[0]:
                raise ConnectionError(f"handshake rejected: {lines[0]}")
            response_headers = {
                row.split(":", 1)[0].lower(): row.split(":", 1)[1].strip()
                for row in lines[1:]
                if ":" in row
            }
            expected = base64.b64encode(
                hashlib.sha1(
                    (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")
                ).digest()
            ).decode("ascii")
            if response_headers.get("sec-websocket-accept") != expected:
                raise ConnectionError("WebSocket accept key mismatch")
            backoff = 1.0
            state.set_status(websocket="connected")
            state.log("device/ws", "telemetry connection established")
            fragments = bytearray()
            while True:
                opcode, payload = recv_frame(sock)
                if opcode == 9:
                    send_control(sock, 10, payload)
                    continue
                if opcode == 8:
                    raise ConnectionError("server closed telemetry stream")
                if opcode == 1:
                    fragments = bytearray(payload)
                elif opcode == 0:
                    fragments.extend(payload)
                    continue
                else:
                    continue
                try:
                    packet = json.loads(fragments.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                update_telemetry(state, packet)
        except Exception as exc:
            state.set_status(websocket=f"reconnecting ({type(exc).__name__})")
            state.log("device/ws", f"{type(exc).__name__}: {exc}")
            time.sleep(backoff)
            backoff = min(backoff * 2, 20.0)
        finally:
            if sock is not None:
                with contextlib.suppress(OSError):
                    send_control(sock, 8)
                sock.close()


def update_telemetry(state: DashboardState, packet: dict[str, Any]) -> None:
    kind = packet.get("type", "unknown")
    if kind == "telemetry":
        fleet = packet.get("fleet", {})
        pc = fleet.get("gaming_pc", {}) if isinstance(fleet, dict) else {}
        gpu = pc.get("gpu_utilization_percent")
        latency = pc.get("vision_queue_latency_ms")
        state.set_status(
            link=fleet.get("link_mode", "unknown"),
            gpu=f"{gpu}%" if gpu is not None else "n/a",
            vision=f"{latency} ms queue" if latency is not None else "idle/no sample",
            memory=packet.get("memory_consolidation", {}).get("phase", "unknown"),
            updated=datetime.now().strftime("%H:%M:%S"),
        )
        device = packet.get("device", {})
        state.log(
            "telemetry",
            f"state r{device.get('revision', '?')} {device.get('activity', '?')}/"
            f"{device.get('emotion', '?')} | link={fleet.get('link_mode', 'unknown')} "
            f"GPU={gpu if gpu is not None else 'n/a'} "
            f"vision_q={latency if latency is not None else 'n/a'}ms",
        )
    elif kind == "memory_consolidation":
        state.set_status(memory=packet.get("phase", "updated"))
        state.log(
            "memory", json.dumps(packet, ensure_ascii=False, separators=(",", ":"))
        )
    elif kind == "speech_interrupt":
        state.log(
            "speech",
            "barge-in cancellation: " + json.dumps(packet, separators=(",", ":")),
        )
    elif kind == "briefing":
        state.log(
            "briefing", json.dumps(packet, ensure_ascii=False, separators=(",", ":"))
        )
    elif kind != "heartbeat":
        state.log(
            "telemetry", json.dumps(packet, ensure_ascii=False, separators=(",", ":"))
        )


def draw(stdscr: Any, state: DashboardState, stop: threading.Event) -> None:
    curses.curs_set(0)
    stdscr.nodelay(True)
    while not stop.is_set():
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        with state.lock:
            status = dict(state.status)
            logs = list(state.logs)
        title = " KAI LIVE BRING-UP  |  Venus  |  q: quit "
        stdscr.addnstr(0, 0, title, max(0, width - 1), curses.A_REVERSE)
        rows = [
            f"Backend API: {status.get('backend')}",
            f"Container:   {status.get('container')}",
            f"Telemetry:   {status.get('websocket')}  | last packet "
            f"{status.get('updated')}",
            f"PC link:     {status.get('link')}  | GPU {status.get('gpu')}  | "
            f"vision queue {status.get('vision')}",
            f"Memory job:  {status.get('memory')}",
            "",
            "Recent events:",
        ]
        for index, row in enumerate(rows, start=1):
            if index < height:
                stdscr.addnstr(index, 0, row, max(0, width - 1))
        start = max(0, len(logs) - max(0, height - len(rows) - 2))
        y = len(rows) + 1
        for timestamp, message in logs[start:]:
            if y >= height - 1:
                break
            stdscr.addnstr(y, 0, f"{timestamp} {message}", max(0, width - 1))
            y += 1
        stdscr.refresh()
        if stdscr.getch() in (ord("q"), ord("Q")):
            stop.set()
        time.sleep(0.15)


def main() -> int:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api-url", default=os.environ.get("KAI_API_URL", "http://127.0.0.1:8765")
    )
    parser.add_argument(
        "--journal-scope", choices=("user", "system", "off"), default="user"
    )
    parser.add_argument(
        "--compose-file",
        type=Path,
        default=Path(__file__).with_name("docker-compose.yml"),
    )
    args = parser.parse_args()
    token = os.environ.get("KAI_AUTH_TOKEN", "")

    if not os.isatty(1):
        parser.error("run this dashboard in an interactive terminal")
    state = DashboardState()
    stop = threading.Event()
    commands = []
    if args.journal_scope != "off":
        journal = ["journalctl"]
        if args.journal_scope == "user":
            journal.append("--user")
        journal += ["--follow", "--unit=kai-backend", "--output=short-iso"]
        commands.append(("journal", journal))
    commands.append(
        (
            "docker",
            [
                "docker",
                "compose",
                "-f",
                str(args.compose_file.resolve()),
                "logs",
                "--follow",
                "--tail=40",
                "--no-color",
                "kai-backend",
            ],
        )
    )
    for label, command in commands:
        threading.Thread(
            target=tail_process,
            args=(state, label, command),
            daemon=True,
        ).start()
    threading.Thread(
        target=health_worker,
        args=(state, args.api_url, token, args.compose_file.resolve()),
        daemon=True,
    ).start()
    threading.Thread(
        target=telemetry_worker,
        args=(state, args.api_url, token),
        daemon=True,
    ).start()
    try:
        curses.wrapper(draw, state, stop)
    except KeyboardInterrupt:
        stop.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
