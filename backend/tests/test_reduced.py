"""Reduced-basis frequency sweeps (improvement plan A2): the same answers as the plain grouped sweep."""
import numpy as np
import pytest

from speakersim.fem import reduced
from speakersim.fem.simulation import log_frequencies, release_reduced, run_sweep


@pytest.fixture(scope="module")
def sealed():
    import validate_sealed_box as v
    _drv, _mesh, model, obs, _Vb, _t = v.build(f_max=250.0, order=2)
    return model, obs


def _db(x):
    return 20 * np.log10(np.abs(x))


def test_affine_terms_rebuild_the_system(sealed):
    model, _obs = sealed
    terms = model.affine()
    assert terms is not None
    for f in (31.0, 97.0, 240.0):
        A = sum(Aq * th(f) for Aq, th in terms)
        S = model.system(f)
        assert abs(A - S).max() <= 1e-12 * abs(S).max()


def test_reduced_sweep_matches_the_grouped_sweep(sealed):
    model, obs = sealed
    freqs = log_frequencies(20.0, 250.0, 24)
    a = run_sweep(model, freqs, obs, method="cluster")
    b = run_sweep(model, freqs, obs, method="reduced")
    try:
        assert b.timings["method"] == "reduced"
        assert b.timings.get("reduced_solves", 0) > len(freqs) // 2       # most members came from the reduced model
        assert np.abs(_db(a.H) - _db(b.H)).max() < 0.01
        assert (np.abs(a.Za - b.Za) / np.abs(a.Za)).max() < 1e-4
        # the extra points around a resonance continue the kept groups (no new factorisation) with the same answer
        kept = len(model._rb_keep)
        assert kept >= 1
        fe = np.array([97.3, 101.1, 104.9])
        c = run_sweep(model, fe, obs, method="cluster")
        d = run_sweep(model, fe, obs, method="reduced")
        assert d.timings["factorisations"] == 0
        assert np.abs(_db(c.H) - _db(d.H)).max() < 0.01
        assert (np.abs(c.Za - d.Za) / np.abs(c.Za)).max() < 1e-4
    finally:
        release_reduced(model)
    assert not getattr(model, "_rb_keep", [])


def test_small_groups_and_non_affine_models_use_the_plain_method(sealed):
    model, _obs = sealed
    assert not reduced.applicable(model, reduced.MIN_MEMBERS - 1)
    assert reduced.applicable(model, reduced.MIN_MEMBERS)

    class Pml:
        ndofs = 1000
        sources = [0]

        def affine(self):
            return None
    assert not reduced.applicable(Pml(), 40)
