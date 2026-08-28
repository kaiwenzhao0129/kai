"""Main window: assembles the widgets.

It owns *display* state - what is on screen - and nothing else. Conversation
history lives in the backend's memory module, keyed by `conversation_id`; the
window sends that id and the server replays the history to the model. Closing
the window no longer loses the conversation.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from kai.frontend.client import BackendClient
from kai.frontend.widgets import ChatView, InputBar, StatusIndicator
from kai.frontend.widgets.message_bubble import MessageBubble
from kai.frontend.workers import ConversationWorker, StatusWorker, StreamWorker

STATUS_INTERVAL_MS = 15_000


class MainWindow(QMainWindow):
    def __init__(self, client: BackendClient, parent=None) -> None:
        super().__init__(parent)
        self._client = client
        self._conversation_id: int | None = None
        self._conversation_worker: ConversationWorker | None = None
        self._stream: StreamWorker | None = None
        self._status_worker: StatusWorker | None = None
        self._current_bubble: MessageBubble | None = None
        self._closing = False

        self.setWindowTitle("Kai")
        self.resize(900, 720)

        self.status_indicator = StatusIndicator()
        self.chat_view = ChatView()
        self.input_bar = InputBar()
        self.input_bar.sent.connect(self.send)
        self.input_bar.stop_requested.connect(self.stop)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.status_indicator)
        layout.addWidget(self.chat_view, 1)
        layout.addWidget(self.input_bar)
        self.setCentralWidget(central)

        self.statusBar().addPermanentWidget(
            QLabel("local-first · nothing leaves this machine")
        )

        self._start_conversation()

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self.refresh_status)
        self._status_timer.start(STATUS_INTERVAL_MS)
        QTimer.singleShot(0, self.refresh_status)

    # -- conversation -----------------------------------------------------

    def _start_conversation(self) -> None:
        """Ask the backend for a conversation id.

        Failure is not fatal: without an id the window falls back to sending no
        history, so Kai still answers - it just does not remember. A dead
        backend should degrade, not prevent the app from opening.
        """
        worker = ConversationWorker(self._client, self)
        worker.ready.connect(self._on_conversation)
        worker.failed.connect(lambda detail: log_conversation_failure(self, detail))
        self._conversation_worker = worker
        worker.start()

    def _on_conversation(self, conversation_id: int) -> None:
        self._conversation_id = conversation_id

    # -- status -----------------------------------------------------------

    def refresh_status(self) -> None:
        if self._closing:
            return
        if self._status_worker is not None and self._status_worker.isRunning():
            return
        worker = StatusWorker(self._client, self)
        worker.ready.connect(self._on_status)
        worker.failed.connect(self._on_status_failed)
        self._status_worker = worker
        worker.start()

    def _on_status(self, status) -> None:
        if status.available:
            self.status_indicator.set_state(
                "connected", f"{status.model} via {status.provider}"
            )
        else:
            self.status_indicator.set_state(
                "degraded",
                f"backend up, model unreachable ({status.model})",
            )

    def _on_status_failed(self, detail: str) -> None:
        self.status_indicator.set_state("disconnected", detail)

    # -- chat -------------------------------------------------------------

    def send(self, prompt: str) -> None:
        if self._stream is not None and self._stream.isRunning():
            return

        self.chat_view.add_message("user", prompt)
        self._current_bubble = self.chat_view.add_message("assistant", "")
        self.input_bar.set_busy(True)
        self.status_indicator.set_state("busy", "thinking…")

        worker = StreamWorker(self._client, prompt, (), self._conversation_id, self)
        worker.fragment.connect(self._on_fragment)
        worker.failed.connect(self._on_failed)
        worker.finished_ok.connect(lambda: self._on_finished(prompt))
        self._stream = worker
        worker.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.cancel()

    def _on_fragment(self, fragment: str) -> None:
        if self._current_bubble is not None:
            self._current_bubble.append(fragment)
            self.chat_view._scroll_to_bottom()

    def _on_failed(self, detail: str, hint: str) -> None:
        if self._current_bubble is not None and not self._current_bubble.text():
            # Nothing was generated: reuse the empty bubble for the error so
            # the transcript does not keep a blank assistant turn.
            self._current_bubble.setStyleSheet(
                "QFrame { background:#5a1f1f; color:#ffd7d7; border-radius:12px; }"
            )
            self._current_bubble.set_text(detail + (f"\n\n{hint}" if hint else ""))
        else:
            self.chat_view.add_message("error", detail)
        self._finish()
        self.refresh_status()

    def _on_finished(self, prompt: str) -> None:
        """Nothing to record here - the backend already stored both turns."""
        del prompt
        self._finish()

    def _finish(self) -> None:
        self.input_bar.set_busy(False)
        self._current_bubble = None
        self.status_indicator.set_state("connected", self.status_indicator.text())
        self.refresh_status()

    # -- lifecycle --------------------------------------------------------

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Shut workers down before the window dies.

        Order matters. The poll timer is stopped *first* and `_closing` set,
        because otherwise a tick during teardown starts a fresh StatusWorker
        that outlives its parent - which is what produced Qt's "QThread:
        Destroyed while thread is still running" warning. A QThread destroyed
        while running can take the process with it.
        """
        self._closing = True
        self._status_timer.stop()

        if self._stream is not None:
            self._stream.cancel()

        for worker in (
            self._stream,
            self._status_worker,
            self._conversation_worker,
        ):
            # Generous wait: a status poll can be mid-request against a
            # backend that is slow precisely because something is wrong.
            if worker is not None and worker.isRunning() and not worker.wait(5000):
                worker.requestInterruption()
                worker.wait(1000)
        super().closeEvent(event)

    def clear_conversation(self) -> None:
        """Clear the view and begin a fresh server-side conversation."""
        self.chat_view.clear()
        self._conversation_id = None
        self._start_conversation()


def log_conversation_failure(window: MainWindow, detail: str) -> None:
    """Degrade rather than fail: no id means no memory, but Kai still answers."""
    window.status_indicator.set_state("degraded", f"memory unavailable: {detail}")


def confirm_quit(parent) -> bool:  # pragma: no cover - trivial dialog
    return (
        QMessageBox.question(
            parent,
            "Kai",
            "Quit?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        == QMessageBox.StandardButton.Yes
    )
