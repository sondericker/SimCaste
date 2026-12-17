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
from ..units import fmt_hz

log = logging.getLogger("speakersim.app.field")


def _cmaps():
    from ..viewport.field_overlay import diverging
    div = diverging()                      # blue - black (zero, the middle) - pink, the same in every view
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
        from ..nokeys import no_keys
        no_keys(self.plotter)  # no hidden VTK keys
        from ..viewport.lighting import studio_lighting
        studio_lighting(self.plotter)
        row = QHBoxLayout(); row.setSpacing(0); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.plotter.interactor, 1)
        from ..viewport.colorbar import ColorRangeBar
        self.crange = ColorRangeBar()            # draggable pressure legend (pressure views only)
        self.crange.setVisible(False)
        self.crange.rangeChanged.connect(self._range_changed)
        row.addWidget(self.crange)
        lay.addLayout(row, 1)
        self._range_actor = None
        t = theme.current()
        self.plotter.set_background(t.view_bottom, top=t.view_top)
        self.plotter.enable_anti_aliasing("ssaa")
        from ..viewport.viewcube import ViewCube
        self.cube = ViewCube(self.plotter, self._look, self._turn)

    # ------------------------------------------------------------------ camera: view cube + memory
    def cam_key(self):
        """Which remembered camera this view uses (one per kind of 3D view)."""
        return type(self).__name__

    def _look(self, direction, up=(0, 1, 0), zoom=1.0):
        """Look at the scene from `direction` (the view cube's faces, edges and corners)."""
        b = self.plotter.bounds
        c = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])
        d = np.asarray(direction, float)
        d /= np.linalg.norm(d)
        self.plotter.camera_position = [tuple(c + d), tuple(c), tuple(up)]
        self.plotter.reset_camera()
        self.plotter.camera.zoom(zoom)
        self.plotter.render()

    def _turn(self, kind):
        from ..viewport.viewcube import turn_camera
        turn_camera(self.plotter.camera, kind)
        self.plotter.renderer.ResetCameraClippingRange()
        self.plotter.render()

    def save_camera(self):
        """Remember the orientation and zoom, so the view comes back the same when the user returns to it."""
        if not getattr(self, "_cam_ready", False):
            return
        try:
            cam = self.plotter.camera
            store = self.session.__dict__.setdefault("cameras", {})
            store[self.cam_key()] = (list(map(tuple, self.plotter.camera_position)), cam.parallel_projection,
                                     cam.parallel_scale, cam.view_angle)
        except Exception:  # noqa: BLE001  (the render window may already be gone)
            pass

    def _first_camera(self, default):
        """Set the camera the first time the scene is drawn: the remembered one if there is one, else default()."""
        saved = getattr(self.session, "cameras", {}).get(self.cam_key())
        if saved:
            pos, par, scale, angle = saved
            self.plotter.camera_position = pos
            cam = self.plotter.camera
            cam.parallel_projection = par
            cam.parallel_scale = scale
            cam.view_angle = angle
            self.plotter.renderer.ResetCameraClippingRange()
        else:
            default()
        self._cam_ready = True

    def hideEvent(self, e):
        self.save_camera()
        super().hideEvent(e)

    # ------------------------------------------------------------------ draggable pressure range
    def _pressure_mesh(self, mesh, title, auto, peak, **kw):
        """Add `mesh` colored by its "value" with the diverging map; the draggable legend sets the range."""
        div, _seq = _cmaps()
        self.crange.set_title(title)
        self.crange.set_auto(auto, peak)
        self.crange.setVisible(True)
        R = self.crange.half_range
        self._range_actor = self.plotter.add_mesh(mesh, scalars="value", cmap=div, clim=(-R, R), name="slice",
                                                  interpolate_before_map=True, show_scalar_bar=False, **kw)
        return self._range_actor

    def _no_pressure_range(self):
        self.crange.setVisible(False)
        self._range_actor = None

    def _range_changed(self, R):
        a = self._range_actor
        if a is None:
            return
        try:
            a.mapper.scalar_range = (-R, R)
        except Exception:  # noqa: BLE001  (actor gone with the scene)
            return
        self.plotter.render()

    def _label(self, txt):
        lab = QLabel(txt)
        lab.setObjectName("dim")
        self.bar.addWidget(lab)

    def closeEvent(self, e):
        self.save_camera()
        self.plotter.close()
        super().closeEvent(e)


class _Span:
    """Frequency range of the field slider over two sources: the FEM snapshots (FieldInterpolator) and, above
    them, the transient solver's fields (FdtdField)."""

    def __init__(self, interp, fd):
        self.interp, self.fd = interp, fd
        fs = list(interp.f_snap)
        if fd is not None:
            fs += [f for f in fd.f_snap if f > interp.fmax * 1.001]
        self.f_snap = np.asarray(sorted(fs))

    @property
    def fmin(self):
        return float(self.f_snap[0])

    @property
    def fmax(self):
        return float(self.f_snap[-1])

    def uses_fd(self, f):
        return self.fd is not None and f > self.interp.fmax * 1.001

    def nearest_snapshot(self, f):
        k = int(np.argmin(np.abs(np.log(self.f_snap) - np.log(f))))
        return k, float(self.f_snap[k])

    def is_simulated(self, f, rel=2e-3):
        return abs(self.nearest_snapshot(f)[1] / f - 1) < rel


