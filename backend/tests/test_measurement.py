"""The virtual measurement setup (post/measurement.py): baffle factor, gate, smoothing, the record, and the device
previews' setup choice."""
import numpy as np
import pytest

from speakersim.post import measurement as ms


def test_setup_record_check_and_project_round_trip():
    s = ms.PRESETS["bench"]
    s.check()
    assert ms.Setup.from_record(s.to_record()) == s
    assert ms.Setup.from_record({**s.to_record(), "unknown": 1}) == s      # newer files load
    for bad in ({"baffle": "wall"}, {"baffle": "box"}, {"x": 1.2}, {"distance": 0.01}, {"gate_ms": -1}):
        with pytest.raises(ValueError):
            ms.Setup.from_record({**ms.Setup().to_record(), **bad}).check()
    assert ms.is_plain(ms.PRESETS["endless"]) and not ms.is_plain(s)
    from speakersim.project.model import Project
    p = Project()
    p.measurement = s.to_record()
    q = Project.from_dict(p.to_dict())
    assert ms.Setup.from_record(q.measurement) == s
    p.measurement = {"baffle": "box"}                                      # unreadable: back to the endless baffle
    assert Project.from_dict(p.to_dict()).measurement == {}


def test_endless_baffle_distance_and_air():
    f = np.array([100.0, 500.0])
    F = ms.baffle_factor(ms.Setup(distance=2.0), 0.05, f, (0.0, 30.0))
    assert np.allclose(np.abs(F), 0.5, atol=0.01)                          # far field: 1/r
    c, rho = ms.air(20.0)
    assert abs(c - 343.2) < 0.5 and abs(rho - 1.204) < 0.003


def test_test_box_limits_and_blend():
    """A small closed test box: the full-space limit (about -6 dB) at low frequency, the endless baffle's level
    well above the baffle step, and the boundary-element and edge models meeting at the blend."""
    s = ms.PRESETS["bench"]
    top = ms.bem_top(s)
    f = np.array([60.0, top / 1.02, top * 1.02, 6000.0])
    dB = 20 * np.log10(np.abs(ms.baffle_factor(s, 0.055, f, (0.0, 45.0))))
    assert -6.5 < dB[0, 0] < -4.5 and -6.5 < dB[0, 1] < -4.5
    assert np.all(np.abs(dB[1:, 0]) < 1.5)
    assert abs(dB[1, 0] - dB[2, 0]) < 1.0 and abs(dB[1, 1] - dB[2, 1]) < 1.0
    fe = np.array([top / 2 ** (1 / 3), top])
    gap = 20 * np.log10(np.abs(ms._edge_model(s, 0.055, fe, (0.0,)) / ms._bem_model(s, 0.055, fe, (0.0,))))
    assert np.all(np.abs(gap) < 1.0)


def test_gate_removes_a_late_reflection():
    f = np.geomspace(200, 10000, 3000)                                 # resolves the 125 Hz ripple
    w = 2 * np.pi * f
    direct = np.exp(-1j * w * 1.0 / 343.0)
    echo = 0.5 * np.exp(-1j * w * (1.0 / 343.0 + 8e-3))                   # a reflection 8 ms late
    p = (direct + echo)[:, None]
    ripple = np.ptp(20 * np.log10(np.abs(p[f > 1000])))
    g = ms.gate(f, p, 5.0, distance=1.0, c=343.0)
    dB = 20 * np.log10(np.abs(g[(f > 1000) & (f < 8000)]))
    assert ripple > 8 and np.ptp(dB) < 0.5 and abs(dB.mean()) < 0.3
    assert ms.gate(f, p, 0.0) is p


def test_smoothing_keeps_flat_flat_and_fills_a_notch():
    f = np.geomspace(100, 10000, 600)
    p = np.exp(1j * f / 1000)
    assert np.allclose(np.abs(ms.smooth(f, p, 6)), 1.0)
    assert np.allclose(np.angle(ms.smooth(f, p, 6)), np.angle(p))
    notch = np.where(np.abs(np.log2(f / 1000)) < 0.01, 0.01, 1.0)
    out = np.abs(ms.smooth(f, notch, 3))
    assert out[np.argmin(np.abs(f - 1000))] > 0.9


