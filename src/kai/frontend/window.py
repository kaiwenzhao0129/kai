"""Main window: assembles the widgets and owns conversation state.

State here is *display* state - what the user can see and scroll back through.
It is not memory. When Module 5 exists, history will come from the backend
instead of from this list, and this file will get smaller.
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

from kai.frontend.client import BackendClient, Turn
from kai.frontend.widgets import ChatView, InputBar, StatusIndicator
from kai.frontend.workers import StatusWorker, StreamWorker

STATUS_INTERVAL_MS = 15_000


class MainWindow(QMainWindow):
    def __init__(self, client: BackendClient, parent=None) -> None:
        super().__init__(parent)
        self._client = client
        self._history: list[Turn] = []
        self._stream: StreamWorker | None = None
        self._status_worker: StatusWorker | None = None
        self._current_bubble = None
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

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self.refresh_status)
        self._status_timer.start(STATUS_INTERVAL_MS)
        QTimer.singleShot(0, self.refresh_status)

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

        worker = StreamWorker(self._client, prompt, list(self._history), self)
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
        if self._current_bubble is not None:
            self._history.append(Turn(role="user", content=prompt))
            self._history.append(
                Turn(role="assistant", content=self._current_bubble.text())
            )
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

        for worker in (self._stream, self._status_worker):
            # Generous wait: a status poll can be mid-request against a
            # backend that is slow precisely because something is wrong.
            if worker is not None and worker.isRunning() and not worker.wait(5000):
                worker.requestInterruption()
                worker.wait(1000)
        super().closeEvent(event)

    def clear_conversation(self) -> None:
        self.chat_view.clear()
        self._history.clear()


def confirm_quit(parent) -> bool:  # pragma: no cover - trivial dialog
    return (
        QMessageBox.question(parent, "Kai", "Quit?", QMessageBox.Yes | QMessageBox.No)
        == QMessageBox.Yes
    )
