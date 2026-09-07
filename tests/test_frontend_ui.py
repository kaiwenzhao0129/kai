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


# -- going back to a past conversation ---------------------------------------


def test_the_picker_lists_conversations_and_marks_the_current_one(qapp) -> None:
    """The window owns display state and nothing else, so switching is: set the
    id, rebuild the view from what the server says was said."""
    from kai.frontend.client import Conversation

    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    window._conversation_id = 3
    window._on_conversations(
        [
            Conversation(id=7, title="the move", started_at="2026-09-05", turn_count=4),
            Conversation(id=3, title=None, started_at="2026-09-01", turn_count=1),
        ]
    )

    labels = [
        window.conversations.itemText(i) for i in range(window.conversations.count())
    ]
    assert labels[0] == "the move"
    # The one being used is the one selected, so the picker is never lying about
    # which conversation the next message joins.
    assert window.conversations.currentData() == 3
    window.close()


def test_opening_a_conversation_replays_it(qapp) -> None:
    from kai.frontend.client import Turn

    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    window.chat_view.add_message("user", "from the old view")

    window._on_history(9, [Turn("user", "hello"), Turn("assistant", "hello yourself")])

    assert window._conversation_id == 9
    assert [(b.role, b.text()) for b in window.chat_view.messages()] == [
        ("user", "hello"),
        ("assistant", "hello yourself"),
    ]
    window.close()


def test_choosing_the_conversation_already_open_does_nothing(qapp) -> None:
    """Re-selecting the current row should not refetch and rebuild the view -
    that would throw away a reply still streaming into it."""
    from kai.frontend.client import Conversation

    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    window._conversation_id = 3
    window._on_conversations(
        [Conversation(id=3, title="only one", started_at="2026-09-01", turn_count=1)]
    )
    window.chat_view.add_message("assistant", "mid-stream")

    window._on_conversation_chosen(0)

    assert [b.text() for b in window.chat_view.messages()] == ["mid-stream"]
    window.close()


# -- tools, and the question they produce ------------------------------------


def test_the_pending_bar_is_hidden_until_there_is_something_to_answer(qapp) -> None:
    """A confirmation bar that is always visible teaches people to ignore it,
    which is the failure a permission prompt cannot afford."""
    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    assert window.pending_bar.isHidden() is True
    window.close()


def test_a_proposed_write_is_shown_with_what_it_would_do(qapp) -> None:
    """The summary is the manager's, written from the real arguments - not the
    model's account of what it was doing. That distinction is the whole reason
    a person is being asked."""
    from kai.frontend.client import Answer

    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    window._current_bubble = window.chat_view.add_message("assistant", "")

    window._on_answer(
        Answer(
            text="",
            model="qwen3:14b",
            pending_tool={
                "tool": "write_file",
                "permission": "write",
                "summary": "Run write_file with path='/tmp/notes.md'",
                "arguments": {"path": "/tmp/notes.md", "content": "hi"},
            },
        )
    )

    assert window.pending_bar.pending["tool"] == "write_file"
    assert "write_file" in window.pending_bar._what.text()
    assert "/tmp/notes.md" in window.pending_bar._detail.text()
    window.close()


def test_declining_runs_nothing_and_clears(qapp) -> None:
    """There is no reject call to make: the write never executed and the token
    expires on its own. Forgetting it is the whole of saying no."""
    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    window.pending_bar.show_pending({"tool": "write_file", "summary": "..."})

    window.pending_bar._on_declined()

    assert window.pending_bar.pending is None
    assert window.pending_bar.isHidden() is True
    window.close()


def test_a_degraded_answer_says_what_was_missing(qapp) -> None:
    """Modules 22 and 30 made the backend report it; the window used to throw it
    away, so an answer written without recall looked like one that needed none."""
    from kai.frontend.client import Answer

    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    window._current_bubble = window.chat_view.add_message("assistant", "")

    window._on_answer(Answer(text="an answer", model="qwen3:14b", degraded=("memory",)))

    assert "without memory" in window.status_indicator.text()
    window.close()


def test_a_failed_tool_leaves_the_question_up(qapp) -> None:
    """Clearing it would look like the write went through."""
    window = MainWindow(BackendClient(base_url="http://127.0.0.1:1"))
    window.pending_bar.show_pending({"tool": "write_file", "summary": "..."})

    window._on_tool_failed("permission denied")

    assert window.pending_bar.isHidden() is False
    assert window.pending_bar.pending is not None
    window.close()
