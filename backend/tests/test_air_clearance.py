"""The size of the 3D air ball: automatic per outside-air treatment, or the user's clearance."""
import numpy as np


def _radius(doc):
    from speakersim.project.pipeline import build_mesh, resolve_drivers
    pls, _ = resolve_drivers(doc.project)
    out = build_mesh(doc, pls)
    mesh = out[0] if isinstance(out, tuple) else out
    pts = np.asarray(mesh.p if hasattr(mesh, "p") else mesh.points)
    pts = pts.T if pts.shape[0] == 3 else pts
    return float(np.max(np.linalg.norm(pts - pts.mean(axis=0), axis=1)))


def test_air_clearance_sets_the_ball_size():
    from test_engine_suite import _example
    doc = _example("sealed_10")
    doc.project.sweep.fem_fmax = 150.0
    doc.project.sweep.f_max = 150.0
    r_auto = _radius(doc)                         # exact boundary: 5 cm clearance
    doc.project.sweep.air_clearance = 0.25
    r_big = _radius(doc)
    assert r_big - r_auto > 0.15                  # 25 cm instead of 5 cm (allowing for the mesh's facets)
