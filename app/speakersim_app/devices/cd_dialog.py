"""Compression driver designer (geometry/cd_design.py): the diaphragm, compression chamber, phase plug slots and exit
bore in the user's units, the motor values, a section through the axis, and a preview in an endless plane-wave tube
(SPL at 1 mW with the ideal lumped curve, and the impedance). Saving solves the diaphragm-to-throat two-port into a
library entry marked as a simulated design."""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGroupBox, QLabel,
                               QLineEdit, QPushButton, QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QHBoxLayout,
                               QWidget)
from speakersim.drivers.compression import REAR_FILL_NAMES
from ..explain import tag

from speakersim.constants import P_REF
from speakersim.fem.axisym import Cancelled
from speakersim.geometry import cd_design as cd

from speakersim.project.preflight import _units    # the engine's "N mm" in the user's units
from .. import theme
from ..analysis import plotkit
from ..units import LENGTH
from .preview_plot import PreviewProgress

PREVIEW_F = np.geomspace(400, 20000, 56)
# the designer's starting motor: example design values for a 1.75 in diaphragm (inputs, not a product's data)
MOTOR = {"Re_ohm": 6.0, "Le_mH": 0.05, "Bl_Tm": 12.0, "Mms_g": 1.2, "Fs_Hz": 700.0, "Qms": 4.0,
         "rear_chamber_cm3": 15.0, "nominal_impedance_ohm": 8.0}
MOTOR_FIELDS = (("Re_ohm", "Re", "Ω", 0.5, 64, 2), ("Le_mH", "Le", "mH", 0.0, 2, 3), ("Bl_Tm", "Bl", "T·m", 1, 40, 2),
                ("Mms_g", "Moving mass", "g", 0.1, 20, 2), ("Fs_Hz", "Fs", "Hz", 100, 3000, 0),
                ("Qms", "Qms", "", 0.3, 30, 2), ("rear_chamber_cm3", "Rear chamber", "cm³", 0, 500, 1),
                ("nominal_impedance_ohm", "Nominal Z", "Ω", 1, 32, 0))


def run(design: cd.CDDesign, motor: dict, progress=None, cancel=None):
    """(result into the endless tube, two-port record, motor-driven curves at 1 mW into the nominal impedance)."""
    from speakersim.drivers.library import record_to_driver
    from .preview_plot import ticker
    tick = ticker([PREVIEW_F, PREVIEW_F], progress)
    tp, res = cd.twoport(design, PREVIEW_F, tick=tick, cancel=cancel, with_result=True)
    drv = record_to_driver(cd.driver_record(design, motor, tp, "preview")).complete()
    V = math.sqrt(1e-3 * (drv.nominal_impedance or drv.Re))
    out = cd.with_motor(drv, res, V)
    ideal = cd.ideal(design, PREVIEW_F, cd.throat_ratio(design)) * np.abs(out["velocity"])
    out["ideal_spl"] = 20 * np.log10(ideal / P_REF)
    # peak excursion at 1 W into the nominal impedance (the preview runs at 1 mW: the motor is linear)
    V1 = math.sqrt(1.0 * (drv.nominal_impedance or drv.Re))
    out["x_peak_1w"] = np.abs(out["excursion"]) * V1 / V * math.sqrt(2)
    return res, tp, out


