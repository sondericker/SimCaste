"""Horn / waveguide designer: a round horn or a rectangular waveguide on the baffle in front of a placed driver,
drawn in section over the driver, with its numbers (cut-off, coverage, where the mouth takes control) and an A/B
preview (bare driver vs with the horn, on an infinite baffle, on axis and off axis) from the axisymmetric solver.
A rectangular waveguide is previewed plane by plane as the round waveguide with that plane's profile (approximate;
the 3D run uses the real shape).

The preview runs in a background thread; the dialog stays usable meanwhile."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QSplitter, QVBoxLayout, QWidget)

from speakersim.geometry import horn as hornmod

from speakersim.project.preflight import _units    # the engine's "N mm" in the user's units
from .. import theme
from .preview_plot import PreviewProgress
from speakersim.fem.axisym import Cancelled
from ..analysis import plotkit
from ..units import LENGTH
from .plug_dialog import driver_cone
from ..units import fmt_hz

PROFILE_TEXT = {"os": "Waveguide (oblate spheroid)", "exponential": "Exponential", "tractrix": "Tractrix",
                "conical": "Conical", "rosse": "R-OSSE (rolled-back mouth)", "freeform": "Your own profile (CSV)"}
ROSSE_ROWS = (("a", "Coverage half-angle", "°", 5.0, 85.0, 1), ("a0", "Throat angle", "°", 0.0, 60.0, 1),
              ("k", "Throat expansion k", "", 0.1, 10.0, 2), ("r", "Apex radius r", "", 0.01, 3.0, 2),
              ("m", "Apex shift m", "", 0.0, 1.0, 2), ("b", "Bending b", "", 0.0, 2.0, 2),
              ("q", "Throat shape q", "", 0.5, 20.0, 2))
PREVIEW_F = np.geomspace(300.0, 20000.0, 49)          # about 1/8 octave
CONE_TOP = 10000.0                                     # cone drivers: their break-up rules above here anyway
PREVIEW_ANGLES = (0.0, 30.0, 60.0)


def throat_of(drv, geom) -> float:
    """The radius the throat should match: the frame opening of a cone driver (the cone and surround fit inside),
    else the radiating area (a dome or a compression driver's exit)."""
    return float(geom.r_sur) + 0.001 if geom is not None else float(drv.piston_radius)   # clear of the surround


DEFAULT_SHELL = 0.004            # wall of a new horn-shaped body (m)


def _fill_polygon(pi, P, sign=1):
    """A closed outline (n, 2) filled in the brand's deep color with a pink edge (a horn-shaped body's half)."""
    from PySide6.QtGui import QPainterPath, QPolygonF
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QGraphicsPathItem
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(float(x), float(y)) for x, y in P]))
    path.closeSubpath()
    item = QGraphicsPathItem(path)
    item.setBrush(pg.mkBrush(theme.BRAND_DEEP))
    pen = pg.mkPen(theme.BRAND_RED, width=2)
    pen.setCosmetic(True)
    item.setPen(pen)
    pi.addItem(item)


def plane_horns(horn):
    """A rectangular waveguide's two planes as round OS waveguides with the same throat, depth and flange:
    (horizontal = across the width, vertical)."""
    w, h = (float(v) for v in horn.half_widths(horn.length))
    return tuple(hornmod.Horn(profile="os", throat_radius=horn.throat_radius, mouth_radius=m, length=horn.length,
                              rim=horn.rim, shell=horn.shell) for m in (w, h))


def preview(horn, geom, a, bare=None, f_min=None, progress=None, cancel=None):
    """(freqs, H_bare, H_horn): far field at 1 m and PREVIEW_ANGLES on an infinite baffle. A cone driver is driven
    per unit force on the voice coil in its mass-controlled band, flexing as in the 3D run; a flat exit per unit
    acceleration (flat in the piston band, as a mass-controlled diaphragm). bare: H_bare from an earlier call (only the horn changes between previews)."""
    from speakersim.fem import axisym
    F = PREVIEW_F[PREVIEW_F <= CONE_TOP * 1.001] if geom is not None else PREVIEW_F
    if f_min is not None and f_min < F[0]:     # a mid horn: start below the band's lower edge
        F = np.geomspace(f_min, F[-1], int(round(len(F) * np.log(F[-1] / f_min) / np.log(F[-1] / F[0]))))
    if geom is not None:
        from speakersim.geometry.cone import flex_mass_factor
        drive = 2j * np.pi * F[:, None] * flex_mass_factor(geom.flex_record(), F)[:, None]
    else:                                    # a mass-controlled diaphragm: per unit acceleration, like the cone
        drive = 2j * np.pi * F[:, None]
    from .preview_plot import ticker
    n = (2 if hornmod.is_rect(horn) else 1) + (1 if bare is None else 0)
    tick = ticker([F] * n, progress)
    if bare is None:
        bare = axisym.sweep(axisym.horn_in_baffle(None, geom, flex=geom is not None, a=a), F,
                            angles_deg=PREVIEW_ANGLES, tick=tick, cancel=cancel).H[:, :, 0] / drive

    def one(h):
        return axisym.sweep(axisym.horn_in_baffle(h, geom, flex=geom is not None), F,
                            angles_deg=PREVIEW_ANGLES, tick=tick, cancel=cancel).H[:, :, 0] / drive
    if hornmod.is_rect(horn):                # (n, angles, 2): horizontal plane, vertical plane
        return F, bare, np.stack([one(h) for h in plane_horns(horn)], -1)
    return F, bare, one(horn)


