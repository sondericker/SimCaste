"""View cube in the corner of the 3D view: its 26 pieces (6 faces, 12 edges, 8 corners) close up into a solid."""
import numpy as np
import pytest

pytest.importorskip("vtk")
import trimesh  # noqa: E402

from speakersim_app.viewport.viewcube import _regions, turn_camera  # noqa: E402


def test_cube_pieces_form_a_closed_chamfered_cube():
    regs = _regions()
    assert len(regs) == 26
    V, F = [], []
    for d, pts in regs:
        n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        assert n @ np.array(d, float) > 0                       # every piece faces its own view direction
        base = len(V)
        V += list(pts)
        F += [[base, base + i, base + i + 1] for i in range(1, len(pts) - 1)]
    m = trimesh.Trimesh(np.array(V), np.array(F))
    m.merge_vertices()
    assert m.is_watertight and 0.8 < m.volume < 1.0


def test_turn_camera_moves_left_and_up():
    import vtk
    cam = vtk.vtkCamera()
    cam.SetPosition(0, 0, 1); cam.SetFocalPoint(0, 0, 0); cam.SetViewUp(0, 1, 0)
    turn_camera(cam, "left")
    assert cam.GetPosition()[0] < -0.5                          # now looking from the left (-x)
    turn_camera(cam, "up")
    assert cam.GetPosition()[1] > 0.5
