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


def test_surround_resonance():
    # the roll rides on the cone edge: transmissibility 1 below, 1 / (2 zeta)-ish at its frequency, falling above
    _drv, g = _cone({"sur_freq": 2500.0, "sur_zeta": 0.2})
    assert g.surround() == [2500.0, 0.2] and g.flex_record()["sur"] == [2500.0, 0.2]
    _d, g0 = _cone()
    assert g0.surround() is None and g0.flex_record()["sur"] is None
    T = conemod.surround_transmissibility(np.array([100.0, 2500.0, 25000.0]), 2500.0, 0.2)
    assert abs(T[0] - 1) < 0.01 and abs(abs(T[1]) - np.hypot(1, 0.4) / 0.4) < 1e-9 and abs(T[2]) < 0.1
    f = np.geomspace(100, 20000, 400)
    w, w0 = conemod.flex_weights(g.flex_record(), f), conemod.flex_weights(g0.flex_record(), f)
    assert np.allclose(w[:, :-1], w0[:, :-1]) and not np.allclose(w[:, -1], w0[:, -1])   # the last node only
    assert np.all(conemod.flex_mass_factor(g.flex_record(), f).imag <= 1e-9)            # still absorbs energy
    with pytest.raises(ValueError):
        conemod.ConeShape.from_record({**g.shape.to_record(), "sur_zeta": -0.1})
    # the transient solver's digital form
    from scipy.signal import freqz
    from speakersim.fdtd.engine import _surround_filter
    dt = 1e-6
    b, a = _surround_filter(2500.0, dt, 0.2)
    _w, h = freqz(b, a, worN=[2 * np.pi * 2500.0 * dt])
    assert abs(abs(h[0]) - abs(T[1])) < 0.02


def test_fit_finds_a_known_surround_resonance(tmp_path):
    drv, g = _cone()
    f = np.geomspace(300, 16000, 60)
    b = bf.basis(drv, g, f)
    truth = (0.8 * g.wave_speed(), 0.4, 0.45, 2200.0, 0.12)
    p = ms.apply(ms.PRESETS["endless"], f, bf.response(b, *truth), b.a, accel=b.accel)
    y = 20 * np.log10(np.abs(p[:, 0]) / 2e-5) + 1.0
    ref = {"name": "sheet", "kind": "spl", "f": list(f), "mag": list(y), "phase": None, "offset_db": 0.0,
           "source": ""}
    r = bf.fit(drv, g, ref, per_octave=8, surround=True)
    assert abs(r.sur_freq / 2200 - 1) < 0.05 and abs(r.sur_zeta - 0.12) < 0.04
    assert r.rms_db < 0.3 and r.rms_db_no_sur > r.rms_db + bf.SUR_GAIN_DB
    s = conemod.ConeShape.from_record(bf.calibrated_record({}, drv.cone_shape(), r, "measurement", "m")["cone"])
    assert abs(s.sur_freq - r.sur_freq) < 0.1 and "surround" in s.flex_note
    assert bf.physics_only(s).sur_freq == 0.0
    r0 = bf.fit(drv, g, {**ref, "mag": list(20 * np.log10(np.abs(ms.apply(
        ms.PRESETS["endless"], f, bf.response(b, *truth[:3]), b.a, accel=b.accel)[:, 0]) / 2e-5))},
        per_octave=8, surround=True)
    assert r0.sur_freq == 0.0                  # no surround in the curve: none kept


def test_fit_to_several_angles_shares_one_level():
    from speakersim.post import reference
    assert reference.guess_angle("RS180P-8@30") == 30 and reference.guess_angle("w_45deg_set") == 45
    assert reference.guess_angle("woofer 2.83V") is None
    assert reference.guess_angle("woofer @ 2.83V") is None and reference.guess_angle("SPL @1m") is None
    assert reference.guess_angle("RS180P-8@45.frd") == 45
    rec = {"name": "x", "kind": "spl", "f": [1, 2, 3], "mag": [1, 2, 3], "angle": 30}
    assert reference.check(rec)["angle"] == 30.0 and "angle" not in reference.check({**rec, "angle": 0})
    drv, g = _cone()
    f = np.geomspace(500, 16000, 50)
    truth = (0.7 * g.wave_speed(), 0.35, 0.5)
    refs = []
    for ang, b in zip((0.0, 30.0, 60.0), bf.bases(drv, g, f, (0.0, 30.0, 60.0))):
        p = ms.apply(ms.PRESETS["endless"], f, bf.response(b, *truth), b.a, accel=b.accel)
        refs.append({"name": f"set@{ang:g}", "kind": "spl", "f": list(f), "angle": ang,
                     "mag": list(20 * np.log10(np.abs(p[:, 0]) / 2e-5) - 3.0), "phase": None, "offset_db": 0.0})
    r = bf.fit(drv, g, refs, per_octave=8)
    assert abs(r.wave_speed / truth[0] - 1) < 0.05 and abs(r.zeta - 0.35) < 0.06 and abs(r.rigid - 0.5) < 0.06
    assert len(r.curves) == 3 and [c["angle"] for c in r.curves] == [0, 30, 60]
    assert r.rms_db < 0.5 and abs(r.offset_db + 3.0) < 0.3     # (the coarse synthetic curve, interpolated)
    note = bf.calibrated_record({}, drv.cone_shape(), r, "measurement", "set")["cone"]["flex_note"]
    assert "0/30/60 deg" in note


def test_breakup_dialog_picks_one_measurement_set():
    import os
    import sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim_app.devices.breakup_dialog import BreakupDialog
    drv, g = _cone()
    f = list(np.geomspace(200, 20000, 30))
    mk = lambda n, a=None: {"name": n, "kind": "spl", "f": f, "mag": [80.0] * 30, **({"angle": a} if a else {})}  # noqa: E731
    refs = [mk("drv@0"), mk("drv@15", 15.0), mk("drv@30", 30.0), mk("other 2.83V"), mk("x", None) | {"kind": "z"}]
    dlg = BreakupDialog(drv, g, refs, {})
    sel = dlg.selected()
    assert [r["name"] for r in sel] == ["drv@0", "drv@15", "drv@30"] and [r["angle"] for r in sel] == [0, 15, 30]
    assert dlg.curve_name() == "drv"
    dlg.angles[3].setValue(10.0)
    from PySide6.QtCore import Qt
    dlg.curves.item(3, 0).setCheckState(Qt.Checked)
    assert dlg.selected()[-1]["angle"] == 10.0 and dlg.curve_name() == "drv@0"
    dlg.done(0)