class CDDialog(QDialog, PreviewProgress):
    """Design (or edit) a compression driver. saved: the library record after Save, else None."""

    def __init__(self, units: str, parent=None, record: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("Compression driver designer")
        self.units = units
        self.saved = None
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job = None
        self._done = None              # (design, motor, tp, out) of the last finished preview
        rec = record or {}
        design = cd.CDDesign.from_record(rec["cd_design"]) if rec.get("cd_design") else cd.CDDesign()
        motor = {k: rec.get(k, v) for k, v in MOTOR.items()}

        root = QVBoxLayout(self)
        intro = QLabel("A compression driver squeezes the air from a large diaphragm through a thin chamber into a "
                       "small throat, and its phase plug's slots lead the air out so it arrives together. Design the "
                       "chamber and plug here; they are solved in 2D (with the losses in the narrow gaps) into a "
                       "library entry you can put on any horn. It is a simulated design, not a product.")
        intro.setWordWrap(True); intro.setObjectName("dim")
        root.addWidget(intro)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 8, 0)
        s, lab, dec = LENGTH[units]
        self._scale = s

        def spin(v, lo, hi, extra=1):
            sp = QDoubleSpinBox(); sp.setDecimals(dec + extra); sp.setSuffix(f" {lab}")
            sp.setRange(lo / s, hi / s); sp.setSingleStep(0.05 if units == "in" else 1.0)
            sp.setKeyboardTracking(False); sp.setValue(v / s)
            return sp
        geo = QGroupBox("Diaphragm, chamber and plug"); gf = QFormLayout(geo)
        self.name = QLineEdit(rec.get("model", "My compression driver"))
        gf.addRow("Name", self.name)
        self.diam = spin(2 * design.radius, 0.01, 0.2)
        self.dome = spin(design.dome_height, 0.0, cd.DOME_MAX * 0.1, 2)
        self.dome.setToolTip("Dome rise at the center; 0 = a flat diaphragm")
        self.depth = spin(design.depth, 0.0001, 0.005, 3)
        self.depth.setSingleStep(0.002 if units == "in" else 0.05)
        self.depth.setToolTip("Air gap between the diaphragm and the plug")
        self.ratio = QDoubleSpinBox(); self.ratio.setRange(1.5, 40); self.ratio.setDecimals(1)
        self.ratio.setKeyboardTracking(False); self.ratio.setValue(design.ratio); self.ratio.setSuffix(" : 1")
        self.ratio.setToolTip("Diaphragm area over the slots' entrance area")
        self.slots = QSpinBox(); self.slots.setRange(0, len(cd.MODE_ZEROS)); self.slots.setValue(design.slots)
        self.slots.setKeyboardTracking(False)
        self.slots.setToolTip("Ring slots at Smith's radii; 0 = one central exit")
        self.plug = spin(design.plug_length, 0.002, 0.08)
        self.throat = spin(2 * design.throat_radius, 0.005, 0.1)
        self.bore = spin(design.tube_length, 0.003, 0.1)
        self.bore.setToolTip("Exit bore to the throat; at least its radius")
        for txt, w in (("Diaphragm diameter", self.diam), ("Dome height", self.dome), ("Chamber depth", self.depth), ("Compression ratio", self.ratio),
                       ("Ring slots", self.slots), ("Plug length", self.plug), ("Throat diameter", self.throat),
                       ("Exit bore", self.bore)):
            gf.addRow(txt, w)
        lv.addWidget(geo)
        mot = QGroupBox("Motor (your design values)"); mf = QFormLayout(mot)
        self.motor = {}
        for key, txt, unit, lo, hi, d in MOTOR_FIELDS:
            sp = QDoubleSpinBox(); sp.setRange(lo, hi); sp.setDecimals(d); sp.setKeyboardTracking(False)
            if unit:
                sp.setSuffix(f" {unit}")
            sp.setValue(float(motor[key]))
            self.motor[key] = sp
            mf.addRow(txt, sp)
        self.fill = QComboBox()
        for k, txt in REAR_FILL_NAMES.items():
            self.fill.addItem(txt, k)
        self.fill.setCurrentIndex(max(0, self.fill.findData(rec.get("rear_fill") or "none")))
        self.fill.setToolTip("Damping in the rear chamber (estimated effect)")
        mf.addRow("Rear chamber fill", self.fill)
        tag(self.fill, "device:cd_rear_fill")
        lv.addWidget(mot)
        self.readout = QLabel(""); self.readout.setWordWrap(True); self.readout.setTextFormat(Qt.RichText)
        lv.addWidget(self.readout)
        lv.addStretch(1)
        split.addWidget(left)

        right = QWidget(); rv = QVBoxLayout(right); rv.setContentsMargins(8, 0, 0, 0)
        t = theme.current()
        self.section = pg.PlotWidget(background=t.plot_bg)
        pi = self.section.getPlotItem()
        plotkit.style_plot(pi, "Section through the axis", f"Radius ({lab})", f"Along the axis ({lab})")
        pi.setAspectLocked(True)
        self.section.setMinimumHeight(200)
        rv.addWidget(self.section, 2)
        row = QHBoxLayout()
        self.run_btn = QPushButton(self.RUN_TEXT)
        self.run_btn.setObjectName("primary")
        self.run_btn.setToolTip("Solve the chamber and plug into a plane-wave tube")
        self._run_tip = self.run_btn.toolTip()
        self.run_btn.clicked.connect(self._preview_clicked)
        row.addWidget(self.run_btn); row.addStretch(1)
        rv.addLayout(row)
        self.status = QLabel(""); self.status.setObjectName("dim"); self.status.setWordWrap(True)
        rv.addWidget(self.status)
        self.graph = plotkit.freq_plot("In an endless plane-wave tube at 1 mW", "Level", "dB SPL")
        self.zgraph = plotkit.freq_plot("Impedance", "Impedance", "Ω")
        self.xgraph = plotkit.freq_plot("Excursion at 1 W", "Peak excursion", LENGTH[self.units][1])
        for g in (self.graph, self.zgraph, self.xgraph):
            g.setMinimumHeight(150)
        tag(self.xgraph, "device:cd_excursion")
        rv.addWidget(self.graph, 3)
        low = QTabWidget()
        low.addTab(self.zgraph, "Impedance")
        low.addTab(self.xgraph, "Excursion")
        rv.addWidget(low, 2)
        split.addWidget(right)
        split.setSizes([380, 680])

        self.bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Save).setText("Save to my library")
        self.bb.button(QDialogButtonBox.Save).setEnabled(False)
        self.bb.accepted.connect(self._save)
        self.bb.rejected.connect(self.reject)
        root.addWidget(self.bb)

        for w in (self.diam, self.dome, self.depth, self.ratio, self.plug, self.throat, self.bore, *self.motor.values()):
            w.valueChanged.connect(self._edited)
        self.slots.valueChanged.connect(self._edited)
        self.fill.currentIndexChanged.connect(self._edited)
        for w in (intro, self.diam, self.dome, self.depth, self.ratio, self.slots, self.plug, self.throat, self.bore,
                  self.run_btn, self.graph, self.zgraph):
            tag(w, "device:compression_driver")
        self._edited()
        self.resize(1120, 780)
        theme.keep_on_screen(self)

    # ---------------------------------------------------------------- values
    def design(self) -> cd.CDDesign:
        s = self._scale
        return cd.CDDesign(radius=self.diam.value() * s / 2, depth=self.depth.value() * s, ratio=self.ratio.value(),
                           slots=self.slots.value(), plug_length=self.plug.value() * s,
                           throat_radius=self.throat.value() * s / 2, tube_length=self.bore.value() * s,
                           dome_height=self.dome.value() * s)

    def motor_record(self) -> dict:
        out = {k: w.value() for k, w in self.motor.items()}
        fill = self.fill.currentData()
        if fill and fill != "none":
            out["rear_fill"] = fill
        return out

    def _edited(self, *_):
        t = theme.current()
        top = cd.DOME_MAX * self.diam.value() / 2          # the highest dome for this diameter (display units)
        if abs(self.dome.maximum() - top) > 1e-12:
            self.dome.blockSignals(True)
            self.dome.setMaximum(top)
            self.dome.blockSignals(False)
        d = self.design()
        try:
            d.check()
            ok = True
        except ValueError as e:
            ok = False
            self.readout.setText(f"<span style='color:{t.error}'>{_units(str(e), self.units)}</span>")
        self.run_btn.setEnabled(ok or self._job is not None)
        if ok:
            s, lab, dec = LENGTH[self.units]
            if d.slots:
                r, w = d.radii(), d.widths()
                slots = ", ".join(f"{ri / s:.{dec}f}" for ri in r)
                rule = "Smith for this dome" if d.sphere() else "Smith"
                sl = (f"Slots at {slots} {lab} ({rule}: {', '.join(f'{x:.3f}' for x in r / d.radius)} of the radius), "
                      f"{', '.join(f'{wi / s:.{dec + 2}f}' for wi in w)} {lab} wide")
                if float(np.min(w)) < 2e-4:
                    sl += (f" <span style='color:{t.warn}'>(a slot under {2e-4 / s:.{dec + 2}f} {lab} is too fine to "
                           "build, and beyond what the slit model covers: fewer slots or a lower ratio)</span>")
            else:
                sl = f"One central exit, {2 * d.central_radius() / s:.{dec + 1}f} {lab} across"
            self.readout.setText(
                f"{sl}.<br>Chamber volume {d.volume() * 1e6:.2f} cm³ · knee (ideal) {d.knee() / 1000:.1f} kHz · first chamber mode "
                f"{d.mode_frequency(1) / 1000:.1f} kHz · throat compression {d.area / (math.pi * d.throat_radius ** 2):.1f}"
                f" : 1.")
        self._draw_section(d if ok else None)
        if self._done is not None and (self._done[0] != d or self._done[1] != self.motor_record()):
            self.bb.button(QDialogButtonBox.Save).setEnabled(False)
            if self._job is None:
                self.status.setText("Changed since the preview: preview again to save.")

    def _draw_section(self, d):
        t = theme.current()
        s = self._scale
        pi = self.section.getPlotItem()
        pi.clear()
        if d is None:
            return
        from .cover_dialog import _polygon
        lay = d.layout()
        z2, z3 = lay["z2"], lay["z3"]
        plug = np.array(lay["plug"])                            # the underside, rim -> axis
        rp = max(float(plug[0, 0]) * 1.08, d.throat_radius * 1.3)
        body = np.vstack([plug, [(0.0, z2), (rp, z2), (rp, plug[0, 1])]])
        dia = np.array(lay["diaphragm"])
        for sign in (-1, 1):
            pi.addItem(_polygon(np.c_[sign * body[:, 0], body[:, 1]] / s, theme.BRAND_DEEP, theme.BRAND_RED))
            bore = np.array([(d.throat_radius, z2), (rp, z2), (rp, z3), (d.throat_radius, z3)])
            pi.addItem(_polygon(np.c_[sign * bore[:, 0], bore[:, 1]] / s, theme.BRAND_DEEP, theme.BRAND_RED))
            for c in lay["channels"]:
                q = np.array([p for p, _nm in c])
                pi.addItem(_polygon(np.c_[sign * q[:, 0], q[:, 1]] / s, t.plot_bg, t.plot_bg, 1))
            pi.plot(sign * dia[:, 0] / s, dia[:, 1] / s, pen=pg.mkPen(theme.BRAND_RED, width=3))   # the diaphragm
        pi.setRange(xRange=(-1.15 * rp / s, 1.15 * rp / s), yRange=(-0.1 * z3 / s, 1.1 * z3 / s), padding=0)

    # ---------------------------------------------------------------- preview
    def _run_preview(self):
        if self._job is not None:
            return
        d, m = self.design(), self.motor_record()
        self._start_progress()
        self.status.setText("Solving the chamber, slots and bore (two loads, 400 Hz to 20 kHz)…")
        self._solving_text = self.status.text()
        self._pending = (d, m)
        self._job = self._pool.submit(run, d, m, **self._progress_kw())
        self._poll = QTimer(self); self._poll.timeout.connect(self._check); self._poll.start(150)

    def _check(self):
        if self._job is None:
            return
        if not self._job.done():
            self._show_progress()
            return
        self._poll.stop()
        job, self._job = self._job, None
        self._end_progress()
        try:
            res, tp, out = job.result()
        except Cancelled:
            self.status.setText("Stopped. Press Preview again when you're ready.")
            return
        except Exception as e:  # noqa: BLE001 - a failed preview never closes the dialog
            self.status.setText(f"The preview failed: {e}")
            return
        d, m = self._pending
        self._done = (d, m, tp, out)
        t = theme.current()
        pi = self.graph.getPlotItem(); pi.clear()
        pi.plot(PREVIEW_F, out["ideal_spl"], pen=plotkit.pen(color=t.text_dim, width=1.8, style="dash"),
                name="Ideal: chamber into the throat, no modes or losses")
        pi.plot(PREVIEW_F, out["spl"], pen=plotkit.pen(color=theme.BRAND_RED, width=2.4), name="This design")
        zi = self.zgraph.getPlotItem(); zi.clear()
        zi.plot(PREVIEW_F, np.abs(out["impedance"]), pen=plotkit.pen(color=theme.BRAND_RED, width=2.2), name="|Z|")
        xi = self.xgraph.getPlotItem(); xi.clear()
        s, lab, dec = LENGTH[self.units]
        xi.plot(PREVIEW_F, out["x_peak_1w"] / s, pen=plotkit.pen(color=theme.BRAND_RED, width=2.2),
                name="Peak excursion, 1 W")
        xi.plot(PREVIEW_F[[0, -1]], [d.depth / s] * 2, pen=plotkit.pen(color=t.text_dim, width=1.6, style="dash"),
                name="Chamber depth (the diaphragm hits the plug)")
        xmax = float(out["x_peak_1w"].max())
        # the power at which the peak excursion reaches half the chamber depth (excursion goes as sqrt(P))
        p_half = (0.5 * d.depth / xmax) ** 2 if xmax > 0 else float("inf")
        band = (PREVIEW_F > 1000) & (PREVIEW_F < 0.8 * d.mode_frequency(1))
        lvl = float(np.median(out["spl"][band])) if band.any() else float(np.median(out["spl"]))
        dev = out["spl"] - out["ideal_spl"]
        self.status.setText(
            f"PWT sensitivity about {lvl:.0f} dB at 1 mW. Largest dip below the ideal "
            f"{-dev.min():.1f} dB at {PREVIEW_F[np.argmin(dev)] / 1000:.1f} kHz. Peak excursion at 1 W "
            f"up to {xmax / s:.{dec + 2}f} {lab} (at {PREVIEW_F[int(np.argmax(out['x_peak_1w']))]:.0f} Hz); it reaches half the "
            f"chamber depth at about {p_half:.0f} W. Saving keeps this solved design.")
        self.bb.button(QDialogButtonBox.Save).setEnabled(self.design() == d and self.motor_record() == m)

    def _save(self):
        if self._done is None:
            return
        d, m, tp, _out = self._done
        from speakersim.drivers.library import record_to_driver
        rec = cd.driver_record(d, m, tp, self.name.text().strip() or "My compression driver")
        try:
            record_to_driver(rec).complete()
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"Can't save: {e}")
            return
        self.saved = rec
        self.accept()

    def done(self, r):
        self._stop_preview()
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().done(r)