class FieldView(_Base):
    """Pressure on a section plane through the air domain, animated in time.

    Row 1: what to show, the plane and its position, the cabinet.  Row 2: a fine frequency slider (blended between
    simulated frequencies, labeled).  Row 3: the cone-cycle slider (0-359 deg) that holds the animation at any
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
            # the transient solver's fields above the 3D FEM range, on its grid of sampled cubes
            self._fd, self._img = None, None
            fpath = doc.results_dir(ds.run_id) / "fdtd_field.npz"
            if fpath.exists():
                from speakersim.post.field import FdtdField
                self._fd = FdtdField(fpath)
                self._img = pv.ImageData(dimensions=self._fd.shape, spacing=(self._fd.spacing,) * 3,
                                         origin=tuple(self._fd.origin))
            wt = self.mesh.walls()
            wp = self.mesh.points[np.unique(wt)] if len(wt) else self.mesh.points
            self._box_size = float(np.max(wp.max(0) - wp.min(0)))
        self.snaps = snapshot_pressures(self.sweep, ds.res)
        if not self.snaps:
            self._interp = None
            self.info.setText("No 3D snapshots stored for this run (set them on the Simulation page ▸ More options ▸ 3D field at).")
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

    def _span(self):
        """The fine slider's range: the 3D snapshots, then the transient solver's fields above them."""
        return _Span(self._interp, getattr(self, "_fd", None))

    def _freq(self):
        from ..viewport.field_overlay import slider_freq
        return slider_freq(self._span(), self.freq.value())

    def _rebuild(self, *_):
        if self._interp is None:
            return
        from ..viewport.field_overlay import freq_label
        t = theme.current()
        f = self._freq()
        self._X = self._interp.excursion(f)
        span = self._span()
        self.freq_label.setText(freq_label(span, f) + ("  ·  transient solver" if span.uses_fd(f) else ""))
        if span.uses_fd(f):
            p = self._fd.pressure(f, self._interp.excitation(f))
            data = self._img
            data.point_data["pr"] = p.real.ravel(order="F")
            data.point_data["pi"] = p.imag.ravel(order="F")
        else:
            p = self._interp.pressure(f)
            data = self.grid
            self.grid.point_data["pr"] = p.real
            self.grid.point_data["pi"] = p.imag
        axis = ("x", "y", "z")[self.plane.currentIndex()]
        ref = self._img if self._img is not None else self.grid      # same plane position for both sources
        b = ref.bounds
        ax = "xyz".index(axis)
        lo, hi = b[2 * ax], b[2 * ax + 1]
        origin = list(ref.center)
        origin[ax] = lo + (hi - lo) * (0.02 + 0.96 * self.pos.value() / 100)
        sl = data.slice(normal=axis, origin=origin)
        if sl.n_points == 0:
            self.info.setText("The plane is outside the field here; move it")
            return
        self._slice = sl
        self.plotter.clear_actors()
        div, seq = _cmaps()
        mode = self.qty.currentIndex()
        pc = sl.point_data["pr"] + 1j * sl.point_data["pi"]
        fin = np.isfinite(pc)
        pc = np.where(fin, pc, 0)
        self._pc = pc
        animated = mode == 0
        for w in (self.phase, self.phase_name, self.phase_label, self.play):
            w.setEnabled(animated)
        if mode == 0:
            # the cavity pressure is often 20-40 dB above the radiated field; scale to the
            # exterior majority so the outgoing wave is visible (cavity saturates)
            amax = float(np.percentile(np.abs(pc[fin]), 70)) * 2.0 if fin.any() else 1.0
            amax = amax or 1.0
            from ..viewport.field_overlay import cycle
            sl.point_data["value"] = (pc * cycle(self._X, self._phase)).real
            self._pressure_mesh(sl, "Pressure (Pa)", amax, float(np.abs(pc).max()))
        elif mode == 1:
            self._no_pressure_range()
            spl = 20 * np.log10(np.abs(pc) / 20e-6 + 1e-12)
            spl = np.where(fin, spl, np.nan)
            hi_db = float(np.nanpercentile(spl, 99.5))
            sl.point_data["value"] = spl
            self.plotter.add_mesh(sl, scalars="value", cmap=seq, clim=(hi_db - 40, hi_db), name="slice",
                                  scalar_bar_args=dict(title="SPL (dB)", color=t.text, fmt="%.0f"))
        else:
            self._no_pressure_range()
            sl.point_data["value"] = np.degrees(np.angle(pc))
            self.plotter.add_mesh(sl, scalars="value", cmap="twilight", clim=(-180, 180), name="slice",
                                  scalar_bar_args=dict(title="Phase (°)", color=t.text, fmt="%.0f"))
        self._cones = []
        if self.walls.isChecked():
            tris = self.mesh.walls()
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
            def default():
                self.plotter.camera_position = [tuple(np.array(self.grid.center) + np.array([2.6, 1.6, 3.2])),
                                                tuple(self.grid.center), (0, 1, 0)]
                self.plotter.reset_camera()
                self.plotter.camera.zoom(1.5)
            self._first_camera(default)
            self._cam_set = True
        self.info.setText(f"max {20 * np.log10(np.abs(pc).max() / 20e-6):.0f} dB SPL in plane")
        self._apply_phase(render=False)
        self.plotter.render()

    def _apply_phase(self, render=True):
        """Field (pressure mode) and cones at the current phase; the cycle label and slider follow."""
        from ..viewport.field_overlay import cone_state, cycle
        X = self._X
        e = cycle(X, self._phase)
        if self._slice is not None and self.qty.currentIndex() == 0:
            self._slice.point_data["value"] = (self._pc * e).real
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
    """3D directivity balloon from the full-sphere far field, with the cabinet drawn at its center (shrunk to fit,
    oriented as in the room) and the listening axis as an arrow."""

    def __init__(self, session, parent=None):
        super().__init__(session, parent)
        # two rows, so nothing overlaps in a narrow tile: frequency on top, range + cabinet below
        def name(text):
            lab = QLabel(text); lab.setObjectName("dim"); lab.setFixedWidth(74); return lab
        self.bar.addWidget(name("Frequency"))
        self.slider = QSlider(Qt.Horizontal); self.slider.setMinimumWidth(100); self.bar.addWidget(self.slider, 1)
        self.flab = QLabel(""); self.flab.setMinimumWidth(70)
        f = self.flab.font(); f.setBold(True); self.flab.setFont(f)
        self.bar.addWidget(self.flab)
        row2 = QHBoxLayout(); row2.setSpacing(8)
        self.layout().insertLayout(self.layout().indexOf(self.plotter.interactor), row2)
        row2.addWidget(name("Range"))
        self.rng = QSlider(Qt.Horizontal); self.rng.setRange(3, 40); self.rng.setValue(30); self.rng.setSingleStep(1)
        self.rng.setPageStep(5); self.rng.setMinimumWidth(100)
        self.rng.setTickPosition(QSlider.TicksBelow); self.rng.setTickInterval(5)
        row2.addWidget(self.rng, 1)
        self.rlab = QLabel("30 dB"); self.rlab.setMinimumWidth(70); row2.addWidget(self.rlab)
        self.cab = QCheckBox("Cabinet"); self.cab.setChecked(True); row2.addWidget(self.cab)
        self.plotter.enable_depth_peeling(number_of_peels=6)   # correct see-through balloon around the cabinet
        self.slider.valueChanged.connect(self._draw)
        self.rng.valueChanged.connect(self._draw)
        self.cab.toggled.connect(self._draw)
        from ..explain import tag
        tag(self.slider, "balloon:freq"); tag(self.rng, "balloon:range"); tag(self.rlab, "balloon:range")
        tag(self.cab, "field:cabinet")
        self._tri = None
        self._run = None
        self._cabinet = None
        self._fwd = np.array([0.0, 0.0, 1.0])

    def refresh(self):
        ds = self.session.primary_data()
        if ds is None or "balloon_spl" not in ds.A["directivity"]:
            return
        D = ds.A["directivity"]
        self.dirs = D["balloon_dirs"]
        self.bspl = D["balloon_spl"]
        self.f = ds.A["freqs"]
        self._tri = balloon_triangles(self.dirs)
        if self._run != ds.run_id:
            self._run = ds.run_id
            self._load_cabinet(ds.run_id)
        self.slider.blockSignals(True)
        self.slider.setRange(0, len(self.f) - 1)
        if self.slider.value() == 0:
            self.slider.setValue(len(self.f) // 2)
        self.slider.blockSignals(False)
        self._draw()

    def _load_cabinet(self, run_id):
        """The cabinet's wall surface (from the run's mesh), centered on the far-field reference point and scaled so
        it sits inside the balloon. The balloon is direction-only, so the cabinet is not to scale with it."""
        self._cabinet, self._cones = None, []
        doc = self.session.doc
        try:
            obs = doc.load_run(run_id).obs
            self._fwd = np.asarray(obs.forward, float) / (np.linalg.norm(obs.forward) or 1.0)
            mpath = doc.results_dir(run_id) / "mesh.npz"
            if not mpath.exists():
                return
            mesh = load_mesh(mpath)
            wall = mesh.walls()
            if not len(wall):
                return
            wp = mesh.points[np.unique(wall)]
            lo, hi = wp.min(0), wp.max(0)
            centre = (lo + hi) / 2
            scale = 0.42 / (float(np.max(hi - lo)) / 2 or 1.0)   # half the largest side -> 0.42 balloon units
            tf = lambda P: (P - centre) * scale  # noqa: E731  (the cabinet, centred in the balloon)
            self._cabinet = pv.PolyData(tf(mesh.points), np.hstack([np.full((len(wall), 1), 3), wall]).ravel())
            for name in mesh.tag_names:
                if name.startswith("cone_front"):
                    tris = mesh.tris_with_tag(name)
                    if len(tris):
                        self._cones.append(pv.PolyData(tf(mesh.points), np.hstack([np.full((len(tris), 1), 3),
                                                                                   tris]).ravel()))
        except Exception as e:  # noqa: BLE001  (an old run without mesh / observation data: balloon only)
            log.info("balloon: no cabinet (%s)", e)

    def _draw(self, *_):
        if self._tri is None:
            return
        t = theme.current()
        j = self.slider.value()
        R = float(self.rng.value())
        self.rlab.setText(f"{R:.0f} dB")
        db = self.bspl[:, j] - self.bspl[:, j].max()
        r = 0.08 + 0.92 * np.clip((db + R) / R, 0, 1)
        pts = self.dirs * r[:, None]
        faces = np.hstack([np.full((len(self._tri), 1), 3), self._tri]).ravel()
        pd = pv.PolyData(pts, faces)
        pd.point_data["dB"] = db
        # the far field is sampled at a few hundred directions: smooth the surface (and the dB colours with it) so
        # the lighting doesn't pick out every facet
        try:
            pd = pd.subdivide(2, subfilter="loop").compute_normals(auto_orient_normals=True)
        except Exception:  # noqa: BLE001
            pass
        _, seq = _cmaps()
        show_cab = self.cab.isChecked() and self._cabinet is not None
        self.plotter.clear_actors()
        self.plotter.add_mesh(pd, scalars="dB", cmap=seq, clim=(-R, 0), smooth_shading=True, name="balloon",
                              opacity=0.62 if show_cab else 1.0, culling="back" if show_cab else None,
                              scalar_bar_args=dict(title="dB re max", color=t.text, fmt="%.0f"))
        if show_cab:
            from ..viewport.lighting import CABINET
            self.plotter.add_mesh(self._cabinet, color=t.enclosure, name="cabinet", smooth_shading=False, **CABINET)
            for k, c in enumerate(self._cones[:8]):
                self.plotter.add_mesh(c, color=theme.BRAND_RED, name=f"cone{k}")
        self.plotter.add_mesh(pv.Arrow(start=(0, 0, 0), direction=tuple(self._fwd * 1.25), scale=1.0),
                              color="#ffffff", opacity=0.6, name="axis")
        self.flab.setText(f"{fmt_hz(self.f[j])}")
        if not hasattr(self, "_cam"):
            def default():
                self.plotter.camera_position = [(2.4, 1.6, 3.0), (0, 0, 0), (0, 1, 0)]
                self.plotter.reset_camera()
                self.plotter.camera.zoom(1.35)
            self._first_camera(default)
            self._cam = True
        self.plotter.render()


class SurfaceView(_Base):
    """A level landscape in 3D (waterfall, directivity, line pressure): x = frequency (log), depth = the second axis,
    height and color = level. Labeled axes with units, a level-range slider, a height slider and Reset view."""

    LX, LY, LZ = 1.6, 1.0, 0.55    # scene box (the data are normalised into it; the labels carry the real values)

    def __init__(self, session, parent=None):
        super().__init__(session, parent)

        def name(text):
            lab = QLabel(text); lab.setObjectName("dim"); return lab
        self.bar.addWidget(name("Range"))
        self.rng = QSlider(Qt.Horizontal); self.rng.setRange(6, 60); self.rng.setValue(40); self.rng.setMinimumWidth(90)
        self.rng.setPageStep(5)
        self.bar.addWidget(self.rng, 1)
        self.rlab = QLabel("40 dB"); self.rlab.setMinimumWidth(48); self.bar.addWidget(self.rlab)
        self.bar.addWidget(name("Height"))
        self.hgt = QSlider(Qt.Horizontal); self.hgt.setRange(20, 200); self.hgt.setValue(100); self.hgt.setMinimumWidth(70)
        self.bar.addWidget(self.hgt, 1)
        self.reset = QPushButton("Reset view"); self.bar.addWidget(self.reset)
        self.rng.valueChanged.connect(lambda *_: self._draw())
        self.hgt.valueChanged.connect(lambda *_: self._draw())
        self.reset.clicked.connect(self._reset_view)
        from ..explain import tag
        tag(self.rng, "view:range"); tag(self.rlab, "view:range")
        self.spec = None
        self._gid = None

    def set_spec(self, spec, gid):
        first = self.spec is None or gid != self._gid
        self.spec, self._gid = spec, gid
        if first:
            self.rng.blockSignals(True); self.rng.setValue(int(round(spec.span))); self.rng.blockSignals(False)
        self._draw(reset_camera=first)

    # ---------------------------------------------------------------- geometry
    def _xn(self, f):
        lf = np.log10(np.asarray(f, float))
        return (lf - self._lx0) / (self._lx1 - self._lx0 or 1.0) * self.LX

    def _yn(self, y):
        u = (np.asarray(y, float) - self._y0) / (self._y1 - self._y0 or 1.0)
        if self.spec is not None and self.spec.style == "waterfall":
            u = 1 - u          # waterfall: time zero at the back, later (decayed) slices step towards the viewer
        return u * self.LY

    def _zn(self, z):
        return (np.clip(z, self._zlo, self._zhi) - self._zlo) / (self._zhi - self._zlo or 1.0) * self._lz

    def _draw(self, reset_camera=False):
        sp = self.spec
        if sp is None:
            return
        t = theme.current()
        f = np.asarray(sp.x, float)
        y = np.asarray(sp.y, float)
        z = np.asarray(sp.z, float)
        keep = np.isfinite(f) & (f > 0)
        f, z = f[keep], z[:, keep]
        R = float(self.rng.value())
        if sp.style == "waterfall":   # stop the time axis where everything has decayed below the floor
            live = np.where(np.nanmax(z, axis=1) > np.nanmax(z) - R + 1.0)[0]
            if len(live) and live[-1] + 2 < len(y):
                n = live[-1] + 2
                y, z = y[:n], z[:n]
        self._lx0, self._lx1 = np.log10(f.min()), np.log10(f.max())
        self._y0, self._y1 = float(y.min()), float(y.max())
        self.rlab.setText(f"{R:.0f} dB")
        self._zhi = float(np.nanmax(z))
        self._zlo = self._zhi - R
        self._lz = self.LZ * self.hgt.value() / 100
        X, Y = np.meshgrid(self._xn(f), self._yn(y))
        Zc = np.clip(z, self._zlo, self._zhi)
        grid = pv.StructuredGrid(X, Y, self._zn(Zc))
        grid.point_data["level"] = Zc.ravel(order="F")
        _, seq = _cmaps()
        pl = self.plotter
        pl.clear_actors()
        pl.add_mesh(grid, scalars="level", cmap=seq, clim=(self._zlo, self._zhi), smooth_shading=True,
                    name="surface", show_scalar_bar=True,
                    scalar_bar_args=dict(title=f"{sp.zlabel}\n", color=t.text, fmt="%.0f", n_labels=4, vertical=True,
                                         position_x=0.89, position_y=0.22, height=0.56, width=0.045))
        if sp.style == "waterfall":   # a ridge line along every time slice, like a printed waterfall
            for j in range(0, len(y), max(1, len(y) // 40)):
                pts = np.c_[X[j], Y[j], self._zn(Zc[j]) + 0.002]
                pl.add_mesh(pv.lines_from_points(pts), color="#ffffff", opacity=0.55, line_width=1.2,
                            name=f"ridge{j}")
        for c in sp.contours:          # iso-level lines (e.g. -3 / -6 / -10 dB beamwidth contours)
            if self._zlo < c < self._zhi:
                try:
                    iso = grid.contour([c], scalars="level")
                    if iso.n_points:
                        iso.points[:, 2] += 0.003
                        pl.add_mesh(iso, color="#ffffff", line_width=2, name=f"iso{c}")
                except Exception:  # noqa: BLE001
                    pass
        self._axes(sp, f, y)
        if not hasattr(self, "_cam_set"):
            self._first_camera(self._reset_view)
            self._cam_set = True
            pl.render()
        elif reset_camera:
            self._reset_view()
        else:
            pl.render()

    def _axes(self, sp, f, y):
        """Floor frame, tick labels with units, and axis titles (the scene is normalized; labels carry real values)."""
        t = theme.current()
        pl = self.plotter
        LX, LY, lz = self.LX, self.LY, self._lz
        frame = [((0, 0, 0), (LX, 0, 0)), ((0, 0, 0), (0, LY, 0)), ((0, LY, 0), (LX, LY, 0)), ((LX, 0, 0), (LX, LY, 0)),
                 ((0, LY, 0), (0, LY, lz))]
        for k, (a, b) in enumerate(frame):
            pl.add_mesh(pv.Line(a, b), color=t.text_dim, line_width=1, name=f"frame{k}")
        # frequency ticks along the front edge
        cands = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
        fts = [v for v in cands if f.min() * 0.999 <= v <= f.max() * 1.001]
        if len(fts) < 3:
            fts = list(np.round(np.geomspace(f.min(), f.max(), 4), 0))
        lab = lambda v: (f"{v / 1000:g}k" if v >= 1000 else f"{v:g}") + " Hz"  # noqa: E731
        pts = np.c_[self._xn(fts), np.full(len(fts), -0.07), np.zeros(len(fts))]
        pl.add_point_labels(pts, [lab(v) for v in fts], font_size=11, text_color=t.text, shape_opacity=0,
                            show_points=False, always_visible=True, name="xt")
        # second axis ticks along the left edge
        unit = sp.ylabel[sp.ylabel.rindex("(") + 1:sp.ylabel.rindex(")")] if "(" in sp.ylabel else ""
        yts = np.linspace(self._y0, self._y1, 5)
        ytxt = [(f"{v:.0f}" if abs(self._y1 - self._y0) >= 20 else f"{v:.1f}") + ("" if unit == "°" else " ") + unit
                for v in yts]
        pts = np.c_[np.full(5, -0.1), self._yn(yts), np.zeros(5)]
        pl.add_point_labels(pts, ytxt, font_size=11, text_color=t.text, shape_opacity=0, show_points=False,
                            always_visible=True, name="yt")
        # level ticks up the back-right post
        zts = np.linspace(self._zlo, self._zhi, 3)
        zl = sp.zlabel or ""
        zu = zl[zl.rindex("(") + 1:zl.rindex(")")] if "(" in zl and zl.endswith(")") else (zl.split()[0] if zl else "")
        pl.add_mesh(pv.Line((LX, LY, 0), (LX, LY, lz)), color=t.text_dim, line_width=1, name="zpost")
        pts = np.c_[np.full(3, LX + 0.05), np.full(3, LY), self._zn(zts)]
        pl.add_point_labels(pts, [f"{v:.0f} {zu}" for v in zts], font_size=10, text_color=t.text_dim,
                            shape_opacity=0, show_points=False, always_visible=True, name="zt")
        # axis titles
        titles = [((LX / 2, -0.2, 0), "Frequency"), ((-0.5, LY / 2, 0), sp.ylabel.split(" (")[0])]
        pl.add_point_labels(np.array([p for p, _ in titles], float), [s for _, s in titles], font_size=12,
                            text_color=t.accent, shape_opacity=0, show_points=False, always_visible=True,
                            name="titles")

    def _reset_view(self):
        pl = self.plotter
        c = (self.LX / 2, self.LY / 2, self._lz / 3 if hasattr(self, "_lz") else 0.15)
        pl.camera_position = [(self.LX * 0.55, -1.75, 1.35), c, (0, 0, 1)]
        pl.reset_camera()
        pl.camera.zoom(1.25)
        self._cam_set = True
        pl.render()

    def refresh(self):
        if self.spec is not None:
            self._draw()


class ModeView(_Base):
    """Box resonances (eigenmodes from the 3D model): pick a resonance, see its pressure pattern on a section plane,
    animated as it rings (pink = compression, blue = suction, black = a pressure node)."""

    def __init__(self, session, parent=None):
        super().__init__(session, parent)
        self._label("Resonance")
        self.mode = QComboBox(); self.mode.setMinimumContentsLength(24)
        self.mode.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.bar.addWidget(self.mode, 1)
        self._label("Plane")
        self.plane = QComboBox(); self.plane.addItems(["Side (YZ)", "Top (XZ)", "Front (XY)"])
        self.bar.addWidget(self.plane)
        self.pos = QSlider(Qt.Horizontal); self.pos.setRange(0, 100); self.pos.setValue(50); self.pos.setFixedWidth(110)
        self.pos.setToolTip("Section plane position")
        self.bar.addWidget(self.pos)
        self.walls = QCheckBox("Cabinet"); self.walls.setChecked(True); self.bar.addWidget(self.walls)
        self.play = QPushButton("Pause"); self.play.setCheckable(True); self.bar.addWidget(self.play)
        lay = self.layout()
        self.info = QLabel(""); self.info.setObjectName("dim"); self.info.setWordWrap(True)
        lay.insertWidget(lay.indexOf(self.plotter.interactor), self.info)
        from ..explain import tag
        for w in (self.mode, self.info):
            tag(w, "graph:modes")
        tag(self.plane, "field:plane"); tag(self.pos, "field:cut"); tag(self.walls, "field:cabinet")
        tag(self.play, "field:play")
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.plane.currentIndexChanged.connect(self._rebuild)
        self.pos.valueChanged.connect(self._moved)
        self.walls.toggled.connect(self._moved)
        self.play.toggled.connect(lambda on: self.play.setText("Play" if on else "Pause"))
        self.timer = QTimer(self); self.timer.setInterval(33); self.timer.timeout.connect(self._tick)
        self._phase = 0.0
        self._keep_phase = False
        self._run = None
        self._slice = None
        self.ms = None

    def refresh(self):
        from speakersim.fem.modes import ModeSet
        ds = self.session.primary_data()
        if ds is None or not len(ds.A.get("modes", {}).get("freqs", [])):
            return
        if self._run != ds.run_id:
            self._run = ds.run_id
            doc = self.session.doc
            self.mesh = load_mesh(doc.results_dir(ds.run_id) / "mesh.npz")
            cells = np.hstack([np.full((len(self.mesh.tets), 1), 4), self.mesh.tets]).ravel()
            self.grid = pv.UnstructuredGrid(cells, np.full(len(self.mesh.tets), pv.CellType.TETRA), self.mesh.points)
            self.ms = ModeSet.load(ds.A["modes"]["path"])
            wt = self.mesh.walls()
            wp = self.mesh.points[np.unique(wt)] if len(wt) else self.mesh.points
            self._wall_lo, self._wall_hi = wp.min(0), wp.max(0)
            self.mode.blockSignals(True)
            self.mode.clear()
            for k, (f, q, wh) in enumerate(zip(self.ms.freqs, self.ms.q, self.ms.where)):
                self.mode.addItem(f"{k + 1}  ·  {f:.0f} Hz  ·  Q {q:.0f}" + (f"  ·  {wh}" if wh else ""))
            self.mode.blockSignals(False)
            self._mode_changed()
        else:
            self._rebuild()
        self.timer.start()

    def _mode_changed(self, *_):
        """Show each resonance on the plane that cuts across its standing wave (not along a pressure node)."""
        k = max(0, self.mode.currentIndex())
        wh = self.ms.where[k] if self.ms is not None and k < len(self.ms.where) else ""
        if wh.startswith("across"):
            plane = 2 if "depth" not in wh else (0 if "width" not in wh else (1 if "height" not in wh else 2))
            self.plane.blockSignals(True)
            self.plane.setCurrentIndex(plane)
            self.plane.blockSignals(False)
        self._rebuild()

    def _rebuild(self, *_):
        if self.ms is None or not len(self.ms.freqs):
            return
        t = theme.current()
        k = max(0, self.mode.currentIndex())
        shape = self.ms.shapes[k]
        self.grid.point_data["mr"] = shape.real
        self.grid.point_data["mi"] = shape.imag
        ax = self.plane.currentIndex()
        axis = "xyz"[ax]
        lo, hi = self._wall_lo[ax], self._wall_hi[ax]                 # the cut moves through the cabinet
        origin = list(0.5 * (self._wall_lo + self._wall_hi))
        origin[ax] = lo + (hi - lo) * (0.02 + 0.96 * self.pos.value() / 100)
        sl = self.grid.slice(normal=axis, origin=origin)
        # only the inside of the cabinet: that is where a box resonance lives
        pad = 1e-4
        b = (self._wall_lo[0] - pad, self._wall_hi[0] + pad, self._wall_lo[1] - pad, self._wall_hi[1] + pad,
             self._wall_lo[2] - pad, self._wall_hi[2] + pad)
        try:
            sl = sl.clip_box(b, invert=False)
        except Exception:  # noqa: BLE001
            pass
        self._slice = sl
        self._pc = sl.point_data["mr"] + 1j * sl.point_data["mi"]
        self.plotter.clear_actors()
        if not self._keep_phase:
            self._phase = 0.0                    # each resonance starts at its moment of peak pressure
        self._keep_phase = False
        sl.point_data["value"] = (self._pc * np.cos(self._phase)).real
        self._pressure_mesh(sl, "Pressure (rel.)", 1.0, float(np.abs(self._pc).max()))
        if self.walls.isChecked():
            tris = self.mesh.walls()
            if len(tris):
                faces = np.hstack([np.full((len(tris), 1), 3), tris]).ravel()
                from ..viewport.lighting import CABINET
                self.plotter.add_mesh(pv.PolyData(self.mesh.points, faces), color=t.enclosure, opacity=0.18,
                                      name="wall", smooth_shading=False, **CABINET)
        if getattr(self, "_cam_plane", None) is None and getattr(self.session, "cameras", {}).get(self.cam_key()):
            self._first_camera(lambda: None)
            self._cam_plane = ax
        if getattr(self, "_cam_plane", None) != ax:
            # look at the section plane, a little from the side so the box still reads as 3D
            c = 0.5 * (self._wall_lo + self._wall_hi)
            size = float(np.max(self._wall_hi - self._wall_lo))
            view = {0: np.array([2.4, 0.7, 0.9]), 1: np.array([0.7, 2.4, 0.9]), 2: np.array([0.9, 0.7, 2.4])}[ax]
            up = (0, 0, -1) if ax == 1 else (0, 1, 0)
            self.plotter.camera_position = [tuple(c + size * view), tuple(c), up]
            self.plotter.reset_camera()
            self.plotter.camera.zoom(1.25)
            self._cam_plane = ax
            self._cam_ready = True
        f, q, wh = self.ms.freqs[k], self.ms.q[k], self.ms.where[k]
        ring = "rings for a long time" if q > 50 else ("rings clearly" if q > 10 else "is well damped")
        self.info.setText(f"Resonance {k + 1} of {len(self.ms.freqs)}: {f:.1f} Hz, Q {q:.0f} (it {ring})"
                          + (f", standing wave {wh}" if wh and wh.startswith("across") else (f", {wh}" if wh else ""))
                          + ". Black bands are pressure nodes; damping material works best where the color is "
                            "strongest.")
        self.plotter.render()

    def _moved(self, *_):
        self._keep_phase = True          # moving the plane keeps the animation where it is
        self._rebuild()

    def _tick(self):
        if self._slice is None or self.play.isChecked() or not self.isVisible():
            return
        self._phase = (self._phase + 0.12) % (2 * np.pi)
        self._slice.point_data["value"] = (self._pc * np.cos(self._phase)).real
        self.plotter.render()


class MovieView(_Base):
    """Sound in motion: the transient solver's own time frames. Each driver's cone gives one short pulse; the
    picture shows the pressure on a section plane as the wave leaves the cone, wraps round the cabinet, bounces
    off the edges and rings inside the box. Colors use a square-root scale so the weaker reflections stay
    visible next to the strong wave at the cone."""

    def __init__(self, session, parent=None):
        super().__init__(session, parent)
        self._label("Driver")
        self.src = QComboBox(); self.src.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.bar.addWidget(self.src)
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
        h = QHBoxLayout(); h.setSpacing(8)
        lab = QLabel("Time"); lab.setObjectName("dim"); lab.setFixedWidth(74); h.addWidget(lab)
        self.time = QSlider(Qt.Horizontal); self.time.setRange(0, 1); h.addWidget(self.time, 1)
        self.time_label = QLabel("—"); self.time_label.setMinimumWidth(190)
        f = self.time_label.font(); f.setBold(True); self.time_label.setFont(f)
        h.addWidget(self.time_label)
        self.play = QPushButton("Pause"); self.play.setCheckable(True); h.addWidget(self.play)
        self.speed = QComboBox(); self.speed.addItems(["Slow", "Normal", "Fast"]); self.speed.setCurrentIndex(1)
        h.addWidget(self.speed)
        lay.insertLayout(lay.indexOf(self.plotter.interactor), h)
        self.play.toggled.connect(lambda on: self.play.setText("Play" if on else "Pause"))
        for w in (self.src, self.plane):
            w.currentIndexChanged.connect(self._rebuild)
        self.pos.valueChanged.connect(self._rebuild)
        self.walls.toggled.connect(self._rebuild)
        self.time.valueChanged.connect(self._frame)
        self.time.sliderPressed.connect(lambda: self.play.setChecked(True))
        self.timer = QTimer(self); self.timer.setInterval(40); self.timer.timeout.connect(self._tick)
        self._run = None
        self._slice = None
        self.movie = None

    def cam_key(self):
        return "movie"

    def refresh(self):
        ds = self.session.primary_data()
        if ds is None:
            return
        doc = self.session.doc
        if self._run == ds.run_id:
            return
        self._run = ds.run_id
        path = doc.results_dir(ds.run_id) / "fdtd_movie.npz"
        if not path.exists():
            self.movie = None
            self.info.setText("This run has no time movie: choose the Transient solver on the Simulation page and run "
                              "again.")
            return
        from speakersim.post.field import FdtdMovie
        self.movie = FdtdMovie(path)
        m = self.movie
        self.img = pv.ImageData(dimensions=m.solid.shape, spacing=(m.spacing,) * 3, origin=tuple(m.origin))
        self.src.blockSignals(True); self.src.clear()
        for lab in self.session.doc.load_run(ds.run_id).source_labels[:m.frames.shape[0]]:
            self.src.addItem(lab)
        self.src.blockSignals(False)
        self.time.setRange(0, m.nframes - 1)
        mpath = doc.results_dir(ds.run_id) / "mesh.npz"
        self.mesh = load_mesh(mpath) if mpath.exists() else None
        self._rebuild()
        self.timer.start()

    def _rebuild(self, *_):
        if self.movie is None:
            return
        t = theme.current()
        axis = ("x", "y", "z")[self.plane.currentIndex()]
        ax = "xyz".index(axis)
        b = self.img.bounds
        origin = list(self.img.center)
        origin[ax] = b[2 * ax] + (b[2 * ax + 1] - b[2 * ax]) * (0.02 + 0.96 * self.pos.value() / 100)
        self.img.point_data["v"] = np.zeros(self.img.n_points, np.float32)
        self._slice = self.img.slice(normal=axis, origin=origin)
        # which grid points the slice samples: probe once, then each frame is a gather
        self._probe = self._slice.points
        self.plotter.clear_actors()
        self._slice.point_data["value"] = np.zeros(self._slice.n_points, np.float32)
        self._pressure_mesh(self._slice, "Pressure (rel.)", 1.0, 1.0)
        if self.walls.isChecked() and self.mesh is not None:
            tris = self.mesh.walls()
            if len(tris):
                faces = np.hstack([np.full((len(tris), 1), 3), tris]).ravel()
                from ..viewport.lighting import CABINET
                self.plotter.add_mesh(pv.PolyData(self.mesh.points, faces), color=t.enclosure, opacity=0.15,
                                      name="wall", smooth_shading=False, **CABINET)
        if not hasattr(self, "_cam_set"):
            def default():
                c = np.array(self.img.center)
                self.plotter.camera_position = [tuple(c + np.array([3.6, 0.9, 1.3])), tuple(c), (0, 1, 0)]
                self.plotter.reset_camera()
                self.plotter.camera.zoom(1.4)
            self._first_camera(default)
            self._cam_set = True
        self._frame(self.time.value())

    def _frame(self, k):
        if self.movie is None or self._slice is None:
            return
        m = self.movie
        j = max(self.src.currentIndex(), 0)
        fr = m.frames[j, int(k)].astype(np.float32)
        self.img.point_data["v"] = fr.ravel(order="F")
        vals = self._slice.sample(self.img).point_data["v"]
        x = np.asarray(vals) / m.scale[j]
        self._slice.point_data["value"] = np.tanh(3.0 * x) / np.tanh(3.0)    # soft compression: quiet tail stays visible
        tm = m.time_ms(int(k))
        self.time_label.setText(f"{tm:+.2f} ms  ·  sound travels {max(tm, 0) * 34.3:.0f} cm")
        band = f"  ·  sound up to {m.f_show / 1000:.1f} kHz" if m.f_show else ""
        self.info.setText(f"frame {int(k) + 1} of {m.nframes}{band}")
        self.plotter.render()

    def _tick(self):
        if self.movie is None or self.play.isChecked() or not self.isVisible():
            return
        step = (1, 1, 2)[self.speed.currentIndex()]
        if self.speed.currentIndex() == 0:
            self._slow = not getattr(self, "_slow", False)
            if self._slow:
                return
        k = (self.time.value() + step) % self.movie.nframes
        self.time.blockSignals(True); self.time.setValue(k); self.time.blockSignals(False)
        self._frame(k)
