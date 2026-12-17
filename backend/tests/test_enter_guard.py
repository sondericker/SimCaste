"""Enter in a dialog's field takes the value and never closes the dialog (app/speakersim_app/enter_guard.py)."""
import sys

import pytest

pytest.importorskip("PySide6")


def test_enter_in_a_field_does_not_close_the_dialog():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QDoubleSpinBox, QLineEdit, QVBoxLayout
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from speakersim_app import enter_guard
    enter_guard.install(app)
    dlg = QDialog()
    lay = QVBoxLayout(dlg)
    spin, line = QDoubleSpinBox(), QLineEdit()
    returned = []
    line.returnPressed.connect(lambda: returned.append(1))
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    for w in (spin, line, bb):
        lay.addWidget(w)
    dlg.show()
    app.processEvents()
    spin.setFocus()
    spin.lineEdit().selectAll()
    QTest.keyClicks(spin, "3.5")
    QTest.keyClick(spin, Qt.Key_Return)
    app.processEvents()
    assert dlg.isVisible() and dlg.result() == 0
    assert spin.value() == pytest.approx(3.5)          # the typed value was taken
    line.setFocus()
    QTest.keyClick(line, Qt.Key_Enter)
    app.processEvents()
    assert dlg.isVisible() and returned == [1]
    ok = bb.button(QDialogButtonBox.Ok)                # a focused button still answers Enter
    ok.setFocus()
    QTest.keyClick(ok, Qt.Key_Return)
    app.processEvents()
    assert not dlg.isVisible() and dlg.result() == QDialog.Accepted
