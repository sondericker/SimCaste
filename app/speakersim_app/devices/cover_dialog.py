"""Slotted cover designer (slot loading): a spacer ring and a plate with openings on the baffle in front of a placed
driver. Shows the plate from the front and in section over the driver, the numbers that set its sound (open area and
compression, chamber volume, the chamber + openings resonance, the chamber's first mode) and an A/B preview (bare
driver vs with the cover, infinite baffle) from the axisymmetric solver: exact for a central hole and ring slots
without bridges, else rings with the same open area (labeled approximate; the 3D run uses the real shape).

The preview runs in a background thread; the dialog stays usable meanwhile."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget)

from speakersim.geometry import cover as cv

from speakersim.project.preflight import _units    # the engine's "N mm" in the user's units
from .. import theme
from .preview_plot import PreviewProgress
from speakersim.fem.axisym import Cancelled
from ..analysis import plotkit
from ..units import LENGTH
from .horn_dialog import CONE_TOP, PREVIEW_ANGLES, PREVIEW_F, throat_of
from .plug_dialog import driver_cone
from ..units import fmt_hz


def preview(cover, geom, a, bare=None, progress=None, cancel=None):
    """(freqs, H_bare, H_cover): far field at 1 m and PREVIEW_ANGLES on an infinite baffle, driven as the horn
    preview drives (per unit force on a cone in its mass-controlled band, per unit acceleration for a flat exit)."""
    from speakersim.fem import axisym
    F = PREVIEW_F[PREVIEW_F <= CONE_TOP * 1.001] if geom is not None else PREVIEW_F
    if geom is not None:
        from speakersim.geometry.cone import flex_mass_factor
        drive = 2j * np.pi * F[:, None] * flex_mass_factor(geom.flex_record(), F)[:, None]
    else:
        drive = 2j * np.pi * F[:, None]
    R = None if geom is not None else 1.1 * np.hypot(cover.outer_radius, cover.depth) + 0.02
    from .preview_plot import ticker
    tick = ticker([F] * (1 if bare is not None else 2), progress)
    if bare is None:
        bare = axisym.sweep(axisym.horn_in_baffle(None, geom, flex=geom is not None, a=a, R=R), F,
                            angles_deg=PREVIEW_ANGLES, tick=tick, cancel=cancel).H[:, :, 0] / drive
    hc = axisym.sweep(axisym.cover_in_baffle(cover, geom, flex=geom is not None, a=a, R=R), F,
                      angles_deg=PREVIEW_ANGLES, tick=tick, cancel=cancel).H[:, :, 0] / drive
    return F, bare, hc


def readout_text(c, a: float, units: str, extra_volume: float = 0.0) -> str:
    s, lab, dec = LENGTH[units]
    L = lambda x: f"{x / s:.{dec + 1}f} {lab}"                           # noqa: E731
    from ..units import fmt_hz as k
    if units == "in":
        A = lambda x: f"{x / 0.0254 ** 2:.1f} in²"                       # noqa: E731
        V = lambda x: f"{x / 0.0254 ** 3:.1f} in³"                       # noqa: E731
    else:
        A = lambda x: f"{x * 1e4:.1f} cm²"                               # noqa: E731
        V = lambda x: f"{x * 1e6:.0f} cm³"                               # noqa: E731
    return "<br>".join([
        f"<b>Open area:</b> {A(c.open_area())}: the driver's area is squeezed {c.compression(a):.1f} : 1 "
        "into the openings.",
        f"<b>Chamber:</b> {V(c.chamber_volume() + extra_volume)} (with the air in front of the cone); "
        f"the cover stands {L(c.depth)} off the baffle, {L(2 * c.outer_radius)} across.",
        f"<b>Resonance:</b> about {k(c.resonance(extra_volume))}: the chamber and the air in the openings lift "
        "the level around here, then the output rolls off above it.",
        f"<b>First chamber mode:</b> about {k(c.first_mode())}: a dip or ripple can appear from here up."])


def _polygon(P, edge, fill, z=0):
    """A filled polygon item for a plot (data coordinates)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPolygonF
    from PySide6.QtWidgets import QGraphicsPolygonItem
    item = QGraphicsPolygonItem(QPolygonF([QPointF(float(x), float(y)) for x, y in P]))
    pen = pg.mkPen(edge, width=1.5)
    pen.setCosmetic(True)
    item.setPen(pen)
    item.setBrush(pg.mkBrush(fill))
    item.setZValue(z)
    return item


