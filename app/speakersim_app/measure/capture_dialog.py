"""New MLS measurement: audio devices, stimulus, level check and the capture itself (in a worker thread)."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QSpinBox, QVBoxLayout)

from speakersim.measure import capture, mls

from .. import theme
from ..theme import COMPANY, PRODUCT

RATES = (44100, 48000, 88200, 96000)
ORDERS = (14, 15, 16, 17, 18, 19)


class _CaptureWorker(QThread):
    progress = Signal(float, str)
    done = Signal(object, str)          # CaptureResult or None, error text

    def __init__(self, settings: capture.CaptureSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._abort = False

    def abort(self):
        self._abort = True

    def run(self):
        try:
            r = capture.capture(self.settings, progress=lambda f, t: self.progress.emit(f, t),
                                should_abort=lambda: self._abort)
            self.done.emit(r, "")
        except capture.CaptureError as e:
            self.done.emit(None, str(e))
        except Exception as e:  # noqa: BLE001 - never let the thread die silently
            self.done.emit(None, f"Unexpected error: {e}")


def _h(text):
    lab = QLabel(text.upper())
    lab.setObjectName("eyebrow")
    lab.setContentsMargins(0, 8, 0, 2)
    return lab


class CaptureDialog(QDialog):
    """exec() -> Accepted with .result (CaptureResult) and .name set."""

    def __init__(self, default_name="Measurement", parent=None):
        super().__init__(parent)
        self.setWindowTitle("New measurement")
        self.setMinimumWidth(560)
        self.setProperty("eli5", "meas:new")
        self.result: capture.CaptureResult | None = None
        self.name = default_name
        self._worker = None
        self._checking = False
        self._qs = QSettings(COMPANY, PRODUCT)
        t = theme.current()
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)

        # ---- devices
        v.addWidget(_h("Audio devices"))
        fd = QFormLayout(); fd.setHorizontalSpacing(12)
        self.out_dev = QComboBox(); self.in_dev = QComboBox()
        self.out_ch = QSpinBox(); self.out_ch.setRange(1, 64); self.out_ch.setPrefix("channel ")
        self.in_ch = QSpinBox(); self.in_ch.setRange(1, 64); self.in_ch.setPrefix("channel ")
        r1 = QHBoxLayout(); r1.addWidget(self.out_dev, 1); r1.addWidget(self.out_ch)
        r2 = QHBoxLayout(); r2.addWidget(self.in_dev, 1); r2.addWidget(self.in_ch)
        fd.addRow("Output (to the amplifier)", r1)
        fd.addRow("Input (microphone)", r2)
        self.ref_on = QCheckBox("Loopback reference on input")
        self.ref_ch = QSpinBox(); self.ref_ch.setRange(1, 64); self.ref_ch.setValue(2); self.ref_ch.setPrefix("channel ")
        r3 = QHBoxLayout(); r3.addWidget(self.ref_on); r3.addWidget(self.ref_ch); r3.addStretch(1)
        fd.addRow("", r3)
        v.addLayout(fd)
        self.cal_lab = QLabel(""); self.cal_lab.setObjectName("dim"); self.cal_lab.setWordWrap(True)
        v.addWidget(self.cal_lab)

        # ---- stimulus
        v.addWidget(_h("Stimulus"))
        fs_ = QFormLayout(); fs_.setHorizontalSpacing(12)
        self.method = QComboBox()
        self.method.addItem("MLS (maximum length sequence)", "mls")
        self.method.addItem("Logarithmic sine sweep (with distortion)", "sweep")
        fs_.addRow("Method", self.method)
        self.rate = QComboBox()
        for r in RATES:
            self.rate.addItem(f"{r / 1000:g} kHz", r)
        self.order = QComboBox()
        self.averages = QSpinBox(); self.averages.setRange(1, 64); self.averages.setValue(4)
        self.level = QDoubleSpinBox(); self.level.setRange(-60, 0); self.level.setDecimals(0); self.level.setSuffix(" dBFS")
        self.level.setValue(-20)
        fs_.addRow("Sample rate", self.rate)
        self.lab_order = QLabel("MLS length")
        fs_.addRow(self.lab_order, self.order)
        self.sw_len = QDoubleSpinBox(); self.sw_len.setRange(0.5, 60); self.sw_len.setDecimals(1); self.sw_len.setSuffix(" s")
        self.sw_f1 = QDoubleSpinBox(); self.sw_f1.setRange(1, 1000); self.sw_f1.setDecimals(0); self.sw_f1.setSuffix(" Hz")
        self.sw_f2 = QDoubleSpinBox(); self.sw_f2.setRange(1000, 48000); self.sw_f2.setDecimals(0); self.sw_f2.setSuffix(" Hz")
        self.sw_gap = QDoubleSpinBox(); self.sw_gap.setRange(0.2, 10); self.sw_gap.setDecimals(1); self.sw_gap.setSuffix(" s")
        self.sw_to = QLabel("to")
        rr = QHBoxLayout(); rr.addWidget(self.sw_f1); rr.addWidget(self.sw_to); rr.addWidget(self.sw_f2); rr.addStretch(1)
        self.lab_swlen, self.lab_swrange, self.lab_swgap = QLabel("Sweep length"), QLabel("Sweep range"), QLabel("Silence after")
        fs_.addRow(self.lab_swlen, self.sw_len)
        fs_.addRow(self.lab_swrange, rr)
        fs_.addRow(self.lab_swgap, self.sw_gap)
        fs_.addRow("Averages", self.averages)
        fs_.addRow("Level", self.level)
        v.addLayout(fs_)
        self.timing = QLabel(""); self.timing.setObjectName("dim"); self.timing.setWordWrap(True)
        v.addWidget(self.timing)
        warn = QLabel("Start quiet and raise the level with Check level. MLS is broadband noise: protect tweeters "
                      "(use the crossover) and your ears.")
        warn.setWordWrap(True); warn.setStyleSheet(f"color:{t.warn}")
        v.addWidget(warn)

        # ---- level check
        lrow = QHBoxLayout()
        self.b_check = QPushButton("Check level"); self.b_check.setAutoDefault(False)
        self.b_check.clicked.connect(self._check_level)
        self.meter = QProgressBar(); self.meter.setRange(0, 600); self.meter.setTextVisible(False)
        self.meter_lab = QLabel("input peak —"); self.meter_lab.setObjectName("dim")
        lrow.addWidget(self.b_check); lrow.addWidget(self.meter, 1); lrow.addWidget(self.meter_lab)
        v.addLayout(lrow)

        # ---- name, run
        sep = QFrame(); sep.setFrameShape(QFrame.HLine); sep.setStyleSheet(f"color:{t.border}")
        v.addWidget(sep)
        fn = QFormLayout()
        self.name_edit = QLineEdit(default_name)
        fn.addRow("Name", self.name_edit)
        v.addLayout(fn)
        self.bar = QProgressBar(); self.bar.setRange(0, 1000); self.bar.setTextVisible(False); self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.status = QLabel(""); self.status.setWordWrap(True); self.status.setTextFormat(Qt.RichText)
        v.addWidget(self.status)
        brow = QHBoxLayout()
        self.b_cancel = QPushButton("Cancel"); self.b_cancel.setAutoDefault(False); self.b_cancel.clicked.connect(self._cancel)
        self.b_measure = QPushButton("Measure"); self.b_measure.setObjectName("primary"); self.b_measure.setDefault(True)
        self.b_measure.clicked.connect(self._measure)
        brow.addStretch(1); brow.addWidget(self.b_cancel); brow.addWidget(self.b_measure)
        v.addLayout(brow)

        from ..explain import tag
        for w, k in ((self.out_dev, "cap:output"), (self.out_ch, "cap:output"), (self.in_dev, "cap:input"),
                     (self.in_ch, "cap:input"), (self.ref_on, "cap:reference"), (self.ref_ch, "cap:reference"),
                     (self.rate, "cap:rate"), (self.order, "cap:length"), (self.averages, "cap:averages"),
                     (self.level, "cap:level"), (self.b_check, "cap:check"), (self.meter, "cap:check"),
                     (self.b_measure, "cap:measure"), (self.method, "cap:method"), (self.sw_len, "cap:sweep"),
                     (self.sw_f1, "cap:sweep"), (self.sw_f2, "cap:sweep"), (self.sw_gap, "cap:sweep")):
            tag(w, k)
        for w in (self.rate, self.averages, self.order, self.method, self.sw_len, self.sw_gap, self.sw_f1, self.sw_f2):
            (w.currentIndexChanged if isinstance(w, QComboBox) else w.valueChanged).connect(self._update_timing)
        self.method.currentIndexChanged.connect(self._method_changed)
        self.ref_on.toggled.connect(self.ref_ch.setEnabled)
        self.in_dev.currentIndexChanged.connect(self._show_cal)
        self.in_ch.valueChanged.connect(self._show_cal)
        self._load_devices()
        self._restore()
        self._update_timing()
        self._show_cal()

    def _show_cal(self, *_):
        from . import audio_prefs as ap
        cal = ap.spl_cal(self.in_dev.currentData(Qt.ToolTipRole) or "", self.in_ch.value())
        self.cal_lab.setText(("SPL calibrated for this input (" + cal["date"] + "): results read in dB SPL.") if cal
                             else "Levels will be relative. Calibrate SPL in Settings ▸ Audio interface.")

    # ------------------------------------------------------------------ setup
    def _load_devices(self):
        try:
            self.devs = capture.list_devices()
        except capture.CaptureError as e:
            self.devs = {"inputs": [], "outputs": []}
            self._error(str(e))
        for combo, key, dflt in ((self.out_dev, "outputs", self.devs.get("default_out")),
                                 (self.in_dev, "inputs", self.devs.get("default_in"))):
            combo.clear()
            for d in self.devs[key]:
                combo.addItem(f"{d['name']}  ({d['channels']} ch)", d["index"])
                combo.setItemData(combo.count() - 1, d["name"], Qt.ToolTipRole)
            i = combo.findData(dflt)
            combo.setCurrentIndex(max(i, 0))
        ok = bool(self.devs["inputs"]) and bool(self.devs["outputs"])
        self.b_measure.setEnabled(ok); self.b_check.setEnabled(ok)
        if not ok and not self.status.text():
            self._error("No audio input or output device was found.")

    def _restore(self):
        q = self._qs
        for combo, key in ((self.out_dev, "measure/out_name"), (self.in_dev, "measure/in_name")):
            name = q.value(key, "")
            for i in range(combo.count()):
                if combo.itemData(i, Qt.ToolTipRole) == name:
                    combo.setCurrentIndex(i)
        self.out_ch.setValue(int(q.value("measure/out_ch", 1)))
        self.in_ch.setValue(int(q.value("measure/in_ch", 1)))
        self.ref_on.setChecked(q.value("measure/ref_on", "false") in (True, "true"))
        self.ref_ch.setValue(int(q.value("measure/ref_ch", 2)))
        self.ref_ch.setEnabled(self.ref_on.isChecked())
        self.rate.setCurrentIndex(max(self.rate.findData(int(q.value("measure/fs", 48000))), 0))
        self.method.setCurrentIndex(max(self.method.findData(q.value("measure/method", "mls")), 0))
        self.sw_len.setValue(float(q.value("measure/sweep_s", 5.0)))
        self.sw_f1.setValue(float(q.value("measure/sweep_f1", 20.0)))
        self.sw_f2.setValue(float(q.value("measure/sweep_f2", 20000.0)))
        self.sw_gap.setValue(float(q.value("measure/sweep_gap", 1.0)))
        self._method_changed()
        self.averages.setValue(int(q.value("measure/averages", 4)))
        self.level.setValue(float(q.value("measure/level", -20)))
        self._fill_orders(int(q.value("measure/order", 16)))

    def _save(self):
        q = self._qs
        q.setValue("measure/out_name", self.out_dev.currentData(Qt.ToolTipRole) or "")
        q.setValue("measure/in_name", self.in_dev.currentData(Qt.ToolTipRole) or "")
        for k, v in (("out_ch", self.out_ch.value()), ("in_ch", self.in_ch.value()), ("ref_on", self.ref_on.isChecked()),
                     ("ref_ch", self.ref_ch.value()), ("fs", self.rate.currentData()), ("averages", self.averages.value()),
                     ("level", self.level.value()), ("order", self.order.currentData()),
                     ("method", self.method.currentData()), ("sweep_s", self.sw_len.value()),
                     ("sweep_f1", self.sw_f1.value()), ("sweep_f2", self.sw_f2.value()), ("sweep_gap", self.sw_gap.value())):
            q.setValue(f"measure/{k}", v)

    def _fill_orders(self, want=None):
        fs = self.rate.currentData() or 48000
        cur = want or self.order.currentData() or 16
        self.order.blockSignals(True)
        self.order.clear()
        for o in ORDERS:
            self.order.addItem(f"2^{o}−1 = {(1 << o) - 1:,} samples ({mls.period_seconds(o, fs):.2f} s)", o)
        self.order.setCurrentIndex(max(self.order.findData(cur), 0))
        self.order.blockSignals(False)

    def _method_changed(self, *_):
        sweep = self.method.currentData() == "sweep"
        for w in (self.lab_order, self.order):
            w.setVisible(not sweep)
        for w in (self.lab_swlen, self.sw_len, self.lab_swrange, self.sw_f1, self.sw_to, self.sw_f2, self.lab_swgap,
                  self.sw_gap):
            w.setVisible(sweep)
        self.sw_f2.setMaximum(0.5 * (self.rate.currentData() or 48000))

    def settings(self, order=None, averages=None, method=None) -> capture.CaptureSettings:
        return capture.CaptureSettings(
            method=method or self.method.currentData(), sweep_s=float(self.sw_len.value()),
            sweep_f1=float(self.sw_f1.value()), sweep_f2=float(min(self.sw_f2.value(), 0.5 * self.rate.currentData())),
            sweep_gap_s=float(self.sw_gap.value()),
            fs=int(self.rate.currentData()), order=int(order or self.order.currentData()),
            averages=int(averages or self.averages.value()), level_dbfs=float(self.level.value()),
            out_device=self.out_dev.currentData(), in_device=self.in_dev.currentData(),
            out_channel=self.out_ch.value(), in_channel=self.in_ch.value(),
            ref_channel=self.ref_ch.value() if self.ref_on.isChecked() else None)

    def _update_timing(self, *_):
        if self.sender() is self.rate:
            self._fill_orders()
        s = self.settings()
        if s.method == "sweep":
            self.sw_f2.setMaximum(0.5 * s.fs)
            self.timing.setText(f"Takes {capture.duration_s(s):.1f} s. Each sweep is followed by {s.sweep_gap_s:.1f} s of "
                                "silence: the room must decay within it. Distortion is measured separately (harmonics "
                                f"2-5); averaging {s.averages}× lowers the noise by {10 * np.log10(s.averages):.1f} dB.")
            return
        per = mls.period_seconds(s.order, s.fs)
        self.timing.setText(f"Takes {capture.duration_s(s):.1f} s. Each period is {per:.2f} s: the response must die "
                            f"away within it (room decay included), and averaging {s.averages}× lowers the noise by "
                            f"{10 * np.log10(s.averages):.1f} dB.")

    # ------------------------------------------------------------------ running
    def _busy(self, on):
        for w in (self.out_dev, self.in_dev, self.out_ch, self.in_ch, self.ref_on, self.ref_ch, self.rate, self.order,
                  self.averages, self.level, self.b_check, self.b_measure, self.name_edit):
            w.setEnabled(not on)
        if not on:
            self.ref_ch.setEnabled(self.ref_on.isChecked())
        self.b_cancel.setText("Stop" if on else "Cancel")
        self.bar.setVisible(on)

    def _start(self, s):
        self._error("")
        self._busy(True)
        self.bar.setValue(0)
        self._worker = _CaptureWorker(s, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.done.connect(self._on_done)
        self._worker.start()

    def _check_level(self):
        self._checking = True
        self._start(self.settings(order=min(15, self.order.currentData()), averages=1, method="mls"))

    def _measure(self):
        self._checking = False
        self._save()
        self._start(self.settings())

    def _on_progress(self, frac, text):
        self.bar.setValue(int(frac * 1000))
        self.status.setText(text)

    def _on_done(self, result, err):
        self._busy(False)
        self._worker = None
        if result is None:
            self._error(err)
            return
        pk = result.meta.get("peak_dbfs", -120.0)
        self.meter.setValue(int(np.clip(pk + 60, 0, 60) * 10))
        clipped = result.meta.get("clipped")
        col = theme.current()
        note = ("clipping! lower the level or the gain" if clipped else
                "good" if -20 <= pk <= -3 else ("low: raise the level or the gain" if pk < -20 else "close to clipping"))
        self.meter_lab.setText(f"input peak {pk:.1f} dBFS · {note}")
        self.meter_lab.setStyleSheet(f"color:{col.error if clipped else (col.ok if -20 <= pk <= -3 else col.warn)}")
        if self._checking:
            self.status.setText("Level checked. Adjust the level or gain if needed, then press Measure.")
            return
        if clipped:
            self._error("The input clipped, so the result would be distorted. Lower the level or the input gain and "
                        "measure again.")
            return
        from . import audio_prefs as ap
        cal = ap.spl_cal(self.in_dev.currentData(Qt.ToolTipRole) or "", self.in_ch.value())
        if cal:                                   # this input is SPL-calibrated: the measurement reads in dB SPL
            result.meta["spl_k"] = cal["k"]
            result.meta["spl_cal"] = {"ref_db": cal["ref_db"], "date": cal["date"]}
        self.result = result
        self.name = self.name_edit.text().strip() or self.name
        self.accept()

    def _cancel(self):
        if self._worker is not None:
            self._worker.abort()
            return
        self.reject()

    def _error(self, text):
        self.status.setText(f'<span style="color:{theme.current().error}">{text}</span>' if text else "")

    def closeEvent(self, e):
        if self._worker is not None:
            self._worker.abort()
            self._worker.wait(3000)
        super().closeEvent(e)
