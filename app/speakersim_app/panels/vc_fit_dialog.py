"""Fit a driver's voice coil (Le, L2, R2) to a measured impedance curve (drivers/vc_fit.py): open a ZMA file, fit,
compare the datasheet coil and the fitted one against the curve, and keep the fit in the driver."""
from __future__ import annotations

import os

from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout)

from speakersim.drivers import vc_fit as vf

from .. import theme
from ..analysis import plotkit


class VcFitDialog(QDialog):
    def __init__(self, drv, fitted: bool = False, parent=None, path: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"Fit the voice coil: {drv.manufacturer} {drv.model}".strip())
        self.resize(980, 640)
        self.drv = drv
        self.data = None            # (f, |Z|, name)
        self.result = None
        self.reset = False
        root = QVBoxLayout(self)
        intro = QLabel("A datasheet gives one inductance, measured at one frequency. A real voice coil's inductance "
                       "falls as frequency rises, so with that single value the impedance above about 1 kHz comes "
                       "out too high and the response droops too early. Fit the coil to the driver's measured "
                       "impedance (a ZMA file, often on the maker's or seller's product page) to fix that. The "
                       "fitted values are marked as fitted in the library.")
        intro.setWordWrap(True)
        root.addWidget(intro)
        form = QFormLayout()
        frow = QHBoxLayout()
        self.file_lbl = QLabel("No curve yet")
        self.file_lbl.setObjectName("dim")
        b = QPushButton("Open a ZMA file…")
        b.setAutoDefault(False)
        b.setToolTip("An impedance curve: lines of Hz, ohms, phase")
        b.clicked.connect(self._open)
        frow.addWidget(b)
        frow.addWidget(self.file_lbl, 1)
        form.addRow("Impedance curve", frow)
        band = QHBoxLayout()
        self.lo, self.hi = QDoubleSpinBox(), QDoubleSpinBox()
        for w in (self.lo, self.hi):
            w.setRange(20, 40000); w.setDecimals(0); w.setSuffix(" Hz"); w.setKeyboardTracking(False)
            w.valueChanged.connect(self._fit)
            band.addWidget(w)
        band.addStretch(1)
        self.lo.setToolTip("Start of the fit band (well above the resonance)")
        self.hi.setToolTip("End of the fit band")
        form.addRow("Fit band", band)
        root.addLayout(form)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.graph = plotkit.freq_plot("Impedance: the curve, the datasheet coil and the fitted coil", "Impedance", "Ω")
        root.addWidget(self.graph, 1)
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText("Use the fit")
        self.bb.button(QDialogButtonBox.Ok).setEnabled(False)
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        if fitted:
            rb = self.bb.addButton("Back to the datasheet coil", QDialogButtonBox.ResetRole)
            rb.clicked.connect(self._revert)
        root.addWidget(self.bb)
        if path:
            self.load(path)

    def _open(self):
        path, _ = QFileDialog.getOpenFileName(self, "Impedance curve", "",
                                              "Impedance (*.zma *.txt *.csv);;All files (*)")
        if path:
            self.load(path)

    def load(self, path: str):
        from speakersim.post import reference
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                f, z, _ph = reference.parse(fh.read())
        except (OSError, ValueError) as e:
            self.status.setText(f"Can't read that file: {e}")
            return
        name = os.path.splitext(os.path.basename(path))[0]
        self.data = (f, z, name)
        self.file_lbl.setText(f"{name}: {len(f)} points, {f[0]:.0f} Hz – {f[-1] / 1000:.1f} kHz")
        lo, hi = vf.default_band(self.drv, f)
        for w, v in ((self.lo, lo), (self.hi, hi)):
            w.blockSignals(True); w.setValue(v); w.blockSignals(False)
        self._fit()

    def _fit(self, *_):
        if self.data is None:
            return
        f, z, _name = self.data
        try:
            self.result = vf.fit(self.drv, f, z, (self.lo.value(), self.hi.value()))
        except ValueError as e:
            self.result = None
            self.status.setText(f"The fit failed: {e}")
        else:
            r, v = self.result, self.result.values()
            le0 = f"{self.drv.Le * 1e3:g} mH" if self.drv.Le else "none"
            self.status.setText(
                f"Fitted: Le {v['Le_mH']:g} mH, L2 {v['L2_mH']:g} mH, R2 {v['R2_ohm']:g} Ω. Impedance error "
                f"{r.rms_pct:.1f} % RMS over the band; the driver's current coil (Le {le0}) gives "
                f"{r.rms_pct_before:.0f} %.")
        self.bb.button(QDialogButtonBox.Ok).setEnabled(self.result is not None)
        self._draw()

    def _draw(self):
        pi = self.graph.getPlotItem()
        pi.clear()
        if self.data is None:
            return
        t = theme.current()
        f, z, name = self.data
        pi.plot(f, z, pen=plotkit.pen(color=t.text, width=1.8, style="dashdot"), name=f"Curve: {name}")
        r = self.result
        if r is None:
            return
        pi.plot(r.f, r.z_before, pen=plotkit.pen(color=t.text_dim, width=2), name="Current coil")
        pi.plot(r.f, r.z_after, pen=plotkit.pen(color=theme.BRAND_RED, width=2.4), name="Fitted coil")

    def curve_name(self) -> str:
        return self.data[2] if self.data else ""

    def _revert(self):
        self.reset = True
        self.result = None
        super().accept()
