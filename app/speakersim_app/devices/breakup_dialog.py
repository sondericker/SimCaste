"""Calibrate a cone's break-up to a measured or datasheet curve of the bare driver (post/breakup_fit.py): pick the
curve, what it is and how it was measured, fit, compare physics-only and fitted, and keep the fit in the driver."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

from speakersim.post import breakup_fit as bf
from speakersim.post import measurement as ms

from .. import theme
from ..analysis import plotkit

SOURCES = {"datasheet": "The driver's datasheet", "measurement": "My own measurement"}


def describe(shape, geom=None) -> str:
    """One line on the driver page: physics only, or what the flex was calibrated to."""
    if shape.flex_source:
        who = "datasheet" if shape.flex_source == "datasheet" else "your measurement"
        return f"Calibrated to the {who}: {shape.flex_note}"
    onset = f", flexes from about {geom.flex_onset() / 1000:.1f} kHz" if geom is not None else ""
    return f"Physics only ({shape.material} cone{onset})"


class BreakupDialog(QDialog):
    def __init__(self, drv, geom, references, measurement=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Calibrate the break-up: {drv.manufacturer} {drv.model}".strip())
        self.resize(1050, 680)
        self.drv, self.geom = drv, geom
        self.refs = [r for r in (references or []) if r.get("kind") == "spl"]
        self.result = None
        self._job = None
        self._msg = ("", 0.0)
        self._pool = ThreadPoolExecutor(max_workers=1)
        root = QVBoxLayout(self)
        intro = QLabel("Above a few kHz a real cone bends, and how it bends depends on its material and build. "
                       "Fit the cone's flex model to a curve of the bare driver (not in a box with a plug or horn) "
                       "so the designers and the 3D run use it. The level of the curve doesn't matter, only its "
                       "shape over the band.")
        intro.setWordWrap(True)
        root.addWidget(intro)
        form = QFormLayout()
        self.curve = QComboBox()
        for k, r in enumerate(self.refs):
            self.curve.addItem(r["name"], k)
        self.curve.setToolTip("A measured or digitised SPL curve of this project")
        form.addRow("Curve", self.curve)
        self.source = QComboBox()
        for k, txt in SOURCES.items():
            self.source.addItem(txt, k)
        self.source.setToolTip("Where the curve came from (shown with the driver)")
        form.addRow("It is", self.source)
        self.setup = QComboBox()
        cur = ms.Setup.from_record(measurement) if measurement else None
        for k, s in ms.PRESETS.items():
            self.setup.addItem(s.name, s)
        if cur is not None and cur.to_record() not in [s.to_record() for s in ms.PRESETS.values()]:
            self.setup.addItem(f"The project's setup: {cur.name}", cur)
            self.setup.setCurrentIndex(self.setup.count() - 1)
        elif cur is not None:
            self.setup.setCurrentIndex([s.to_record() for s in ms.PRESETS.values()].index(cur.to_record()))
        self.setup.setToolTip("How the curve was measured (baffle, gate, smoothing)")
        form.addRow("Measured on", self.setup)
        band = QHBoxLayout()
        self.lo, self.hi = QDoubleSpinBox(), QDoubleSpinBox()
        for w in (self.lo, self.hi):
            w.setRange(50, 40000); w.setDecimals(0); w.setSuffix(" Hz")
            band.addWidget(w)
        self.lo.setToolTip("Start of the band the fit looks at")
        self.hi.setToolTip("End of the band the fit looks at")
        form.addRow("Band", band)
        self.sur = QCheckBox("Also fit the surround's own resonance")
        self.sur.setToolTip("Kept only if it clearly lowers the error")
        self.sur.setChecked(bool(geom.shape.sur_freq))
        form.addRow("", self.sur)
        root.addLayout(form)
        row = QHBoxLayout()
        self.fit_btn = QPushButton("Fit")
        self.fit_btn.setObjectName("primary")
        self.fit_btn.clicked.connect(self.run_fit)
        row.addWidget(self.fit_btn)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        root.addLayout(row)
        self.graph = plotkit.freq_plot("Bare driver: the curve, physics only and fitted", "Level", "dB SPL")
        root.addWidget(self.graph, 1)
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText("Use the fit")
        self.bb.button(QDialogButtonBox.Ok).setEnabled(False)
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        self.physics_btn = None
        if geom.shape.flex_source:
            self.physics_btn = self.bb.addButton("Back to physics only", QDialogButtonBox.ResetRole)
            self.physics_btn.clicked.connect(self._physics_only)
        root.addWidget(self.bb)
        self.reset = False
        self.curve.currentIndexChanged.connect(self._curve_changed)
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._check)
        self._curve_changed()
        self.fit_btn.setEnabled(bool(self.refs))
        if not self.refs:
            self.status.setText("Add the driver's SPL curve first: a graph's ⋯ menu ▸ Add a measured curve, or "
                                "Digitise a datasheet graph.")

    def _curve_changed(self, *_):
        if not self.refs:
            return
        lo, hi = bf.band_for(self.geom, self.refs[self.curve.currentData()])
        self.lo.setValue(lo)
        self.hi.setValue(hi)
        self.result = None
        self.bb.button(QDialogButtonBox.Ok).setEnabled(False)
        self._draw()

    def run_fit(self):
        if self._job is not None or not self.refs:
            return
        ref = self.refs[self.curve.currentData()]
        setup = self.setup.currentData()
        band = (self.lo.value(), self.hi.value())
        self.fit_btn.setEnabled(False)

        def prog(x, msg):
            self._msg = (msg, x)
        self._job = self._pool.submit(bf.fit, self.drv, self.geom, ref, setup, band, 12, prog,
                                      self.sur.isChecked())
        self._poll.start(150)

    def _check(self):
        if self._job is None:
            return
        if not self._job.done():
            msg, x = self._msg
            self.status.setText(f"{msg} {100 * x:.0f} %")
            return
        self._poll.stop()
        job, self._job = self._job, None
        self.fit_btn.setEnabled(True)
        try:
            self.result = job.result()
        except Exception as e:  # noqa: BLE001 - a failed fit never closes the dialog
            self.status.setText(f"The fit failed: {e}")
            return
        r = self.result
        c0 = self.geom.wave_speed()
        self.status.setText(
            f"Fitted: wave speed {r.wave_speed:.0f} m/s ({r.wave_speed / c0:.2f} × the {self.geom.shape.material} "
            f"estimate), damping {r.zeta:.2f}, rigid share {r.rigid:.2f}. Error {r.rms_db:.1f} dB RMS, physics only "
            f"{r.rms_db_before:.1f} dB. The curve sits {r.offset_db:+.1f} dB from the T/S level."
            + (f" Surround resonance {r.sur_freq / 1000:.2f} kHz (damping {r.sur_zeta:.2f}); without it "
               f"{r.rms_db_no_sur:.1f} dB." if r.sur_freq else
               " The surround's resonance didn't lower the error enough to keep." if self.sur.isChecked() else ""))
        self.bb.button(QDialogButtonBox.Ok).setEnabled(True)
        self._draw()

    def _draw(self):
        pi = self.graph.getPlotItem()
        pi.clear()
        t = theme.current()
        if not self.refs:
            return
        from speakersim.post.reference import curve
        ref = self.refs[self.curve.currentData()]
        f, y = curve(ref)
        pi.plot(f, y, pen=plotkit.pen(color=t.text, width=1.8, style="dashdot"), name=f"Curve: {ref['name']}")
        r = self.result
        if r is None:
            return
        d0 = np.median(r.ref_db - r.before_db)
        pi.plot(r.f, r.before_db + d0, pen=plotkit.pen(color=t.text_dim, width=2), name="Physics only")
        pi.plot(r.f, r.after_db + r.offset_db, pen=plotkit.pen(color=theme.BRAND_RED, width=2.4), name="Fitted")

    def _physics_only(self):
        self.reset = True
        self.result = None
        super().accept()

    def done(self, r):
        self._poll.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().done(r)
