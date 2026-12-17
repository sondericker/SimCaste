"""3D views without hidden keyboard shortcuts.

VTK and PyVista give every render window single-letter keys of their own ("q" closes the renderer, "v", "w",
"s", "e", "3", the arrows and so on). SimCaste has no app-specific shortcuts, so a 3D view swallows its key
presses. Escape and Enter still reach the main window (they cancel or finish a pick).
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget

_PASS = (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter)


class _NoKeys(QObject):
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.KeyPress, QEvent.KeyRelease):
            if t == QEvent.KeyPress and ev.key() in _PASS and isinstance(obj, QWidget):
                win = obj.window()
                if isinstance(win, QMainWindow):
                    QApplication.sendEvent(win, QKeyEvent(QEvent.KeyPress, ev.key(), ev.modifiers(), ev.text()))
            return True
        return False


def no_keys(widget: QWidget) -> QWidget:
    """Stop a 3D view (QtInteractor) from acting on key presses."""
    f = _NoKeys(widget)
    widget.installEventFilter(f)
    widget._nokeys_filter = f   # keep it alive with the widget
    return widget
