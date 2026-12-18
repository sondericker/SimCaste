"""Rebuilding a wizard form from a signal of one of its own widgets must not delete that widget on the spot: Qt still
uses it after the signal (picking an opening in "Mounted on" crashed the app)."""
import os
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "app"


def test_a_form_rebuilt_from_its_own_drop_down_keeps_it_until_the_event_is_over():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if str(APP) not in sys.path:
        sys.path.insert(0, str(APP))
    import shiboken6
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication, QComboBox, QFormLayout, QHBoxLayout, QPushButton, QWidget
    from speakersim_app.wizard.design_wizard import _clear_form
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    f = QFormLayout(host)
    combo, nested, seen = QComboBox(), QPushButton("in a row"), []
    combo.addItems(["a", "b"])
    f.addRow("Mounted on", combo)
    row = QHBoxLayout()
    row.addWidget(nested)
    f.addRow("Row", row)

    def rebuild(_i):
        _clear_form(f)
        seen.append(shiboken6.isValid(combo))
        f.addRow("New", QPushButton("new"))
    combo.currentIndexChanged.connect(rebuild)
    combo.setCurrentIndex(1)
    assert seen == [True]                       # still alive while its own signal runs
    assert f.rowCount() == 1
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    assert not shiboken6.isValid(combo) and not shiboken6.isValid(nested)    # and gone afterwards
