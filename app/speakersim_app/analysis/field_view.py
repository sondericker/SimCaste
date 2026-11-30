"""3D acoustic views inside analysis panels: section-plane pressure field and directivity balloon."""
from __future__ import annotations

import logging
import os

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
import pyvista as pv
from matplotlib.colors import LinearSegmentedColormap
from pyvistaqt import QtInteractor
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from speakersim.post.field import balloon_triangles, load_mesh, snapshot_pressures

from .. import theme

log = logging.getLogger("speakersim.app.field")


def _cmaps():
    t = theme.current()
    div = LinearSegmentedColormap.from_list("brand_div", ["#5aa2ff", "#16263d", "#0b0b0c", theme.BRAND_DEEP,
                                                           theme.BRAND_RED, "#ffd0dc"])
    seq = LinearSegmentedColormap.from_list("brand_seq", ["#000000", theme.BRAND_DARK, theme.BRAND_DEEP,
                                                           theme.BRAND_RED, "#ffb38a", "#ffffff"])
    return div, seq


class _Base(QWidget):
    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.bar = QHBoxLayout()
        self.bar.setSpacing(6)
        lay.addLayout(self.bar)
        self.plotter = QtInteractor(self, auto_update=False)
        from ..viewport.lighting import studio_lighting
        studio_lighting(self.plotter)
        lay.addWidget(self.plotter.interactor, 1)
        t = theme.current()
        self.plotter.set_background(t.view_bottom, top=t.view_top)
        self.plotter.enable_anti_aliasing("ssaa")

    def _label(self, txt):
        lab = QLabel(txt)
        lab.setObjectName("dim")
        self.bar.addWidget(lab)

    def closeEvent(self, e):
        self.plotter.close()
        super().closeEvent(e)