class CoverDialog(QDialog, PreviewProgress):
    """Edit (or add) the slotted cover of one placed driver. result_record(): the record, or None = no cover."""

    def __init__(self, drv, inst, units: str, parent=None, references=None, measurement=None):
        super().__init__(parent)
        self.setWindowTitle(f"Slotted cover · {inst.label}")
        self.drv, self.inst, self.units = drv, inst, units
        self.geom = driver_cone(drv, inst) if drv.kind == "woofer" else None
        self.a = throat_of(drv, self.geom)            # the chamber should clear the moving part
        self.a_rad = float(drv.piston_radius)
        self._removed = False
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job = None
        self._bare = None
        start = cv.from_record(inst.cover) if getattr(inst, "cover", None) else cv.starting_cover(self.a_rad, chamber_radius=self.a)
        self.cover = start
        self._extra = self._cone_air()

        root = QVBoxLayout(self)
        intro = QLabel("A slotted cover puts a plate a little in front of the driver: the sound leaves through "
                       "its openings. The shallow chamber and the air in the openings form a resonance that lifts "
                       "the level below it and rolls the top off above it (slot loading). The 3D run uses the "
                       "cover exactly as drawn here.")
        intro.setWordWrap(True); intro.setObjectName("dim")
        root.addWidget(intro)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 8, 0)
        form = QFormLayout(); form.setHorizontalSpacing(12)
        self.pattern = QComboBox()
        for key in cv.PATTERNS:
            self.pattern.addItem(cv.PATTERN_NAMES[key], key)
        s, lab, dec = LENGTH[units]
        self._scale = s

        def spin(lo, hi):
            sp = QDoubleSpinBox(); sp.setDecimals(dec + 1); sp.setSuffix(f" {lab}")
            sp.setRange(lo / s, hi / s); sp.setSingleStep(0.05 if units == "in" else 0.5)
            sp.setKeyboardTracking(False)
            return sp
        self.depth = spin(0.0005, 0.1)
        self.depth.setToolTip("Gap from the baffle to the back of the plate")
        self.chamber = spin(0.006, 1.2)
        self.plate = spin(0.0005, 0.08)
        self.plate.setToolTip("Plate thickness: the length of the openings")
        self.rim = spin(0.001, 0.15)
        self.slot = spin(0.0005, 0.2)
        self.count = QSpinBox(); self.count.setRange(1, cv.MAX_COUNT); self.count.setKeyboardTracking(False)
        self.open = spin(0.001, 1.2)
        self.open.setToolTip("The openings stay inside this circle")
        self.inner = spin(0.0, 1.0)
        self.bridges = QSpinBox(); self.bridges.setRange(0, 12); self.bridges.setKeyboardTracking(False)
        self.bridges.setToolTip("Spokes that hold the rings in place")
        self.turn = QDoubleSpinBox(); self.turn.setRange(-180, 180); self.turn.setDecimals(0)
        self.turn.setSuffix("°"); self.turn.setKeyboardTracking(False)
        self.turn.setToolTip("Turns the pattern about the driver's axis")
        form.addRow("Pattern", self.pattern)
        form.addRow("Chamber depth", self.depth)
        form.addRow("Chamber diameter", self.chamber)
        form.addRow("Plate thickness", self.plate)
        form.addRow("Ring width (outside the chamber)", self.rim)
        self.slot_label = QLabel("Slot width")
        form.addRow(self.slot_label, self.slot)
        self.count_label = QLabel("Number of slots")
        form.addRow(self.count_label, self.count)
        self.open_label = QLabel("Open diameter")
        form.addRow(self.open_label, self.open)
        form.addRow("Slots start at diameter", self.inner)
        form.addRow("Bridges", self.bridges)
        form.addRow("Turn", self.turn)
        self.form = form
        lv.addLayout(form)
        row = QHBoxLayout()
        auto = QPushButton("Start from a cover squeezing")
        auto.setToolTip("Size the openings for this compression ratio")
        auto.clicked.connect(self._auto)
        self.ratio = QDoubleSpinBox(); self.ratio.setRange(1.2, 12.0); self.ratio.setDecimals(1)
        self.ratio.setSingleStep(0.5); self.ratio.setValue(3.0); self.ratio.setPrefix(""); self.ratio.setSuffix(" : 1")
        self.ratio.setKeyboardTracking(False)
        row.addWidget(auto, 1); row.addWidget(self.ratio)
        lv.addLayout(row)
        self.fit = QLabel(""); self.fit.setWordWrap(True)
        lv.addWidget(self.fit)
        self.readout = QLabel(""); self.readout.setWordWrap(True); self.readout.setTextFormat(Qt.RichText)
        lv.addWidget(self.readout)
        note = QLabel(f"The chamber should clear the driver's moving part ({2 * self.a / s:.{dec + 1}f} {lab} "
                      "across). " + ("Cone breakup is in the preview as in the 3D run." if self.geom is not None
                                     else "The driver is a flat piston in the preview."))
        note.setWordWrap(True); note.setObjectName("dim")
        lv.addWidget(note)
        lv.addStretch(1)
        split.addWidget(left)

        right = QWidget(); rv = QVBoxLayout(right); rv.setContentsMargins(8, 0, 0, 0)
        t = theme.current()
        views = QHBoxLayout()
        self.front = pg.PlotWidget(background=t.plot_bg)
        plotkit.style_plot(self.front.getPlotItem(), "From the front", f"({lab})", f"({lab})")
        self.front.getPlotItem().setAspectLocked(True)
        self.section = pg.PlotWidget(background=t.plot_bg)
        plotkit.style_plot(self.section.getPlotItem(), "Section through the axis", f"Radius ({lab})",
                           f"Along the axis ({lab})")
        self.section.getPlotItem().setAspectLocked(True)
        for w in (self.front, self.section):
            w.setMinimumHeight(240)
            views.addWidget(w, 1)
        rv.addLayout(views, 3)
        row = QHBoxLayout()
        self.run_btn = QPushButton("Preview the response")
        self.run_btn.setObjectName("primary")
        self.run_btn.setToolTip("Bare vs with the cover, flat baffle")
        self._run_tip = self.run_btn.toolTip()
        self.run_btn.clicked.connect(self._preview_clicked)
        self.status = QLabel(""); self.status.setObjectName("dim"); self.status.setWordWrap(True)
        row.addWidget(self.run_btn); row.addStretch(1)
        from .export_part import export_buttons
        self.stl_btn, self.step_btn = export_buttons("The cover", self._export_stl, self._export_step)
        row.addWidget(self.stl_btn); row.addWidget(self.step_btn)
        rv.addLayout(row)
        rv.addWidget(self.status)
        self.graph = plotkit.freq_plot("Bare driver vs with the cover", "Level", "dB")
        self.graph.setMinimumHeight(220)
        from .preview_plot import PreviewView
        self.pview = PreviewView(self.graph, drv, references, self, measurement, units)
        rv.addLayout(self.pview.row)
        rv.addWidget(self.graph, 3)
        split.addWidget(right)
        split.setSizes([400, 680])

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.remove_btn = bb.addButton("Remove the cover", QDialogButtonBox.DestructiveRole)
        self.remove_btn.setEnabled(bool(getattr(inst, "cover", None)))
        self.remove_btn.clicked.connect(self._remove)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

        self._load(start)
        self.pattern.currentIndexChanged.connect(self._pattern_changed)
        for w in self._widgets()[1:]:
            w.valueChanged.connect(self._edited)
        from ..explain import tag
        for w in (intro, self.run_btn, self.graph, self.front, self.section) + self._widgets():
            tag(w, "device:cover")
        self.resize(1120, 740)
        theme.keep_on_screen(self)

    # ---------------------------------------------------------------- values
    def _widgets(self):
        return (self.pattern, self.depth, self.chamber, self.plate, self.rim, self.slot, self.count, self.open,
                self.inner, self.bridges, self.turn)

    def _cone_air(self) -> float:
        """Air between the cone and the frame plane inside the chamber (m^3): part of the chamber's spring."""
        g = self.geom
        if g is None:
            return 0.0
        r = np.linspace(0, g.r_sur, 200)
        z = np.array([g.z_front(x) for x in r])
        dr = r[1] - r[0]
        return float(np.sum(2 * np.pi * r * np.clip(-z, 0, None)) * dr)

    def _show_rows(self):
        p = self.pattern.currentData()
        center = p == "center"
        for w, on in ((self.slot, not center), (self.count, not center), (self.inner, p == "radial"),
                      (self.bridges, p == "annular"), (self.turn, p in ("parallel", "radial", "annular"))):
            self.form.setRowVisible(w, on)
        self.open_label.setText("Hole diameter" if center else "Open diameter")
        self.count_label.setText("Number of rings" if p == "annular" else "Number of slots")

    def _load(self, c):
        for w in self._widgets():
            w.blockSignals(True)
        s = self._scale
        self.pattern.setCurrentIndex(max(0, self.pattern.findData(c.pattern)))
        self.depth.setValue(c.chamber_depth / s)
        self.chamber.setValue(2 * c.chamber_radius / s)
        self.plate.setValue(c.plate / s)
        self.rim.setValue(c.rim / s)
        self.slot.setValue(c.slot_width / s)
        self.count.setValue(c.count)
        self.open.setValue(2 * c.open_radius / s)
        self.inner.setValue(2 * c.inner_radius / s)
        self.bridges.setValue(c.bridges)
        self.turn.setValue(c.rotation)
        for w in self._widgets():
            w.blockSignals(False)
        self._edited()

    def _read(self) -> cv.Cover:
        s = self._scale
        return cv.Cover(pattern=self.pattern.currentData(), chamber_depth=self.depth.value() * s,
                        chamber_radius=0.5 * self.chamber.value() * s, plate=self.plate.value() * s,
                        rim=self.rim.value() * s, slot_width=self.slot.value() * s, count=self.count.value(),
                        open_radius=0.5 * self.open.value() * s, inner_radius=0.5 * self.inner.value() * s,
                        bridges=self.bridges.value(), rotation=float(self.turn.value()))

    def _auto(self):
        c = cv.starting_cover(self.a_rad, self.pattern.currentData(), float(self.ratio.value()), chamber_radius=self.a)
        c.rotation = float(self.turn.value())
        self._load(c)

    def _pattern_changed(self, *_):
        """A new pattern starts sized for the same compression as the current cover."""
        self.ratio.setValue(round(self.cover.compression(self.a_rad) * 2) / 2)    # the cover before the switch
        self._auto()

    def _edited(self, *_):
        t = theme.current()
        self._show_rows()
        try:
            c = self._read()
            c.check_values()
        except ValueError as e:
            self.fit.setText(f"⚠ {_units(str(e)[0].upper() + str(e)[1:], self.units)}.")
            self.fit.setStyleSheet(f"color:{t.warn}")
            return
        self.cover = c
        probs = c.fit(self.a_rad if self.geom is None else self.geom.r_cone, cv.cone_protrusion(self.geom))
        if probs:
            self.fit.setText("⚠ " + " ".join(p[0].upper() + p[1:] + "." for p in (_units(q, self.units) for q in probs)))
            self.fit.setStyleSheet(f"color:{t.warn}")
        else:
            self.fit.setText("✓ The cover clears the driver.")
            self.fit.setStyleSheet(f"color:{t.ok}")
        self.readout.setText(readout_text(c, self.a_rad, self.units, self._extra))
        self._draw()
        if self._job is None and self.graph.getPlotItem().listDataItems():
            self.pview.clear()
            self.status.setText("Changed: preview again to see the effect.")

    def _export_stl(self):
        self._export("stl")

    def _export_step(self):
        self._export("step")

    def _export(self, kind):
        from .export_part import export_file
        cover = self.cover
        export_file(self, kind, "the slotted cover", "slotted_cover",
                    lambda k, p: (cv.write_stl if k == "stl" else cv.write_step)(cover, p),
                    self.status, "millimeters, baffle side at z = 0, axis +Z")

    def _remove(self):
        self._removed = True
        self.accept()

    def result_record(self):
        return None if self._removed else self.cover.to_record()

    # ---------------------------------------------------------------- drawing
    def _draw(self):
        t = theme.current()
        s = self._scale
        c = self.cover
        th = np.linspace(0, 2 * np.pi, 145)
        pi = self.front.getPlotItem()
        pi.clear()
        Ro = c.outer_radius
        pi.addItem(_polygon(np.c_[Ro * np.cos(th), Ro * np.sin(th)] / s, theme.BRAND_RED, theme.BRAND_DEEP))
        rot = np.radians(c.rotation)
        Rm = np.array([[np.cos(rot), -np.sin(rot)], [np.sin(rot), np.cos(rot)]])
        polys = [np.asarray(q, float) @ Rm.T / s for q in c.openings_2d(96).to_polygons()]
        for P in polys:              # outer contours as holes (background), inner ones (islands) back on top
            area2 = np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])
            pi.addItem(_polygon(P, t.text, t.plot_bg if area2 > 0 else theme.BRAND_DEEP, z=1 if area2 > 0 else 2))
        pi.plot(c.chamber_radius * np.cos(th) / s, c.chamber_radius * np.sin(th) / s,
                pen=pg.mkPen(t.text_dim, width=1, style=Qt.DashLine))
        pi.autoRange()

        ps = self.section.getPlotItem()
        ps.clear()
        g = self.geom
        for sign in (-1, 1):
            if g is not None:
                front = np.array([q for n, p in g.segments() if n != "pole" for q in p])
                ps.plot(sign * front[:, 0] / s, front[:, 1] / s, pen=pg.mkPen(t.text, width=2))
            else:
                ps.plot([0, sign * self.a_rad / s], [0, 0], pen=pg.mkPen(t.text, width=3))
            for poly in c.rz_polygons(under=0.0):
                P = np.asarray(poly, float)
                ps.addItem(_polygon(np.c_[sign * P[:, 0], P[:, 1]] / s, theme.BRAND_RED, theme.BRAND_DEEP))
        ps.plot([-1.3 * Ro / s, -Ro / s], [0, 0], pen=pg.mkPen(t.edge, width=3))      # the baffle
        ps.plot([Ro / s, 1.3 * Ro / s], [0, 0], pen=pg.mkPen(t.edge, width=3))
        ps.autoRange()

    # ---------------------------------------------------------------- preview
    def _run_preview(self):
        if self._job is not None:
            return
        self._start_progress()
        what = "the cover" if self._bare is not None else "the bare driver and with the cover"
        top = "10" if self.geom is not None else "20"
        self.status.setText(f"Solving… ({what}, 300 Hz to {top} kHz)")
        self._solving_text = self.status.text()
        self._job = self._pool.submit(preview, self.cover, self.geom, self.a_rad, self._bare, **self._progress_kw())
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
            f, hb, hc = job.result()
            self._bare = hb
        except Cancelled:
            self.status.setText("Stopped. Press Preview again when you're ready.")
            return
        except Exception as e:  # noqa: BLE001 - a failed preview never closes the dialog
            self.status.setText(f"The preview failed: {e}")
            return
        t = theme.current()
        approx = "" if self.cover.exact_axisym else (
            "Approximate: the openings as rings with the same open area (the 3D run uses the real shape). ")
        if self.cover.pattern == "annular" and self.cover.bridges:
            approx = "The bridges are left out of this quick preview. "
        curves = []
        for k, style in ((0, None), (1, "dash"), (2, "dot")):
            curves.append((hb[:, k], hb[:, k], f"bare {PREVIEW_ANGLES[k]:.0f}°", t.text_dim, 1.8, style, True,
                           PREVIEW_ANGLES[k]))
            curves.append((hc[:, k], hb[:, k], f"with cover {PREVIEW_ANGLES[k]:.0f}°", theme.BRAND_RED, 2.4, style,
                           False, PREVIEW_ANGLES[k]))
        self.pview.set_curves(f, curves)
        self.pview.describe(self.status, approx, "Pink: with the cover. Gray: bare driver. Solid on axis, "
                            "dashed 30°, dotted 60°.")

    def done(self, r):
        self._stop_preview()
        self._pool.shutdown(wait=False, cancel_futures=True)
        self.pview.shutdown()
        super().done(r)
