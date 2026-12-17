"""Settings ▸ General: temperature unit, default smoothing and drive level (app/speakersim_app/units.py,
panels/preferences.py)."""
import sys

import numpy as np
import pytest

pytest.importorskip("PySide6")


def test_temperature_helpers():
    from speakersim_app.units import fmt_temp, fmt_temp_rise, temp_rise_label, to_temp, to_temp_rise
    assert to_temp(100.0, "F") == pytest.approx(212.0) and to_temp(20.0, "C") == 20.0
    assert fmt_temp(0.0, "F") == "32 °F" and fmt_temp(25.0, "C") == "25 °C"
    assert np.allclose(to_temp_rise(np.array([10.0, 50.0]), "F"), [18.0, 90.0])
    assert to_temp_rise(40.0, "C") == 40.0
    assert temp_rise_label("C") == "K" and temp_rise_label("F") == "°F"
    assert fmt_temp_rise(50.0, "F") == "90 °F rise" and fmt_temp_rise(50.0, "C") == "50 K rise"


def test_preferences_save_and_getters(tmp_path, monkeypatch):
    import PySide6.QtCore as qc
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    ini = str(tmp_path / "settings.ini")
    real = qc.QSettings

    class TmpSettings(real):          # never touch the user's real settings
        def __init__(self, *_a, **_k):
            super().__init__(ini, real.IniFormat)

    from speakersim_app.panels import preferences as pf
    monkeypatch.setattr(pf, "QSettings", TmpSettings)
    monkeypatch.setattr(qc, "QSettings", TmpSettings)      # units.temp_unit imports it when called
    from speakersim_app import units
    dlg = pf.PreferencesDialog()
    assert dlg.temp.currentData() == "C" and dlg.drive.currentData() == pytest.approx(2.83)   # the defaults
    dlg.temp.setCurrentIndex(dlg.temp.findData("F"))
    dlg.smooth.setCurrentIndex(dlg.smooth.findData(1 / 3))
    dlg.drive.setCurrentIndex(dlg.drive.findData(2.0))
    dlg._ok()
    assert units.temp_unit() == "F"
    assert pf.default_smoothing_oct() == pytest.approx(1 / 3)
    assert pf.default_drive_voltage() == pytest.approx(2.0)
    dlg2 = pf.PreferencesDialog()           # opens on what was saved
    assert dlg2.temp.currentData() == "F" and dlg2.drive.currentData() == pytest.approx(2.0)
    dlg2.reject()
    app.processEvents()
