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


def _diverging():
    """Blue (suction) → black (rest) → pink (compression), in the brand palette."""
    from matplotlib.colors import LinearSegmentedColormap
    return LinearSegmentedColormap.from_list("simcaste_div", ["#3fa7ff", "#12324f", "#050506", theme.BRAND_DEEP,
                                                             theme.BRAND_RED])


class FieldBar(QWidget):
    """Controls under the Design 3D view. Hidden until the project has a run with stored fields."""
    toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("fieldbar")
        t = theme.current()
        self.setStyleSheet(f"QWidget#fieldbar {{ background: {t.panel}; border-top: 1px solid {t.border}; }}")
        from PySide6.QtWidgets import QSizePolicy, QVBoxLayout
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 6, 10, 4)
        outer.setSpacing(2)
        h = QHBoxLayout()
        h.setSpacing(6)
        outer.addLayout(h)
        self.show_btn = QPushButton("Show pressure"); self.show_btn.setCheckable(True)
        self.show_btn.setObjectName("primary")
        h.addWidget(self.show_btn)
        self.run = QComboBox(); self.run.setMinimumWidth(110)
        self.run.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); self.run.setMinimumContentsLength(10)
        h.addWidget(self.run)
        self.mode = QComboBox(); self.mode.addItems(MODES); h.addWidget(self.mode)
        self.pos_label = QLabel("Cut"); h.addWidget(self.pos_label)
        self.pos = QSlider(Qt.Horizontal); self.pos.setRange(0, 100); self.pos.setValue(50); self.pos.setFixedWidth(70)
        h.addWidget(self.pos)
        self.freq = QSlider(Qt.Horizontal); self.freq.setMinimumWidth(120); h.addWidget(self.freq, 1)
        self.freq_label = QLabel("—"); self.freq_label.setMinimumWidth(70)
        f = self.freq_label.font(); f.setBold(True); self.freq_label.setFont(f)
        h.addWidget(self.freq_label)
        self.play = QPushButton("Pause"); self.play.setCheckable(True); h.addWidget(self.play)
        self.sweep = QCheckBox("Sweep"); h.addWidget(self.sweep)
        self.scale = QComboBox(); self.scale.addItems(["Inside scale", "Radiated scale"])
        h.addWidget(self.scale)
        self.info = QLabel(""); self.info.setObjectName("dim")
        self.info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # never forces the window wider
        outer.addWidget(self.info)
        self.show_btn.toggled.connect(self.toggled)
        self.play.toggled.connect(lambda on: self.play.setText("Play" if on else "Pause"))
        self._controls = [self.run, self.mode, self.pos_label, self.pos, self.freq, self.freq_label, self.play,
                          self.sweep, self.scale, self.info]
        self.set_active(False)
        from ..explain import tag, tooltip_for
        for w, k in ((self.show_btn, "field:show"), (self.freq, "field:freq"), (self.mode, "field:mode"),
                     (self.scale, "field:scale"), (self.sweep, "field:sweep"), (self.play, "field:play"),
                     (self.pos, "field:cut"), (self.pos_label, "field:cut"), (self.run, "field:run")):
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
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)
        b = bar
        b.toggled.connect(self.set_active)
        b.run.currentIndexChanged.connect(self._run_changed)
        for w in (b.mode, b.scale):
            w.currentIndexChanged.connect(lambda *_: self.redraw())
        b.pos.valueChanged.connect(lambda *_: self.redraw())
        b.freq.valueChanged.connect(self._freq_changed)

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
        from speakersim.post.field import load_mesh, snapshot_pressures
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
        self.run_id = rid
        self._mesh = mesh
        # air grid near the box (the exterior sphere is mostly empty space at this zoom)
        cells = np.hstack([np.full((len(mesh.tets), 1), 4), mesh.tets]).ravel()
        full = pv.UnstructuredGrid(cells, np.full(len(mesh.tets), pv.CellType.TETRA), mesh.points)
        full.point_data["vid"] = np.arange(len(mesh.points))
        wall = mesh.tris_with_tag("wall")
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
        self._cones = []
        for name in mesh.tag_names:
            if name.startswith("cone_front"):
                tris = mesh.tris_with_tag(name)
                if len(tris):
                    self._cones.append(pv.PolyData(mesh.points, np.hstack([np.full((len(tris), 1), 3), tris]).ravel()))
        n = len(self._snaps)
        b.freq.blockSignals(True)
        b.freq.setRange(0, max(n - 1, 0))
        # start near the low end where the box action is (about a third of the way up)
        b.freq.setValue(min(n // 3, max(n - 1, 0)))
        b.freq.blockSignals(False)
        if n <= 8:
            b.info.setText(f"{n} stored frequencies (re-run for a smooth slider)")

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

    def _clear(self):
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

    def _freq_changed(self, *_):
        self.redraw()

    def redraw(self):
        """(Re)build the displayed dataset for the current frequency / mode / cut."""
        if not self.active or not self._snaps:
            return
        b = self.bar
        k = int(np.clip(b.freq.value(), 0, len(self._snaps) - 1))
        f, p = self._snaps[k]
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
        ds.point_data["value"] = (pc * np.exp(1j * self._phase)).real
        self._ds, self._pc = ds, pc
        pl = self.vp.plotter
        t = theme.current()
        self._remove_bar()  # pyvista shares bars by title: a stale one would keep the old colour range
        pl.add_mesh(ds, scalars="value", cmap=_diverging(), clim=(-amax, amax), name="field", pickable=False,
                    smooth_shading=False, show_scalar_bar=True,
                    scalar_bar_args=dict(title="Pressure (Pa)\n", color=t.text, fmt="%.0f", n_labels=3, vertical=True,
                                         position_x=0.9, position_y=0.25, height=0.5, width=0.05))
        for i, c in enumerate(self._cones[:8]):
            pl.add_mesh(c, color=theme.BRAND_RED, name=f"field_cone{i}", pickable=False)
        spl_in = 20 * np.log10(float(np.max(np.abs(p[self._inside]))) / 20e-6) if self._inside.any() else 0
        b.info.setText(f"peak in the box {spl_in:.0f} dB SPL · pink = compression, blue = suction")
        pl.render()

    def _tick(self):
        if not self.active or self._ds is None or not self.vp.isVisible():
            return
        b = self.bar
        if not b.play.isChecked():
            self._phase = (self._phase + 2 * np.pi / 36) % (2 * np.pi)
            self._ds.point_data["value"] = (self._pc * np.exp(1j * self._phase)).real
            self._frames += 1
            if b.sweep.isChecked() and self._frames % 36 == 0:  # one full cycle per frequency step
                n = b.freq.maximum() + 1
                b.freq.setValue((b.freq.value() + 1) % max(n, 1))
                return
            self.vp.plotter.render()
