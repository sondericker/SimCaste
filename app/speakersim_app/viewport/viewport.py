"""3D scene: enclosure, drivers, ports. Built on pyvistaqt.QtInteractor (VTK).

Geometry is built off the UI thread would be nicer for large CAD; for Phase 0
the wizard/STEP tessellation is fast enough (<0.5 s) to do inline.
"""
from __future__ import annotations

import logging
import os

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout,
                               QWidget)

from speakersim.geometry.tessellate import DisplaySurface, tessellate_occ, tessellate_trimesh
from speakersim.project.pipeline import enclosure_geometry, resolve_drivers

from .. import theme

log = logging.getLogger("speakersim.app.viewport")


def _polydata(s: DisplaySurface) -> pv.PolyData:
    faces = np.hstack([np.full((len(s.tris), 1), 3), s.tris]).ravel()
    pd = pv.PolyData(s.points, faces)
    pd.cell_data["face_id"] = s.face_id
    return pd


def _ring(center, axis, r_in, r_out, res=64):
    d = pv.Disc(center=center, inner=r_in, outer=r_out, normal=axis, r_res=1, c_res=res)
    return d


class PlacementBar(QFrame):
    """Section tools above the 3D view (Design mode): cut the box open across X, Y or Z, drag the slider to choose
    how much is cut away (moving it switches the cut on), flip which side is kept, and make the walls see-through.
    Views are picked on the cube in the corner of the 3D view."""

    def __init__(self, vp):
        super().__init__(vp)
        self.vp = vp
        self.setObjectName("placementbar")
        t = theme.current()
        self.setStyleSheet(f"QFrame#placementbar {{ background: {t.raised}; border-bottom: 1px solid {t.border}; }}"
                           "QFrame#placementbar QPushButton { padding: 3px 10px; }"
                           f"QFrame#placementbar QPushButton:checked {{ background: {theme.BRAND_DEEP}; "
                           f"border: 1px solid {theme.BRAND_RED}; color: #ffffff; }}")
        h = QHBoxLayout(self); h.setContentsMargins(10, 5, 10, 5); h.setSpacing(6)

        def btn(text, tip, checkable=False):
            b = QPushButton(text); b.setToolTip(tip); b.setCheckable(checkable); b.setAutoDefault(False)
            b.setFocusPolicy(Qt.NoFocus)
            h.addWidget(b)
            return b
        self.cut = btn("Cut", "Cut the box open to see inside", True)
        self.axes = QButtonGroup(self)
        for a in "XYZ":
            b = btn(a, f"Cut across the {a} axis", True)
            b.setFixedWidth(34)
            self.axes.addButton(b)
            b.setProperty("axis", a.lower())
            if a == "X":
                b.setChecked(True)
        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(0, 1000); self.slider.setValue(500)
        self.slider.setMinimumWidth(70); self.slider.setMaximumWidth(320)
        self.slider.setToolTip("Drag to choose how much of the box is cut away")
        h.addWidget(self.slider, 1)
        self.flip = btn("Flip", "Keep the other side of the cut", True)
        h.addSpacing(6)
        self.xray = btn("X-ray", "Make the walls see-through", True)
        h.addStretch(1)
        self.cut.toggled.connect(lambda on: vp.set_section(on=on))
        self.axes.buttonClicked.connect(lambda b: vp.set_section(on=True, axis=b.property("axis")))
        self.slider.valueChanged.connect(lambda v: vp.set_section(on=True, frac=v / 1000))
        self.flip.toggled.connect(lambda on: vp.set_section(on=True, flip=on))
        self.xray.toggled.connect(lambda on: vp.set_xray(on))
        self.sync()

    def sync(self):
        """Show the viewport's current cut / see-through state (they can also be switched from the menus)."""
        vp = self.vp
        for w, v in ((self.cut, vp.clip), (self.xray, vp.xray), (self.flip, vp.clip_flip)):
            w.blockSignals(True); w.setChecked(v); w.blockSignals(False)
        for b in self.axes.buttons():
            b.blockSignals(True); b.setChecked(b.property("axis") == vp.clip_axis); b.blockSignals(False)
        self.slider.blockSignals(True); self.slider.setValue(int(round(vp.clip_frac * 1000)))
        self.slider.blockSignals(False)
        self.slider.setToolTip(f"Cut at {vp.clip_frac * 100:.0f} % of the box: drag to cut away more or less")


