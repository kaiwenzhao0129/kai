"""Prompt entry."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QTextEdit, QWidget


class PromptEdit(QTextEdit):
    """Enter sends; Shift+Enter inserts a newline."""

    submitted = Signal()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if enter and not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submitted.emit()
            return
        super().keyPressEvent(event)


class InputBar(QWidget):
    """Emits `sent` with the prompt text. Does no network work."""

    sent = Signal(str)
    stop_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

        self.edit = PromptEdit()
        self.edit.setPlaceholderText(
            "Ask Kai…  (Enter to send, Shift+Enter for a new line)"
        )
        self.edit.setFixedHeight(72)
        self.edit.submitted.connect(self._submit)

        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self._submit)

        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.stop_requested.emit)
        self.stop_button.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 16)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.send_button)
        layout.addWidget(self.stop_button)

    def _submit(self) -> None:
        text = self.edit.toPlainText().strip()
        if not text:
            return
        self.edit.clear()
        self.sent.emit(text)

    def set_busy(self, busy: bool) -> None:
        self.send_button.setVisible(not busy)
        self.stop_button.setVisible(busy)
        self.edit.setReadOnly(busy)
