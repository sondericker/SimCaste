"""Port / interior probes: a click always drops a marker (no "no opening found" dead end), and the marker is then
moved with the X / Y / Z nudge buttons and turned in Properties."""
import os
import sys
from pathlib import Path

import numpy as np

APP = Path(__file__).resolve().parents[2] / "app"
EX = APP / "speakersim_app" / "examples" / "paraflex_top" / "paraflex_top.ssim"


def test_drop_and_nudge_a_port_marker():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim_app import theme
    theme.apply(app)
    from speakersim_app.main_window import MainWindow
    w = MainWindow()
    w.show()
    w.open_path(str(EX), confirm=False)
    QTest.qWait(200)
    p = w.doc.project
    n0 = len(p.sweep.probes)
    w._start_pick("port")
    w._face_picked(0, np.array([5.0, 5.0, 5.0]), np.array([0.0, 1.0, 0.0]))     # far from any opening
    assert len(p.sweep.probes) == n0 + 1
    pr = p.sweep.probes[-1]
    assert pr["kind"] == "disc" and np.allclose(pr["center"], [5.0, 5.01, 5.0])
    assert w.viewport.selected_probe == n0                                      # selected, drawn highlighted
    plus = [b for b in w.inspector.widget().findChildren(QPushButton) if b.text() == "+"]
    plus[0].click()                                                             # +X by one step
    assert pr["center"][0] > 5.0
    flip = [b for b in w.inspector.widget().findChildren(QPushButton) if b.text() == "Flip direction"]
    flip[0].click()
    assert np.allclose(pr["normal"], [0.0, -1.0, 0.0])
    w.dirty = False
    w.close()
