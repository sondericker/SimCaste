"""Settings ▸ Audio: the measurement audio interface (devices, channels, sample rate, loopback) and SPL calibration."""
from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from speakersim.measure import capture

from .. import theme
from . import audio_prefs as ap

RATES = (44100, 48000, 88200, 96000)


class _RecordWorker(QThread):
    done = Signal(object, str)

    def __init__(self, device, channel, fs, parent=None):
        super().__init__(parent)
        self.args = (device, channel, fs)

    def run(self):
        try:
            self.done.emit(capture.record_level(*self.args), "")
        except capture.CaptureError as e:
            self.done.emit(None, str(e))
        except Exception as e:  # noqa: BLE001
            self.done.emit(None, f"Unexpected error: {e}")


class CalibrateDialog(QDialog):
    """Record an acoustic calibrator (nothing is played) and derive the input's dBFS → SPL constant."""

    def __init__(self, device, in_name, channel, fs, parent=None):
        super().__init__(parent)
        self.setWindowTitle("SPL calibration")
        self.setProperty("eli5", "cap:spl_cal")
        self.device, self.in_name, self.channel, self.fs = device, in_name, channel, fs
        self.reading = None
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        intro = QLabel(f"Fit the acoustic calibrator onto the microphone on <b>{in_name}</b>, channel {channel}, "
                       "switch it on, then press Record. Nothing is played. Keep the input gain the same afterwards.")
        intro.setWordWrap(True); intro.setTextFormat(Qt.RichText)
        v.addWidget(intro)
        f = QFormLayout()
        self.ref = QDoubleSpinBox(); self.ref.setRange(60, 140); self.ref.setDecimals(1); self.ref.setValue(94.0)
        self.ref.setSuffix(" dB SPL")
        f.addRow("Calibrator level", self.ref)
        v.addLayout(f)
        self.result = QLabel(""); self.result.setWordWrap(True); self.result.setTextFormat(Qt.RichText)
        v.addWidget(self.result)
        row = QHBoxLayout()
        self.b_rec = QPushButton("Record 3 s"); self.b_rec.setAutoDefault(False); self.b_rec.clicked.connect(self._record)
        self.b_save = QPushButton("Save calibration"); self.b_save.setObjectName("primary"); self.b_save.setEnabled(False)
        self.b_save.clicked.connect(self._save)
        b_cancel = QPushButton("Cancel"); b_cancel.setAutoDefault(False); b_cancel.clicked.connect(self.reject)
        row.addWidget(self.b_rec); row.addStretch(1); row.addWidget(b_cancel); row.addWidget(self.b_save)
        v.addLayout(row)
        from ..explain import tag
        for w in (self.ref, self.b_rec, self.b_save):
            tag(w, "cap:spl_cal")

    def _record(self):
        self.b_rec.setEnabled(False); self.b_save.setEnabled(False)
        self.result.setText("Recording…")
        self._w = _RecordWorker(self.device, self.channel, self.fs, self)
        self._w.done.connect(self._done)
        self._w.start()

    def _done(self, r, err):
        t = theme.current()
        self.b_rec.setEnabled(True)
        if r is None:
            self.result.setText(f'<span style="color:{t.error}">{err}</span>')
            return
        self.reading = r
        ok_f = any(abs(r["freq_hz"] / f0 - 1) < 0.05 for f0 in (250.0, 1000.0))
        clip = r["peak_dbfs"] > -1.0
        msg = f"Input {r['rms_dbfs']:.1f} dBFS rms, tone {r['freq_hz']:.0f} Hz."
        if clip:
            msg += f' <span style="color:{t.error}">It clipped: lower the input gain and record again.</span>'
        elif not ok_f:
            msg += (f' <span style="color:{t.warn}">Calibrators play 1 kHz (or 250 Hz): check that it is on and '
                    'fitted properly.</span>')
        self.result.setText(msg)
        self.b_save.setEnabled(not clip)

    def _save(self):
        r = self.reading
        k = capture.spl_constant(self.ref.value(), r["rms_dbfs"])
        ap.set_spl_cal(self.in_name, self.channel, k, self.ref.value(), r["rms_dbfs"], r["freq_hz"])
        self.accept()


