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
    """Pressure on a section plane through the air domain, animated in time."""

    def __init__(self, session, parent=None):
        super().__init__(session, parent)
        self._label("Frequency")
        self.freq = QComboBox(); self.bar.addWidget(self.freq)
        self._label("Show")
        self.qty = QComboBox()
        self.qty.addItems(["Pressure (animated)", "SPL", "Phase"])
        self.qty.setCurrentIndex(1)
        self.bar.addWidget(self.qty)
        self._label("Plane")
        self.plane = QComboBox(); self.plane.addItems(["Side (YZ)", "Top (XZ)", "Front (XY)"])
        self.bar.addWidget(self.plane)
        self.pos = QSlider(Qt.Horizontal); self.pos.setRange(0, 100); self.pos.setValue(50); self.pos.setFixedWidth(120)
        self.pos.setToolTip("Section plane position")
        self.bar.addWidget(self.pos)
        self.walls = QCheckBox("Cabinet"); self.walls.setChecked(True); self.bar.addWidget(self.walls)
        self.play = QPushButton("Pause"); self.play.setCheckable(True); self.bar.addWidget(self.play)
        self.bar.addStretch(1)
        self.info = QLabel(""); self.info.setObjectName("dim"); self.bar.addWidget(self.info)
        from ..explain import tag
        for w, k in ((self.freq, "field:freq"), (self.qty, "field:qty"), (self.plane, "field:plane"),
                     (self.pos, "field:cut"), (self.walls, "field:cabinet"), (self.play, "field:play")):
            tag(w, k)
        for w in (self.freq, self.qty, self.plane):
            w.currentIndexChanged.connect(self._rebuild)
        self.pos.valueChanged.connect(self._rebuild)
        self.walls.toggled.connect(self._rebuild)
        self.play.toggled.connect(lambda on: self.play.setText("Play" if on else "Pause"))
        self.timer = QTimer(self); self.timer.setInterval(40); self.timer.timeout.connect(self._tick)
        self._phase = 0.0
        self._run = None
        self._slice = None

    def refresh(self):
        ds = self.session.primary_data()
        if ds is None:
            return
        doc = self.session.doc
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
        self.snaps = snapshot_pressures(self.sweep, ds.res)
        cur = self.freq.currentText()
        self.freq.blockSignals(True)
        self.freq.clear()
        for f, _ in self.snaps:
            self.freq.addItem(f"{f:.1f} Hz")
        i = self.freq.findText(cur)
        self.freq.setCurrentIndex(i if i >= 0 else min(len(self.snaps) // 3, len(self.snaps) - 1))
        self.freq.blockSignals(False)
        if not self.snaps:
            self.info.setText("No 3D snapshots stored for this run (set snapshot frequencies in Sweep settings).")
            return
        self._rebuild()
        self.timer.start()

    def _rebuild(self, *_):
        if not getattr(self, "snaps", None):
            return
        t = theme.current()
        k = max(self.freq.currentIndex(), 0)
        f, p = self.snaps[k]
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
        if mode == 0:
            # the cavity pressure is often 20-40 dB above the radiated field; scale to the
            # exterior majority so the outgoing wave is visible (cavity saturates)
            amax = float(np.percentile(np.abs(pc), 70)) * 2.0 or 1.0
            sl.point_data["value"] = pc.real
            self.plotter.add_mesh(sl, scalars="value", cmap=div, clim=(-amax, amax), name="slice",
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
        if self.walls.isChecked():
            for tag, col, op in (("wall", t.enclosure, 0.55), ):
                tris = self.mesh.tris_with_tag(tag)
                if len(tris):
                    faces = np.hstack([np.full((len(tris), 1), 3), tris]).ravel()
                    from ..viewport.lighting import CABINET
                    self.plotter.add_mesh(pv.PolyData(self.mesh.points, faces), color=col, opacity=op,
                                          name=tag, smooth_shading=False, **CABINET)
            for name in self.mesh.tag_names:
                if name.startswith("cone_front"):
                    tris = self.mesh.tris_with_tag(name)
                    faces = np.hstack([np.full((len(tris), 1), 3), tris]).ravel()
                    self.plotter.add_mesh(pv.PolyData(self.mesh.points, faces), color=theme.BRAND_RED, name=name)
        if not hasattr(self, "_cam_set"):
            self.plotter.camera_position = [tuple(np.array(self.grid.center) + np.array([2.6, 1.6, 3.2])),
                                            tuple(self.grid.center), (0, 1, 0)]
            self.plotter.reset_camera()
            self.plotter.camera.zoom(1.5)
            self._cam_set = True
        self.info.setText(f"{f:.1f} Hz · max {20 * np.log10(np.abs(pc).max() / 20e-6):.0f} dB SPL in plane")
        self.plotter.render()

    def _tick(self):
        if self.qty.currentIndex() != 0 or self._slice is None or self.play.isChecked() or not self.isVisible():
            return
        self._phase = (self._phase + 2 * np.pi / 36) % (2 * np.pi)
        self._slice.point_data["value"] = (self._pc * np.exp(1j * self._phase)).real
        self.plotter.render()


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
