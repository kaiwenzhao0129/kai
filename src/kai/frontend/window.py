"""Main window: assembles the widgets.

It owns *display* state - what is on screen - and nothing else. Conversation
history lives in the backend's memory module, keyed by `conversation_id`; the
window sends that id and the server replays the history to the model. Closing
the window no longer loses the conversation.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from kai.frontend.client import BackendClient
from kai.frontend.widgets import ChatView, InputBar, PendingBar, StatusIndicator
from kai.frontend.widgets.message_bubble import MessageBubble
from kai.frontend.workers import (
    ChatWorker,
    ConversationsWorker,
    ConversationWorker,
    HistoryWorker,
    StatusWorker,
    StreamWorker,
    ToolWorker,
)

STATUS_INTERVAL_MS = 15_000


class MainWindow(QMainWindow):
    def __init__(self, client: BackendClient, parent=None) -> None:
        super().__init__(parent)
        self._client = client
        self._conversation_id: int | None = None
        self._conversation_worker: ConversationWorker | None = None
        self._stream: StreamWorker | None = None
        self._status_worker: StatusWorker | None = None
        self._conversations_worker: ConversationsWorker | None = None
        self._history_worker: HistoryWorker | None = None
        self._chat_worker: ChatWorker | None = None
        self._tool_worker: ToolWorker | None = None
        self._current_bubble: MessageBubble | None = None
        self._closing = False

        self.setWindowTitle("Kai")
        self.resize(900, 720)

        self.status_indicator = StatusIndicator()

        # Picking a past conversation. The window keeps the ids alongside the
        # combo's rows rather than in the labels, because two conversations can
        # honestly have the same title and a label is for a person to read.
        self.conversations = QComboBox()
        self.conversations.setMinimumWidth(240)
        self.conversations.activated.connect(self._on_conversation_chosen)
        self.new_button = QPushButton("New")
        self.new_button.clicked.connect(self.clear_conversation)

        # Tools are opt-in here exactly as they are in the API. Turning them on
        # also turns off streaming, because `/chat/stream` does not run the
        # agent loop - a tool call is a decision that has to finish before
        # anything can be said about it.
        self.use_tools = QCheckBox("Tools")
        self.use_tools.setToolTip(
            "Let Kai use read-only tools, and ask before anything that changes."
        )

        self.pending_bar = PendingBar()
        self.pending_bar.approved.connect(self._approve_pending)

        self.chat_view = ChatView()
        self.input_bar = InputBar()
        self.input_bar.sent.connect(self.send)
        self.input_bar.stop_requested.connect(self.stop)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.status_indicator)

        picker_row = QWidget()
        picker = QHBoxLayout(picker_row)
        picker.setContentsMargins(8, 6, 8, 6)
        picker.addWidget(QLabel("Conversation"))
        picker.addWidget(self.conversations, 1)
        picker.addWidget(self.new_button)
        picker.addWidget(self.use_tools)
        layout.addWidget(picker_row)

        layout.addWidget(self.chat_view, 1)
        layout.addWidget(self.pending_bar)
        layout.addWidget(self.input_bar)
        self.setCentralWidget(central)

        self.statusBar().addPermanentWidget(
            QLabel("local-first · nothing leaves this machine")
        )

        self._start_conversation()
        self.refresh_conversations()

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
        self.refresh_conversations()

    # -- picking a past one ------------------------------------------------

    def refresh_conversations(self) -> None:
        """Reload the list of conversations, without disturbing the view.

        Failure is not fatal, for the same reason `_start_conversation` is not:
        a list that could not be fetched means you cannot switch conversations,
        which is worse than having them and better than an app that will not
        open.
        """
        if self._closing:
            return
        worker = ConversationsWorker(self._client, parent=self)
        worker.ready.connect(self._on_conversations)
        worker.failed.connect(
            lambda detail: self.status_indicator.set_state(
                "degraded", f"cannot list conversations: {detail}"
            )
        )
        self._conversations_worker = worker
        worker.start()

    def _on_conversations(self, conversations: list) -> None:
        self.conversations.blockSignals(True)
        self.conversations.clear()
        for conversation in conversations:
            self.conversations.addItem(conversation.label(), conversation.id)
        index = self.conversations.findData(self._conversation_id)
        if index >= 0:
            self.conversations.setCurrentIndex(index)
        self.conversations.blockSignals(False)

    def _on_conversation_chosen(self, index: int) -> None:
        """Open the chosen conversation and replay it into the view."""
        chosen = self.conversations.itemData(index)
        if chosen is None or chosen == self._conversation_id:
            return
        worker = HistoryWorker(self._client, int(chosen), parent=self)
        worker.ready.connect(self._on_history)
        worker.failed.connect(
            lambda detail: self.status_indicator.set_state(
                "degraded", f"cannot open that conversation: {detail}"
            )
        )
        self._history_worker = worker
        worker.start()

    def _on_history(self, conversation_id: int, turns: list) -> None:
        """Replace what is on screen with the conversation that was chosen.

        The window owns display state and nothing else, so this is the whole of
        switching: the id changes, and the view is rebuilt from what the server
        says was said. Nothing is cached here to go stale.
        """
        self._conversation_id = conversation_id
        self.chat_view.clear()
        for turn in turns:
            self.chat_view.add_message(turn.role, turn.content)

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
        if self._chat_worker is not None and self._chat_worker.isRunning():
            return

        self.chat_view.add_message("user", prompt)
        self._current_bubble = self.chat_view.add_message("assistant", "")
        self.input_bar.set_busy(True)
        self.pending_bar.clear()

        if self.use_tools.isChecked():
            # No streaming with tools, and the status says so rather than
            # leaving a person watching an empty bubble wondering why nothing
            # is arriving a word at a time.
            self.status_indicator.set_state("busy", "thinking (tools, no stream)…")
            # Its own name, not `worker`: the streaming branch below binds a
            # `StreamWorker` to that, and one name for two worker types is how
            # a type checker ends up asserting a `ChatWorker` has `fragment`.
            chatting = ChatWorker(
                self._client,
                prompt,
                conversation_id=self._conversation_id,
                use_tools=True,
                parent=self,
            )
            chatting.answered.connect(self._on_answer)
            chatting.failed.connect(self._on_failed)
            self._chat_worker = chatting
            chatting.start()
            return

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

    def _on_answer(self, answer) -> None:
        """A complete reply, and possibly a question about a write.

        Says which model answered and what could not be reached. Modules 22 and
        30 made the backend report both and this window used to discard them,
        so an answer written without recall looked exactly like an answer that
        needed none.
        """
        if self._current_bubble is not None:
            self._current_bubble.set_text(answer.text or "")
        self.input_bar.set_busy(False)
        self._current_bubble = None
        self._chat_worker = None

        note = answer.model or "answered"
        if answer.degraded:
            note += f" - without {', '.join(answer.degraded)}"
        self.status_indicator.set_state(
            "degraded" if answer.degraded else "connected", note
        )

        if answer.pending_tool:
            self.pending_bar.show_pending(answer.pending_tool)

    def _approve_pending(self) -> None:
        """Run the write the person just approved.

        The arguments sent are the ones in the proposal they read, unchanged.
        `BackendClient.run_confirmed` mints the token and spends it, which is
        two requests because a model can name a tool and only a person's
        decision produces the second.
        """
        pending = self.pending_bar.pending
        if pending is None:
            return
        self.pending_bar.set_busy(True)
        worker = ToolWorker(
            self._client,
            str(pending.get("tool", "")),
            dict(pending.get("arguments", {})),
            parent=self,
        )
        worker.done.connect(self._on_tool_done)
        worker.failed.connect(self._on_tool_failed)
        self._tool_worker = worker
        worker.start()

    def _on_tool_done(self, output: str) -> None:
        self.pending_bar.set_busy(False)
        self.pending_bar.clear()
        self.chat_view.add_message("assistant", output or "(the tool said nothing)")
        self._tool_worker = None

    def _on_tool_failed(self, detail: str) -> None:
        """A refused or broken tool leaves the bar up.

        Clearing it would look like the write went through. The person asked for
        something that did not happen, and the honest thing is to say so and
        leave the decision where it was.
        """
        self.pending_bar.set_busy(False)
        self.status_indicator.set_state("degraded", f"tool failed: {detail}")
        self._tool_worker = None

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
