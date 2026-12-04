"""Every 3D graph opens and draws without errors (balloon with cabinet, landscapes, pressure field)."""
import os
import sys
from pathlib import Path

import pytest

EX = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples"


@pytest.mark.parametrize("example,gid", [("paraflex_mid", "balloon"), ("paraflex_mid", "hmap3d"),
                                         ("paraflex_mid", "vmap3d"), ("ported_12", "csd3d"),
                                         ("tl_10", "line3d"), ("ported_12", "field")])
def test_3d_graph_draws(example, gid):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.project.io import ProjectDocument
    from speakersim_app.analysis.graph_panel import GraphPanel
    from speakersim_app.analysis.session import AnalysisSession
    s = AnalysisSession()
    s.set_document(ProjectDocument.open(EX / example / f"{example}.ssim"))
    p = GraphPanel(s, gid)
    p.resize(800, 600)
    p.show()
    p.set_graph(gid)
    view = p.stack.currentWidget()
    assert hasattr(view, "plotter"), f"{gid}: no 3D view ({p.readout.text()})"
    if gid == "balloon":
        assert view._cabinet is not None
        view.rng.setValue(3); view.rng.setValue(40)            # the range slider redraws at both ends
        assert view.rlab.text() == "40 dB"
    if gid in ("hmap3d", "vmap3d", "csd3d", "line3d"):
        view.rng.setValue(12); view.hgt.setValue(150)
        assert view.rlab.text() == "12 dB"
    if gid == "field":
        view.freq.setValue(500); view._phase_moved(90)
        assert view.phase_label.text().startswith("90°")
    p.close()


def test_3d_view_has_cube_and_keeps_its_camera():
    """The analysis 3D views carry the view cube, and come back with the same orientation and zoom after the
    panel shows something else."""
    import numpy as np
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.project.io import ProjectDocument
    from speakersim_app.analysis.graph_panel import GraphPanel
    from speakersim_app.analysis.session import AnalysisSession
    s = AnalysisSession()
    s.set_document(ProjectDocument.open(EX / "ported_12" / "ported_12.ssim"))
    p = GraphPanel(s, "field")
    p.resize(800, 600)
    p.show()
    p.set_graph("field")
    view = p.stack.currentWidget()
    assert view.cube is not None
    view._look((1, 1, 1))
    view._turn("left")
    view.plotter.camera.zoom(1.6)
    before = [np.array(v) for v in view.plotter.camera_position]
    p.set_graph("spl")
    p.set_graph("field")
    after = [np.array(v) for v in p.stack.currentWidget().plotter.camera_position]
    assert all(np.allclose(a, b, atol=1e-6) for a, b in zip(before, after))
    p.close()