def readout_text(horn, units: str) -> str:
    s, lab, dec = LENGTH[units]
    L = lambda x: f"{x / s:.{dec + 1}f} {lab}"                           # noqa: E731
    from ..units import fmt_hz as k
    if hornmod.is_rect(horn):
        X, Y = horn.outer
        ch, cv = horn.coverage()
        fh, fv = horn.mouth_frequency()
        which = "across" if abs(horn.rotation) < 45 else "up and down"
        return "<br>".join([
            f"<b>Depth:</b> {L(horn.depth)} from the baffle; outside {L(2 * X)} × {L(2 * Y)}.",
            f"<b>Coverage:</b> about {ch:.0f}° × {cv:.0f}° (width × height; the width runs {which})."
            + (f" <b>{horn.cells_w} × {horn.cells_h} cells</b> of about {ch / horn.cells_w:.0f}° × "
               f"{cv / horn.cells_h:.0f}° each, vanes {L(horn.vane)} thick from {L(horn.vane_start)}."
               if horn.multicell else ""),
            f"<b>Mouth:</b> controls the width's directivity from about {k(fh)} and the height's from about {k(fv)} "
            "up; below that the sound spreads as from the bare driver."])
    lines = [f"<b>Depth:</b> {L(horn.depth)} from the baffle; outside diameter {L(2 * hornmod.outer_radius(horn))}.",
             f"<b>Coverage:</b> about {horn.coverage():.0f}° at the mouth."]
    fc = horn.cutoff()
    if fc > 0:
        lines.append(f"<b>Cut-off:</b> {k(fc)}: below it the horn stops loading the driver.")
    lines.append(f"<b>Mouth:</b> holds about {horn.coverage():.0f}° from about {k(hornmod.pattern_frequency(horn))} up "
                 f"(Keele's rule) and starts to narrow the beam from about {k(horn.mouth_frequency())}; lower down "
                 "the sound spreads as from the bare driver.")
    return "<br>".join(lines)


