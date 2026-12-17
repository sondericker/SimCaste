"""Calibrate a cone's break-up to a measured or datasheet curve of the bare driver (post/breakup_fit.py): pick the
curve, what it is and how it was measured, fit, compare physics-only and fitted, and keep the fit in the driver."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from speakersim.post import breakup_fit as bf
from speakersim.post import measurement as ms

from .. import theme
from ..analysis import plotkit

def _base(name: str) -> str:
    """A curve's name without its angle: curves of one measurement set share it."""
    import re
    return re.sub(r"@\s*\d+|(?<![\d.])\d{1,3}\s*(?:deg|°)", "", name, flags=re.I).strip(" _-·").lower()


SOURCES = {"datasheet": "The driver's datasheet", "measurement": "My own measurement"}


def describe(shape, geom=None) -> str:
    """One line on the driver page: physics only, or what the flex was calibrated to."""
    if shape.flex_source:
        who = "datasheet" if shape.flex_source == "datasheet" else "your measurement"
        return f"Calibrated to the {who}: {shape.flex_note}"
    onset = f", breakup from about {geom.flex_onset() / 1000:.1f} kHz" if geom is not None else ""
    return f"Physics only ({shape.material} cone{onset})"


class BreakupDialog(QDialog):
    def __init__(self, drv, geom, references, measurement=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Calibrate the break-up: {drv.manufacturer} {drv.model}".strip())
        self.resize(1050, 680)
        self.drv, self.geom = drv, geom
        self.refs = [dict(r) for r in (references or []) if r.get("kind") == "spl"]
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
        self.curves = QTableWidget(len(self.refs), 2)
        self.curves.setHorizontalHeaderLabels(["Curve", "Off axis"])
        self.curves.verticalHeader().hide()
        self.curves.setSelectionMode(QAbstractItemView.NoSelection)
        self.curves.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.curves.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.curves.setToolTip("Tick the curves to fit: one set at several angles")
        first = _base(self.refs[0]["name"]) if self.refs else ""
        self.angles = []
        for k, r in enumerate(self.refs):
            it = QTableWidgetItem(r["name"])
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            on = k == 0 or (_base(r["name"]) == first and bool(r.get("angle")))
            it.setCheckState(Qt.Checked if on else Qt.Unchecked)
            self.curves.setItem(k, 0, it)
            sp = QDoubleSpinBox(); sp.setRange(0, 90); sp.setDecimals(0); sp.setSingleStep(5); sp.setSuffix("°")
            sp.setValue(float(r.get("angle") or 0.0)); sp.setFrame(False)
            sp.setToolTip("How far off axis the curve was measured")
            sp.valueChanged.connect(self._curve_changed)
            self.curves.setCellWidget(k, 1, sp)
            self.angles.append(sp)
        self.curves.setMaximumHeight(min(170, 34 + 30 * max(1, len(self.refs))))
        self.curves.itemChanged.connect(self._curve_changed)
        form.addRow("Curves", self.curves)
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
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._check)
        self._curve_changed()
        self.fit_btn.setEnabled(bool(self.refs))
        if not self.refs:
            self.status.setText("Add the driver's SPL curve first: a graph's ⋯ menu ▸ Add a measured curve, or "
                                "Digitize a datasheet graph.")

    def selected(self) -> list:
        """The ticked curves, each with its angle from the table."""
        out = []
        for k, r in enumerate(self.refs):
            if self.curves.item(k, 0).checkState() == Qt.Checked:
                out.append({**r, "angle": self.angles[k].value()})
        return out

    def curve_name(self) -> str:
        sel = self.selected()
        names = {_base(r["name"]) for r in sel}
        return sel[0]["name"] if len(sel) == 1 or len(names) > 1 else sel[0]["name"].split("@")[0].strip()

    def _curve_changed(self, *_):
        if not self.refs:
            return
        sel = self.selected()
        self.fit_btn.setEnabled(bool(sel)) if hasattr(self, "fit_btn") else None
        if not sel:
            self.result = None
            self._draw()
            return
        lo, hi = bf.band_for(self.geom, sel[0])
        self.lo.setValue(lo)
        self.hi.setValue(hi)
        self.result = None
        self.bb.button(QDialogButtonBox.Ok).setEnabled(False)
        self._draw()

    def run_fit(self):
        if self._job is not None or not self.selected():
            return
        ref = self.selected()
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
               " The surround's resonance didn't lower the error enough to keep." if self.sur.isChecked() else "")
            + ("<br>Per curve: " + " · ".join(f"{c['angle']:g}° {c['rms_db']:.1f} dB" for c in r.curves)
               if len(r.curves) > 1 else ""))
        self.bb.button(QDialogButtonBox.Ok).setEnabled(True)
        self._draw()

    def _draw(self):
        pi = self.graph.getPlotItem()
        pi.clear()
        t = theme.current()
        if not self.refs:
            return
        from speakersim.post.reference import curve
        sel = self.selected()
        for k, ref in enumerate(sel):
            f, y = curve(ref)
            pi.plot(f, y, pen=plotkit.pen(color=t.text, width=1.8 if k == 0 else 1.2, style="dashdot"),
                    name=("Curves" if len(sel) > 1 else f"Curve: {ref['name']}") if k == 0 else None)
        r = self.result
        if r is None:
            return
        d0 = np.median(np.concatenate([c["ref_db"] - c["before_db"] for c in r.curves]))
        for k, c in enumerate(r.curves):
            pi.plot(r.f, c["before_db"] + d0, pen=plotkit.pen(color=t.text_dim, width=2 if k == 0 else 1.3),
                    name="Physics only" if k == 0 else None)
        for k, c in enumerate(r.curves):
            pi.plot(r.f, c["after_db"] + r.offset_db,
                    pen=plotkit.pen(color=theme.BRAND_RED, width=2.4 if k == 0 else 1.6), name="Fitted" if k == 0 else None)

    def _physics_only(self):
        self.reset = True
        self.result = None
        super().accept()

    def done(self, r):
        self._poll.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().done(r)
