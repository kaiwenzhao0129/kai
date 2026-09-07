"""Background workers.

Qt runs the UI on one thread and repaints only when that thread is idle. A
network call on it freezes the window - which for a streaming response would
mean the entire point of streaming is lost. Everything that touches the backend
therefore runs on a QThread and reports back through signals.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QThread, Signal

from kai.frontend.client import (
    BackendClient,
    BackendError,
    Conversation,  # noqa: F401 - the payload ConversationsWorker emits
    Turn,
)


class StreamWorker(QThread):
    """Streams one answer, emitting a signal per fragment."""

    fragment = Signal(str)
    failed = Signal(str, str)  # detail, hint
    finished_ok = Signal()

    def __init__(
        self,
        client: BackendClient,
        prompt: str,
        history: Sequence[Turn] = (),
        conversation_id: int | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._client = client
        self._prompt = prompt
        self._history = list(history)
        self._conversation_id = conversation_id
        self._cancelled = False

    def cancel(self) -> None:
        """Ask the worker to stop after the current fragment.

        Cooperative rather than a hard kill: terminating a thread mid-read
        leaves the socket in an undefined state.
        """
        self._cancelled = True

    def run(self) -> None:  # noqa: D102 - QThread entry point
        try:
            for fragment in self._client.stream_chat(
                self._prompt,
                self._history,
                conversation_id=self._conversation_id,
            ):
                if self._cancelled:
                    break
                self.fragment.emit(fragment)
        except BackendError as exc:
            self.failed.emit(str(exc), exc.hint or "")
            return
        except Exception as exc:  # pragma: no cover - defensive
            self.failed.emit(f"unexpected error: {exc}", "")
            return
        self.finished_ok.emit()


class ConversationWorker(QThread):
    """Creates the server-side conversation, off the UI thread."""

    ready = Signal(int)
    failed = Signal(str)

    def __init__(self, client: BackendClient, parent=None) -> None:
        super().__init__(parent)
        self._client = client

    def run(self) -> None:  # noqa: D102
        try:
            self.ready.emit(self._client.start_conversation("Desktop"))
        except BackendError as exc:
            self.failed.emit(str(exc))


class StatusWorker(QThread):
    """Polls the backend so the indicator reflects reality, not hope."""

    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, client: BackendClient, parent=None) -> None:
        super().__init__(parent)
        self._client = client

    def run(self) -> None:  # noqa: D102
        try:
            self.ready.emit(self._client.status())
        except BackendError as exc:
            self.failed.emit(str(exc))


class ConversationsWorker(QThread):
    """Fetches the list of past conversations.

    Its own worker rather than a call on the UI thread for the reason in the
    module docstring: this reaches the backend, and a backend on another machine
    that has gone away would freeze the window while it timed out.
    """

    ready = Signal(list)
    failed = Signal(str)

    def __init__(self, client: BackendClient, limit: int = 20, parent=None) -> None:
        super().__init__(parent)
        self._client = client
        self._limit = limit

    def run(self) -> None:  # noqa: D102 - QThread entry point
        try:
            self.ready.emit(self._client.conversations(limit=self._limit))
        except BackendError as exc:
            self.failed.emit(str(exc))


class HistoryWorker(QThread):
    """Fetches one conversation's turns, so it can be reopened."""

    ready = Signal(int, list)
    failed = Signal(str)

    def __init__(self, client: BackendClient, conversation_id: int, parent=None):
        super().__init__(parent)
        self._client = client
        self._conversation_id = conversation_id

    def run(self) -> None:  # noqa: D102 - QThread entry point
        try:
            turns = self._client.history(self._conversation_id)
            self.ready.emit(self._conversation_id, turns)
        except BackendError as exc:
            self.failed.emit(str(exc))


class ChatWorker(QThread):
    """One complete answer, rather than a stream.

    The path that can use tools: `/chat/stream` deliberately does not run the
    agent loop, because a tool call is a decision that has to finish before
    anything can be said about it. So a window offering tools waits for the
    whole answer, and this is that wait kept off the UI thread.
    """

    answered = Signal(object)
    failed = Signal(str, str)  # detail, hint

    def __init__(
        self,
        client: BackendClient,
        prompt: str,
        conversation_id: int | None = None,
        use_tools: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._client = client
        self._prompt = prompt
        self._conversation_id = conversation_id
        self._use_tools = use_tools

    def run(self) -> None:  # noqa: D102 - QThread entry point
        try:
            self.answered.emit(
                self._client.chat(
                    self._prompt,
                    conversation_id=self._conversation_id,
                    use_tools=self._use_tools,
                )
            )
        except BackendError as exc:
            self.failed.emit(str(exc), exc.hint or "")


class ToolWorker(QThread):
    """Runs a tool a person has approved.

    Started only from a decision somebody made in the window. The client's
    `run_confirmed` says why that matters: it carries the confirmation token, so
    whatever this runs is what the person read.
    """

    done = Signal(str)
    failed = Signal(str)

    def __init__(self, client: BackendClient, tool: str, arguments: dict, parent=None):
        super().__init__(parent)
        self._client = client
        self._tool = tool
        self._arguments = arguments

    def run(self) -> None:  # noqa: D102 - QThread entry point
        try:
            self.done.emit(self._client.run_confirmed(self._tool, self._arguments))
        except BackendError as exc:
            self.failed.emit(str(exc))
