"""Compression driver designer (geometry/cd_design.py): Smith's slot positions, the ideal lumped response
(Berggren et al. 2024) at low frequency, the chamber's first radial mode suppressed by a Smith slot, the solved
two-port, and the designed driver in the library's source module."""
import math
from dataclasses import replace

import numpy as np
import pytest
from scipy.special import j0

from speakersim.geometry import cd_design as cd

BASE = cd.CDDesign(radius=0.022, depth=0.0005, ratio=10, slots=1, plug_length=0.01, throat_radius=0.0127,
                   tube_length=0.02)


def test_smith_positions():
    assert cd.smith_radii(1)[0] == pytest.approx(2.404826 / 3.831706, rel=1e-6)
    for n in (2, 3, 4):
        x = np.array(cd.smith_radii(n))
        q = cd.zone_shares(x)
        assert abs(q.sum() - 1) < 1e-12 and np.all(np.diff(x) > 0) and 0 < x[0] and x[-1] < 1
        for g in cd.MODE_ZEROS[:n]:
            assert abs(np.sum(q * j0(g * x))) < 1e-8
    assert cd.smith_radii(2) == pytest.approx((0.3773, 0.8149), abs=1e-3)
    d = replace(BASE, slots=3)
    d.check()
    r, w = d.radii(), d.widths()
    assert np.sum(2 * np.pi * r * w) == pytest.approx(d.area / d.ratio, rel=1e-9)     # the compression ratio
    rho, we = d.exits()
    assert np.allclose(rho * we, r * w)                                                 # no flare in the plug
    rec = d.to_record()
    assert cd.CDDesign.from_record(rec) == d
    with pytest.raises(ValueError):
        replace(BASE, ratio=2.0).check()                       # slot area larger than the throat
    with pytest.raises(ValueError):
        replace(BASE, slots=2, slot_radii=(0.5,)).check()


def test_ideal_response_at_low_frequency():
    """A central exit as wide as the slots' total (no change of area to the bore): the ideal lumped model (rho c
    kappa, Berggren et al.) within 0.1 dB at the bottom; with the chamber's radial-flow mass added (the air running
    in to the exit, drivers/compression.chamber_flow_mass) within 0.15 dB up to a quarter of the first chamber mode.
    The ideal model leaves that mass out: it misses the mass-compliance rise (+6 dB at 0.35 of the mode here)."""
    from speakersim.constants import C0, RHO0
    from speakersim.drivers.compression import chamber_flow_mass
    for a, d, k in ((0.022, 0.0005, 10), (0.010, 0.0003, 8)):
        des = cd.CDDesign(radius=a, depth=d, ratio=k, slots=0, plug_length=0.005, throat_radius=a / math.sqrt(k),
                          tube_length=0.02)
        f = np.geomspace(300, 0.25 * des.mode_frequency(1), 8)
        r = cd.simulate(des, f, losses=False)
        low = f < 0.04 * des.mode_frequency(1)
        assert np.max(np.abs(20 * np.log10(np.abs(r.Pt[low]) / cd.ideal(des, f[low])))) < 0.1
        w = 2 * np.pi * f
        M = chamber_flow_mass(a, d, des.central_radius())
        Zc, ZL = RHO0 * C0 ** 2 / (1j * w * des.area * d), RHO0 * C0 / (math.pi * des.throat_radius ** 2)
        pt = des.area / (1 / Zc + 1 / (1j * w * M + ZL)) / (1j * w * M + ZL) * ZL
        assert np.max(np.abs(20 * np.log10(np.abs(r.Pt / pt)))) < 0.15


def test_smith_slot_suppresses_the_first_chamber_mode():
    """Around the chamber's first radial mode (9.5 kHz here) a central exit or a slot at the wrong radius gives a
    deep notch; the Smith slot (0.628 a) doesn't. Compared as the deviation from the ideal shape, levelled at low
    frequency."""
    f1 = BASE.mode_frequency(1)
    f = np.concatenate([[500.0], np.geomspace(0.7 * f1, 1.3 * f1, 13)])
    worst = {}
    for name, d in (("central", replace(BASE, slots=0)), ("off", replace(BASE, slot_radii=(0.35,))),
                    ("smith", BASE)):
        dev = 20 * np.log10(np.abs(cd.simulate(d, f).Pt) / cd.ideal(d, f))
        worst[name] = np.max(np.abs(dev[1:] - dev[0]))
    assert worst["smith"] < 12 and worst["smith"] < 0.5 * worst["off"] and worst["smith"] < 0.4 * worst["central"]


def test_two_port_predicts_another_load_and_the_designed_driver():
    from speakersim.drivers import compression as cdm
    from speakersim.drivers.library import DriverLibrary, record_to_driver
    from speakersim.fem import axisym
    d = replace(BASE, slots=2)
    f = np.geomspace(500, 16000, 12)
    tp = cd.twoport(d, f)
    A, B, C, D = cdm.twoport_abcd(tp, f)
    Sd, St = d.area, math.pi * d.throat_radius ** 2
    sw = axisym.sweep(d.axi_design(absorber_z=0.5), f)
    zA = 0.5 * cdm.Z0 / St                                       # the third load (acoustic)
    pt = sw.Pt[:, 0]
    assert np.allclose(Sd / (C * pt + D * pt / zA), 1.0, rtol=0.01)          # unit diaphragm velocity back
    assert np.allclose((A * zA + B) / (C * zA + D) * Sd ** 2, sw.Za[:, 0, 0], rtol=0.01)
    # a designed driver (test motor values, not a product) in the library: its PWT pressure = the direct solve
    motor = {"Re_ohm": 6.0, "Le_mH": 0.05, "Bl_Tm": 12.0, "Mms_g": 1.2, "Fs_Hz": 700.0, "Qms": 4.0,
             "nominal_impedance_ohm": 8.0}
    rec = cd.driver_record(d, motor, tp, "Test 44 mm")
    drv = record_to_driver(rec).complete()
    assert cdm.model_name(drv) == "designed"
    res = cd.simulate(d, f)
    direct = cd.with_motor(drv, res, 1.0)
    p = cdm.pwt_pressure(drv, f, 1.0)
    assert np.max(np.abs(20 * np.log10(np.abs(p / direct["p"])))) < 0.15
    Z = cdm.electrical(drv, f, np.full(len(f), cdm.Z0, complex), 1.0)["impedance"]
    assert np.allclose(Z, direct["impedance"], rtol=0.01)
    lib = DriverLibrary(user_path=None)
    assert rec["id"] == "designed-test-44-mm" and "not a product" in rec["source"]
    del lib


def test_cd_dialog_previews_and_saves():
    """The designer dialog: Save stays off until a preview of the unchanged design, then gives a designed record."""
    import os
    import sys
    import time
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QDialogButtonBox
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim_app.devices.cd_dialog import CDDialog
    dlg = CDDialog("mm")
    save = dlg.bb.button(QDialogButtonBox.Save)
    assert not save.isEnabled() and "Smith" in dlg.readout.text()
    dlg._preview_clicked()
    t0 = time.time()
    while dlg._job is not None and time.time() - t0 < 120:
        app.processEvents(); time.sleep(0.05); dlg._check()
    assert save.isEnabled(), dlg.status.text()
    assert "PWT sensitivity" in dlg.status.text()
    dlg._save()
    rec = dlg.saved
    assert rec["kind"] == "compression" and "not a product" in rec["source"] and rec.get("cd_twoport")