class Viewport(QWidget):
    facePicked = Signal(int, object, object)  # face id, point (m), normal
    stateChanged = Signal()  # cut / see-through switched (keeps the menu checkmarks in step)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.clip_axis, self.clip_frac, self.clip_flip = "x", 0.5, False
        self.selected_probe = None       # index into project.sweep.probes, drawn highlighted
        self.xray = False
        self.clip = False
        self.placement_bar = PlacementBar(self)
        self.placement_bar.setVisible(False)
        lay.addWidget(self.placement_bar)
        self.plotter = QtInteractor(self, auto_update=False)
        from ..nokeys import no_keys
        no_keys(self.plotter)  # no hidden VTK keys
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(0)
        row.addWidget(self.plotter.interactor, 1)
        from .colorbar import ColorRangeBar
        self.crange = ColorRangeBar()           # the pressure field's draggable colour legend
        self.crange.setVisible(False)
        row.addWidget(self.crange)
        lay.addLayout(row, 1)
        from .field_overlay import FieldBar, PressureField
        self.field_bar = FieldBar(self)
        self.field_bar.setVisible(False)
        lay.addWidget(self.field_bar)
        self.surface: DisplaySurface | None = None
        self.ghost = False  # cabinet see-through while the pressure field is shown
        self.field = PressureField(self, self.field_bar)
        self._actors = {}
        self._bounds = None
        self.apply_theme()
        from .lighting import studio_lighting
        studio_lighting(self.plotter)
        self.plotter.enable_anti_aliasing("ssaa")
        self.plotter.add_axes(interactive=False, line_width=2, color=theme.current().text_dim,
                              xlabel="X right", ylabel="Y up", zlabel="Z front")
        from .viewcube import ViewCube, turn_camera
        self._turn_camera = turn_camera
        self.cube = ViewCube(self.plotter, self._look, self.turn)

    # ------------------------------------------------------------------ look
    def apply_theme(self):
        t = theme.current()
        self.plotter.set_background(t.view_bottom, top=t.view_top)

    # ------------------------------------------------------------------ content
    def show_document(self, doc, reset_camera=False):
        self.plotter.clear_actors()
        self._actors.clear()
        self.surface = None
        p = doc.project
        try:
            placements, drivers = resolve_drivers(p) if p.drivers else ([], [])
        except Exception as e:  # unknown driver etc: still show the box
            log.warning("drivers not shown: %s", e)
            placements, drivers = [], []
        try:
            kind, geo = enclosure_geometry(doc, placements)
        except Exception as e:
            log.error("could not build enclosure geometry: %s", e)
            kind, geo = "none", None
        if kind == "occ":
            self.surface = tessellate_occ(geo)
        elif kind == "stl":
            self.surface = tessellate_trimesh(geo)
        if self.surface is not None:
            pd = _polydata(self.surface)
            self._enclosure_pd = pd
            self._add_enclosure(pd)
            self._bounds = pd.bounds
        for pl, drv in zip(placements, drivers):
            self._add_driver(pl, drv)
        self._add_overlays(doc, placements)
        if reset_camera:
            self.view_iso()
        if self.field.active:
            self.field.redraw()
        self.plotter.render()

    def _add_enclosure(self, pd):
        t = theme.current()
        if self.clip:
            b = pd.bounds
            origin = [(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2]
            k = "xyz".index(self.clip_axis)
            lo, hi = b[2 * k], b[2 * k + 1]
            origin[k] = lo + (hi - lo) * min(max(self.clip_frac, 0.002), 0.998)
            pd = pd.clip(normal=self.clip_axis, origin=origin, invert=not self.clip_flip)
        # smooth shading on curved surfaces (port bores), crisp edges between flat panels
        pd = pd.compute_normals(split_vertices=True, feature_angle=30, auto_orient_normals=False)
        from .lighting import CABINET
        kw = dict(color=t.enclosure, smooth_shading=True, **CABINET)
        if self.xray:
            kw.update(opacity=0.22)
        if self.ghost:
            kw.update(opacity=0.12)
        a = self.plotter.add_mesh(pd, name="enclosure", show_edges=False, pickable=True, **kw)
        self._actors["enclosure"] = a
        edges = pd.extract_feature_edges(feature_angle=35, boundary_edges=True, non_manifold_edges=False,
                                         manifold_edges=False)
        self.plotter.remove_actor("edges")
        self._actors.pop("edges", None)
        if edges.n_points:        # a smooth model (sphere, bowl) has no sharp edges to outline
            self._actors["edges"] = self.plotter.add_mesh(edges, name="edges", color=t.edge,
                                                          line_width=1.2, opacity=0.9 if not self.xray else 0.5,
                                                          pickable=False)

    def _add_overlays(self, doc, placements):
        """Listening-axis arrow and probe markers."""
        from speakersim.project import preflight
        p = doc.project
        b = self._bounds
        size = max(b[1] - b[0], b[3] - b[2], b[5] - b[4]) if b else 0.5
        ref, fwd, up, _src = preflight.listening_axis(p)
        if fwd is not None:
            if ref is None and placements:      # the middle of the drivers' fronts, as the simulation uses
                ref = np.mean([np.asarray(pl.front_center, float) for pl in placements], axis=0)
            if ref is not None:
                ref = np.asarray(ref, float)
                fwd = np.asarray(fwd, float) / np.linalg.norm(fwd)
                L = size * 0.9
                arrow = pv.Arrow(start=ref, direction=fwd, scale=L, tip_length=0.12, shaft_radius=0.012,
                                 tip_radius=0.035)
                self.plotter.add_mesh(arrow, color=theme.BRAND_RED, opacity=0.9, name="axis", pickable=False)
                self.plotter.add_point_labels([ref + fwd * L * 1.04], ["on-axis"], font_size=10, text_color="#ffffff",
                                              shape_color="#000000", shape_opacity=0.6, show_points=False,
                                              name="axis_label", always_visible=True)
        self._add_boundaries(p, size)
        self._add_probes(p, size)

    def _add_probes(self, p, size):
        """Probe markers; the one selected in the project tree is drawn in the brand color."""
        from speakersim.project.pipeline import probes_for
        try:
            probes = probes_for(p)
        except Exception:
            probes = []
        first_user = len(probes) - len(p.sweep.probes)         # automatic (wizard) probes come first
        for k, pr in enumerate(probes):
            name = f"probe_{k}"
            col = theme.BRAND_RED if self.selected_probe is not None and k - first_user == self.selected_probe \
                else "#f4f4f5"
            if pr.kind == "disc":
                n = np.asarray(pr.normal, float)
                self.plotter.add_mesh(pv.Disc(center=pr.center, inner=0, outer=pr.radius, normal=n, c_res=48),
                                      color=col, opacity=0.55, name=name, pickable=False)
                self.plotter.add_mesh(pv.Arrow(start=pr.center, direction=n, scale=max(pr.radius * 2.2, 0.04)),
                                      color=col, opacity=0.7, name=name + "_dir", pickable=False)
            elif pr.kind == "point":
                self.plotter.add_mesh(pv.Sphere(radius=size * 0.012, center=pr.center), color=col,
                                      name=name, pickable=False)
            elif pr.kind == "line" and len(pr.path) > 1:
                self.plotter.add_mesh(pv.lines_from_points(np.asarray(pr.path, float)), color=col,
                                      line_width=2, opacity=0.6, name=name, pickable=False)

    def refresh_probes(self, doc, selected=None):
        """Redraw only the probe markers (a probe was moved or selected): fast, the cabinet stays."""
        self.selected_probe = selected
        for name in [n for n in list(self.plotter.actors) if str(n).startswith("probe_")]:
            self.plotter.remove_actor(name, render=False)
        b = self._bounds
        size = max(b[1] - b[0], b[3] - b[2], b[5] - b[4]) if b else 0.5
        self._add_probes(doc.project, size)
        self.plotter.render()

    def _add_boundaries(self, p, size):
        """Translucent floor / wall planes for the placement preset (same rule as pipeline.placement_planes)."""
        from speakersim.project.pipeline import PLACEMENTS
        pl = p.sweep.placement or {}
        kinds = PLACEMENTS.get(pl.get("preset", "free"), [])
        b = self._bounds
        if not kinds or not b:
            return
        lo = np.array([b[0], b[2], b[4]])
        hi = np.array([b[1], b[3], b[5]])
        c = (lo + hi) / 2
        S = size * 2.6
        col = "#9a9aa2"
        if "floor" in kinds:
            y = lo[1] - pl.get("floor", 0.0)
            self.plotter.add_mesh(pv.Plane(center=(c[0], y, c[2] - S * 0.2), direction=(0, 1, 0), i_size=S, j_size=S,
                                           i_resolution=12, j_resolution=12), color=col, opacity=0.18,
                                  show_edges=True, edge_color="#5a5a60", name="bnd_floor", pickable=False)
        if "back" in kinds:
            z = lo[2] - pl.get("back", 0.0)
            yb = lo[1] - pl.get("floor", 0.0) if "floor" in kinds else c[1] - S / 2
            self.plotter.add_mesh(pv.Plane(center=(c[0], yb + S / 2, z), direction=(0, 0, 1), i_size=S, j_size=S,
                                           i_resolution=12, j_resolution=12), color=col, opacity=0.14,
                                  show_edges=True, edge_color="#5a5a60", name="bnd_back", pickable=False)
        if "side" in kinds:
            x = lo[0] - pl.get("side", 0.0) if pl.get("side_dir", "left") == "left" else hi[0] + pl.get("side", 0.0)
            yb = lo[1] - pl.get("floor", 0.0)
            zb = lo[2] - pl.get("back", 0.0)
            self.plotter.add_mesh(pv.Plane(center=(x, yb + S / 2, zb + S / 2), direction=(1, 0, 0), i_size=S, j_size=S,
                                           i_resolution=12, j_resolution=12), color=col, opacity=0.12,
                                  show_edges=True, edge_color="#5a5a60", name="bnd_side", pickable=False)

    def show_mesh(self, mesh):
        """Mesh preview: the air-domain tetrahedra cut in half, edges shown."""
        t = theme.current()
        cells = np.hstack([np.full((len(mesh.tets), 1), 4), mesh.tets]).ravel()
        grid = pv.UnstructuredGrid(cells, np.full(len(mesh.tets), pv.CellType.TETRA), mesh.points)
        c = np.asarray(self._bounds and [(self._bounds[0] + self._bounds[1]) / 2, 0, 0] or [0, 0, 0])
        cut = grid.clip(normal="x", origin=(c[0], 0, 0), crinkle=True)
        self.plotter.remove_actor("mesh_preview")
        self.plotter.add_mesh(cut, name="mesh_preview", show_edges=True, color=t.raised, edge_color=t.text_dim,
                              opacity=0.35, pickable=False)
        self.plotter.render()

    def clear_mesh(self):
        self.plotter.remove_actor("mesh_preview")
        self.plotter.render()

    def _add_driver(self, pl, drv):
        t = theme.current()
        c, ax = np.asarray(pl.center), np.asarray(pl.axis)
        front = c + 0.5 * pl.thickness * ax
        name = f"drv_{pl.label}"
        if getattr(pl, "horn", None) is not None:
            self._add_horn(pl, front, ax, name)
        if getattr(pl, "cover", None) is not None:
            self._add_cover(pl, front, ax, name)
        if getattr(pl, "cone", None) is not None:
            self._add_real_cone(pl, front, ax, name)
            return
        # cone (dark, satin), red surround (brand), black frame, dust cap
        cone = pv.Cone(center=front + ax * pl.radius * 0.12, direction=-ax, height=pl.radius * 0.24,
                       radius=pl.radius * 0.86, resolution=96, capping=False)
        self.plotter.add_mesh(cone, name=name + "_cone", color=t.cone, specular=0.5, specular_power=25,
                              smooth_shading=True, pickable=False)
        self.plotter.add_mesh(_ring(front + ax * 2e-4, ax, pl.radius * 0.86, pl.radius), name=name + "_surround",
                              color=theme.BRAND_RED, specular=0.6, specular_power=30, pickable=False)
        self.plotter.add_mesh(_ring(front + ax * 1e-4, ax, pl.radius, pl.seal_radius), name=name + "_frame",
                              color="#0d0d0e", specular=0.7, specular_power=40, pickable=False)
        dust = pv.Disc(center=front + ax * 3e-4, inner=0, outer=pl.radius * 0.24, normal=ax, c_res=64)
        self.plotter.add_mesh(dust, name=name + "_dust", color="#0a0a0b", specular=0.8, specular_power=50,
                              pickable=False)
        self.plotter.add_point_labels([front + ax * pl.radius * 0.35], [pl.label], font_size=11,
                                      text_color="#ffffff", shape_color="#000000", shape_opacity=0.75,
                                      show_points=False, name=name + "_label", always_visible=True)

    def _add_horn(self, pl, front, ax, name):
        """A horn on the baffle: its section revolved (the same body the 3D model uses)."""
        from speakersim.geometry import horn as hornmod
        if hornmod.is_rect(pl.horn):
            V, F = hornmod.surface_mesh(pl.horn, front, ax, 160)
            surf = pv.PolyData(V, np.c_[np.full(len(F), 3), F].ravel())
            self.plotter.add_mesh(surf, name=f"{name}_horn", color="#2b2b2f", specular=0.6, specular_power=30,
                                  pickable=False)
            return
        ax = ax / np.linalg.norm(ax)
        ref = np.array([1.0, 0, 0]) if abs(ax[0]) < 0.9 else np.array([0, 1.0, 0])
        e = np.cross(ax, ref)
        e /= np.linalg.norm(e)
        P = np.array([r * e + z * ax for r, z in pl.horn.polygon()])
        P = np.vstack([P, P[:1]])
        surf = pv.lines_from_points(P).extrude_rotate(resolution=120, rotation_axis=ax, capping=False)
        self.plotter.add_mesh(surf.translate(front), name=f"{name}_horn", color="#2b2b2f", specular=0.6,
                              specular_power=30, smooth_shading=True, pickable=False)

    def _add_cover(self, pl, front, ax, name):
        """A slotted cover on the baffle (the same solid the 3D model uses)."""
        from speakersim.geometry import cover as covmod
        V, F = covmod.surface_mesh(pl.cover, front, ax, 160)
        surf = pv.PolyData(V, np.c_[np.full(len(F), 3), F].ravel())
        self.plotter.add_mesh(surf, name=f"{name}_cover", color="#2b2b2f", specular=0.6, specular_power=30,
                              pickable=False)

    def _add_real_cone(self, pl, front, ax, name):
        """Real cone shapes on: the actual cap / cone / surround profile, revolved (the same shape the 3D model uses)."""
        t = theme.current()
        g = pl.cone
        ax = ax / np.linalg.norm(ax)
        ref = np.array([1.0, 0, 0]) if abs(ax[0]) < 0.9 else np.array([0, 1.0, 0])
        e = np.cross(ax, ref)
        e /= np.linalg.norm(e)
        for piece, pts in g.segments(n_cone=17, n_roll=17, n_cap=13):
            P = np.array([r * e + z * ax for r, z in pts])       # about the origin, then moved to the driver
            line = pv.lines_from_points(P)
            surf = line.extrude_rotate(resolution=96, rotation_axis=ax, capping=False).translate(front)
            col = theme.BRAND_RED if piece == "roll" else ("#0a0a0b" if piece in ("cap", "pole") else t.cone)
            self.plotter.add_mesh(surf, name=f"{name}_{piece}", color=col, specular=0.5, specular_power=25,
                                  smooth_shading=True, pickable=False)
        dev = getattr(pl, "device", None)
        if dev is not None:              # phase plug: each piece's outline revolved (the slots show the cone)
            for k, Q in enumerate(dev.polygons(g, n=24)):
                P = np.array([r * e + z * ax for r, z in Q])
                P = np.vstack([P, P[:1]])
                surf = pv.lines_from_points(P).extrude_rotate(resolution=96, rotation_axis=ax, capping=False)
                self.plotter.add_mesh(surf.translate(front), name=f"{name}_plug{k}", color="#2b2b2f", specular=0.8,
                                      specular_power=40, smooth_shading=True, pickable=False)
        self.plotter.add_mesh(_ring(front + ax * 1e-4, ax, g.r_sur, pl.seal_radius), name=name + "_frame",
                              color="#0d0d0e", specular=0.7, specular_power=40, pickable=False)
        self.plotter.add_point_labels([front + ax * pl.radius * 0.35], [pl.label], font_size=11,
                                      text_color="#ffffff", shape_color="#000000", shape_opacity=0.75,
                                      show_points=False, name=name + "_label", always_visible=True)

    # ------------------------------------------------------------------ picking
    def start_pick(self):
        """One-shot: the next left click on the enclosure emits facePicked(face_id, point, outward normal)."""
        if self.surface is None:
            return False
        self.stop_pick()
        self._pick_obs = self.plotter.iren.add_observer("LeftButtonPressEvent", self._on_pick_click)
        self.plotter.interactor.setCursor(Qt.CrossCursor)
        return True

    def channel_middle(self, pos, normal):
        """Point in the middle of the air channel in front of a picked inside wall: cast a ray into
        the air (-normal first; +normal for STLs with flipped faces) to the opposite wall."""
        pd = getattr(self, "_enclosure_pd", None)
        pos, normal = np.asarray(pos, float), np.asarray(normal, float)
        if pd is not None:
            for sgn in (-1.0, 1.0):
                d = sgn * normal
                pts, _ = pd.ray_trace(pos + d * 1e-4, pos + d * 5.0)  # all hits: first_point is unreliable
                pts = np.asarray(pts, float).reshape(-1, 3)
                dist = np.linalg.norm(pts - pos, axis=1) if len(pts) else np.zeros(0)
                ok = dist > 0.005
                if ok.any():
                    return (pos + pts[ok][np.argmin(dist[ok])]) / 2
        return pos - normal * 0.05

    def show_temp_path(self, pts):
        """Live preview of a line probe being traced."""
        self.plotter.remove_actor("temp_path", render=False)
        self.plotter.remove_actor("temp_pts", render=False)
        if len(pts):
            P = np.asarray(pts, float)
            self.plotter.add_mesh(pv.PolyData(P), color=theme.BRAND_RED, point_size=12,
                                  render_points_as_spheres=True, name="temp_pts", pickable=False)
            if len(P) > 1:
                self.plotter.add_mesh(pv.lines_from_points(P), color=theme.BRAND_RED, line_width=4,
                                      name="temp_path", pickable=False)
        self.plotter.render()

    def stop_pick(self):
        obs = getattr(self, "_pick_obs", None)
        if obs is not None:
            self.plotter.iren.remove_observer(obs)
            self._pick_obs = None
        self.plotter.interactor.unsetCursor()

    def _on_pick_click(self, *_):
        import vtk
        x, y = self.plotter.iren.get_event_position()
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.0005)
        actor = self._actors.get("enclosure")
        if actor is not None:
            picker.PickFromListOn()
            picker.AddPickList(actor)
        if not picker.Pick(x, y, 0, self.plotter.renderer) or picker.GetCellId() < 0:
            return
        ds = pv.wrap(picker.GetDataSet())
        if "face_id" not in ds.cell_data:
            return
        fid = int(ds.cell_data["face_id"][picker.GetCellId()])
        pos = np.array(picker.GetPickPosition())
        _, normal = self.surface.face_plane(fid)
        self.stop_pick()
        self.facePicked.emit(fid, pos, normal)

    # ------------------------------------------------------------------ view controls
    def set_ghost(self, on: bool):
        """See-through cabinet so the pressure field inside is visible."""
        if on == self.ghost:
            return
        self.ghost = on
        enc = self._actors.get("enclosure")
        if enc is not None:
            enc.GetProperty().SetOpacity(0.12 if on else (0.22 if self.xray else 1.0))
        edges = self._actors.get("edges")
        if edges is not None:
            edges.GetProperty().SetOpacity(0.35 if on else (0.5 if self.xray else 0.9))
        self.plotter.render()

    def set_xray(self, on: bool, doc=None):
        self.xray = on
        self._refresh_enclosure()
        self.placement_bar.sync()
        self.stateChanged.emit()

    def set_clip(self, on: bool, doc=None):
        self.set_section(on=on)

    def set_section(self, on=None, axis=None, frac=None, flip=None):
        """Cut the box open: on/off, across which axis, where (0..1 of the box) and which side is kept."""
        if flip is not None:
            self.clip_flip = bool(flip)
        if on is not None:
            self.clip = bool(on)
        if axis is not None:
            self.clip_axis = axis
        if frac is not None:
            self.clip_frac = float(frac)
        self._refresh_enclosure()
        self.placement_bar.sync()
        self.stateChanged.emit()

    def _refresh_enclosure(self):
        """Redraw only the cabinet (cut / see-through changed); drivers and overlays stay."""
        pd = getattr(self, "_enclosure_pd", None)
        if pd is None or self.surface is None:
            return
        for name in ("enclosure", "edges"):
            self.plotter.remove_actor(name, render=False)
        self._add_enclosure(pd)
        self.plotter.render()

    # Speaker convention: +y is up, the front baffle faces +z (towards the listener).
    def _look(self, direction, up=(0, 1, 0), zoom=1.0):
        b = self._bounds or self.plotter.bounds
        c = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])
        d = np.asarray(direction, float)
        d /= np.linalg.norm(d)
        self.plotter.camera_position = [tuple(c + d), tuple(c), tuple(up)]
        self.plotter.reset_camera()
        self.plotter.camera.zoom(zoom)
        self.plotter.render()

    def view_iso(self):
        self._look((0.75, 0.55, 1.25), zoom=1.05)  # front-right, slightly above

    def view_front(self):
        self._look((0, 0, 1))

    def view_top(self):
        self._look((0, 1, 0), up=(0, 0, -1))

    def view_side(self):
        self._look((1, 0, 0))

    def fit(self):
        self.plotter.reset_camera(); self.plotter.render()

    def turn(self, kind):
        """Turn the view 45 degrees (the arrows around the view cube)."""
        self._turn_camera(self.plotter.camera, kind)
        self.plotter.renderer.ResetCameraClippingRange()
        self.plotter.render()

    def screenshot(self, path):
        self.plotter.render()
        self.plotter.screenshot(path)

    def closeEvent(self, e):
        self.plotter.close()
        super().closeEvent(e)
