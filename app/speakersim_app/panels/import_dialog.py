"""Import an enclosure from CAD: file report, units, repair settings and ORIENTATION.

SimCaste's frame is +Y up and +Z = front (toward the listener). CAD exports are
often Z-up or face another way, so the dialog shows a live 3D preview with UP and
FRONT arrows and one-click 90° rotations. Drivers, listening axis and probes are
set up afterwards in the main 3D view (Setup checklist).
"""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from .. import theme


def guess_units(extent: float) -> str:
    """Guess CAD units from the largest bounding-box extent of a loudspeaker enclosure."""
    if extent > 150:
        return "mm"
    if extent > 60:
        return "cm"
    if extent > 3:
        return "in"
    return "m"


class ImportDialog(QDialog):
    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = Path(path)
        self.kind = "step" if self.path.suffix.lower() in (".step", ".stp") else "stl"
        self.rotations: list = []
        self.setWindowTitle(f"Import {self.path.name}")
        from .. import theme as _th
        _th.fit_to_screen(self, 1120, 700)
        root = QHBoxLayout(self)
        # ---------------- left: settings
        left = QVBoxLayout()
        h = QLabel("Import enclosure"); h.setObjectName("h1"); left.addWidget(h)
        sub = QLabel(self.path.name); sub.setObjectName("dim"); left.addWidget(sub)
        self.report = QLabel("Reading…"); self.report.setWordWrap(True); self.report.setTextFormat(Qt.RichText)
        left.addWidget(self.report)
        eb = QLabel("1 · UNITS"); eb.setObjectName("eyebrow"); left.addWidget(eb)
        form = QFormLayout()
        self.units = QComboBox(); self.units.addItems(["mm", "cm", "in", "m", "ft"])
        form.addRow("File units", self.units)
        self.size = QLabel(""); self.size.setWordWrap(True); form.addRow("Size", self.size)
        left.addLayout(form)
        if self.kind == "stl":
            eb = QLabel("2 · REPAIR"); eb.setObjectName("eyebrow"); left.addWidget(eb)
            f2 = QFormLayout()
            self.pitch = QDoubleSpinBox(); self.pitch.setRange(1, 20); self.pitch.setValue(4); self.pitch.setSuffix(" mm")
            self.pitch.setToolTip("Smaller = more detail, slower")
            self.wall = QDoubleSpinBox(); self.wall.setRange(3, 100); self.wall.setValue(30); self.wall.setSuffix(" mm")
            self.wall.setToolTip("Thinner pockets count as solid panel")
            f2.addRow("Resolution", self.pitch)
            f2.addRow("Max wall thickness", self.wall)
            left.addLayout(f2)
        eb = QLabel(("3" if self.kind == "stl" else "2") + " · ORIENTATION"); eb.setObjectName("eyebrow")
        left.addWidget(eb)
        tip = QLabel("Rotate the model until the <b>UP</b> arrow points to the top of the speaker and the "
                     "<b>FRONT</b> arrow comes out of the baffle (toward the listener).")
        tip.setWordWrap(True); tip.setTextFormat(Qt.RichText); tip.setObjectName("dim")
        left.addWidget(tip)
        g = QGridLayout()
        for r, axis in enumerate("xyz"):
            lab = QLabel(f"Around {axis.upper()}"); lab.setObjectName("dim"); g.addWidget(lab, r, 0)
            for c, deg in enumerate((-90, 90, 180)):
                b = QPushButton(f"{deg:+d}°" if deg != 180 else "180°"); b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, a=axis, d=deg: self._rotate(a, d))
                g.addWidget(b, r, c + 1)
        left.addLayout(g)
        rr = QHBoxLayout()
        reset = QPushButton("Reset orientation"); reset.setAutoDefault(False); reset.clicked.connect(self._reset)
        self.rot_label = QLabel("No rotation"); self.rot_label.setObjectName("dim")
        rr.addWidget(reset); rr.addWidget(self.rot_label, 1)
        left.addLayout(rr)
        nxt = QLabel("Next: mount drivers, set the listening axis and mark ports in the main 3D view "
                     "(the Setup checklist guides you).")
        nxt.setWordWrap(True); nxt.setObjectName("dim")
        left.addSpacing(8); left.addWidget(nxt)
        left.addStretch(1)
        row = QHBoxLayout(); row.addStretch(1)
        cancel = QPushButton("Cancel"); cancel.setAutoDefault(False); cancel.clicked.connect(self.reject)
        ok = QPushButton("Import"); ok.setObjectName("primary"); ok.setDefault(True); ok.clicked.connect(self.accept)
        row.addWidget(cancel); row.addWidget(ok)
        left.addLayout(row)
        lw = QWidget(); lw.setLayout(left); lw.setFixedWidth(400)
        root.addWidget(lw)
        # ---------------- right: preview
        from pyvistaqt import QtInteractor
        self.view = QtInteractor(self, auto_update=False)
        t = theme.current()
        self.view.set_background(t.view_bottom, top=t.view_top)
        from ..viewport.lighting import studio_lighting
        studio_lighting(self.view)
        root.addWidget(self.view.interactor, 1)
        self._pts = self._faces = None
        self._analyse()
        self.units.currentTextChanged.connect(self._show_size)
        self._draw()

    # ------------------------------------------------------------------ reading
    def _analyse(self):
        t = theme.current()
        try:
            if self.kind == "stl":
                from speakersim.geometry.stl_builder import load_stl, stl_report
                m = load_stl(str(self.path), "m")  # raw file numbers
                r = stl_report(m)
                self._pts, self._faces = np.asarray(m.vertices, float), np.asarray(m.faces)
                ok = r["watertight"]
                self.report.setText(
                    f"<b>STL mesh</b>: {r['triangles']:,} triangles in {r['bodies']} bodies · "
                    f"{'watertight' if ok else 'not watertight'} · {r['open_edges']} open edges.<br>"
                    + (f"<span style='color:{t.ok}'>✓ Clean mesh.</span>" if ok else
                       f"<span style='color:{t.warn}'>! Gaps or overlaps found. SimCaste repairs the model by "
                       "voxelising the surfaces (accurate to about the repair resolution).</span>"))
            else:
                import netgen.occ as occ
                from speakersim.geometry.tessellate import tessellate_occ
                shape = occ.OCCGeometry(str(self.path)).shape
                n = len(list(shape.solids))
                s = tessellate_occ(shape)
                self._pts, self._faces = s.points, s.tris
                self.report.setText(f"<b>STEP model</b>: {n} solid bod{'y' if n == 1 else 'ies'}. "
                                    + (f"<span style='color:{t.ok}'>✓ Exact geometry is used.</span>" if n else
                                       f"<span style='color:{t.error}'>✖ No solids found: export solid bodies, "
                                       "not surfaces.</span>"))
        except Exception as e:  # noqa: BLE001
            self.report.setText(f"<span style='color:{t.error}'>Could not read the file: {e}</span>")
        ext = (self._pts.max(0) - self._pts.min(0)) if self._pts is not None else np.ones(3)
        self.raw_extent = ext
        self.units.setCurrentText(guess_units(float(ext.max())))
        self._show_size()

    def _show_size(self, *_):
        from speakersim.constants import UNIT_SCALE
        s = UNIT_SCALE[self.units.currentText()]
        from speakersim.geometry.orient import rotation_matrix
        e = np.abs(rotation_matrix(self.rotations) @ self.raw_extent) * s
        self.size.setText(f"W {e[0] * 1000:.0f} × H {e[1] * 1000:.0f} × D {e[2] * 1000:.0f} mm<br>"
                          f"({e[0] / 0.0254:.1f} × {e[1] / 0.0254:.1f} × {e[2] / 0.0254:.1f} in)")
        self.size.setTextFormat(Qt.RichText)

    # ------------------------------------------------------------------ orientation
    def _rotate(self, axis, deg):
        if self.rotations and self.rotations[-1][0] == axis:
            d = (self.rotations[-1][1] + deg) % 360
            d = d - 360 if d > 180 else d
            self.rotations[-1][1] = d
            if d == 0:
                self.rotations.pop()
        else:
            self.rotations.append([axis, deg])
        self._draw()
        self._show_size()

    def _reset(self):
        self.rotations = []
        self._draw()
        self._show_size()

    def _draw(self):
        import pyvista as pv
        from speakersim.geometry.orient import orient_points
        t = theme.current()
        v = self.view
        v.clear_actors()
        self.rot_label.setText(" then ".join(f"{d:+d}° about {a.upper()}" for a, d in self.rotations) or "No rotation")
        if self._pts is None:
            v.render()
            return
        P = orient_points(self._pts, self.rotations, recenter=True)
        size = float(np.ptp(P, axis=0).max())
        faces = np.hstack([np.full((len(self._faces), 1), 3), self._faces]).ravel()
        pd = pv.PolyData(P, faces)
        from ..viewport.lighting import CABINET
        v.add_mesh(pd, color=t.enclosure, opacity=0.75, smooth_shading=False, **CABINET)
        v.add_mesh(pd.extract_feature_edges(35, boundary_edges=True, manifold_edges=False, non_manifold_edges=False),
                   color=t.edge, line_width=1)
        c = P.mean(axis=0)
        L = size * 0.75
        up = pv.Arrow(start=c, direction=(0, 1, 0), scale=L, tip_length=0.18, shaft_radius=0.02, tip_radius=0.06)
        fr = pv.Arrow(start=c, direction=(0, 0, 1), scale=L, tip_length=0.18, shaft_radius=0.02, tip_radius=0.06)
        v.add_mesh(up, color="#ffffff")
        v.add_mesh(fr, color=theme.BRAND_RED)
        v.add_point_labels([c + [0, L * 1.05, 0], c + [0, 0, L * 1.05]], ["UP", "FRONT"], font_size=14,
                           text_color="#ffffff", shape_color="#000000", shape_opacity=0.7, show_points=False,
                           always_visible=True)
        v.camera_position = [tuple(c + np.array([1.1, 0.8, 1.6]) * size * 1.4), tuple(c), (0, 1, 0)]
        v.render()

    def result_spec(self):
        stl = self.kind == "stl"
        return dict(kind=self.kind, units=self.units.currentText(),
                    voxel_pitch=self.pitch.value() / 1000 if stl else None,
                    max_wall_thickness=self.wall.value() / 1000 if stl else 0.03,
                    rotations=[list(r) for r in self.rotations])

    def done(self, r):
        try:
            self.view.close()
        except Exception:
            pass
        super().done(r)