class AudioSettings(QWidget):
    """The Audio tab of Settings."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("eli5", "cap:interface")
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 8, 4, 4)
        f = QFormLayout(); f.setHorizontalSpacing(12)
        self.out_dev, self.in_dev = QComboBox(), QComboBox()
        self.out_ch, self.in_ch = QSpinBox(), QSpinBox()
        for sp in (self.out_ch, self.in_ch):
            sp.setRange(1, 64); sp.setPrefix("channel ")
        r1 = QHBoxLayout(); r1.addWidget(self.out_dev, 1); r1.addWidget(self.out_ch)
        r2 = QHBoxLayout(); r2.addWidget(self.in_dev, 1); r2.addWidget(self.in_ch)
        f.addRow("Output (to the amplifier)", r1)
        f.addRow("Input (microphone)", r2)
        self.ref_on = QCheckBox("Loopback reference on input")
        self.ref_ch = QSpinBox(); self.ref_ch.setRange(1, 64); self.ref_ch.setPrefix("channel ")
        r3 = QHBoxLayout(); r3.addWidget(self.ref_on); r3.addWidget(self.ref_ch); r3.addStretch(1)
        f.addRow("", r3)
        self.rate = QComboBox()
        for r in RATES:
            self.rate.addItem(f"{r / 1000:g} kHz", r)
        f.addRow("Sample rate", self.rate)
        v.addLayout(f)
        self.b_refresh = QPushButton("Rescan devices"); self.b_refresh.setAutoDefault(False)
        self.b_refresh.clicked.connect(self._load)
        v.addWidget(self.b_refresh, 0, Qt.AlignLeft)
        h = QLabel("SPL CALIBRATION"); h.setObjectName("eyebrow"); h.setContentsMargins(0, 10, 0, 2)
        v.addWidget(h)
        self.cal_lab = QLabel(""); self.cal_lab.setWordWrap(True); self.cal_lab.setObjectName("dim")
        v.addWidget(self.cal_lab)
        row = QHBoxLayout()
        self.b_cal = QPushButton("Calibrate with an acoustic calibrator…"); self.b_cal.setAutoDefault(False)
        self.b_cal_clear = QPushButton("Clear"); self.b_cal_clear.setAutoDefault(False)
        row.addWidget(self.b_cal); row.addWidget(self.b_cal_clear); row.addStretch(1)
        v.addLayout(row)
        self.status = QLabel(""); self.status.setWordWrap(True)
        v.addWidget(self.status)
        v.addStretch(1)
        self.b_cal.clicked.connect(self._calibrate)
        self.b_cal_clear.clicked.connect(self._clear_cal)
        self.in_dev.currentIndexChanged.connect(self._refresh_cal)
        self.in_ch.valueChanged.connect(self._refresh_cal)
        self.ref_on.toggled.connect(self.ref_ch.setEnabled)
        from ..explain import tag
        for w, k in ((self.out_dev, "cap:output"), (self.out_ch, "cap:output"), (self.in_dev, "cap:input"),
                     (self.in_ch, "cap:input"), (self.ref_on, "cap:reference"), (self.ref_ch, "cap:reference"),
                     (self.rate, "cap:rate"), (self.b_cal, "cap:spl_cal"), (self.b_cal_clear, "cap:spl_cal"),
                     (self.cal_lab, "cap:spl_cal"), (self.b_refresh, "cap:interface")):
            tag(w, k)
        self._load()

    def _load(self):
        try:
            devs = capture.list_devices()
            self.status.setText("")
        except capture.CaptureError as e:
            devs = {"inputs": [], "outputs": []}
            self.status.setText(f'<span style="color:{theme.current().error}">{e}</span>')
        for combo, key, dflt, saved in ((self.out_dev, "outputs", devs.get("default_out"), ap.get("out_name", "")),
                                        (self.in_dev, "inputs", devs.get("default_in"), ap.get("in_name", ""))):
            combo.blockSignals(True)
            combo.clear()
            for d in devs[key]:
                combo.addItem(f"{d['name']}  ({d['channels']} ch)", d["index"])
                combo.setItemData(combo.count() - 1, d["name"], Qt.ToolTipRole)
            i = next((j for j in range(combo.count()) if combo.itemData(j, Qt.ToolTipRole) == saved), None)
            combo.setCurrentIndex(i if i is not None else max(combo.findData(dflt), 0))
            combo.blockSignals(False)
        self.out_ch.setValue(int(ap.get("out_ch", 1)))
        self.in_ch.setValue(int(ap.get("in_ch", 1)))
        self.ref_on.setChecked(ap.get("ref_on", "false") in (True, "true"))
        self.ref_ch.setValue(int(ap.get("ref_ch", 2)))
        self.ref_ch.setEnabled(self.ref_on.isChecked())
        self.rate.setCurrentIndex(max(self.rate.findData(int(ap.get("fs", 48000))), 0))
        has = self.in_dev.count() > 0
        self.b_cal.setEnabled(has)
        self._refresh_cal()

    def _in_name(self):
        return self.in_dev.currentData(Qt.ToolTipRole) or ""

    def _refresh_cal(self, *_):
        cal = ap.spl_cal(self._in_name(), self.in_ch.value())
        self.cal_lab.setText(ap.describe(cal))
        self.b_cal_clear.setEnabled(cal is not None)

    def _calibrate(self):
        dlg = CalibrateDialog(self.in_dev.currentData(), self._in_name(), self.in_ch.value(),
                              int(self.rate.currentData()), self)
        dlg.exec()
        self._refresh_cal()

    def _clear_cal(self):
        ap.clear_spl_cal(self._in_name(), self.in_ch.value())
        self._refresh_cal()

    def save(self):
        ap.put("out_name", self.out_dev.currentData(Qt.ToolTipRole) or "")
        ap.put("in_name", self._in_name())
        for k, val in (("out_ch", self.out_ch.value()), ("in_ch", self.in_ch.value()),
                       ("ref_on", self.ref_on.isChecked()), ("ref_ch", self.ref_ch.value()),
                       ("fs", self.rate.currentData())):
            ap.put(k, val)
