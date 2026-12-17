"""No app-specific keyboard shortcuts: only the ones every program shares (new, open, save, undo, ...), F1 for
help, and 3D views that ignore VTK's own letter keys (app/speakersim_app/nokeys.py)."""
import os
import sys

import pytest

pytest.importorskip("PySide6")

GENERIC = {"Ctrl+N", "Ctrl+O", "Ctrl+S", "Ctrl+Shift+S", "Ctrl+Q", "Ctrl+Z", "Ctrl+Y", "Ctrl+,"}


def test_main_window_has_only_generic_shortcuts():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QAction, QKeySequence
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from speakersim_app.main_window import MainWindow
    w = MainWindow()
    try:
        used = {a.shortcut().toString(QKeySequence.PortableText) for a in w.findChildren(QAction)}
        used.discard("")
        assert used <= GENERIC, sorted(used - GENERIC)
    finally:
        w.close(); w.deleteLater(); app.processEvents()


def test_3d_view_ignores_letter_keys():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from pyvistaqt import QtInteractor
    from speakersim_app.nokeys import no_keys
    view = QtInteractor(auto_update=False)
    no_keys(view)
    hit = []
    view.iren.clear_key_event_callbacks()
    view.add_key_event("v", lambda: hit.append("v"))
    view.show(); app.processEvents()
    for k in (Qt.Key_V, Qt.Key_Q):
        QTest.keyClick(view, k)
    app.processEvents()
    assert hit == []                      # PyVista's key callbacks never ran
    assert view.renderer is not None and not view._closed
    view.close()
