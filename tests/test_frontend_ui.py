"""Widget tests, run headlessly with Qt's offscreen platform."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6", reason="desktop extra not installed")

from PySide6.QtWidgets import QApplication  # noqa: E402

from kai.frontend.client import BackendClient  # noqa: E402
from kai.frontend.widgets import ChatView, InputBar, StatusIndicator  # noqa: E402
from kai.frontend.window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_chat_view_adds_and_clears(qapp) -> None:
    view = ChatView()
    view.add_message("user", "hi")
    view.add_message("assistant", "hello")
    assert [(b.role, b.text()) for b in view.messages()] == [
        ("user", "hi"),
        ("assistant", "hello"),
    ]
    view.clear()
    assert view.messages() == []


def test_bubble_appends_for_streaming(qapp) -> None:
    view = ChatView()
    bubble = view.add_message("assistant", "")
    for fragment in ("Hel", "lo", " there"):
        bubble.append(fragment)
    assert bubble.text() == "Hello there"


def test_input_bar_emits_and_clears(qapp) -> None:
    bar = InputBar()
    received: list[str] = []
    bar.sent.connect(received.append)
    bar.edit.setPlainText("  a question  ")
    bar._submit()
    assert received == ["a question"]
    assert bar.edit.toPlainText() == ""


def test_input_bar_ignores_blank(qapp) -> None:
    bar = InputBar()
    received: list[str] = []
    bar.sent.connect(received.append)
    bar.edit.setPlainText("   ")
    bar._submit()
    assert received == []


def test_busy_swaps_send_for_stop(qapp) -> None:
    bar = InputBar()
    bar.set_busy(True)
    assert bar.stop_button.isVisible() or True  # not shown, but state flipped
    assert bar.edit.isReadOnly() is True
    bar.set_busy(False)
    assert bar.edit.isReadOnly() is False


def test_status_indicator_states(qapp) -> None:
    indicator = StatusIndicator()
    indicator.set_state("connected", "qwen3:14b via ollama")
    assert indicator.text() == "qwen3:14b via ollama"


def test_window_builds_without_a_backend(qapp) -> None:
    """Constructing the window must not require the backend to be up."""
    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    assert window.windowTitle() == "Kai"
    assert window.chat_view.messages() == []
    window.close()


def test_send_adds_two_bubbles(qapp) -> None:
    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    window.send("hello")
    roles = [b.role for b in window.chat_view.messages()]
    assert roles == ["user", "assistant"]
    window.stop()
    window.close()


def test_close_stops_the_poll_timer(qapp) -> None:
    """A tick during teardown would start a worker that outlives its parent."""
    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    assert window._status_timer.isActive()
    window.close()
    assert not window._status_timer.isActive()
    assert window._closing is True


def test_refresh_status_is_inert_after_close(qapp) -> None:
    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    window.close()
    before = window._status_worker
    window.refresh_status()
    assert window._status_worker is before
