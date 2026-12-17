"""Enter never closes a window.

Qt dialogs press their default button (usually OK) when Return / Enter reaches them from a spin box, slider or line
edit, so typing a value and pressing Enter closes the dialog. This filter lets the field have the key first (the value
is taken, returnPressed / editingFinished still fire), then stops it before the dialog sees it. A focused button
still reacts to Enter (it handles the key itself); message boxes, file and input dialogs keep the usual behaviour.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox, QProgressDialog

_KEYS = (Qt.Key_Return, Qt.Key_Enter)
_KEEP = (QMessageBox, QFileDialog, QInputDialog, QProgressDialog)


class EnterGuard(QObject):
    def eventFilter(self, obj, ev):     # noqa: N802 (Qt name)
        if (ev.type() == QEvent.KeyPress and isinstance(obj, QDialog) and not isinstance(obj, _KEEP)
                and ev.key() in _KEYS):
            return True                 # the field below already had it; the dialog's default button doesn't
        return False


_guard: EnterGuard | None = None


def install(app) -> None:
    global _guard
    if _guard is None:
        _guard = EnterGuard(app)
        app.installEventFilter(_guard)
