"""Room placement: image-method boundaries add the expected low-frequency gain."""
import numpy as np
import pytest

from speakersim.fem.simulation import image_points
from speakersim.post.response import spl
from speakersim.project import ProjectDocument, example_ported_sub
from speakersim.project.pipeline import evaluate_run, run


def test_image_points_count_and_mirror():
    pts = np.array([[1.0, 2.0, 3.0]])
    imgs = image_points(pts, [(1, 0.0), (2, -1.0)])
    assert len(imgs) == 4
    assert np.allclose(imgs[1], [[1.0, -2.0, 3.0]])
    assert np.allclose(imgs[2], [[1.0, 2.0, -5.0]])
    assert np.allclose(imgs[3], [[1.0, -2.0, -5.0]])


@pytest.mark.slow
def test_floor_and_corner_gain_at_low_frequency():
    res = {}
    for preset in ("free", "floor", "corner"):
        p = example_ported_sub()
        p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 20.0, 60.0, 3
        p.mesh.f_max = 120.0
        p.sweep.sphere_points = 0
        p.sweep.placement = {"preset": preset, "floor": 0.0, "back": 0.0, "side": 0.0, "side_dir": "left"}
        doc = ProjectDocument(p)
        rec = run(doc, workers=4)
        res[preset] = spl(evaluate_run(doc, rec.id)["on_axis"])
    # at 20-30 Hz the box is tiny vs the wavelength: each boundary adds ~6 dB
    assert np.allclose(res["floor"][:2] - res["free"][:2], 6.0, atol=0.6)
    assert np.allclose(res["corner"][:2] - res["free"][:2], 18.0, atol=1.5)
