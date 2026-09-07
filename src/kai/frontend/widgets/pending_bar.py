"""A write Kai wants to make, and the two buttons that answer it.

The desktop counterpart of the console's "waiting for you". Kai stops before
every change and asks; until this, a chat client had nowhere to put the question,
so `use_tools` produced an answer that quietly said it had stopped and a person
had no way to say yes.

Hidden until there is something to answer. A confirmation bar that is always
visible teaches people to ignore it, which is the failure mode a permission
prompt cannot afford.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class PendingBar(QWidget):
    """Shows one proposed write and takes a decision about it."""

    approved = Signal()
    declined = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._pending: dict | None = None

        self._what = QLabel()
        self._what.setWordWrap(True)
        self._what.setStyleSheet("font-weight: 600;")
        self._detail = QLabel()
        self._detail.setWordWrap(True)
        self._detail.setStyleSheet("color: palette(mid);")

        self._yes = QPushButton("Approve")
        self._yes.clicked.connect(self._on_approved)
        self._no = QPushButton("Decline")
        self._no.clicked.connect(self._on_declined)

        buttons = QHBoxLayout()
        buttons.addWidget(self._yes)
        buttons.addWidget(self._no)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.addWidget(self._what)
        layout.addWidget(self._detail)
        layout.addLayout(buttons)

        self.setStyleSheet("QWidget { background: rgba(210, 153, 34, 0.12); }")
        self.setVisible(False)

    # -- state -------------------------------------------------------------

    @property
    def pending(self) -> dict | None:
        return self._pending

    def show_pending(self, pending: dict) -> None:
        """Ask about one write.

        The summary shown is the manager's, written from the real arguments -
        not the model's account of what it was doing. That distinction is the
        whole reason a person is being asked.
        """
        self._pending = pending
        tool = str(pending.get("tool", "something"))
        permission = str(pending.get("permission", "")).upper()
        self._what.setText(f"Kai wants to run {tool} ({permission})")
        self._detail.setText(str(pending.get("summary", "")))
        self.setVisible(True)

    def clear(self) -> None:
        self._pending = None
        self.setVisible(False)

    def set_busy(self, busy: bool) -> None:
        self._yes.setEnabled(not busy)
        self._no.setEnabled(not busy)

    # -- decisions ---------------------------------------------------------

    def _on_approved(self) -> None:
        if self._pending is not None:
            self.approved.emit()

    def _on_declined(self) -> None:
        """Declining runs nothing and needs to tell nobody.

        True here for a better reason than the one this used to give. It said a
        token had been minted and would expire on its own - but on the chat
        path no token exists to expire. `agent.run` under `WritePolicy.STOP`
        returns the tool, its arguments and a summary and stops *before*
        proposing anything, so nothing was ever issued; `client.run_confirmed`
        mints one and spends it in the same breath, only when a person has said
        yes. Forgetting really is the whole of saying no.

        Where a token does exist - a run's queued proposals - refusing revokes
        it, because there "it lapses eventually" is not good enough. See
        `Orchestrator.cancel` and `ToolManager.revoke`.
        """
        self.clear()
        self.declined.emit()
