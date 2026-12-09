"""Live pressure field in the Design 3D view: after a run, show how the air inside (and around)
the box moves, animated in time, with a frequency slider.

The FEM stores, per run, the vertex pressure field per unit source excitation at the snapshot
frequencies (every sweep frequency for normal meshes). Combined with the driver velocities from the
instant drive evaluation this gives the actual complex pressure p (Pa rms) at every mesh vertex.
The display shows Re(p·e^{jφ}) with φ advancing each frame, i.e. the real pressure in slow motion.
"""
from __future__ import annotations

import numpy as np
import pyvista as pv
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QWidget

from .. import theme

MODES = ["Section · side", "Section · top", "Section · front", "Inside walls"]


def diverging():
    """Blue (suction) → black (rest) → pink (compression), in the brand palette."""
    from matplotlib.colors import LinearSegmentedColormap
    # mirrored stops: black exactly at the middle of the scale (zero pressure), as many steps each side
    return LinearSegmentedColormap.from_list("simcaste_div", [
        (0.0, "#bfe0ff"), (0.25, "#3fa7ff"), (0.42, "#12324f"), (0.5, "#050506"),
        (0.58, theme.BRAND_DEEP), (0.75, theme.BRAND_RED), (1.0, "#ffd0e6")])


FREQ_STEPS = 1000   # fine frequency slider: positions across the stored range (log-spaced)


def cycle(X: dict, phase: float) -> complex:
    """The factor that puts every complex quantity (pressure, excursions) at this point of the cone cycle.

    The cycle is counted from the cone, not from the drive signal: 0° is the cone of the driver moving most pushed
    fully out, 90° moving in, 180° pulled fully in, 270° moving out, at every frequency. (Counted from the signal,
    the cone lags by a frequency-dependent angle, so the same slider position showed the cone somewhere else at each
    frequency.)"""
    ref = np.angle(X[max(X, key=lambda j: abs(X[j]))]) if X else 0.0
    return complex(np.exp(1j * (phase - ref)))


def cone_state(X: dict, phase: float) -> str:
    """'90°  ·  cone moving in' for the cycle label, from the drivers' complex excursions X at this phase."""
    deg = int(round(np.rad2deg(phase))) % 360
    if not X:
        return f"{deg}°"
    j0 = max(X, key=lambda j: abs(X[j]))
    e = cycle(X, phase)
    a = abs(X[j0]) or 1.0
    x_now, v_now = (X[j0] * e).real / a, (1j * X[j0] * e).real / a
    if x_now > 0.8:
        what = "cone pushed out"
    elif x_now < -0.8:
        what = "cone pulled in"
    else:
        what = "cone moving out" if v_now > 0 else "cone moving in"
    return f"{deg}°  ·  {what}"


def freq_label(interp, f) -> str:
    """'75.2 Hz  ·  simulated' or '75.2 Hz  ·  blended 72-79' for the fine frequency slider."""
    if interp.is_simulated(f):
        return f"{f:.1f} Hz  ·  simulated"
    ls = interp.f_snap
    i = int(np.clip(np.searchsorted(ls, f) - 1, 0, len(ls) - 2))
    return f"{f:.1f} Hz  ·  blended {ls[i]:.0f}-{ls[i + 1]:.0f}"


def slider_freq(interp, value) -> float:
    """Frequency of a fine-slider position (log-spaced over the stored range)."""
    x = value / FREQ_STEPS
    return float(interp.fmin * (interp.fmax / interp.fmin) ** x) if interp.fmax > interp.fmin else interp.fmin
PHASE_STEP_DEG = 2  # animation step per frame (2 deg at ~33 ms = one cycle in about 6 s)


