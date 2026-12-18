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


def test_dome_layer_modes_and_geometry():
    """The thin spherical layer's modes (cap_modes) against the exact Legendre ones on a hemisphere
    (nu = 2, 4, 6: kR = sqrt(nu (nu + 1))) and the flat disc's Bessel zeros for a shallow cap; a dome's Smith
    positions tend to the flat ones; its chamber volume, slot areas and record round trip."""
    kR, _t, _psi = cd.cap_modes(math.pi / 2, 3)
    assert kR == pytest.approx([math.sqrt(6), math.sqrt(20), math.sqrt(42)], rel=2e-4)
    kR, _t, _psi = cd.cap_modes(0.05, 3)
    assert kR * 0.05 == pytest.approx(cd.MODE_ZEROS[:3], rel=2e-4)
    assert cd.smith_radii_dome(2, 0.05) == pytest.approx(cd.smith_radii(2), abs=1e-4)
    d = replace(BASE, slots=3, dome_height=0.008)
    d.check()
    Rc, zc, t0 = d.sphere()
    assert Rc == pytest.approx((0.022 ** 2 + 0.008 ** 2) / 0.016) and zc + Rc == pytest.approx(0.008)
    assert d.volume() == pytest.approx(2 * math.pi / 3 * ((Rc + d.depth) ** 3 - Rc ** 3) * (1 - math.cos(t0)))
    lo, hi = np.array(d._entrances()).T
    R = Rc + d.depth
    assert np.sum(2 * math.pi * R * R * (np.cos(lo) - np.cos(hi))) == pytest.approx(d.area / d.ratio, rel=1e-9)
    assert d.mode_frequency(1) < replace(d, dome_height=0).mode_frequency(1)      # a longer path over the dome
    assert cd.CDDesign.from_record(d.to_record()) == d
    with pytest.raises(ValueError):
        replace(d, dome_height=0.7 * d.radius).check()
    lay = d.layout()
    assert lay["z_top"] == pytest.approx(0.008 + d.depth) and lay["z2"] == pytest.approx(lay["z_top"] + d.plug_length)


def test_dome_low_frequency_and_smith_position():
    """A dome: the ideal model with the effective depth (volume / projected area) within 0.1 dB at the bottom; the
    slot position that leaves the first chamber mode unexcited at low frequency (fitted from the 2D solve's mode-1
    content at three positions) is within 0.02 of the dome's Smith position, closer than the flat rule (0.628).
    Nearer the mode the best position drifts outward: the chamber's compliance puts the slot's flow out of phase
    with the dome, so no single slot nulls a dome's mode."""
    a, k = 0.022, 10
    des = cd.CDDesign(radius=a, depth=0.0005, ratio=k, slots=0, plug_length=0.005, throat_radius=a / math.sqrt(k),
                      tube_length=0.02, dome_height=0.012)
    f = np.array([300.0, 0.04 * des.mode_frequency(1)])
    r = cd.simulate(des, f, losses=False)
    assert np.max(np.abs(20 * np.log10(np.abs(r.Pt) / cd.ideal(des, f)))) < 0.1
    B = cd.CDDesign(radius=a, depth=0.0005, ratio=k, slots=1, plug_length=0.012, dome_height=0.012)
    Rc, zc, t0 = B.sphere()
    kR, tt, psi = cd.cap_modes(t0, 1)
    f = 0.2 * B.mode_frequency(1)
    t = np.linspace(0, 0.999 * t0, 600)
    R = Rc + B.depth / 2
    pts = np.c_[R * np.sin(t), zc + R * np.cos(t)]
    p1 = np.interp(t, tt, psi[:, 0])
    xs = np.array([0.62, 0.66, 0.70])
    c = []
    for x in xs:
        m = replace(B, slot_radii=(float(x),)).axi_design(losses=False).model(1.1 * f, 10.0)
        p = m.field_at(m.solve(f), pts)[:, 0]
        c.append(np.trapezoid(p * p1 * np.sin(t), t))
    at = np.interp(np.arcsin(xs * math.sin(t0)), tt, psi[:, 0])
    (al, be), *_ = np.linalg.lstsq(np.c_[np.ones(3), at], np.array(c), rcond=None)
    psi_star = float((-al / be).real)                     # mode-1 content vanishes where psi_1(slot) = psi_star
    xg = np.linspace(0.6, 0.72, 1201)
    x_star = xg[np.argmin(np.abs(np.interp(np.arcsin(xg * math.sin(t0)), tt, psi[:, 0]) - psi_star))]
    x_dome = B.radii()[0] / a
    assert abs(x_star - x_dome) < 0.02 and abs(x_star - x_dome) < abs(x_star - cd.smith_radii(1)[0])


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
    dlg.dome.setValue(8.0)                                       # an 8 mm dome
    assert "this dome" in dlg.readout.text() and dlg.design().dome_height == pytest.approx(0.008)
    dlg._preview_clicked()
    t0 = time.time()
    while dlg._job is not None and time.time() - t0 < 120:
        app.processEvents(); time.sleep(0.05); dlg._check()
    assert save.isEnabled(), dlg.status.text()
    assert "PWT sensitivity" in dlg.status.text()
    dlg._save()
    rec = dlg.saved
    assert rec["kind"] == "compression" and "not a product" in rec["source"] and rec.get("cd_twoport")
    assert cd.CDDesign.from_record(rec["cd_design"]).dome_height == pytest.approx(0.008)


def test_rear_chamber_fill_softens_and_damps_the_spring():
    """Fill in the rear chamber (an estimate): the chamber acts bigger (a softer spring) and takes energy out."""
    import numpy as np
    from types import SimpleNamespace
    from speakersim.drivers.compression import rear_chamber_z
    w = 2 * np.pi * 1000.0
    base = dict(Sd=1.5e-3, rear_chamber=15e-6)
    air = rear_chamber_z(SimpleNamespace(**base, rear_fill=None), w)
    for fill in ("light", "dense"):
        z = rear_chamber_z(SimpleNamespace(**base, rear_fill=fill), w)
        assert abs(z.imag) < abs(air.imag)          # softer
        assert z.real > 0 and air.real == 0         # lossy
    assert rear_chamber_z(SimpleNamespace(Sd=1e-3, rear_chamber=None), w) == 0.0
