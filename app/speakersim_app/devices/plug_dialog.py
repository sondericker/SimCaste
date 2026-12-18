"""Phase plug designer: the plug on a placed driver, drawn in section over the real cone, with fit checks at Xmax
and an A/B preview (bare driver vs with the plug, in an infinite baffle) from the axisymmetric solver.

The preview runs in a background thread (a few seconds); the dialog stays usable meanwhile."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget)

from speakersim.geometry import cone as conemod
from speakersim.geometry import device as devmod

from speakersim.project.preflight import _units    # the engine's "N mm" in the user's units
from .. import theme
from .preview_plot import PreviewProgress
from speakersim.fem.axisym import Cancelled
from ..analysis import plotkit
from ..units import LENGTH

MOUNT_TEXT = {"pole": "On the pole piece (through the open center)", "front": "In front of the dust cap",
              "conformal": "Following the cone (thin air layer over it)"}
PROFILE_TEXT = {"ogive": "Bullet (ogive)", "ellipse": "Rounded (ellipse)", "cone": "Pointed (cone)"}
PREVIEW_F = np.geomspace(200.0, 16000.0, 49)          # 1/8 octave
PREVIEW_ANGLES = (0.0, 45.0)


def driver_cone(drv, inst):
    """The cone geometry the run will use for this placed driver (as project.pipeline.real_cone does)."""
    shape = drv.cone_shape()
    if shape is None:
        return None
    a = drv.piston_radius
    seal = inst.seal_radius or a + 0.015
    return conemod.resolve(shape, drv.Sd, max_outer=seal - 0.006, min_depth=inst.thickness,
                           mounting_depth=getattr(drv, "mounting_depth", None))


def preview(geom, plug, bare=None, progress=None, cancel=None):
    """(freqs, H_bare, H_plug): far field at 1 m, angles PREVIEW_ANGLES, per unit force on the voice coil in the
    mass-controlled band (flat in the piston band, like a real driver above its resonance), with the cone flexing as
    in the 3D run (geometry/cone.py). bare: H_bare from an earlier call (the plug changes only the second solve)."""
    from speakersim.fem import axisym
    R = 0.3
    from speakersim.geometry.cone import flex_mass_factor
    jw = 2j * np.pi * PREVIEW_F[:, None] * flex_mass_factor(geom.flex_record(), PREVIEW_F)[:, None]
    from .preview_plot import ticker
    tick = ticker([PREVIEW_F] * (1 if bare is not None else 2), progress)
    if bare is None:
        bare = axisym.sweep(axisym.cone_in_baffle(geom, R=R, flex=True), PREVIEW_F,
                            angles_deg=PREVIEW_ANGLES, tick=tick, cancel=cancel).H[:, :, 0] / jw
    withp = axisym.sweep(axisym.cone_in_baffle(geom, R=R, plug=plug, flex=True), PREVIEW_F, angles_deg=PREVIEW_ANGLES,
                         tick=tick, cancel=cancel)
    return PREVIEW_F, bare, withp.H[:, :, 0] / jw


def _khz(f):
    return "above 20 kHz" if not np.isfinite(f) or f > 20000 else f"about {f / 1000:.1f} kHz"


def readout_text(geom, plug, units: str) -> str:
    """The plug's design numbers (devmod.readouts) as short lines in the user's units."""
    try:
        ro = devmod.readouts(geom, plug)
    except Exception as e:                       # a read-out must never break editing
        return f"(no read-outs: {e})"
    s, lab, dec = LENGTH[units]
    vs, vlab = (0.0254 ** 3, "in³") if units == "in" else (1e-6, "cm³")
    L = lambda x: f"{x / s:.{dec + 1}f} {lab}"
    V = lambda x: f"{x / vs:.1f} {vlab}"
    fill = 1.0 - ro["volume"] / ro["volume_bare"] if ro["volume_bare"] > 0 else 0.0
    lines = [f"<b>Air in front of the cone:</b> {V(ro['volume_bare'])} bare, {V(ro['volume'])} with the plug "
             f"({fill * 100:.0f} % filled)."]
    dp = ro["path"] - ro["path_bare"]
    trend = ("shorter" if dp < -0.0005 else "longer" if dp > 0.0005 else "unchanged")
    lines.append(f"<b>Path differences to the front:</b> {L(ro['path_bare'])} bare, {L(ro['path'])} with the plug "
                 f"({trend}). They reach half a wavelength at {_khz(ro['f_path_bare'])} bare, "
                 f"{_khz(ro['f_path'])} with the plug.")
    ch = ro["chamber"]
    if ch:
        lines.append(f"<b>{'Air layer' if plug.mount == 'conformal' else 'Chamber'} under the plug:</b> "
                     f"{V(ch['volume'])}, {'exits' if plug.slots else 'exit ring'} {ch['exit_area'] / s ** 2:.2f} "
                     f"{lab}² ("
                     + (f"compression {ch['compression']:.1f}:1" if ch["compression"] >= 1.05 else
                        "no compression: the exit is as large as the area it covers")
                     + f"). It cuts the {'cone' if plug.mount == 'conformal' else 'cap'}'s output above "
                     f"{_khz(ch['f_lowpass'])}; first chamber resonance {_khz(ch['f_mode'])}.")
    return "<br>".join(lines)


class PlugDialog(QDialog, PreviewProgress):
    """Edit (or add) the phase plug of one placed driver. result_record(): the device record, or None = no plug."""

    def __init__(self, drv, inst, units: str, parent=None, references=None, measurement=None):
        super().__init__(parent)
        self.setWindowTitle(f"Phase plug · {inst.label}")
        self.drv, self.inst, self.units = drv, inst, units
        self.geom = driver_cone(drv, inst)
        self.xmax = float(drv.Xmax or 0.0)
        self._removed = False
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job = None
        self._bare = None                     # the bare driver's preview curves (they never change here)
        start = devmod.from_record(inst.device) if getattr(inst, "device", None) else \
            devmod.bullet_for(self.geom, self.xmax)
        self.plug = start

        root = QVBoxLayout(self)
        intro = QLabel("A phase plug is a fixed solid in front of the cone. It changes the path lengths from the cone "
                       "to the listener, which is what fills in the cone's high-frequency dips. The 3D run uses it "
                       "exactly as drawn here.")
        intro.setWordWrap(True); intro.setObjectName("dim")
        root.addWidget(intro)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # ---- left: the plug's numbers
        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 8, 0)
        form = QFormLayout(); form.setHorizontalSpacing(12)
        self.mount = QComboBox()
        for k in devmod.MOUNTS:
            self.mount.addItem(MOUNT_TEXT[k], k)
        self.profile = QComboBox()
        for k in devmod.PROFILES:
            self.profile.addItem(PROFILE_TEXT[k], k)
        s, lab, dec = LENGTH[units]
        self._scale = s

        def spin(v, lo, hi):
            sp = QDoubleSpinBox(); sp.setDecimals(dec + 1); sp.setSuffix(f" {lab}")
            sp.setRange(lo / s, hi / s); sp.setSingleStep(0.05 if units == "in" else 1.0)
            sp.setKeyboardTracking(False); sp.setValue(v / s)
            return sp
        self.length = spin(start.length, 0.002, 0.5)
        self.diam = spin(2 * start.base_radius, 0.002, 0.6)
        self.gap = spin(start.gap, 0.0, 0.1)
        form.addRow("Mounted", self.mount)
        form.addRow("Shape", self.profile)
        form.addRow("Length", self.length)
        form.addRow("Base diameter", self.diam)
        self.gap_label = QLabel("Gap")
        form.addRow(self.gap_label, self.gap)
        self.slots = QSpinBox(); self.slots.setRange(0, devmod.MAX_SLOTS); self.slots.setKeyboardTracking(False)
        self.slots.setToolTip("Annular slots through the plug; 0 = exit at the rim")
        self.slot_w = spin(start.slot_width, 0.0005, 0.05)
        form.addRow("Ring slots", self.slots)
        form.addRow("Slot width", self.slot_w)
        self.form = form
        self._slot_radii = tuple(start.slot_radii)
        lv.addLayout(form)
        row = QHBoxLayout()
        auto = QPushButton("Start from")
        auto.setToolTip("A plug of this family sized from this cone")
        auto.clicked.connect(self._auto)
        self.template = QComboBox()
        for k, txt in devmod.TEMPLATES.items():
            self.template.addItem(txt, k)
        row.addWidget(auto); row.addWidget(self.template, 1)
        lv.addLayout(row)
        self.eq_btn = QPushButton("Equalize the paths")
        self.eq_btn.setToolTip("Reshape for the most equal path lengths")
        self.eq_btn.clicked.connect(self._equalise)
        lv.addWidget(self.eq_btn)
        self.eq_note = QLabel(""); self.eq_note.setWordWrap(True); self.eq_note.setObjectName("dim")
        lv.addWidget(self.eq_note)
        self.fit = QLabel(""); self.fit.setWordWrap(True)
        lv.addWidget(self.fit)
        self.readout = QLabel(""); self.readout.setWordWrap(True); self.readout.setTextFormat(Qt.RichText)
        lv.addWidget(self.readout)
        shape_note = conemod.ConeShape.from_record(drv.cone).source if drv.cone else "estimated"
        note = QLabel(("Cone sizes from the driver library (" + shape_note + ")." if drv.cone else
                       "This driver has no measured cone sizes, so its shape is estimated from Sd. Add the real "
                       "sizes in the driver library for a plug you mean to build.")
                      + (f" Xmax {self.xmax * 1000:.1f} mm." if self.xmax else " No Xmax in the library: the fit "
                         "check assumes the cone does not move.")
                      + f" The {self.geom.shape.material} cone starts to flex at about "
                        f"{self.geom.flex_onset() / 1000:.1f} kHz; above that its edge moves less and lags.")
        note.setWordWrap(True); note.setObjectName("dim")
        lv.addWidget(note)
        lv.addStretch(1)
        split.addWidget(left)

        # ---- right: section + preview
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
        self.run_btn.setToolTip("Bare vs with the plug, flat baffle (about 15 s)")
        self._run_tip = self.run_btn.toolTip()
        self.run_btn.clicked.connect(self._preview_clicked)
        self.status = QLabel(""); self.status.setObjectName("dim"); self.status.setWordWrap(True)
        row.addWidget(self.run_btn); row.addStretch(1)
        from .export_part import export_buttons
        self.stl_btn, self.step_btn = export_buttons("The plug", self._export_stl, self._export_step)
        row.addWidget(self.stl_btn); row.addWidget(self.step_btn)
        rv.addLayout(row)
        rv.addWidget(self.status)
        self.graph = plotkit.freq_plot("Bare driver vs with the plug", "Level", "dB")
        self.graph.setMinimumHeight(220)
        from .preview_plot import PreviewView
        self.pview = PreviewView(self.graph, drv, references, self, measurement, units)
        rv.addLayout(self.pview.row)
        rv.addWidget(self.graph, 3)
        split.addWidget(right)
        split.setSizes([360, 640])

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.remove_btn = bb.addButton("Remove the plug", QDialogButtonBox.DestructiveRole)
        self.remove_btn.setEnabled(bool(getattr(inst, "device", None)))
        self.remove_btn.clicked.connect(self._remove)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

        self._load(start)
        self.mount.currentIndexChanged.connect(self._mount_changed)
        self.profile.currentIndexChanged.connect(self._edited)
        for w in (self.length, self.diam, self.gap, self.slot_w):
            w.valueChanged.connect(self._edited)
        self.slots.valueChanged.connect(self._slots_changed)
        from ..explain import tag
        for w in (intro, self.mount, self.profile, self.length, self.diam, self.gap, self.run_btn, self.graph,
                  self.slots, self.slot_w, self.template, self.eq_btn):
            tag(w, "device:phase_plug")
        self.resize(1080, 720)
        theme.keep_on_screen(self)

    # ---------------------------------------------------------------- values
    def _load(self, p):
        ws = (self.mount, self.profile, self.length, self.diam, self.gap, self.slots, self.slot_w)
        for w in ws:
            w.blockSignals(True)
        self.slots.setValue(p.slots)
        self.slot_w.setValue(p.slot_width / self._scale)
        self._slot_radii = tuple(p.slot_radii)
        self.mount.setCurrentIndex(max(0, self.mount.findData(p.mount)))
        self.profile.setCurrentIndex(max(0, self.profile.findData(p.profile)))
        self.length.setValue(p.length / self._scale)
        self.diam.setValue(2 * p.base_radius / self._scale)
        self.gap.setValue(p.gap / self._scale)
        for w in ws:
            w.blockSignals(False)
        self._edited()

    def _read(self):
        conf = self.mount.currentData() == "conformal"
        n = self.slots.value() if conf else 0
        return devmod.PhasePlug(mount=self.mount.currentData(), profile=self.profile.currentData(),
                                length=self.length.value() * self._scale,
                                base_radius=0.5 * self.diam.value() * self._scale, gap=self.gap.value() * self._scale,
                                slots=n, slot_width=self.slot_w.value() * self._scale,
                                slot_radii=self._slot_radii if n and len(self._slot_radii) == n else ())

    def _auto(self):
        self.eq_note.setText("")
        self._load(devmod.template(self.template.currentData(), self.geom, self.xmax))

    def _mount_changed(self, *_):
        """A new mount starts from that mount's template sized for this cone: a cap-sized bullet switched to
        'following the cone' would still sit on the cap and look (and act) the same."""
        m = self.mount.currentData()
        key = {"pole": "bullet", "front": "cap", "conformal": "conformal"}.get(m)
        try:
            q = devmod.template(key, self.geom, self.xmax)
        except Exception:  # noqa: BLE001 - keep the typed numbers
            self._edited()
            return
        q.mount = m
        self._load(q)
        i = self.template.findData(key)
        if i >= 0:
            self.template.setCurrentIndex(i)
        self.eq_note.setText("Resized for this mount from the cone's sizes; change any number from here.")

    def _slots_changed(self, *_):
        self._slot_radii = ()                      # a new count: back to equal cone areas
        self._edited()

    def _equalise(self):
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QApplication
        QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
        try:
            q, before, after = devmod.equalise(self.geom, self.plug, self.xmax)
        except Exception as e:  # noqa: BLE001
            self.eq_note.setText(f"Could not equalize: {e}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        s, lab, dec = LENGTH[self.units]
        if q is self.plug:
            self.eq_note.setText(f"Already as even as this plug gets (path spread {before / s:.{dec + 1}f} {lab}).")
            return
        self._load(q)
        what = "slot positions and height" if q.slots else "length and base"
        note = (f"Path spread {before / s:.{dec + 1}f} → {after / s:.{dec + 1}f} {lab} (by its {what}; "
                "it keeps most of its volume and clears the cone at ±Xmax).")
        try:
            bare = devmod._path_spread(self.geom, None)
        except Exception:  # noqa: BLE001 - the note is extra
            bare = None
        if bare is not None and after > bare * 1.02:
            note += (f" The bare cone's spread is {bare / s:.{dec + 1}f} {lab}: a plug in front of a cone only adds "
                     "path, so it can't beat the bare cone here. It helps by blocking the late center path and "
                     "loading a horn, which the preview shows.")
        self.eq_note.setText(note)

    def _edited(self, *_):
        conf = self.mount.currentData() == "conformal"
        self.form.setRowVisible(self.slots, conf)
        self.form.setRowVisible(self.slot_w, conf and self.slots.value() > 0)
        try:
            self.plug = self._read()
            self.plug.check_values()
        except ValueError as e:
            t = theme.current()
            self.fit.setText(f"⚠ {_units(str(e)[0].upper() + str(e)[1:], self.units)}.")
            self.fit.setStyleSheet(f"color:{t.warn}")
            return
        self.gap_label.setText("Gap to the cone's edge" if self.plug.mount == "pole" else "Gap over the cone")
        t = theme.current()
        probs = self.plug.fit(self.geom, self.xmax)
        if probs:
            self.fit.setText("⚠ " + " ".join(p[0].upper() + p[1:] + "." for p in (_units(q, self.units) for q in probs)))
            self.fit.setStyleSheet(f"color:{t.warn}")
        else:
            self.fit.setText("✓ Clear of the cone at ±Xmax.")
            self.fit.setStyleSheet(f"color:{t.ok}")
        self.readout.setText(readout_text(self.geom, self.plug, self.units))
        self._draw_section()
        if self._job is None and self.graph.getPlotItem().listDataItems():
            self.pview.clear()
            self.status.setText("Changed: preview again to see the effect.")

    def _export_stl(self):
        self._export("stl")

    def _export_step(self):
        self._export("step")

    def _export(self, kind):
        from .export_part import export_file
        note = "millimeters, base at z = 0, axis +Z"
        if self.plug.mount == "conformal" and self.plug.slots:
            note += "; the slots cut it into separate rings: add spokes or bridges to hold them"
        geom, plug = self.geom, self.plug
        export_file(self, kind, "the phase plug", "phase_plug",
                    lambda k, p: (devmod.write_stl if k == "stl" else devmod.write_step)(plug, geom, p),
                    self.status, note)

    def _remove(self):
        self._removed = True
        self.accept()

    def result_record(self):
        return None if self._removed else self.plug.to_record()

    # ---------------------------------------------------------------- drawing
    def _draw_section(self):
        t = theme.current()
        s = self._scale
        pi = self.section.getPlotItem()
        pi.clear()
        g = self.geom
        segs = [p for n, p in g.segments() if n != "pole"]
        front = np.array([q for p in segs for q in p])
        back = front.copy(); back[:, 1] -= g.thickness
        for sign in (-1, 1):                          # mirrored: the full section through the axis
            fr = front * [sign, 1]
            pi.plot(fr[:, 0] / s, fr[:, 1] / s, pen=pg.mkPen(t.text, width=2))
            pi.plot(back[:, 0] * sign / s, back[:, 1] / s, pen=pg.mkPen(t.text_dim, width=1))
            if self.xmax:
                for dz in (-self.xmax, self.xmax):
                    pi.plot(fr[:, 0] / s, (fr[:, 1] + dz) / s, pen=plotkit.pen(color=t.text_dim, width=1, style="dot"))
            # motor
            mot = np.array([(0, g.z_back), (g.r_mag, g.z_back), (g.r_mag, g.z_mag_top), (g.r_pole, g.z_mag_top),
                            (g.r_pole, g.z_pole_top), (0, g.z_pole_top)])
            pi.plot(mot[:, 0] * sign / s, mot[:, 1] / s, pen=pg.mkPen(t.text_dim, width=1),
                    fillLevel=None)
        # frame plane
        pi.plot([-g.r_sur * 1.3 / s, -g.r_sur / s], [0, 0], pen=pg.mkPen(t.edge, width=3))
        pi.plot([g.r_sur / s, g.r_sur * 1.3 / s], [0, 0], pen=pg.mkPen(t.edge, width=3))
        # the plug, filled: every piece, both halves
        from .cover_dialog import _polygon
        for P in self.plug.polygons(g, 40):
            P = np.asarray(P, float)
            for sign in (-1, 1):
                pi.addItem(_polygon(np.c_[sign * P[:, 0], P[:, 1]] / s, theme.BRAND_RED, theme.BRAND_DEEP))
        pi.autoRange()

    # ---------------------------------------------------------------- preview
    def _run_preview(self):
        if self._job is not None:
            return
        self._start_progress()
        what = "the plug" if self._bare is not None else "the bare driver and with the plug"
        self.status.setText(f"Solving… ({what}, 200 Hz to 16 kHz)")
        self._solving_text = self.status.text()
        self._job = self._pool.submit(preview, self.geom, self.plug, self._bare, **self._progress_kw())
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
            f, hb, hp = job.result()
            self._bare = hb
        except Cancelled:
            self.status.setText("Stopped. Press Preview again when you're ready.")
            return
        except Exception as e:  # noqa: BLE001 - a failed preview never closes the dialog
            self.status.setText(f"The preview failed: {e}")
            return
        t = theme.current()
        curves = []
        for k, style in ((0, None), (1, "dash")):
            curves.append((hb[:, k], hb[:, k], f"bare {PREVIEW_ANGLES[k]:.0f}°", t.text_dim, 2, style, True,
                           PREVIEW_ANGLES[k]))
            curves.append((hp[:, k], hb[:, k], f"with plug {PREVIEW_ANGLES[k]:.0f}°", theme.BRAND_RED, 2.4, style,
                           False, PREVIEW_ANGLES[k]))
        self.pview.set_curves(f, curves)
        self.pview.describe(self.status, "", "Pink: with the plug. Gray: bare driver. Solid on axis, dashed 45° "
                            "off axis.")

    def done(self, r):
        self._stop_preview()
        self._pool.shutdown(wait=False, cancel_futures=True)
        self.pview.shutdown()
        super().done(r)