class FieldBar(QWidget):
    """Controls under the Design 3D view. Hidden until the project has a run with stored fields.

    Row 1: show / run / display / cut / colour scale.  Row 2: the fine frequency slider.
    Row 3: the cycle (phase) slider that steps the cone through its 360 degree motion, Play/Pause and Sweep."""
    toggled = Signal(bool)
    phaseMoved = Signal(int)   # degrees, from the user dragging the cycle slider

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("fieldbar")
        t = theme.current()
        self.setStyleSheet(f"QWidget#fieldbar {{ background: {t.panel}; border-top: 1px solid {t.border}; }}")
        from PySide6.QtWidgets import QSizePolicy, QVBoxLayout
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 6, 10, 4)
        outer.setSpacing(4)

        def row():
            h = QHBoxLayout(); h.setSpacing(8); outer.addLayout(h); return h

        def name(text):
            lab = QLabel(text); lab.setObjectName("dim"); lab.setFixedWidth(74); return lab

        # row 1
        h = row()
        self.show_btn = QPushButton("Show pressure"); self.show_btn.setCheckable(True)
        self.show_btn.setObjectName("primary")
        h.addWidget(self.show_btn)
        self.run = QComboBox(); self.run.setMinimumWidth(110)
        self.run.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); self.run.setMinimumContentsLength(10)
        h.addWidget(self.run)
        self.mode = QComboBox(); self.mode.addItems(MODES); h.addWidget(self.mode)
        self.pos_label = QLabel("Cut"); h.addWidget(self.pos_label)
        self.pos = QSlider(Qt.Horizontal); self.pos.setRange(0, 100); self.pos.setValue(50); self.pos.setFixedWidth(90)
        h.addWidget(self.pos)
        self.scale = QComboBox(); self.scale.addItems(["Inside scale", "Radiated scale"])
        h.addWidget(self.scale)
        # narrow Design views (small screens, wide side docks): the drop-downs and the cut slider give way,
        # never the buttons
        for cb in (self.run, self.mode, self.scale):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(6)
            cb.setMinimumWidth(60)
            cb.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.pos.setFixedWidth(16777215); self.pos.setMinimumWidth(50); self.pos.setMaximumWidth(90)
        h.addStretch(1)
        # row 2: fine frequency
        h = row()
        self.freq_name = name("Frequency"); h.addWidget(self.freq_name)
        self.freq = QSlider(Qt.Horizontal); self.freq.setRange(0, FREQ_STEPS); self.freq.setMinimumWidth(120)
        self.freq.setSingleStep(1); self.freq.setPageStep(20)
        h.addWidget(self.freq, 1)
        self.freq_label = QLabel("—"); self.freq_label.setMinimumWidth(150)
        f = self.freq_label.font(); f.setBold(True); self.freq_label.setFont(f)
        h.addWidget(self.freq_label)
        # row 3: the cone's 360 degree cycle
        h = row()
        self.phase_name = name("Cone cycle"); h.addWidget(self.phase_name)
        self.phase = QSlider(Qt.Horizontal); self.phase.setRange(0, 359); self.phase.setSingleStep(1)
        self.phase.setPageStep(15); self.phase.setMinimumWidth(120)
        self.phase.setTickPosition(QSlider.TicksBelow); self.phase.setTickInterval(90)
        h.addWidget(self.phase, 1)
        self.phase_label = QLabel("0°"); self.phase_label.setMinimumWidth(150)
        h.addWidget(self.phase_label)
        self.play = QPushButton("Pause"); self.play.setCheckable(True); h.addWidget(self.play)
        self.sweep = QCheckBox("Sweep"); h.addWidget(self.sweep)
        self.info = QLabel(""); self.info.setObjectName("dim")
        self.info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # never forces the window wider
        outer.addWidget(self.info)
        for wdg in (self.show_btn, self.play, self.sweep):
            wdg.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.show_btn.toggled.connect(self.toggled)
        self.play.toggled.connect(lambda on: self.play.setText("Play" if on else "Pause"))
        self.phase.sliderMoved.connect(self.phaseMoved)                 # dragging
        self.phase.actionTriggered.connect(lambda *_: QTimer.singleShot(0, lambda: self.phaseMoved.emit(
            self.phase.value())))                                         # clicks / arrow keys
        self._controls = [self.run, self.mode, self.pos_label, self.pos, self.scale, self.freq_name, self.freq,
                          self.freq_label, self.phase_name, self.phase, self.phase_label, self.play, self.sweep,
                          self.info]
        self.set_active(False)
        from ..explain import tag, tooltip_for
        for w, k in ((self.show_btn, "field:show"), (self.freq, "field:freq"), (self.freq_name, "field:freq"),
                     (self.mode, "field:mode"), (self.scale, "field:scale"), (self.sweep, "field:sweep"),
                     (self.play, "field:play"), (self.pos, "field:cut"), (self.pos_label, "field:cut"),
                     (self.run, "field:run"), (self.phase, "field:phase"), (self.phase_name, "field:phase"),
                     (self.phase_label, "field:phase")):
            tag(w, k)
        self.show_btn.setToolTip(tooltip_for("field:show", self.show_btn.text()))

    def set_active(self, on):
        for w in self._controls:
            w.setVisible(on)
        self.show_btn.setText("Hide pressure" if on else "Show pressure")