def test_preview_setup_choice_is_kept_in_the_project():
    import os
    import sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.constants import RHO0
    from speakersim.drivers.library import DriverLibrary
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.plug_dialog import PlugDialog
    drv = DriverLibrary().get("generic-6.5-mid")
    f = np.geomspace(300, 3000, 20)
    record = {}
    dlg = PlugDialog(drv, DriverInstance(label="M", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1]), "mm",
                     measurement=record)
    pv = dlg.pview
    H = np.full(len(f), RHO0 * drv.Sd / (2 * np.pi), complex)
    curves = [(H, H, "bare", "#888888", 2, None, True, 0.0), (H, H, "45", "#888888", 2, "dash", True, 45.0)]
    pv.set_curves(f, curves)
    y1 = dlg.graph.getPlotItem().listDataItems()[0].getData()[1]
    pv.set_setup(ms.Setup(name="Custom", distance=2.0, voltage=5.66))       # twice the distance, twice the volts
    assert record["distance"] == 2.0                                        # the project's record, in place
    y2 = dlg.graph.getPlotItem().listDataItems()[0].getData()[1]
    assert np.allclose(y2, y1, atol=0.1)
    assert "Custom" in pv.setup_box.currentText()
    pv.set_setup(ms.PRESETS["endless"])
    assert record == {}
    pv.set_setup(ms.PRESETS["bench"])                                       # the box is computed in the background
    assert pv.busy() and dlg.graph.getPlotItem().listDataItems() == []
    pv._job[1].result()
    pv._check()
    items = dlg.graph.getPlotItem().listDataItems()
    assert len(items) == 2 and np.all(np.isfinite(items[0].getData()[1]))
    dlg2 = PlugDialog(drv, DriverInstance(label="M", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1]), "mm",
                      measurement=record)
    assert dlg2.pview.setup == ms.PRESETS["bench"] and dlg2.pview.setup_box.currentData() == "bench"
    dlg.done(0)
    dlg2.done(0)


def test_near_field_splice():
    """Below the splice the curve has the cone's own (endless-baffle) shape at the far-field level of the splice
    point; above it, the far-field curve; on an endless baffle a splice changes nothing."""
    f = np.geomspace(20, 5000, 400)
    H = np.ones((len(f), 1), complex)
    plain = ms.apply(ms.Setup(), f, H, 0.06)
    assert np.allclose(ms.apply(ms.Setup(splice_hz=300.0), f, H, 0.06), plain)
    # a baffle with a step and a ripple (given as the factor: no box solve needed)
    fac = ((0.5 + 0.5 * f / (f + 300.0)) * (1 + 0.2 * np.sin(f / 40.0)))[:, None].astype(complex)
    box = ms.Setup(name="b", baffle="box", width=0.3, height=0.4, depth=0.3)
    far = ms.apply(box, f, H, 0.06, factor=fac)
    sp = ms.apply(ms.Setup(**{**box.to_record(), "splice_hz": 400.0}), f, H, 0.06, factor=fac)
    lo, hi = f < 400 / 2 ** (1 / 6) * 0.99, f > 400 * 2 ** (1 / 6) * 1.01
    k = np.interp(0.0, np.log2(f / 400.0), np.abs(far[:, 0]))
    assert np.allclose(np.abs(sp[lo, 0]), k, rtol=1e-6)           # flat like the cone alone, at the splice level
    assert np.allclose(sp[hi], far[hi])
    assert np.std(20 * np.log10(np.abs(far[lo, 0]))) > 1.0         # (the far-field curve itself isn't flat there)
    with pytest.raises(ValueError):
        ms.Setup(splice_hz=-1.0).check()


def test_splice_of_curves_out_of_phase_has_no_notch():
    """Two flat curves of the same level half a turn apart: the spliced level stays flat through the crossfade."""
    f = np.geomspace(100, 1000, 200)
    near = np.ones((len(f), 1), complex)
    far = -np.ones((len(f), 1), complex)
    sp = ms.splice(f, near, far, 300.0)
    assert np.allclose(np.abs(sp), 1.0)
    assert np.allclose(sp[f < 200], near[f < 200]) and np.allclose(sp[f > 450], far[f > 450])