class HornDialog(QDialog, PreviewProgress):
    """Edit (or add) the horn of one placed driver. result_record(): the horn record, or None = no horn."""

    def __init__(self, drv, inst, units: str, parent=None, f_low: float = None, references=None,
                 measurement=None, family: str | None = None):
        super().__init__(parent)
        # family: "horn" (exponential, tractrix, conical, own profile) or "waveguide" (oblate spheroid, R-OSSE,
        # rectangular, own profile); None = every profile
        self.family = family
        self.setWindowTitle(f"{ {'slotted': 'Slotted horn'}.get(family, (family or 'horn').capitalize())} · "
                            f"{inst.label}")
        self.drv, self.inst, self.units = drv, inst, units
        self.geom = driver_cone(drv, inst) if drv.kind == "woofer" else None
        self.a = throat_of(drv, self.geom)
        self._removed = False
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job = None
        self._bare = None
        start = hornmod.from_record(inst.horn) if getattr(inst, "horn", None) else hornmod.starting_horn(self.a)
        if family == "slotted" and not getattr(inst, "horn", None):   # a pro mid horn: rectangular, plug inside
            start = hornmod.starting_rect_horn(self.a)
        elif family == "horn" and not getattr(inst, "horn", None):
            import dataclasses
            start = dataclasses.replace(start, profile="exponential")
        if not getattr(inst, "horn", None) and not getattr(start, "shell", 0):
            import dataclasses
            start = dataclasses.replace(start, shell=DEFAULT_SHELL)   # a new horn: horn-shaped, printable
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
        self.shape = QComboBox()
        self.shape.addItem("Round", "round")
        self.shape.addItem("Rectangular (own width and height angles)", "rect")
        self.profile = QComboBox()
        keep = {"horn": ("exponential", "tractrix", "conical", "freeform"),
                "slotted": ("exponential", "tractrix", "conical", "freeform"),
                "waveguide": ("os", "rosse", "freeform")}.get(family, hornmod.PROFILES)
        for k in hornmod.PROFILES:
            if k in keep:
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
        self.mouth_w = spin(0.2, 0.01, 1.5)
        self.mouth_h = spin(0.1, 0.01, 1.5)
        self.square = QDoubleSpinBox(); self.square.setRange(2.0, 20.0); self.square.setDecimals(1)
        self.square.setSingleStep(0.5); self.square.setKeyboardTracking(False)
        self.square.setToolTip("2 = oval mouth, 6 = rounded rectangle, 20 = sharp corners")
        self.turn = QComboBox()
        self.turn.addItem("Width runs across (side to side)", 0.0)
        self.turn.addItem("Width runs up and down", 90.0)
        from PySide6.QtWidgets import QSpinBox
        self.cells_w = QSpinBox(); self.cells_w.setRange(1, hornmod.MAX_CELLS); self.cells_w.setSuffix(" across")
        self.cells_h = QSpinBox(); self.cells_h.setRange(1, hornmod.MAX_CELLS); self.cells_h.setSuffix(" up")
        for sb in (self.cells_w, self.cells_h):
            sb.setKeyboardTracking(False)
            sb.setToolTip("Vanes split the mouth into cells; 1 x 1 = no vanes")
        self.cells_row = QWidget(); cr = QHBoxLayout(self.cells_row); cr.setContentsMargins(0, 0, 0, 0)
        cr.addWidget(self.cells_w); cr.addWidget(QLabel("×")); cr.addWidget(self.cells_h)
        self.vane = spin(0.003, 0.0005, 0.02)
        self.vane_start = spin(0.0, 0.0, 1.0)
        self.length = spin(start.length, 0.005, 1.5)
        self.rim = spin(start.rim, 0.0, 0.1)
        self.round = spin(start.roundover, 0.0, 0.1)
        self.body = QComboBox()
        self.body.addItem("Horn-shaped (the outside follows the flare)", "shell")
        self.body.addItem("Block (solid, flat sides)", "block")
        self.body.setToolTip("Shape of the horn's outside")
        self.shell = spin(DEFAULT_SHELL, hornmod.SHELL_RANGE[0], hornmod.SHELL_RANGE[1])
        self.shell.setToolTip("Wall thickness, square to the flare")
        self.coverage = QDoubleSpinBox(); self.coverage.setRange(30, 150); self.coverage.setSuffix("°")
        self.coverage.setDecimals(0); self.coverage.setValue(90); self.coverage.setKeyboardTracking(False)
        self.coverage_v = QDoubleSpinBox(); self.coverage_v.setRange(20, 150); self.coverage_v.setSuffix("°")
        self.coverage_v.setDecimals(0); self.coverage_v.setValue(50); self.coverage_v.setKeyboardTracking(False)
        self.coverage_v.setToolTip("Coverage across the height")
        self.coverage.setToolTip("Coverage across the width (or the whole horn, round)")
        form.addRow("Shape", self.shape)
        form.addRow("Profile", self.profile)
        form.addRow("Throat diameter", self.throat)
        form.addRow("Mouth diameter", self.mouth)
        form.addRow("Mouth width", self.mouth_w)
        form.addRow("Mouth height", self.mouth_h)
        form.addRow("Corner squareness", self.square)
        form.addRow("Orientation", self.turn)
        form.addRow("Cells", self.cells_row)
        form.addRow("Vane thickness", self.vane)
        form.addRow("Vanes start at (from the baffle)", self.vane_start)
        self.length_label = QLabel("Length")
        form.addRow(self.length_label, self.length)
        form.addRow("Flange around the mouth", self.rim)
        form.addRow("Mouth roundover", self.round)
        form.addRow("Body", self.body)
        form.addRow("Wall thickness", self.shell)
        # R-OSSE: the paper's shape parameters (R = half the mouth diameter, r0 = half the throat diameter)
        self.rosse_box = QWidget(); rg = QFormLayout(self.rosse_box); rg.setContentsMargins(0, 0, 0, 0)
        self.rosse_spins = {}
        for key, text, suffix, lo, hi, d in ROSSE_ROWS:
            sp = QDoubleSpinBox(); sp.setRange(lo, hi); sp.setDecimals(d); sp.setSuffix(suffix)
            sp.setSingleStep(1.0 if suffix else 0.05); sp.setKeyboardTracking(False)
            sp.setValue(hornmod.ROSSE_DEFAULTS[key])
            rg.addRow(text, sp)
            self.rosse_spins[key] = sp
        form.addRow(self.rosse_box)
        # free-form: a profile from CAD
        self.ff_box = QWidget(); fr = QHBoxLayout(self.ff_box); fr.setContentsMargins(0, 0, 0, 0)
        self.ff_load = QPushButton("Load profile CSV…")
        self.ff_load.setToolTip("Rows of axial distance, radius (throat first)")
        self.ff_load.clicked.connect(self._load_csv)
        self.ff_units = QComboBox(); self.ff_units.addItem("mm", 1e-3); self.ff_units.addItem("in", 0.0254)
        self.ff_units.setToolTip("Units of the numbers in the file")
        self.ff_save = QPushButton("Save as CSV…")
        self.ff_save.setToolTip("Write this profile as a CSV (mm)")
        self.ff_save.clicked.connect(self._save_csv)
        fr.addWidget(self.ff_load, 1); fr.addWidget(self.ff_units); fr.addWidget(self.ff_save)
        form.addRow(self.ff_box)
        self._points = list(start.points) if getattr(start, "points", None) else None
        self.form = form
        lv.addLayout(form)
        row = QHBoxLayout()
        auto = QPushButton("Start from a waveguide of")
        auto.setToolTip("An OS waveguide sized from this driver")
        auto.clicked.connect(self._auto)
        self.by = QLabel("×")
        row.addWidget(auto, 1); row.addWidget(self.coverage); row.addWidget(self.by); row.addWidget(self.coverage_v)
        lv.addLayout(row)
        # cone-loaded mid horns: a template sized for the band's lower edge
        self.mid_row = QWidget(); mr = QHBoxLayout(self.mid_row); mr.setContentsMargins(0, 0, 0, 0)
        mid_btn = QPushButton("Mid horn")
        mid_btn.setToolTip("A horn for this cone, sized for the band")
        mid_btn.clicked.connect(self._mid)
        self.mid_kind = QComboBox()
        for k, t in hornmod.MID_TEMPLATES.items():
            self.mid_kind.addItem(t, k)
        self.f_low = QDoubleSpinBox(); self.f_low.setRange(80, 5000); self.f_low.setDecimals(0)
        self.f_low.setSuffix(" Hz up"); self.f_low.setValue(round(f_low) if f_low else 300)
        self.f_low.setKeyboardTracking(False)
        self.f_low.setToolTip("Lowest frequency the horn has to cover")
        mr.addWidget(mid_btn); mr.addWidget(self.mid_kind, 1); mr.addWidget(self.f_low)
        lv.addWidget(self.mid_row)
        self.mid_row.setVisible(self.geom is not None)
        self.fit = QLabel(""); self.fit.setWordWrap(True)
        lv.addWidget(self.fit)
        self.readout = QLabel(""); self.readout.setWordWrap(True); self.readout.setTextFormat(Qt.RichText)
        lv.addWidget(self.readout)
        note = QLabel(f"The throat matches the driver's opening ({2 * self.a / s:.{dec + 1}f} {lab} across). "
                      + ("Cone breakup is in the preview as in the 3D run." if self.geom is not None else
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
        self._run_tip = self.run_btn.toolTip()
        self.run_btn.clicked.connect(self._preview_clicked)
        self.status = QLabel(""); self.status.setObjectName("dim")
        row.addWidget(self.run_btn); row.addStretch(1)
        self.stl_btn = QPushButton("Export STL…")
        self.stl_btn.setToolTip("The horn body for a 3D printer (mm)")
        self.stl_btn.clicked.connect(self._export_stl)
        self.step_btn = QPushButton("Export STEP…")
        self.step_btn.setToolTip("The horn body as a CAD solid (mm)")
        self.step_btn.clicked.connect(self._export_step)
        row.addWidget(self.stl_btn); row.addWidget(self.step_btn)
        rv.addLayout(row)
        self.status.setWordWrap(True)
        rv.addWidget(self.status)
        self.graph = plotkit.freq_plot("Bare driver vs with the horn", "Level", "dB")
        self.graph.setMinimumHeight(220)
        from .preview_plot import PreviewView
        self.pview = PreviewView(self.graph, drv, references, self, measurement, units)
        rv.addLayout(self.pview.row)
        rv.addWidget(self.graph, 3)
        split.addWidget(right)
        split.setSizes([380, 640])

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok_btn = bb.button(QDialogButtonBox.Ok)
        self.remove_btn = bb.addButton("Remove the horn", QDialogButtonBox.DestructiveRole)
        self.remove_btn.setEnabled(bool(getattr(inst, "horn", None)))
        self.remove_btn.clicked.connect(self._remove)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

        self._load(start)
        self.profile.currentIndexChanged.connect(self._edited)
        self.shape.currentIndexChanged.connect(self._shape_changed)
        self.turn.currentIndexChanged.connect(self._edited)
        self.body.currentIndexChanged.connect(self._edited)
        for w in (self.shell, self.throat, self.mouth, self.length, self.rim, self.round, self.mouth_w, self.mouth_h,
                  self.square, self.cells_w, self.cells_h, self.vane, self.vane_start, self.f_low,
                  *self.rosse_spins.values()):
            w.valueChanged.connect(self._edited)
        from ..explain import tag
        for w in (intro, self.shape, self.profile, self.throat, self.mouth, self.length, self.rim, self.round,
                  self.mouth_w, self.mouth_h, self.square, self.turn, self.cells_w, self.cells_h, self.vane,
                  self.vane_start, self.run_btn, self.graph, self.body, self.shell, self.stl_btn, self.step_btn, self.mid_kind, self.f_low, *self.rosse_spins.values(),
                  self.ff_load, self.ff_units, self.ff_save):
            tag(w, "device:horn")
        self.resize(1080, 720)
        theme.keep_on_screen(self)

    # ---------------------------------------------------------------- values
    def _widgets(self):
        return (self.body, self.shell, self.shape, self.profile, self.throat, self.mouth, self.length, self.rim,
                self.round, self.mouth_w,
                self.mouth_h, self.square, self.turn, self.cells_w, self.cells_h, self.vane, self.vane_start,
                *self.rosse_spins.values())

    def _rect(self) -> bool:
        return self.shape.currentData() == "rect"

    def _show_rows(self):
        rect = self._rect()
        for w, on in ((self.profile, not rect), (self.mouth, not rect), (self.round, not rect), (self.mouth_w, rect),
                      (self.mouth_h, rect), (self.square, rect), (self.turn, rect), (self.cells_row, rect)):
            self.form.setRowVisible(w, on)
        cells = rect and (self.cells_w.value() > 1 or self.cells_h.value() > 1)
        self.form.setRowVisible(self.vane, cells)
        self.form.setRowVisible(self.vane_start, cells)
        prof = None if rect else self.profile.currentData()
        self.form.setRowVisible(self.rosse_box, prof == "rosse")
        self.form.setRowVisible(self.ff_box, prof == "freeform")
        self.form.setRowVisible(self.round, not rect and prof not in ("rosse", "freeform"))
        for w in (self.throat, self.mouth):
            w.setEnabled(prof != "freeform")
        self.by.setVisible(rect); self.coverage_v.setVisible(rect)
        can = rect or prof != "rosse"          # R-OSSE rolls back to the baffle: always a block
        self.body.setEnabled(can)
        self.form.setRowVisible(self.shell, can and self.body.currentData() == "shell")

    def _load(self, h):
        for w in self._widgets():
            w.blockSignals(True)
        rect = hornmod.is_rect(h)
        self.shape.setCurrentIndex(1 if rect else 0)
        if getattr(h, "shell", 0) > 0:
            self.body.setCurrentIndex(0)
            self.shell.setValue(h.shell / self._scale)
        else:
            self.body.setCurrentIndex(1)
        self.throat.setValue(2 * h.throat_radius / self._scale)
        self.length.setValue(h.depth / self._scale)
        self.rim.setValue(h.rim / self._scale)
        if rect:
            self.mouth_w.setValue(h.mouth_width / self._scale)
            self.mouth_h.setValue(h.mouth_height / self._scale)
            self.square.setValue(h.squareness)
            self.turn.setCurrentIndex(1 if abs(h.rotation) >= 45 else 0)
            self.cells_w.setValue(h.cells_w); self.cells_h.setValue(h.cells_h)
            self.vane.setValue(h.vane / self._scale); self.vane_start.setValue(h.vane_start / self._scale)
        else:
            self.profile.setCurrentIndex(max(0, self.profile.findData(h.profile)))
            self.mouth.setValue(2 * h.mouth_radius / self._scale)
            self.round.setValue(h.roundover / self._scale)
            for k, v in (h.rosse or {}).items():
                if k in self.rosse_spins:
                    self.rosse_spins[k].setValue(float(v))
            if h.points:
                self._points = list(h.points)
        for w in self._widgets():
            w.blockSignals(False)
        self._show_rows()
        self._edited()

    def _shell_value(self) -> float:
        return self.shell.value() * self._scale if self.body.currentData() == "shell" else 0.0

    def _read(self):
        h = self._read_shape()
        if self.body.isEnabled():
            h.shell = self._shell_value()
        return h

    def _read_shape(self):
        s = self._scale
        rim = self.rim.value() * s
        if self._rect():
            return hornmod.RectHorn(throat_radius=0.5 * self.throat.value() * s, mouth_width=self.mouth_w.value() * s,
                                    mouth_height=self.mouth_h.value() * s, length=self.length.value() * s, rim=rim,
                                    squareness=float(self.square.value()), rotation=float(self.turn.currentData()),
                                    cells_w=self.cells_w.value(), cells_h=self.cells_h.value(),
                                    vane=self.vane.value() * s, vane_start=self.vane_start.value() * s)
        prof = self.profile.currentData()
        if prof == "freeform":
            if not self._points:
                raise ValueError("load a profile CSV first")
            return hornmod.Horn(profile="freeform", points=self._points, rim=rim)
        if prof == "rosse":
            return hornmod.Horn(profile="rosse", throat_radius=0.5 * self.throat.value() * s,
                                mouth_radius=0.5 * self.mouth.value() * s, rim=rim,
                                rosse={k: float(w.value()) for k, w in self.rosse_spins.items()})
        return hornmod.Horn(profile=prof, throat_radius=0.5 * self.throat.value() * s,
                            mouth_radius=0.5 * self.mouth.value() * s, length=self.length.value() * s, rim=rim,
                            roundover=min(self.round.value() * s, rim))

    def _load_csv(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        path, _ = QFileDialog.getOpenFileName(self, "Load a horn profile", "", "Profiles (*.csv *.txt);;All files (*)")
        if not path:
            return
        try:
            pts = hornmod.read_profile_csv(path, float(self.ff_units.currentData()))
            h = hornmod.Horn(profile="freeform", points=pts, rim=self.rim.value() * self._scale)
            h.check_values()
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Horn profile", str(e))
            return
        self._points = list(h.points)
        self._load(h)

    def _save_csv(self):
        from PySide6.QtWidgets import QFileDialog
        if self.horn is None or hornmod.is_rect(self.horn):
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save the horn profile", "horn profile.csv", "CSV (*.csv)")
        if path:
            hornmod.write_profile_csv(self.horn, path)

    def _auto(self):
        if self._rect():
            h = hornmod.starting_rect_horn(self.a, float(self.coverage.value()), float(self.coverage_v.value()))
            h.rotation = float(self.turn.currentData())
            h.cells_w, h.cells_h = self.cells_w.value(), self.cells_h.value()
            h.vane, h.vane_start = self.vane.value() * self._scale, self.vane_start.value() * self._scale
            if h.multicell and h.vane_start > 0.9 * h.length:
                h.vane_start = 0.25 * h.length
            h.shell = self._shell_value()
            self._load(h)
        else:
            h = hornmod.starting_horn(self.a, float(self.coverage.value()))
            h.shell = self._shell_value()
            self._load(h)

    def _mid(self):
        h = hornmod.mid_horn(self.mid_kind.currentData(), self.a, float(self.f_low.value()))
        if h.profile != "rosse":
            h.shell = self._shell_value()
        self.shape.blockSignals(True); self.shape.setCurrentIndex(0); self.shape.blockSignals(False)
        self._load(h)

    def _shape_changed(self, *_):
        """Switching shape starts from a matching waveguide of the other kind (same coverage angles)."""
        self._auto()

    def _edited(self, *_):
        t = theme.current()
        self._show_rows()
        tractrix = self.profile.currentData() in ("tractrix", "rosse", "freeform") and not self._rect()
        self.length.setEnabled(not tractrix)
        self.length_label.setText({"tractrix": "Length (set by the mouth)", "rosse": "Length (set by the shape)",
                                   "freeform": "Length (from the profile)"}.get(self.profile.currentData(), "Length")
                                  if tractrix else "Length")
        moved = None
        try:
            h = self._read()
            if hornmod.is_rect(h) and h.multicell:   # cells too narrow where the vanes start: start them deeper
                z = h.min_vane_start()
                if z is not None and z > h.vane_start:
                    h.vane_start = moved = z
                    self.vane_start.blockSignals(True)
                    self.vane_start.setValue(z / self._scale)
                    self.vane_start.blockSignals(False)
            h.check_values()
        except ValueError as e:
            # never let OK keep an older design than the one shown
            self.fit.setText(f"⚠ {_units(str(e)[0].upper() + str(e)[1:], self.units)}.")
            self.fit.setStyleSheet(f"color:{t.warn}")
            if hasattr(self, "ok_btn"):
                self.ok_btn.setEnabled(False)
                self.ok_btn.setToolTip("Fix the warning first")
            return
        if hasattr(self, "ok_btn"):
            self.ok_btn.setEnabled(True)
            self.ok_btn.setToolTip("")
        self.horn = h
        if tractrix:
            for w, v in ((self.length, h.depth), (self.throat, 2 * h.throat_radius), (self.mouth, 2 * h.mouth_radius)):
                w.blockSignals(True); w.setValue(v / self._scale); w.blockSignals(False)
        probs = h.fit(self.a)
        if self.geom is not None:          # a cone driver: is the horn big enough for the band?
            probs += hornmod.band_fit(h, float(self.f_low.value()))
        if moved is not None:
            probs = [f"the vanes now start {moved / LENGTH[self.units][0]:.{LENGTH[self.units][2] + 1}f} "
                     f"{LENGTH[self.units][1]} in, where {h.cells_w} × {h.cells_h} "
                     "cells fit"] + probs
        if probs:
            self.fit.setText("⚠ " + " ".join(p[0].upper() + p[1:] + "." for p in (_units(q, self.units) for q in probs)))
            self.fit.setStyleSheet(f"color:{t.warn}")
        else:
            self.fit.setText("✓ The throat matches the driver" + (
                f" and the horn covers the band from {fmt_hz(self.f_low.value())}." if self.geom is not None
                and not hornmod.is_rect(h) else "."))
            self.fit.setStyleSheet(f"color:{t.ok}")
        self.readout.setText(readout_text(h, self.units))
        self._draw_section()
        if self._job is None and self.graph.getPlotItem().listDataItems():
            self.pview.clear()
            self.status.setText("Changed: preview again to see the effect.")

    def _export_stl(self):          # bound methods, not lambdas holding self (see export_part.py)
        self._export("stl")

    def _export_step(self):
        self._export("step")

    def _export(self, kind: str):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        if self.horn is None:
            return
        ext = {"stl": ("STL for 3D printing (*.stl)", ".stl"), "step": ("STEP solid (*.step *.stp)", ".step")}[kind]
        path, _ = QFileDialog.getSaveFileName(self, "Export the horn", "horn" + ext[1], ext[0])
        if not path:
            return
        from PySide6.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            (hornmod.write_stl if kind == "stl" else hornmod.write_step)(self.horn, path)
        except Exception as e:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Export the horn", f"Could not write the file: {e}")
            return
        QApplication.restoreOverrideCursor()
        self.status.setText(f"Saved {path} (millimeters, throat at the origin, axis +Z).")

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
        rect = hornmod.is_rect(h)
        planes = None
        if rect:     # right half: across the width; left half: across the height (each plane's own wall)
            hw, hh = plane_horns(h)
            planes = {1: (hw, h.outer[0]), -1: (hh, h.outer[1])}
        for sign in (-1, 1):
            if g is not None:
                front = np.array([q for n, p in g.segments() if n != "pole" for q in p])
                pi.plot(sign * front[:, 0] / s, front[:, 1] / s, pen=pg.mkPen(t.text, width=2))
            else:
                pi.plot([0, sign * self.a / s], [0, 0], pen=pg.mkPen(t.text, width=3))
            if rect and h.shaped:
                ph, _R = planes[sign]
                _P = np.array(ph.polygon()); _fill_polygon(pi, np.c_[sign * _P[:, 0], _P[:, 1]] / s, sign)
            if rect:
                ph, R = planes[sign]
                P = np.array(ph.inner())
                P = np.vstack([P, [(R, h.length), (R, 0.0)]])
                poly = np.vstack([P, P[:1]])
                if not h.shaped:
                    pi.plot(sign * poly[:, 0] / s, poly[:, 1] / s, pen=pg.mkPen(theme.BRAND_RED, width=2))
                if not h.shaped:
                    pi.addItem(pg.FillBetweenItem(pg.PlotCurveItem(sign * P[:-2, 0] / s, P[:-2, 1] / s),
                                                  pg.PlotCurveItem(sign * np.full(len(P) - 2, R) / s, P[:-2, 1] / s),
                                                  brush=pg.mkBrush(theme.BRAND_DEEP)))
                zz = np.linspace(h.vane_start, h.length, 30)
                hw_, hh_ = h.half_widths(zz)
                for d, u in h.vanes():                        # the vanes of this plane (one side shown)
                    if (d == 0) == (sign > 0) and u >= 0:
                        pi.plot(sign * u * (hw_ if d == 0 else hh_) / s, zz / s,
                                pen=pg.mkPen(theme.BRAND_RED, width=max(2, 1)))
                lab = pg.TextItem("width →" if sign > 0 else "← height", color=t.text_dim,
                                  anchor=(0 if sign > 0 else 1, 0))
                lab.setPos(sign * 0.05 * R / s, 1.16 * h.length / s)
                pi.plot([0], [1.2 * h.length / s], pen=None, symbol=None)          # room for the label
                pi.addItem(lab)
                continue
            P = np.array(h.polygon())
            if h.shaped:
                _fill_polygon(pi, np.c_[sign * P[:, 0], P[:, 1]] / s, sign)
                continue
            poly = np.vstack([P, P[:1]])
            pi.plot(sign * poly[:, 0] / s, poly[:, 1] / s, pen=pg.mkPen(theme.BRAND_RED, width=2),
                    fillLevel=None)
            fill = pg.FillBetweenItem(pg.PlotCurveItem(sign * P[:, 0] / s, P[:, 1] / s),
                                      pg.PlotCurveItem(sign * np.full(len(P), R) / s, P[:, 1] / s),
                                      brush=pg.mkBrush(theme.BRAND_DEEP))
            pi.addItem(fill)
        Rl, Rr = (h.outer[1], h.outer[0]) if rect else (R, R)
        pi.plot([-1.3 * Rl / s, -Rl / s], [0, 0], pen=pg.mkPen(t.edge, width=3))      # the baffle
        pi.plot([Rr / s, 1.3 * Rr / s], [0, 0], pen=pg.mkPen(t.edge, width=3))
        pi.autoRange()

    # ---------------------------------------------------------------- preview
    def _run_preview(self):
        if self._job is not None:
            return
        self._start_progress()
        f_min = min(300.0, 0.5 * float(self.f_low.value())) if self.geom is not None else None
        if getattr(self, "_bare_fmin", None) != f_min:
            self._bare = None
        self._bare_fmin = f_min
        what = "the horn" if self._bare is not None else "the bare driver and with the horn"
        top = "10" if self.geom is not None else "20"
        self.status.setText(f"Solving… ({what}, {f_min or 300:.0f} Hz to {top} kHz)")
        self._solving_text = self.status.text()
        self._job = self._pool.submit(preview, self.horn, self.geom, self.a, self._bare, f_min, **self._progress_kw())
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
            f, hb, hh = job.result()
            self._bare = hb
        except Cancelled:
            self.status.setText("Stopped. Press Preview again when you're ready.")
            return
        except Exception as e:  # noqa: BLE001 - a failed preview never closes the dialog
            self.status.setText(f"The preview failed: {e}")
            return
        t = theme.current()
        rect = hh.ndim == 3
        if rect:
            cells = (" The cells' vanes are not in this quick preview." if self.horn.multicell else "")
            msg = ("Approximate (each plane as a round waveguide of its profile; the 3D run uses the real shape)."
                   + cells + " Pink: width plane. White: height plane. Gray: bare. Solid on axis, dashed 30°, "
                   "dotted 60°.")
        else:
            msg = "Pink: with the horn. Gray: bare driver. Solid on axis, dashed 30°, dotted 60°."
        curves = []
        for k, style in ((0, None), (1, "dash"), (2, "dot")):
            b = hb[:, k]
            curves.append((b, b, f"bare {PREVIEW_ANGLES[k]:.0f}°", t.text_dim, 1.8, style, True,
                           PREVIEW_ANGLES[k]))
            if rect:
                curves.append((hh[:, k, 0], b, f"width plane {PREVIEW_ANGLES[k]:.0f}°", theme.BRAND_RED, 2.4,
                               style, False, PREVIEW_ANGLES[k]))
                curves.append((hh[:, k, 1], b, f"height plane {PREVIEW_ANGLES[k]:.0f}°", t.text, 2.0, style,
                               False, PREVIEW_ANGLES[k]))
            else:
                curves.append((hh[:, k], b, f"with horn {PREVIEW_ANGLES[k]:.0f}°", theme.BRAND_RED, 2.4, style,
                               False, PREVIEW_ANGLES[k]))
        self.pview.set_curves(f, curves)
        self.pview.describe(self.status, "", msg)

    def done(self, r):
        self._stop_preview()
        self._pool.shutdown(wait=False, cancel_futures=True)
        self.pview.shutdown()
        super().done(r)
