"""Fine frequency slider: blended fields are exact at simulated frequencies and continuous in between."""
from pathlib import Path

import numpy as np

EX = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples" / "ported_12" / "ported_12.ssim"


def _setup():
    from speakersim.post.field import FieldInterpolator, snapshot_pressures
    from speakersim.project.io import ProjectDocument
    from speakersim.project.pipeline import evaluate_run
    doc = ProjectDocument.open(EX)
    rid = doc.project.runs[-1].id
    sweep, res = doc.load_run(rid), evaluate_run(doc, rid)
    return FieldInterpolator(sweep, res), snapshot_pressures(sweep, res)


def test_exact_at_simulated_frequencies():
    it, snaps = _setup()
    for f, p in snaps[:: max(1, len(snaps) // 6)]:
        q = it.pressure(f)
        assert it.is_simulated(f)
        assert np.max(np.abs(q - p)) <= 1e-4 * np.max(np.abs(p)) + 1e-9


def test_continuous_between_neighbours():
    it, snaps = _setup()
    (f0, p0), (f1, p1) = snaps[10], snaps[11]
    fm = np.sqrt(f0 * f1)
    assert not it.is_simulated(fm)
    pm = it.pressure(fm)
    # the blend lies between its neighbours (no jump), and tiny steps change it only a little
    scale = max(np.max(np.abs(p0)), np.max(np.abs(p1)))
    assert np.max(np.abs(pm)) <= 1.5 * scale
    step = it.pressure(fm * 1.0005)
    assert np.max(np.abs(step - pm)) < 0.05 * scale


def test_excursion_is_velocity_over_jw():
    it, _ = _setup()
    f = 50.0
    u = it.velocity(f)
    x = it.excursion(f)
    for j in u:
        assert abs(x[j] * 1j * 2 * np.pi * f - u[j]) < 1e-12 * max(1, abs(u[j]))
