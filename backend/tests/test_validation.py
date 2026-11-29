"""Engine accuracy against analytic lumped models (each test ~10-30 s).

Frequencies are chosen around the features being checked rather than a full
sweep, to keep the suite fast.
"""
import numpy as np
import pytest

from speakersim.fem.simulation import run_sweep
from speakersim.lumped.reference import closed_box, vented_box
from speakersim.post.response import Drive, evaluate, spl


def _refine_extremum(f, y, kind):
    """Parabolic refinement (in log f) of the min/max of sampled data."""
    i = int(np.argmin(y) if kind == "min" else np.argmax(y))
    i = min(max(i, 1), len(f) - 2)
    x = np.log(f[i - 1:i + 2])
    a, b, _ = np.polyfit(x, y[i - 1:i + 2], 2)
    return float(np.exp(-b / (2 * a)))


@pytest.mark.slow
def test_sealed_box():
    import validate_sealed_box as v
    drv, mesh, model, obs, Vb, _ = v.build()
    freqs = np.array([20.0, 40.0, 98.0, 102.0, 106.0, 110.0, 114.0, 200.0])
    res = evaluate(run_sweep(model, freqs, obs), [drv], [Drive(voltage=2.83)])
    ref = closed_box(drv, Vb, freqs, V=2.83)
    Zf = np.abs(res["drivers"]["woofer"]["impedance"])
    peak = _refine_extremum(freqs[2:7], Zf[2:7], "max")
    assert peak == pytest.approx(ref["fc"], rel=0.02)
    low = freqs < 60
    assert np.all(np.abs(spl(res["on_axis"][low]) - spl(ref["p"][low])) < 1.0)
    x_f = np.abs(res["drivers"]["woofer"]["excursion"])
    assert np.allclose(x_f, np.abs(ref["x"]), rtol=0.05)


@pytest.mark.slow
def test_ported_box():
    import validate_ported_box as v
    drv, mesh, model, obs, Vb, Lp, _ = v.build()
    freqs = np.array([15.0, 30.0, 35.0, 36.5, 38.0, 39.5, 41.0, 50.0, 100.0, 200.0])
    res = evaluate(run_sweep(model, freqs, obs), [drv], [Drive(voltage=2.83)])
    ref = vented_box(drv, Vb, v.PORT_R, Lp, freqs, V=2.83)
    Zf = np.abs(res["drivers"]["woofer"]["impedance"])
    # impedance minimum, located the same way (same samples, same fit) for FEM and analytic
    zmin_fem = _refine_extremum(freqs[2:7], Zf[2:7], "min")
    zmin_ref = _refine_extremum(freqs[2:7], np.abs(ref["Z"])[2:7], "min")
    assert zmin_fem == pytest.approx(zmin_ref, rel=0.02)
    assert np.allclose(Zf, np.abs(ref["Z"]), rtol=0.06)
    low = freqs < 60
    assert np.all(np.abs(spl(res["on_axis"][low]) - spl(ref["p"][low])) < 1.0)
