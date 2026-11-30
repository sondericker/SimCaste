"""Per-driver drive & crossover controls. Edits update the project's DriveSpec and
re-evaluate instantly (no FEM solve)."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QVBoxLayout, QWidget)

FILTERS = [("None", None), ("Butterworth 1st", ("bw", 1)), ("Butterworth 2nd", ("bw", 2)),
           ("Butterworth 3rd", ("bw", 3)), ("Butterworth 4th", ("bw", 4)), ("Linkwitz-Riley 2nd", ("lr", 2)),
           ("Linkwitz-Riley 4th", ("lr", 4)), ("Linkwitz-Riley 8th", ("lr", 8))]


def _spin(lo, hi, val, suffix, dec=2, step=0.5):
    s = QDoubleSpinBox()
    s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setValue(val); s.setSuffix(suffix)
    s.setKeyboardTracking(False)
    return s


class _DriverDrive(QFrame):
    changed = Signal()

    def __init__(self, inst):
        super().__init__()
        self.inst = inst
        d = inst.drive
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 8)
        title = QLabel(f"<b>{inst.label}</b>")
        v.addWidget(title)
        form = QFormLayout()
        form.setHorizontalSpacing(10)
        self.enabled = QCheckBox("Enabled"); self.enabled.setChecked(d.enabled)
        self.volt = _spin(0.01, 400, d.voltage, " V rms", 2, 0.5)
        self.gain = _spin(-60, 30, d.gain_db, " dB", 1, 0.5)
        self.pol = QCheckBox("Invert polarity"); self.pol.setChecked(d.polarity < 0)
        self.delay = _spin(0, 100, d.delay_s * 1e3, " ms", 3, 0.1)
        form.addRow(self.enabled)
        form.addRow("Voltage", self.volt)
        form.addRow("Gain", self.gain)
        form.addRow("Delay", self.delay)
        form.addRow(self.pol)
        self.hp_type, self.hp_f = self._filter_row(form, "High-pass", d.hp, 30.0)
        self.lp_type, self.lp_f = self._filter_row(form, "Low-pass", d.lp, 80.0)
        v.addLayout(form)
        for w in (self.volt, self.gain, self.delay, self.hp_f, self.lp_f):
            w.valueChanged.connect(self._emit)
        from PySide6.QtWidgets import QSizePolicy
        for w in (self.volt, self.gain, self.delay, self.hp_type, self.hp_f, self.lp_type, self.lp_f):
            w.setMinimumWidth(44); w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        from ..explain import tag
        for w, k in ((self.enabled, "drive:enabled"), (self.volt, "drive:voltage"), (self.gain, "drive:gain"), (self.delay, "drive:delay"),
                     (self.pol, "drive:polarity"), (self.hp_type, "drive:hp"), (self.hp_f, "drive:hp"),
                     (self.lp_type, "drive:lp"), (self.lp_f, "drive:lp")):
            tag(w, k)
        for w in (self.enabled, self.pol):
            w.toggled.connect(self._emit)
        for w in (self.hp_type, self.lp_type):
            w.currentIndexChanged.connect(self._emit)

    def _filter_row(self, form, label, spec, default_f):
        row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0)
        combo = QComboBox()
        for txt, val in FILTERS:
            combo.addItem(txt, val)
        f = _spin(1, 40000, spec[2] if spec else default_f, " Hz", 0, 1)
        if spec:
            for i, (_, val) in enumerate(FILTERS):
                if val and val[0] == spec[0] and val[1] == spec[1]:
                    combo.setCurrentIndex(i)
        h.addWidget(combo, 1); h.addWidget(f)
        form.addRow(label, row)
        return combo, f

    def _emit(self, *_):
        d = self.inst.drive
        d.enabled = self.enabled.isChecked()
        d.voltage = self.volt.value()
        d.gain_db = self.gain.value()
        d.delay_s = self.delay.value() / 1e3
        d.polarity = -1 if self.pol.isChecked() else 1
        hp, lp = self.hp_type.currentData(), self.lp_type.currentData()
        d.hp = [hp[0], hp[1], self.hp_f.value()] if hp else None
        d.lp = [lp[0], lp[1], self.lp_f.value()] if lp else None
        self.changed.emit()


class DrivePanel(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)  # debounce spin-box edits
        self._timer.timeout.connect(self.changed)

    def set_document(self, doc):
        while self.v.count():
            w = self.v.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for inst in doc.project.drivers:
            w = _DriverDrive(inst)
            w.changed.connect(self._timer.start)
            self.v.addWidget(w)
        if not doc.project.drivers:
            lab = QLabel("No drivers in this project."); lab.setObjectName("dim")
            self.v.addWidget(lab)
