"""Connection indicator."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

COLOURS = {
    "connected": "#3fb950",
    "degraded": "#d29922",
    "disconnected": "#f85149",
    "busy": "#58a6ff",
}


class StatusIndicator(QWidget):
    """Shows whether the backend and the model are actually reachable."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._dot = QLabel("●")
        self._text = QLabel("connecting…")
        self._text.setStyleSheet("color:#9aa0a6;")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 6, 16, 6)
        layout.addWidget(self._dot)
        layout.addWidget(self._text)
        layout.addStretch(1)
        self.set_state("disconnected", "connecting…")

    def set_state(self, state: str, message: str) -> None:
        self._dot.setStyleSheet(f"color:{COLOURS.get(state, '#9aa0a6')};")
        self._text.setText(message)

    def text(self) -> str:
        return self._text.text()