class FieldView(_Base):
    """Pressure on a section plane through the air domain, animated in time.

    Row 1: what to show, the plane and its position, the cabinet.  Row 2: a fine frequency slider (blended between
    simulated frequencies, labelled).  Row 3: the cone-cycle slider (0-359 deg) that holds the animation at any
    moment and moves the cone with it, plus Play/Pause."""

    def __init__(self, session, parent=None):
        super().__init__(session, parent)
        from ..viewport.field_overlay import FREQ_STEPS
        self._label("Show")
        self.qty = QComboBox()
        self.qty.addItems(["Pressure (animated)", "SPL", "Phase"])
        self.qty.setCurrentIndex(0)
        self.qty.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.bar.addWidget(self.qty)
        self._label("Plane")
        self.plane = QComboBox(); self.plane.addItems(["Side (YZ)", "Top (XZ)", "Front (XY)"])
        self.bar.addWidget(self.plane)
        self.pos = QSlider(Qt.Horizontal); self.pos.setRange(0, 100); self.pos.setValue(50); self.pos.setFixedWidth(120)
        self.pos.setToolTip("Section plane position")
        self.bar.addWidget(self.pos)
        self.walls = QCheckBox("Cabinet"); self.walls.setChecked(True); self.bar.addWidget(self.walls)
        self.bar.addStretch(1)
        self.info = QLabel(""); self.info.setObjectName("dim"); self.bar.addWidget(self.info)
        lay = self.layout()

        def row(title):
            h = QHBoxLayout(); h.setSpacing(8)
            lab = QLabel(title); lab.setObjectName("dim"); lab.setFixedWidth(74); h.addWidget(lab)
            lay.insertLayout(lay.indexOf(self.plotter.interactor), h)
            return h, lab
        h, self.freq_name = row("Frequency")
        self.freq = QSlider(Qt.Horizontal); self.freq.setRange(0, FREQ_STEPS); self.freq.setPageStep(20)
        h.addWidget(self.freq, 1)
        self.freq_label = QLabel("—"); self.freq_label.setMinimumWidth(170)
        f = self.freq_label.font(); f.setBold(True); self.freq_label.setFont(f)
        h.addWidget(self.freq_label)
        h, self.phase_name = row("Cone cycle")
        self.phase = QSlider(Qt.Horizontal); self.phase.setRange(0, 359); self.phase.setPageStep(15)
        self.phase.setTickPosition(QSlider.TicksBelow); self.phase.setTickInterval(90)
        h.addWidget(self.phase, 1)
        self.phase_label = QLabel("0°"); self.phase_label.setMinimumWidth(170); h.addWidget(self.phase_label)
        self.play = QPushButton("Pause"); self.play.setCheckable(True); h.addWidget(self.play)
        from ..explain import tag
        for w, k in ((self.freq, "field:freq"), (self.freq_name, "field:freq"), (self.qty, "field:qty"),
                     (self.plane, "field:plane"), (self.pos, "field:cut"), (self.walls, "field:cabinet"),
                     (self.play, "field:play"), (self.phase, "field:phase"), (self.phase_name, "field:phase"),
                     (self.phase_label, "field:phase")):
            tag(w, k)
        for w in (self.qty, self.plane):
            w.currentIndexChanged.connect(self._rebuild)
        self.freq.valueChanged.connect(self._rebuild)
        self.pos.valueChanged.connect(self._rebuild)
        self.walls.toggled.connect(self._rebuild)
        self.play.toggled.connect(lambda on: self.play.setText("Play" if on else "Pause"))
        self.phase.sliderMoved.connect(self._phase_moved)
        self.phase.actionTriggered.connect(lambda *_: QTimer.singleShot(0, lambda: self._phase_moved(self.phase.value())))
        self.timer = QTimer(self); self.timer.setInterval(33); self.timer.timeout.connect(self._tick)
        self._phase = 0.0
        self._run = None
        self._slice = None
        self._interp = None
        self._cones = []        # (moving PolyData, rest points, unit axis, source index)
        self._X = {}

    def refresh(self):
        from speakersim.post.field import FieldInterpolator
        from ..viewport.field_overlay import FREQ_STEPS
        ds = self.session.primary_data()
        if ds is None:
            return
        doc = self.session.doc
        first = self._run is None
        if self._run != ds.run_id:
            self._run = ds.run_id
            mpath = doc.results_dir(ds.run_id) / "mesh.npz"
            if not mpath.exists():
                self.info.setText("This run has no stored mesh.")
                return
            self.mesh = load_mesh(mpath)
            cells = np.hstack([np.full((len(self.mesh.tets), 1), 4), self.mesh.tets]).ravel()
            self.grid = pv.UnstructuredGrid(cells, np.full(len(self.mesh.tets), pv.CellType.TETRA), self.mesh.points)
            self.sweep = doc.load_run(ds.run_id)
            self._cone_src = self._cone_meshes(doc)
            wt = self.mesh.tris_with_tag("wall")
            wp = self.mesh.points[np.unique(wt)] if len(wt) else self.mesh.points
            self._box_size = float(np.max(wp.max(0) - wp.min(0)))
        self.snaps = snapshot_pressures(self.sweep, ds.res)
        if not self.snaps:
            self._interp = None
            self.info.setText("No 3D snapshots stored for this run (set snapshot frequencies in Sweep settings).")
            return
        self._interp = FieldInterpolator(self.sweep, ds.res)
        if first:
            self.freq.blockSignals(True); self.freq.setValue(FREQ_STEPS // 3); self.freq.blockSignals(False)
        self._rebuild()
        self.timer.start()

    def _cone_meshes(self, doc):
        """Each driver cone as its own small mesh, so the cycle slider can move it along its axis."""
        out = []
        insts = list(doc.project.drivers)
        for name in self.mesh.tag_names:
            if not name.startswith("cone_front"):
                continue
            tris = self.mesh.tris_with_tag(name)
            if not len(tris):
                continue
            used = np.unique(tris)
            remap = -np.ones(len(self.mesh.points), int); remap[used] = np.arange(len(used))
            pd = pv.PolyData(self.mesh.points[used].copy(), np.hstack([np.full((len(tris), 1), 3), remap[tris]]).ravel())
            tail = name.rsplit("_", 1)[-1]
            i = int(tail) if tail.isdigit() else len(out)
            ax = np.asarray(insts[i].axis, float) if i < len(insts) else np.array([0.0, 0.0, 1.0])
            out.append((pd, ax / (np.linalg.norm(ax) or 1.0), i))
        return out

    def _freq(self):
        from ..viewport.field_overlay import slider_freq
        return slider_freq(self._interp, self.freq.value())

    def _rebuild(self, *_):
        if self._interp is None:
            return
        from ..viewport.field_overlay import freq_label
        t = theme.current()
        f = self._freq()
        p = self._interp.pressure(f)
        self._X = self._interp.excursion(f)
        self.freq_label.setText(freq_label(self._interp, f))
        self.grid.point_data["pr"] = p.real
        self.grid.point_data["pi"] = p.imag
        axis = ("x", "y", "z")[self.plane.currentIndex()]
        b = self.grid.bounds
        ax = "xyz".index(axis)
        lo, hi = b[2 * ax], b[2 * ax + 1]
        origin = list(self.grid.center)
        origin[ax] = lo + (hi - lo) * (0.02 + 0.96 * self.pos.value() / 100)
        sl = self.grid.slice(normal=axis, origin=origin)
        self._slice = sl
        self.plotter.clear_actors()
        div, seq = _cmaps()
        mode = self.qty.currentIndex()
        pc = sl.point_data["pr"] + 1j * sl.point_data["pi"]
        self._pc = pc
        animated = mode == 0
        for w in (self.phase, self.phase_name, self.phase_label, self.play):
            w.setEnabled(animated)
        if mode == 0:
            # the cavity pressure is often 20-40 dB above the radiated field; scale to the
            # exterior majority so the outgoing wave is visible (cavity saturates)
            amax = float(np.percentile(np.abs(pc), 70)) * 2.0 or 1.0
            sl.point_data["value"] = (pc * np.exp(1j * self._phase)).real
            self.plotter.add_mesh(sl, scalars="value", cmap=div, clim=(-amax, amax), name="slice",
                                  interpolate_before_map=True,
                                  scalar_bar_args=dict(title="Pressure (Pa)", color=t.text, fmt="%.2g"))
        elif mode == 1:
            spl = 20 * np.log10(np.abs(pc) / 20e-6 + 1e-12)
            hi_db = float(np.percentile(spl, 99.5))
            sl.point_data["value"] = spl
            self.plotter.add_mesh(sl, scalars="value", cmap=seq, clim=(hi_db - 40, hi_db), name="slice",
                                  scalar_bar_args=dict(title="SPL (dB)", color=t.text, fmt="%.0f"))
        else:
            sl.point_data["value"] = np.degrees(np.angle(pc))
            self.plotter.add_mesh(sl, scalars="value", cmap="twilight", clim=(-180, 180), name="slice",
                                  scalar_bar_args=dict(title="Phase (°)", color=t.text, fmt="%.0f"))
        self._cones = []
        if self.walls.isChecked():
            tris = self.mesh.tris_with_tag("wall")
            if len(tris):
                faces = np.hstack([np.full((len(tris), 1), 3), tris]).ravel()
                from ..viewport.lighting import CABINET
                self.plotter.add_mesh(pv.PolyData(self.mesh.points, faces), color=t.enclosure, opacity=0.55,
                                      name="wall", smooth_shading=False, **CABINET)
        for k, (pd, axv, j) in enumerate(self._cone_src[:8]):
            moving = pd.copy()
            self.plotter.add_mesh(moving, color=theme.BRAND_RED, name=f"cone{k}", smooth_shading=True)
            self._cones.append((moving, np.asarray(pd.points).copy(), axv, j))
        if not hasattr(self, "_cam_set"):
            self.plotter.camera_position = [tuple(np.array(self.grid.center) + np.array([2.6, 1.6, 3.2])),
                                            tuple(self.grid.center), (0, 1, 0)]
            self.plotter.reset_camera()
            self.plotter.camera.zoom(1.5)
            self._cam_set = True
        self.info.setText(f"max {20 * np.log10(np.abs(pc).max() / 20e-6):.0f} dB SPL in plane")
        self._apply_phase(render=False)
        self.plotter.render()

    def _apply_phase(self, render=True):
        """Field (pressure mode) and cones at the current phase; the cycle label and slider follow."""
        from ..viewport.field_overlay import cone_state
        e = np.exp(1j * self._phase)
        if self._slice is not None and self.qty.currentIndex() == 0:
            self._slice.point_data["value"] = (self._pc * e).real
        X = self._X
        xmax = max((abs(x) for x in X.values()), default=0.0) or 1.0
        amp = 0.035 * getattr(self, "_box_size", 0.3)   # exaggerated cone travel, so the motion is visible
        for pd, rest, axv, j in self._cones:
            pd.points = rest + amp * (X.get(j, 0.0) * e).real / xmax * axv
        self.phase_label.setText(cone_state(X, self._phase))
        deg = int(round(np.rad2deg(self._phase))) % 360
        if self.phase.value() != deg:
            self.phase.blockSignals(True); self.phase.setValue(deg); self.phase.blockSignals(False)
        if render:
            self.plotter.render()

    def _phase_moved(self, deg):
        if not self.play.isChecked():
            self.play.setChecked(True)      # dragging the cycle slider pauses the animation
        self._phase = np.deg2rad(deg % 360)
        self._apply_phase()

    def _tick(self):
        if self.qty.currentIndex() != 0 or self._slice is None or self.play.isChecked() or not self.isVisible():
            return
        from ..viewport.field_overlay import PHASE_STEP_DEG
        self._phase = (self._phase + np.deg2rad(PHASE_STEP_DEG)) % (2 * np.pi)
        self._apply_phase()


class BalloonView(_Base):
    """3D directivity balloon from the full-sphere far field."""

    def __init__(self, session, parent=None):
        super().__init__(session, parent)
        self._label("Frequency")
        self.slider = QSlider(Qt.Horizontal); self.slider.setFixedWidth(220); self.bar.addWidget(self.slider)
        self.flab = QLabel(""); self.bar.addWidget(self.flab)
        self._label("Range")
        self.rng = QComboBox(); self.rng.addItems(["20 dB", "30 dB", "40 dB"]); self.rng.setCurrentIndex(1)
        self.bar.addWidget(self.rng)
        self.bar.addStretch(1)
        self.slider.valueChanged.connect(self._draw)
        self.rng.currentIndexChanged.connect(self._draw)
        from ..explain import tag
        tag(self.slider, "balloon:freq"); tag(self.rng, "balloon:range")
        self._tri = None

    def refresh(self):
        ds = self.session.primary_data()
        if ds is None or "balloon_spl" not in ds.A["directivity"]:
            return
        D = ds.A["directivity"]
        self.dirs = D["balloon_dirs"]
        self.bspl = D["balloon_spl"]
        self.f = ds.A["freqs"]
        self._tri = balloon_triangles(self.dirs)
        self.slider.blockSignals(True)
        self.slider.setRange(0, len(self.f) - 1)
        if self.slider.value() == 0:
            self.slider.setValue(len(self.f) // 2)
        self.slider.blockSignals(False)
        self._draw()

    def _draw(self, *_):
        if self._tri is None:
            return
        t = theme.current()
        j = self.slider.value()
        R = (20, 30, 40)[self.rng.currentIndex()]
        db = self.bspl[:, j] - self.bspl[:, j].max()
        r = 0.08 + 0.92 * np.clip((db + R) / R, 0, 1)
        # local frame: forward (on-axis) = +z in the global frame for the default boxes; draw as-is
        pts = self.dirs * r[:, None]
        faces = np.hstack([np.full((len(self._tri), 1), 3), self._tri]).ravel()
        pd = pv.PolyData(pts, faces)
        pd.point_data["dB"] = db
        _, seq = _cmaps()
        self.plotter.clear_actors()
        self.plotter.add_mesh(pd, scalars="dB", cmap=seq, clim=(-R, 0), smooth_shading=True, name="balloon",
                              scalar_bar_args=dict(title="dB re max", color=t.text, fmt="%.0f"))
        self.plotter.add_mesh(pv.Arrow(start=(0, 0, 0), direction=(0, 0, 1.25), scale=1.0), color="#ffffff", opacity=0.6, name="axis")
        self.flab.setText(f"{self.f[j]:.0f} Hz")
        if not hasattr(self, "_cam"):
            self.plotter.camera_position = [(2.4, 1.6, 3.0), (0, 0, 0), (0, 1, 0)]
            self.plotter.reset_camera()
            self._cam = True
        self.plotter.render()
