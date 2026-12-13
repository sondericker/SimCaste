"""Gate: the Dayton RS180P-8 against its published data (backend/tests/data/rs180p8: Dayton / Parts Express FRD at
0/15/30/45 deg and ZMA, and two samples digitised from the audioXpress Test Bench). Tolerances are what the model
reaches today (docs/PLAN.md, the RS180P-8 gate), with a little room: they guard against regressions, and say
honestly where the model stands. Above about 2 kHz the break-up is a fit, not a prediction."""
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from speakersim.drivers import vc_fit as vf
from speakersim.drivers.library import DriverLibrary
from speakersim.geometry import cone as conemod
from speakersim.lumped.reference import infinite_baffle
from speakersim.post import breakup_fit as bf
from speakersim.post import measurement as ms
from speakersim.post import reference

D = Path(__file__).parent / "data" / "rs180p8"
ANGLES = (0, 15, 30, 45)


def _read(p):
    return reference.parse(p.read_text(encoding="utf-8", errors="replace"))


@pytest.fixture(scope="module")
def rs():
    fz, z, _ = _read(D / "dayton" / "RS180P-8.zma")
    drv0 = DriverLibrary().get("dayton-rs180p-8")
    coil = vf.fit(drv0, fz, z)
    drv = replace(drv0, Le=coil.Le, L2=coil.L2, R2=coil.R2)
    g = conemod.resolve(drv.cone_shape(), drv.Sd, max_outer=drv.piston_radius + 0.009)
    f = np.geomspace(300, 12000, 61)
    B = dict(zip(ANGLES, bf.bases(drv, g, f, ANGLES)))
    day = {}
    for a in ANGLES:
        fd, md, _ = _read(D / "dayton" / f"RS180P-8@{a}.frd")
        day[a] = np.interp(np.log(f), np.log(fd), md)
    return {"drv0": drv0, "drv": drv, "g": g, "f": f, "B": B, "day": day, "zma": (fz, z)}


def _spl(rs, a, params):
    b = rs["B"][a]
    p = ms.apply(ms.PRESETS["endless"], rs["f"], bf.response(b, *params), b.a, accel=b.accel)
    return 20 * np.log10(np.abs(p[:, 0]) / 2e-5)


def _physics(rs):
    return (rs["g"].wave_speed(), conemod.FLEX_ZETA, conemod.FLEX_RIGID)


def test_impedance_peak_matches_the_zma(rs):
    fz, z = rs["zma"]
    ff = np.geomspace(20, 200, 4000)
    zm = np.abs(infinite_baffle(rs["drv0"], ff)["Z"])
    lo = fz < 200
    assert abs(ff[np.argmax(zm)] / fz[lo][np.argmax(z[lo])] - 1) < 0.03
    assert abs(zm.max() / z[lo].max() - 1) < 0.03


def test_level_600_hz_to_2_khz_from_the_ts_data(rs):
    # absolute level (no offset): T/S data, the ZMA-fitted coil, the cone on an endless baffle at 2.83 V / 1 m
    f, y = rs["f"], _spl(rs, 0, _physics(rs))
    s = (f >= 600) & (f <= 2000)
    d = y[s] - rs["day"][0][s]
    assert abs(d.mean()) < 0.5 and np.sqrt(np.mean(d ** 2)) < 1.5
    # the two audioXpress samples: within their spread on average (their worst point is 2.3 dB outside)
    s1, s2 = (np.loadtxt(D / "audioxpress" / f"sample{k}_0deg.frd") for k in (1, 2))
    at = lambda c: np.interp(np.log(f), np.log(c[:, 0]), c[:, 1])      # noqa: E731
    lo, hi = np.minimum(at(s1), at(s2)), np.maximum(at(s1), at(s2))
    out = (np.maximum(lo - y, 0) + np.maximum(y - hi, 0))[s]
    assert out.mean() < 1.0


def test_directivity_1_to_3_khz(rs):
    f, p = rs["f"], _physics(rs)
    s = (f >= 1000) & (f <= 3000)
    for a in ANGLES[1:]:
        model = _spl(rs, a, p) - _spl(rs, 0, p)
        meas = rs["day"][a] - rs["day"][0]
        assert np.sqrt(np.mean((model - meas)[s] ** 2)) < 1.0, a


def test_break_up_fit_to_all_four_angles(rs):
    refs = [reference.load(D / "dayton" / f"RS180P-8@{a}.frd") for a in ANGLES]
    r = bf.fit(rs["drv"], rs["g"], refs, band=(1000, 12000))
    assert r.rms_db < 3.7 and r.rms_db < 0.65 * r.rms_db_before
    assert max(c["rms_db"] for c in r.curves) < 5.0
    assert 0.8 < r.wave_speed / conemod.MATERIALS["paper"] < 1.3          # a paper cone stays a paper cone
