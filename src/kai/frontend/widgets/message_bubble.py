"""One message in the transcript."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout

STYLES = {
    "user": "background:#2f6feb; color:#ffffff;",
    "assistant": "background:#2a2d34; color:#e6e6e6;",
    "error": "background:#5a1f1f; color:#ffd7d7;",
}


class MessageBubble(QFrame):
    """A single turn. Assistant bubbles are updated in place while streaming."""

    def __init__(self, role: str, text: str = "", parent=None) -> None:
        super().__init__(parent)
        self.role = role

        self._label = QLabel(text)
        self._label.setWordWrap(True)
        self._label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum
        )

        inner = QVBoxLayout(self)
        inner.setContentsMargins(12, 8, 12, 8)
        inner.addWidget(self._label)

        self.setStyleSheet(
            f"QFrame {{ {STYLES.get(role, STYLES['assistant'])} border-radius:12px; }}"
        )
        self.setMaximumWidth(680)

    def text(self) -> str:
        return self._label.text()

    def set_text(self, text: str) -> None:
        self._label.setText(text)

    def append(self, fragment: str) -> None:
        """Used by the streaming path, once per fragment."""
        self._label.setText(self._label.text() + fragment)


def align_row(bubble: MessageBubble) -> QHBoxLayout:
    """Wrap a bubble so user messages sit right and everything else left."""
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    if bubble.role == "user":
        row.addStretch(1)
        row.addWidget(bubble)
    else:
        row.addWidget(bubble)
        row.addStretch(1)
    return row