class PressureField:
    """Owns the field actors in a Viewport's plotter."""

    def __init__(self, viewport, bar: FieldBar):
        self.vp = viewport
        self.bar = bar
        self.active = False
        self.doc = None
        self.run_id = None
        self._mesh = None
        self._snaps = []
        self._ds = None
        self._pc = None
        self._phase = 0.0
        self._frames = 0
        self.timer = QTimer(viewport)
        self.timer.setInterval(33)
        self._interp = None
        self._cone_meshes = []   # (moving PolyData, rest points, unit axis, source index)
        self.timer.timeout.connect(self._tick)
        self._actor = None
        viewport.crange.rangeChanged.connect(self._range_changed)
        b = bar
        b.toggled.connect(self.set_active)
        b.run.currentIndexChanged.connect(self._run_changed)
        for w in (b.mode, b.scale):
            w.currentIndexChanged.connect(lambda *_: self.redraw())
        b.pos.valueChanged.connect(lambda *_: self.redraw())
        b.freq.valueChanged.connect(self._freq_changed)
        b.phaseMoved.connect(self._phase_moved)

    # ------------------------------------------------------------------ data
    def set_document(self, doc, run_id=None):
        """Called whenever the project or its runs change."""
        self.doc = doc
        runs = list(doc.project.runs) if doc else []
        b = self.bar
        b.setVisible(bool(runs))
        b.run.blockSignals(True)
        b.run.clear()
        for r in runs:
            b.run.addItem(r.name, r.id)
        want = run_id or (self.run_id if any(r.id == self.run_id for r in runs) else (runs[-1].id if runs else None))
        i = b.run.findData(want)
        b.run.setCurrentIndex(max(i, 0))
        b.run.setVisible(self.active and len(runs) > 1)
        b.run.blockSignals(False)
        if not runs:
            self.set_active(False)
            b.show_btn.setChecked(False)
            return
        if want != self.run_id:
            self.run_id = None  # reload lazily
        if self.active:
            self._load()
            self.redraw()

    def invalidate_drive(self):
        """Drive settings changed (levels, delays, crossover): recompute the pressures."""
        if self.run_id is not None:
            self.run_id = None
            if self.active:
                self._load()
                self.redraw()

    def _run_changed(self, *_):
        self.run_id = None
        if self.active:
            self._load()
            self.redraw()

    def _load(self):
        from speakersim.post.field import FieldInterpolator, load_mesh, snapshot_pressures
        from speakersim.project.pipeline import evaluate_run
        b = self.bar
        rid = b.run.currentData()
        if rid is None or rid == self.run_id:
            return
        mpath = self.doc.results_dir(rid) / "mesh.npz"
        if not mpath.exists():
            self._snaps = []
            b.info.setText("this run has no stored mesh")
            return
        mesh = load_mesh(mpath)
        sweep = self.doc.load_run(rid)
        res = evaluate_run(self.doc, rid)
        self._snaps = snapshot_pressures(sweep, res)
        self._interp = FieldInterpolator(sweep, res) if len(sweep.snap_freqs) else None
        self.run_id = rid
        self._mesh = mesh
        # air grid near the box (the exterior sphere is mostly empty space at this zoom)
        cells = np.hstack([np.full((len(mesh.tets), 1), 4), mesh.tets]).ravel()
        full = pv.UnstructuredGrid(cells, np.full(len(mesh.tets), pv.CellType.TETRA), mesh.points)
        full.point_data["vid"] = np.arange(len(mesh.points))
        wall = mesh.walls()
        wp = mesh.points[np.unique(wall)] if len(wall) else mesh.points
        lo, hi = wp.min(0), wp.max(0)
        self._box = (lo, hi)
        size = float(np.max(hi - lo))
        cen = full.cell_centers().points
        near = np.all((cen > lo - 0.45 * size) & (cen < hi + 0.45 * size), axis=1)
        self._grid = full.extract_cells(np.where(near)[0])
        self._gvid = np.asarray(self._grid.point_data["vid"])
        inside = np.all((mesh.points > lo) & (mesh.points < hi), axis=1)
        self._inside = inside
        if len(wall):
            P = mesh.points[wall]  # (n, 3 vertices, xyz)
            tol = 1e-6 + 1e-4 * size
            skin = np.zeros(len(wall), bool)
            for ax in range(3):
                for edge in (lo[ax], hi[ax]):
                    skin |= np.all(np.abs(P[:, :, ax] - edge) < tol, axis=1)
            wall = wall[~skin]
        faces = np.hstack([np.full((len(wall), 1), 3), wall]).ravel() if len(wall) else None
        self._walls = pv.PolyData(mesh.points, faces) if faces is not None else None
        # driver cones as their own small meshes, so the cycle slider can move them along their axes
        self._cones, self._cone_src = [], []
        insts = list(self.doc.project.drivers)
        for name in mesh.tag_names:
            if name.startswith("cone_front"):
                tris = mesh.tris_with_tag(name)
                if len(tris):
                    used = np.unique(tris)
                    remap = -np.ones(len(mesh.points), int); remap[used] = np.arange(len(used))
                    pd = pv.PolyData(mesh.points[used].copy(),
                                     np.hstack([np.full((len(tris), 1), 3), remap[tris]]).ravel())
                    i = int(name.rsplit("_", 1)[-1]) if name.rsplit("_", 1)[-1].isdigit() else len(self._cones)
                    ax = np.asarray(insts[i].axis, float) if i < len(insts) else np.array([0.0, 0.0, 1.0])
                    self._cones.append((pd, ax / (np.linalg.norm(ax) or 1.0)))
                    self._cone_src.append(i)
        self._size = size
        b.freq.blockSignals(True)
        b.freq.setRange(0, FREQ_STEPS)
        # start near the low end where the box action is (about a third of the way up)
        b.freq.setValue(FREQ_STEPS // 3)
        b.freq.blockSignals(False)
        n = len(self._snaps)
        if n <= 8:
            b.info.setText(f"{n} stored frequencies: between them the field is blended (re-run for more detail)")

    # ------------------------------------------------------------------ display
    def set_active(self, on):
        on = bool(on)
        if on and not (self.doc and self.doc.project.runs):
            self.bar.show_btn.setChecked(False)
            return
        self.active = on
        self.bar.set_active(on)
        self.bar.run.setVisible(on and self.bar.run.count() > 1)
        self.vp.set_ghost(on)
        if on:
            self._load()
            self.redraw()
            self.timer.start()
        else:
            self.timer.stop()
            self._clear()
            self.vp.plotter.render()

    def _range_changed(self, R):
        """The colour legend was dragged: recolour without rebuilding."""
        if self._actor is None or not self.active:
            return
        try:
            self._actor.mapper.scalar_range = (-R, R)
        except Exception:  # noqa: BLE001
            return
        self.vp.plotter.render()

    def _clear(self):
        self.vp.crange.setVisible(False)
        self._actor = None
        pl = self.vp.plotter
        for name in ("field", "field_cone", "field_bar"):
            pl.remove_actor(name, render=False)
        for k in range(8):
            pl.remove_actor(f"field_cone{k}", render=False)
        self._remove_bar()

    def _remove_bar(self):
        pl = self.vp.plotter
        bars = getattr(pl, "scalar_bars", None)
        for title in (list(bars.keys()) if bars is not None else []):
            if title.startswith("Pressure"):
                try:
                    pl.remove_scalar_bar(title, render=False)
                except Exception:  # noqa: BLE001
                    pass

    def _freq(self):
        """Frequency of the fine slider position (log-spaced over the stored range)."""
        it = self._interp
        if it is None:
            k = int(np.clip(self.bar.freq.value() * max(len(self._snaps) - 1, 0) / FREQ_STEPS, 0,
                            max(len(self._snaps) - 1, 0)))
            return self._snaps[k][0]
        x = self.bar.freq.value() / FREQ_STEPS
        return float(it.fmin * (it.fmax / it.fmin) ** x) if it.fmax > it.fmin else it.fmin

    def _freq_changed(self, *_):
        self.redraw()

    def _phase_moved(self, deg):
        """The user moved the cycle slider: hold the animation at that point of the cycle."""
        if not self.bar.play.isChecked():
            self.bar.play.setChecked(True)          # pause ("Play" resumes)
        self._phase = np.deg2rad(deg % 360)
        self._apply_phase()
        self.vp.plotter.render()

    def _apply_phase(self):
        """Show the field and the cone positions at the current phase of the cycle."""
        if self._ds is None:
            return
        X = getattr(self, "_X", {})
        e = cycle(X, self._phase)
        self._ds.point_data["value"] = (self._pc * e).real
        xmax = max((abs(x) for x in X.values()), default=0.0) or 1.0
        amp = 0.035 * getattr(self, "_size", 0.3)      # exaggerated travel, so the motion is visible
        for pd, rest, ax, j in self._cone_meshes:
            d = amp * (X.get(j, 0.0) * e).real / xmax
            pd.points = rest + d * ax
        deg = int(round(np.rad2deg(self._phase))) % 360
        self.bar.phase_label.setText(cone_state(X, self._phase))
        if self.bar.phase.value() != deg:
            self.bar.phase.blockSignals(True); self.bar.phase.setValue(deg); self.bar.phase.blockSignals(False)

    def redraw(self):
        """(Re)build the displayed dataset for the current frequency / mode / cut."""
        if not self.active or not self._snaps:
            return
        b = self.bar
        f = self._freq()
        if self._interp is not None:
            p = self._interp.pressure(f)
            self._X = self._interp.excursion(f)
            if self._interp.is_simulated(f):
                b.freq_label.setText(f"{f:.1f} Hz  ·  simulated")
            else:
                ls = self._interp.f_snap
                i = int(np.clip(np.searchsorted(ls, f) - 1, 0, len(ls) - 2))
                b.freq_label.setText(f"{f:.1f} Hz  ·  blended {ls[i]:.0f}-{ls[i + 1]:.0f}")
        else:
            k = int(np.argmin([abs(fs - f) for fs, _ in self._snaps]))
            f, p = self._snaps[k]
            self._X = {}
            b.freq_label.setText(f"{f:.1f} Hz")
        mode = b.mode.currentIndex()
        lo, hi = self._box
        cen = (lo + hi) / 2
        frac = 0.02 + 0.96 * b.pos.value() / 100
        b.pos_label.setVisible(True); b.pos.setVisible(True)
        if mode < 3:
            ax = (0, 1, 2)[mode]
            origin = cen.copy()
            origin[ax] = lo[ax] + (hi[ax] - lo[ax]) * frac
            g = self._grid
            g.point_data["pr"] = p[self._gvid].real
            g.point_data["pi"] = p[self._gvid].imag
            ds = g.slice(normal="xyz"[ax], origin=origin)
            m = 0.35 * float(np.max(hi - lo))
            ds = ds.clip_box([lo[0] - m, hi[0] + m, lo[1] - m, hi[1] + m, lo[2] - m, hi[2] + m], invert=False)
        else:
            if self._walls is None:
                return
            w = self._walls
            w.point_data["pr"] = p.real
            w.point_data["pi"] = p.imag
            origin = cen.copy()
            origin[0] = lo[0] + (hi[0] - lo[0]) * frac
            ds = w.clip(normal="x", origin=origin)  # cut-away: see the inside walls
        if ds.n_points == 0:
            return
        pc = ds.point_data["pr"] + 1j * ds.point_data["pi"]
        # colour scale fixed over the cycle: |p| inside the box, or the outgoing wave (70th pct)
        if b.scale.currentIndex() == 0:
            ref = np.abs(p[self._inside]) if self._inside.any() else np.abs(pc)
            amax = float(np.percentile(ref, 98)) or 1.0
        else:  # the outgoing wave: reference = air OUTSIDE the cabinet only
            pts = np.asarray(ds.points)
            out = ~np.all((pts > lo) & (pts < hi), axis=1)
            ref = np.abs(pc[out]) if out.sum() > 10 else np.abs(pc)
            amax = float(np.percentile(ref, 95)) or 1.0
        self._amax = amax
        ds.point_data["value"] = (pc * cycle(getattr(self, "_X", {}), self._phase)).real
        self._ds, self._pc = ds, pc
        pl = self.vp.plotter
        self._remove_bar()  # (older versions drew a VTK scalar bar; the draggable Qt legend replaces it)
        cr = self.vp.crange
        cr.set_title("Pressure (Pa)")
        cr.set_auto(amax, float(np.abs(pc).max()))
        cr.setVisible(True)
        R = cr.half_range
        self._actor = pl.add_mesh(ds, scalars="value", cmap=diverging(), clim=(-R, R), name="field", pickable=False,
                                  smooth_shading=False, show_scalar_bar=False, interpolate_before_map=True)
        self._cone_meshes = []
        for i, ((c, ax), j) in enumerate(zip(self._cones[:8], self._cone_src[:8])):
            moving = c.copy()
            pl.add_mesh(moving, color=theme.BRAND_RED, name=f"field_cone{i}", pickable=False, smooth_shading=True)
            self._cone_meshes.append((moving, np.asarray(c.points).copy(), ax, j))
        self._apply_phase()
        spl_in = 20 * np.log10(float(np.max(np.abs(p[self._inside]))) / 20e-6) if self._inside.any() else 0
        b.info.setText(f"peak inside the enclosure {spl_in:.0f} dB SPL · pink = compression, blue = suction")
        pl.render()

    def _tick(self):
        if not self.active or self._ds is None or not self.vp.isVisible():
            return
        b = self.bar
        if b.play.isChecked():          # paused: the cycle slider is in charge
            return
        self._phase = (self._phase + np.deg2rad(PHASE_STEP_DEG)) % (2 * np.pi)
        self._frames += 1
        if b.sweep.isChecked() and self._frames % 6 == 0:   # glide up through the frequencies (~50 s per sweep)
            b.freq.setValue((b.freq.value() + 4) % (FREQ_STEPS + 1))   # redraws at the new frequency
            return
        self._apply_phase()
        self.vp.plotter.render()


_diverging = diverging
