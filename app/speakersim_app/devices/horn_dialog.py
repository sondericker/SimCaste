"""Horn / waveguide designer: a round horn on the baffle in front of a placed driver, drawn in section over the
driver, with its numbers (cut-off, coverage, where the mouth takes control) and an A/B preview (bare driver vs with
the horn, on an infinite baffle, on axis and off axis) from the axisymmetric solver.

The preview runs in a background thread; the dialog stays usable meanwhile."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QSplitter, QVBoxLayout, QWidget)

from speakersim.geometry import horn as hornmod

from .. import theme
from ..analysis import plotkit
from ..units import LENGTH
from .plug_dialog import driver_cone

PROFILE_TEXT = {"os": "Waveguide (oblate spheroid)", "exponential": "Exponential", "tractrix": "Tractrix",
                "conical": "Conical"}
PREVIEW_F = np.geomspace(300.0, 20000.0, 49)          # about 1/8 octave
CONE_TOP = 10000.0                                     # cone drivers: their break-up rules above here anyway
PREVIEW_ANGLES = (0.0, 30.0, 60.0)


def throat_of(drv, geom) -> float:
    """The radius the throat should match: the frame opening of a cone driver (the cone and surround fit inside),
    else the radiating area (a dome or a compression driver's exit)."""
    return float(geom.r_sur) + 0.001 if geom is not None else float(drv.piston_radius)   # clear of the surround


def preview(horn, geom, a, bare=None):
    """(freqs, H_bare, H_horn): far field at 1 m and PREVIEW_ANGLES on an infinite baffle. A cone driver is driven
    per unit force on the voice coil in its mass-controlled band, flexing as in the 3D run; a flat exit per unit
    acceleration (flat in the piston band, as a mass-controlled diaphragm). bare: H_bare from an earlier call (only the horn changes between previews)."""
    from speakersim.fem import axisym
    F = PREVIEW_F[PREVIEW_F <= CONE_TOP * 1.001] if geom is not None else PREVIEW_F
    if geom is not None:
        from speakersim.geometry.cone import flex_mass_factor
        drive = 2j * np.pi * F[:, None] * flex_mass_factor(geom.flex_record(), F)[:, None]
    else:                                    # a mass-controlled diaphragm: per unit acceleration, like the cone
        drive = 2j * np.pi * F[:, None]
    if bare is None:
        bare = axisym.sweep(axisym.horn_in_baffle(None, geom, flex=geom is not None, a=a), F,
                            angles_deg=PREVIEW_ANGLES).H[:, :, 0] / drive
    withh = axisym.sweep(axisym.horn_in_baffle(horn, geom, flex=geom is not None), F,
                         angles_deg=PREVIEW_ANGLES).H[:, :, 0] / drive
    return F, bare, withh


def readout_text(horn, units: str) -> str:
    s, lab, dec = LENGTH[units]
    L = lambda x: f"{x / s:.{dec + 1}f} {lab}"                           # noqa: E731
    k = lambda f: f"{f / 1000:.1f} kHz" if f >= 1000 else f"{f:.0f} Hz"   # noqa: E731
    lines = [f"<b>Depth:</b> {L(horn.depth)} from the baffle; outside diameter {L(2 * hornmod.outer_radius(horn))}.",
             f"<b>Coverage:</b> about {horn.coverage():.0f}° at the mouth."]
    fc = horn.cutoff()
    if fc > 0:
        lines.append(f"<b>Cut-off:</b> {k(fc)}: below it the horn stops loading the driver.")
    lines.append(f"<b>Mouth:</b> takes control of the directivity from about {k(horn.mouth_frequency())} up; "
                 "below that the sound spreads as from the bare driver.")
    return "<br>".join(lines)


class HornDialog(QDialog):
    """Edit (or add) the horn of one placed driver. result_record(): the horn record, or None = no horn."""

    def __init__(self, drv, inst, units: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Horn · {inst.label}")
        self.drv, self.inst, self.units = drv, inst, units
        self.geom = driver_cone(drv, inst) if drv.kind == "woofer" else None
        self.a = throat_of(drv, self.geom)
        self._removed = False
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job = None
        self._bare = None
        start = hornmod.from_record(inst.horn) if getattr(inst, "horn", None) else hornmod.starting_horn(self.a)
        self.horn = start

        root = QVBoxLayout(self)
        intro = QLabel("A horn or waveguide on the baffle shapes where the sound goes: it narrows the beam to its "
                       "coverage angle from where its mouth takes control, and loads the driver (more level for "
                       "the same drive). The 3D run uses it exactly as drawn here.")
        intro.setWordWrap(True); intro.setObjectName("dim")
        root.addWidget(intro)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 8, 0)
        form = QFormLayout(); form.setHorizontalSpacing(12)
        self.profile = QComboBox()
        for k in hornmod.PROFILES:
            self.profile.addItem(PROFILE_TEXT[k], k)
        s, lab, dec = LENGTH[units]
        self._scale = s

        def spin(v, lo, hi):
            sp = QDoubleSpinBox(); sp.setDecimals(dec + 1); sp.setSuffix(f" {lab}")
            sp.setRange(lo / s, hi / s); sp.setSingleStep(0.05 if units == "in" else 1.0)
            sp.setKeyboardTracking(False); sp.setValue(v / s)
            return sp
        self.throat = spin(2 * start.throat_radius, 0.004, 0.6)
        self.mouth = spin(2 * start.mouth_radius, 0.01, 1.5)
        self.length = spin(start.length, 0.005, 1.5)
        self.rim = spin(start.rim, 0.0, 0.1)
        self.round = spin(start.roundover, 0.0, 0.1)
        self.coverage = QDoubleSpinBox(); self.coverage.setRange(30, 150); self.coverage.setSuffix("°")
        self.coverage.setDecimals(0); self.coverage.setValue(90); self.coverage.setKeyboardTracking(False)
        form.addRow("Profile", self.profile)
        form.addRow("Throat diameter", self.throat)
        form.addRow("Mouth diameter", self.mouth)
        self.length_label = QLabel("Length")
        form.addRow(self.length_label, self.length)
        form.addRow("Flange around the mouth", self.rim)
        form.addRow("Mouth roundover", self.round)
        lv.addLayout(form)
        row = QHBoxLayout()
        auto = QPushButton("Start from a waveguide of")
        auto.setToolTip("An OS waveguide sized from this driver")
        auto.clicked.connect(self._auto)
        row.addWidget(auto, 1); row.addWidget(self.coverage)
        lv.addLayout(row)
        self.fit = QLabel(""); self.fit.setWordWrap(True)
        lv.addWidget(self.fit)
        self.readout = QLabel(""); self.readout.setWordWrap(True); self.readout.setTextFormat(Qt.RichText)
        lv.addWidget(self.readout)
        note = QLabel(f"The throat matches the driver's opening ({2 * self.a / s:.{dec + 1}f} {lab} across). "
                      + ("The cone flexes in the preview as in the 3D run." if self.geom is not None else
                         "The driver is a flat exit filling the throat (a dome or a compression driver)."))
        note.setWordWrap(True); note.setObjectName("dim")
        lv.addWidget(note)
        lv.addStretch(1)
        split.addWidget(left)

        right = QWidget(); rv = QVBoxLayout(right); rv.setContentsMargins(8, 0, 0, 0)
        t = theme.current()
        self.section = pg.PlotWidget(background=t.plot_bg)
        pi = self.section.getPlotItem()
        plotkit.style_plot(pi, "Section through the axis", f"Radius ({lab})", f"Along the axis ({lab})")
        pi.setAspectLocked(True)
        self.section.setMinimumHeight(240)
        rv.addWidget(self.section, 3)
        row = QHBoxLayout()
        self.run_btn = QPushButton("Preview the response")
        self.run_btn.setObjectName("primary")
        self.run_btn.setToolTip("Bare vs with the horn, flat baffle")
        self.run_btn.clicked.connect(self._run_preview)
        self.status = QLabel(""); self.status.setObjectName("dim")
        row.addWidget(self.run_btn); row.addWidget(self.status, 1)
        rv.addLayout(row)
        self.graph = plotkit.freq_plot("Bare driver vs with the horn (1 m, flat baffle)", "Level", "dB")
        self.graph.setMinimumHeight(220)
        rv.addWidget(self.graph, 3)
        split.addWidget(right)
        split.setSizes([380, 640])

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.remove_btn = bb.addButton("Remove the horn", QDialogButtonBox.DestructiveRole)
        self.remove_btn.setEnabled(bool(getattr(inst, "horn", None)))
        self.remove_btn.clicked.connect(self._remove)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

        self._load(start)
        self.profile.currentIndexChanged.connect(self._edited)
        for w in (self.throat, self.mouth, self.length, self.rim, self.round):
            w.valueChanged.connect(self._edited)
        from ..explain import tag
        for w in (intro, self.profile, self.throat, self.mouth, self.length, self.rim, self.round, self.run_btn,
                  self.graph):
            tag(w, "device:horn")
        self.resize(1080, 720)
        theme.keep_on_screen(self)

    # ---------------------------------------------------------------- values
    def _widgets(self):
        return (self.profile, self.throat, self.mouth, self.length, self.rim, self.round)

    def _load(self, h):
        for w in self._widgets():
            w.blockSignals(True)
        self.profile.setCurrentIndex(max(0, self.profile.findData(h.profile)))
        self.throat.setValue(2 * h.throat_radius / self._scale)
        self.mouth.setValue(2 * h.mouth_radius / self._scale)
        self.length.setValue(h.depth / self._scale)
        self.rim.setValue(h.rim / self._scale)
        self.round.setValue(h.roundover / self._scale)
        for w in self._widgets():
            w.blockSignals(False)
        self._edited()

    def _read(self):
        s = self._scale
        rim = self.rim.value() * s
        return hornmod.Horn(profile=self.profile.currentData(), throat_radius=0.5 * self.throat.value() * s,
                            mouth_radius=0.5 * self.mouth.value() * s, length=self.length.value() * s, rim=rim,
                            roundover=min(self.round.value() * s, rim))

    def _auto(self):
        self._load(hornmod.starting_horn(self.a, float(self.coverage.value())))

    def _edited(self, *_):
        t = theme.current()
        tractrix = self.profile.currentData() == "tractrix"
        self.length.setEnabled(not tractrix)
        self.length_label.setText("Length (set by the mouth)" if tractrix else "Length")
        try:
            h = self._read()
            h.check_values()
        except ValueError as e:
            self.fit.setText(f"⚠ {str(e)[0].upper() + str(e)[1:]}.")
            self.fit.setStyleSheet(f"color:{t.warn}")
            return
        self.horn = h
        if tractrix:
            self.length.blockSignals(True); self.length.setValue(h.depth / self._scale)
            self.length.blockSignals(False)
        probs = h.fit(self.a)
        if probs:
            self.fit.setText("⚠ " + " ".join(p[0].upper() + p[1:] + "." for p in probs))
            self.fit.setStyleSheet(f"color:{t.warn}")
        else:
            self.fit.setText("✓ The throat matches the driver.")
            self.fit.setStyleSheet(f"color:{t.ok}")
        self.readout.setText(readout_text(h, self.units))
        self._draw_section()
        if self._job is None and self.graph.getPlotItem().listDataItems():
            self.graph.getPlotItem().clear()
            self.status.setText("Changed: preview again to see the effect.")

    def _remove(self):
        self._removed = True
        self.accept()

    def result_record(self):
        return None if self._removed else self.horn.to_record()

    # ---------------------------------------------------------------- drawing
    def _draw_section(self):
        t = theme.current()
        s = self._scale
        pi = self.section.getPlotItem()
        pi.clear()
        h = self.horn
        R = hornmod.outer_radius(h)
        g = self.geom
        for sign in (-1, 1):
            if g is not None:
                front = np.array([q for n, p in g.segments() if n != "pole" for q in p])
                pi.plot(sign * front[:, 0] / s, front[:, 1] / s, pen=pg.mkPen(t.text, width=2))
            else:
                pi.plot([0, sign * self.a / s], [0, 0], pen=pg.mkPen(t.text, width=3))
            P = np.array(h.polygon())
            poly = np.vstack([P, P[:1]])
            pi.plot(sign * poly[:, 0] / s, poly[:, 1] / s, pen=pg.mkPen(theme.BRAND_RED, width=2),
                    fillLevel=None)
            fill = pg.FillBetweenItem(pg.PlotCurveItem(sign * P[:, 0] / s, P[:, 1] / s),
                                      pg.PlotCurveItem(sign * np.full(len(P), R) / s, P[:, 1] / s),
                                      brush=pg.mkBrush(theme.BRAND_DEEP))
            pi.addItem(fill)
        pi.plot([-1.3 * R / s, -R / s], [0, 0], pen=pg.mkPen(t.edge, width=3))      # the baffle
        pi.plot([R / s, 1.3 * R / s], [0, 0], pen=pg.mkPen(t.edge, width=3))
        pi.autoRange()

    # ---------------------------------------------------------------- preview
    def _run_preview(self):
        if self._job is not None:
            return
        self.run_btn.setEnabled(False)
        what = "the horn" if self._bare is not None else "the bare driver and with the horn"
        top = "10" if self.geom is not None else "20"
        self.status.setText(f"Solving… ({what}, 300 Hz to {top} kHz)")
        self._job = self._pool.submit(preview, self.horn, self.geom, self.a, self._bare)
        self._poll = QTimer(self); self._poll.timeout.connect(self._check); self._poll.start(150)

    def _check(self):
        if self._job is None or not self._job.done():
            return
        self._poll.stop()
        job, self._job = self._job, None
        self.run_btn.setEnabled(True)
        try:
            f, hb, hh = job.result()
            self._bare = hb
        except Exception as e:  # noqa: BLE001 - a failed preview never closes the dialog
            self.status.setText(f"The preview failed: {e}")
            return
        self.status.setText("Pink: with the horn. Grey: bare driver. Solid on axis, dashed 30°, dotted 60°.")
        pi = self.graph.getPlotItem()
        pi.clear()
        ref = np.abs(hb[0, 0])
        db = lambda x: 20 * np.log10(np.abs(x) / ref)            # noqa: E731 - dB re the bare driver at 300 Hz
        t = theme.current()
        for k, style in ((0, None), (1, "dash"), (2, "dot")):
            pi.plot(f, db(hb[:, k]), pen=plotkit.pen(color=t.text_dim, width=1.8, style=style),
                    name=f"bare {PREVIEW_ANGLES[k]:.0f}°")
            pi.plot(f, db(hh[:, k]), pen=plotkit.pen(color=theme.BRAND_RED, width=2.4, style=style),
                    name=f"with horn {PREVIEW_ANGLES[k]:.0f}°")

    def done(self, r):
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().done(r)
