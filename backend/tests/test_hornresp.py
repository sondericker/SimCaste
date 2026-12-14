"""Cross-check against Hornresp (improvement plan B4): SimCaste's 1D box & line model against Hornresp 60.90 on the
same designs (hornresp_cases.py; the Hornresp results in data/hornresp were made by tools/hornresp_run.py).

Gates, below the first cross-mode of the box (the 1D models' common limit):
  - every impedance peak Hornresp shows has a SimCaste peak within 3 %
  - SPL (2.83 V, 1 m, half space) within 1 dB, except in deep notches (more than 15 dB below the curve's
    maximum, where the level swings with any tiny shift in frequency)
  - cone excursion within 5 % of its largest value

Known, documented difference: SimCaste adds the cone's own near-field air mass on the inside (Karal's duct
correction, lumped/boxmodel.py) and Hornresp does not, so SimCaste's resonances sit about 1-1.5 % lower. On the
steep flanks next to a resonance that shift alone moves the level by more than 1 dB, so the level gates compare
each SimCaste value with the nearest Hornresp value within +-2 % in frequency (on smooth stretches that is the
value at the same frequency).
"""
import numpy as np
import pytest

import hornresp_cases as hc

CASES = [c for c in hc.CASES if (hc.DATA / f"{c}.txt").exists()]


SHIFT = 0.02     # frequency tolerance of the level gates (the known resonance offset is 1-1.5 %)


def _tolerant(f, a, b, shift=SHIFT):
    """|a(f) - b(f')| minimised over f' within f * (1 +- shift); b is interpolated in log frequency (Hornresp's
    points are 1.45 % apart, so the window holds only one to three of them)."""
    lf = np.log(f)
    out = np.full(len(f), np.inf)
    for s in np.linspace(-shift, shift, 41):
        bs = np.interp(lf + np.log1p(s), lf, b)
        out = np.minimum(out, np.abs(a - bs))
    return out


def _peaks(f, z):
    from scipy.signal import find_peaks
    pk, _ = find_peaks(z, prominence=0.05 * z.max())
    return f[pk]


@pytest.fixture(scope="module", params=CASES)
def pair(request):
    name = request.param
    h = hc.hornresp(name)
    s0 = hc.simcaste(name, h["f"][:1])
    top = min(400.0, s0["valid_fmax"])
    m = (h["f"] >= 10.0) & (h["f"] <= top)
    s = hc.simcaste(name, h["f"][m])
    return name, {k: (v[m] if isinstance(v, np.ndarray) else v) for k, v in h.items()}, s


def test_impedance_peaks_match(pair):
    name, h, s = pair
    fh = _peaks(h["f"], h["Ze"])
    fs = _peaks(s["f"], np.abs(s["Ze"]))
    assert len(fh) >= 1
    for f0 in fh:
        near = fs[np.argmin(np.abs(fs - f0))]
        assert abs(near / f0 - 1) < 0.03, f"{name}: Hornresp peak {f0:.1f} Hz, SimCaste nearest {near:.1f} Hz"


def test_spl_matches(pair):
    name, h, s = pair
    keep = h["spl"] > h["spl"].max() - 15.0
    d = _tolerant(h["f"], s["spl"], h["spl"])[keep]
    assert d.max() < 1.0, f"{name}: SPL differs by up to {d.max():.2f} dB"


def test_excursion_matches(pair):
    name, h, s = pair
    r = _tolerant(h["f"], s["xd"], h["xd"]) / h["xd"].max()
    assert r.max() < 0.05, f"{name}: excursion differs by up to {100 * r.max():.1f} % of its largest value"


def test_reference_data_present():
    """The four topologies the B4 gate covers all have Hornresp results checked in."""
    assert set(CASES) >= {"sealed", "ported", "tl", "paraflex"}


def test_records_are_hornresp_records():
    """The stored input records are what tools/hornresp_run.py feeds Hornresp (so the data can be regenerated)."""
    for name in CASES:
        rec = (hc.DATA / f"{name}_record.txt").read_text(encoding="latin-1")
        assert rec.replace("\r", "").strip() == hc.record(name).replace("\r", "").strip()
