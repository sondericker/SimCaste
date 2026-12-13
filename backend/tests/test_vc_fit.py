"""Voice-coil fit to a measured impedance curve (drivers/vc_fit.py), checked on the Dayton RS180P-8 ZMA."""
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from speakersim.drivers import vc_fit as vf
from speakersim.drivers.library import DriverLibrary, record_to_driver
from speakersim.post.reference import parse

ZMA = Path(__file__).parent / "data" / "rs180p8" / "dayton" / "RS180P-8.zma"


def _curve():
    return parse(ZMA.read_text(encoding="utf-8", errors="replace"))[:2]


def test_fit_rs180p8_zma():
    f, z = _curve()
    drv = DriverLibrary().get("dayton-rs180p-8")
    r = vf.fit(drv, f, z)
    v = r.values()
    assert r.rms_pct < 5.0 and r.rms_pct_before > 30.0
    assert v["Le_mH"] == pytest.approx(0.204, rel=0.05)
    assert v["L2_mH"] == pytest.approx(0.454, rel=0.05)
    assert v["R2_ohm"] == pytest.approx(6.43, rel=0.05)
    at = lambda y, fr: float(np.interp(fr, f, y))      # noqa: E731
    for fr in (2000, 5000, 10000):
        assert abs(at(r.z_after, fr) / at(z, fr) - 1) < 0.08


def test_fit_recovers_a_synthetic_coil():
    drv = DriverLibrary().get("dayton-rs180p-8")
    true = replace(drv, Le=0.3e-3, L2=0.8e-3, R2=12.0)
    f = np.geomspace(20, 20000, 300)
    r = vf.fit(drv, f, vf._model(true, f))
    assert r.rms_pct < 0.1
    assert r.Le == pytest.approx(0.3e-3, rel=0.02) and r.L2 == pytest.approx(0.8e-3, rel=0.02)
    assert r.R2 == pytest.approx(12.0, rel=0.02)


def test_record_apply_refit_revert(tmp_path):
    lib = DriverLibrary(user_path=tmp_path / "drivers.json")
    base = {k: v for k, v in next(r for r in lib.records() if r["id"] == "dayton-rs180p-8").items() if k != "builtin"}
    f, z = _curve()
    r = vf.fit(record_to_driver(base).complete(), f, z)
    rec = vf.apply(base, r, "RS180P-8")
    assert rec["vc_fit"]["datasheet"] == {"Le_mH": base["Le_mH"]} and vf.still_fitted(rec)
    assert "fitted" in vf.describe(rec["vc_fit"]) and "0.84" in vf.describe(rec["vc_fit"])
    lib.add(rec)                                          # stored as the user's version, round trip intact
    back = next(x for x in DriverLibrary(user_path=tmp_path / "drivers.json").records() if x["id"] == base["id"])
    assert back["vc_fit"] == rec["vc_fit"] and not back["builtin"]
    d = DriverLibrary(user_path=tmp_path / "drivers.json").get(base["id"])
    assert d.L2 == pytest.approx(r.L2, rel=1e-3) and d.vc_fit
    again = vf.apply(rec, r, "second")                    # a refit keeps the datasheet values, not the first fit
    assert again["vc_fit"]["datasheet"] == {"Le_mH": base["Le_mH"]}
    orig = vf.revert(again)
    assert orig["Le_mH"] == base["Le_mH"] and "L2_mH" not in orig and "vc_fit" not in orig
    edited = dict(rec, Le_mH=0.5)
    assert not vf.still_fitted(edited)


def test_fit_refuses_bad_input():
    drv = DriverLibrary().get("dayton-rs180p-8")
    f = np.geomspace(20, 20000, 200)
    with pytest.raises(ValueError):
        vf.fit(drv, f, np.full_like(f, 1.0))                 # far below Re: not this driver's impedance
    with pytest.raises(ValueError):
        vf.fit(drv, f[:20], np.full_like(f[:20], 8.0))       # nothing above the resonance


def test_vc_fit_dialog():
    import os
    import sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim_app.panels.vc_fit_dialog import VcFitDialog
    drv = DriverLibrary().get("dayton-rs180p-8")
    dlg = VcFitDialog(drv, fitted=True, path=str(ZMA))
    assert dlg.result is not None and dlg.bb.button(dlg.bb.StandardButton.Ok).isEnabled()
    assert "Le 0.2" in dlg.status.text() and dlg.curve_name() == "RS180P-8"
    dlg.lo.setValue(1000)
    assert dlg.result.band[0] == 1000
    dlg.close()
