"""Cone break-up calibration (post/breakup_fit.py): per-cone flex numbers, the ring-by-ring sweep, the fit."""
import numpy as np
import pytest

from speakersim.drivers.library import DriverLibrary
from speakersim.geometry import cone as conemod
from speakersim.post import breakup_fit as bf
from speakersim.post import measurement as ms


def _cone(shape_kw=None):
    drv = DriverLibrary().get("generic-6.5-mid")
    shape = drv.cone_shape()
    if shape_kw:
        from dataclasses import replace
        shape = replace(shape, **shape_kw)
    return drv, conemod.resolve(shape, drv.Sd, max_outer=drv.piston_radius + 0.009)


def test_flex_numbers_belong_to_the_cone():
    drv, g = _cone()
    rec = g.flex_record()
    assert rec["zeta"] == conemod.FLEX_ZETA and rec["rigid"] == conemod.FLEX_RIGID
    _, g2 = _cone({"flex_zeta": 0.3, "flex_rigid": 0.5, "wave_speed": 2400.0, "flex_source": "datasheet",
                   "flex_note": "x"})
    rec2 = g2.flex_record()
    assert rec2["zeta"] == 0.3 and rec2["rigid"] == 0.5
    f = 1.0 * np.array([x for x in rec2["fr"] if x is not None])[-1]
    assert np.isclose(abs(conemod.flex_weights(rec2, [f])[0, -1]), 1 / 0.6)     # 1 / (2 zeta) at the ring
    assert np.allclose(g2.ring_weights(f), conemod.flex_weights(rec2, [f])[0])
    assert np.isclose(g2.flex_onset() / g.flex_onset(), 2400 / 1800)
    s = conemod.ConeShape.from_record(g2.shape.to_record())
    assert s.to_record() == g2.shape.to_record()
    for bad in ({"flex_zeta": -1}, {"flex_rigid": 1.0}, {"flex_source": "guess"}):
        with pytest.raises(ValueError):
            conemod.ConeShape.from_record({**g.shape.to_record(), **bad})
    # the transient solver's digital ring filter: the same damping
    from scipy.signal import freqz
    from speakersim.fdtd.engine import _ring_filter
    dt = 1e-6
    b, a = _ring_filter(3000.0, dt, 0.3)
    _w, h = freqz(b, a, worN=[2 * np.pi * 3000.0 * dt])
    assert abs(abs(h[0]) - 1 / 0.6) < 0.02


def test_ring_sweep_adds_up_to_the_flexing_cone():
    from speakersim.fem import axisym
    _drv, g = _cone()
    f = np.array([800.0, 3000.0, 7000.0])
    d = axisym.cone_in_baffle(g, R=0.3, flex=True)
    _f, Hr = axisym.ring_sweep(d, f, (0.0, 45.0))
    H = axisym.sweep(d, f, angles_deg=(0.0, 45.0)).H[:, :, 0]
    W = np.array([g.ring_weights(x) for x in f])
    assert np.allclose(np.einsum("fak,fk->fa", Hr, W), H, rtol=1e-3)


def test_fit_finds_the_numbers_of_a_known_cone(tmp_path):
    drv, g = _cone()
    f = np.geomspace(300, 16000, 60)
    b = bf.basis(drv, g, f)
    truth = (0.6 * g.wave_speed(), 0.3, 0.55)
    p = ms.apply(ms.PRESETS["endless"], f, bf.response(b, *truth), b.a, accel=b.accel)
    y = 20 * np.log10(np.abs(p[:, 0]) / 2e-5) + 2.5 + 0.2 * np.sin(f / 300)     # a level offset and ripple
    ref = {"name": "sheet", "kind": "spl", "f": list(f), "mag": list(y), "phase": None, "offset_db": 0.0,
           "source": ""}
    r = bf.fit(drv, g, ref, per_octave=8)
    assert abs(r.wave_speed / truth[0] - 1) < 0.05 and abs(r.zeta - 0.3) < 0.06 and abs(r.rigid - 0.55) < 0.06
    assert r.rms_db < 0.35 and r.rms_db_before > 2.0 and abs(r.offset_db - 2.5) < 0.3
    # kept with the driver (a user entry over the built-in one), and taken off again
    lib = DriverLibrary(tmp_path / "drivers.json")
    rec = next(dict(x) for x in lib.records() if x["id"] == drv.id)
    rec.pop("builtin")
    new = bf.calibrated_record(rec, drv.cone_shape(), r, "datasheet", "sheet")
    lib.add(new)
    s = DriverLibrary(tmp_path / "drivers.json").get(drv.id).cone_shape()
    assert s.flex_source == "datasheet" and "sheet" in s.flex_note and abs(s.flex_zeta - r.zeta) < 1e-3
    assert bf.physics_only(s).flex_source == "" and bf.physics_only(s).wave_speed == 0.0
    with pytest.raises(ValueError):
        bf.fit(drv, g, {**ref, "kind": "z"})
