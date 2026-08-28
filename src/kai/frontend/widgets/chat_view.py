"""Scrolling transcript."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from kai.frontend.widgets.message_bubble import MessageBubble, align_row


class ChatView(QScrollArea):
    """Owns the message list. Knows nothing about the backend."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)

        self._container = QWidget()
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(16, 16, 16, 16)
        self._layout.setSpacing(10)
        self._layout.addStretch(1)
        self.setWidget(self._container)

        self._bubbles: list[MessageBubble] = []

    def add_message(self, role: str, text: str = "") -> MessageBubble:
        bubble = MessageBubble(role, text)
        # Insert before the trailing stretch so messages stack from the top.
        self._layout.insertLayout(self._layout.count() - 1, align_row(bubble))
        self._bubbles.append(bubble)
        self._scroll_to_bottom()
        return bubble

    def messages(self) -> list[MessageBubble]:
        return list(self._bubbles)

    def clear(self) -> None:
        while self._layout.count() > 1:
            # takeAt returns None once the layout is empty, and the count is
            # read separately - so the two can disagree under a concurrent
            # edit. Guarding costs nothing and the alternative is an
            # AttributeError inside a repaint.
            item = self._layout.takeAt(0)
            if item is None:
                break
            if (layout := item.layout()) is not None:
                while layout.count():
                    inner = layout.takeAt(0)
                    if inner is None:
                        break
                    if (widget := inner.widget()) is not None:
                        widget.deleteLater()
                layout.deleteLater()
        self._bubbles.clear()

    def _scroll_to_bottom(self) -> None:
        # Deferred: the layout has not been recalculated yet at this point, so
        # scrolling now would land at the old maximum.
        QTimer.singleShot(
            0,
            lambda: self.verticalScrollBar().setValue(
                self.verticalScrollBar().maximum()
            ),
        )
