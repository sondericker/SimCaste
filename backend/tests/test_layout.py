"""Layout: at a small laptop window size no visible button is squeezed below its text, cut off at the side, or
stretched huge (Setup cards reflow, the pressure bar wraps, Analysis fields shrink)."""
import os
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "app"
EX = APP / "speakersim_app" / "examples" / "paraflex_top" / "paraflex_top.ssim"


def _problems(root):
    from PySide6.QtWidgets import QAbstractButton
    out = []
    for b in root.findChildren(QAbstractButton):
        cls = b.metaObject().className()
        if not b.isVisible() or not b.text().strip() or cls not in ("QPushButton", "QCheckBox") \
                or b.objectName() == "typecard":
            continue
        need, r, vis = b.sizeHint(), b.rect(), b.visibleRegion().boundingRect()
        if r.width() + 2 < need.width():
            out.append(f"squeezed: {b.text()!r} {r.width()} < {need.width()}")
        if 0 < vis.width() < r.width() - 2:
            out.append(f"cut off: {b.text()!r} shows {vis.width()} of {r.width()}")
        if cls == "QPushButton" and r.width() > 3.2 * need.width() and r.width() > 360:
            out.append(f"stretched: {b.text()!r} {r.width()} wide for {need.width()}")
    return out


@pytest.mark.parametrize("size", [(1180, 760), (1470, 864)])
def test_buttons_fit(size):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim_app import theme
    theme.apply(app)
    from speakersim_app.main_window import MainWindow
    w = MainWindow()
    w.show()
    w.open_path(str(EX), confirm=False)
    w.resize(*size)
    QTest.qWait(300)
    w.set_mode("design"); w.d_setup.raise_(); QTest.qWait(300)
    found = _problems(w)
    fb = w.viewport.field_bar
    fb.show_btn.setChecked(True); QTest.qWait(300)
    found += _problems(fb)
    fb.show_btn.setChecked(False)
    w.set_mode("analysis"); QTest.qWait(500)
    found += _problems(w)
    w.dirty = False
    w.close()
    assert not found, found


def test_picking_from_a_properties_dropdown_does_not_crash():
    """Choosing from a Properties drop-down's popup rebuilds the page; the old page (and that drop-down) must
    be deleted after its event, not during it (that crashed: Room placement -> On the floor)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QComboBox
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim_app import theme
    theme.apply(app)
    from speakersim_app.main_window import MainWindow
    w = MainWindow()
    w.show()
    w.open_path(str(EX), confirm=False)
    QTest.qWait(300)
    w.set_mode("design")
    w.tree.select("placement"); QTest.qWait(200)
    combo = next(c for c in w.inspector.findChildren(QComboBox) if c.count() == 4)
    combo.showPopup(); QTest.qWait(200)
    QTest.keyClick(combo.view(), Qt.Key_Down)
    QTest.keyClick(combo.view(), Qt.Key_Return)
    QTest.qWait(300)
    assert w.doc.project.sweep.placement.get("preset") == "floor"
    w.dirty = False
    w.close()
