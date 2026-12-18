"""Import an enclosure from CAD: file report, units, mesh check & repair (STL) and ORIENTATION.

SimCaste's frame is +Y up and +Z = front (toward the listener). CAD exports are
often Z-up or face another way, so the dialog shows a live 3D preview with the three
axes named (X = right, Y = up, Z = front) and one-click 90° turns in plain words. The
axes stay put; the model turns. Drivers are added afterwards in the design wizard.
"""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QRadioButton, QVBoxLayout, QWidget)

from .. import theme


# what -90, +90 and 180 degrees about each fixed axis do to the model, seen by the listener: (button, tooltip)
TURNS = {"x": (("Tip back", "The front turns up"), ("Tip forward", "The top turns to the front"),
               ("Flip over", "Upside down, back to front")),
         "y": (("Turn left", "The front turns to the left"), ("Turn right", "The front turns to the right"),
               ("Turn around", "The back turns to the front")),
         "z": (("Roll right", "The top turns to the right"), ("Roll left", "The top turns to the left"),
               ("Upside down", "The front stays in front"))}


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
        # the exact (OpenCASCADE) route for STEP and IGES; "step" is that route's enclosure kind for both
        self.kind = "step" if self.path.suffix.lower() in (".step", ".stp", ".iges", ".igs") else "stl"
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
            eb = QLabel("2 · CHECK & REPAIR"); eb.setObjectName("eyebrow"); left.addWidget(eb)
            f2 = QFormLayout()
            self.pitch = QDoubleSpinBox(); self.pitch.setRange(1, 25); self.pitch.setValue(6); self.pitch.setSuffix(" mm")
            self.pitch.setDecimals(1)
            self.pitch.setToolTip("Cube size for the rebuild: smaller = finer, slower")
            self.wall = QDoubleSpinBox(); self.wall.setRange(3, 100); self.wall.setValue(30); self.wall.setSuffix(" mm")
            self.wall.setToolTip("Models with gaps: thinner pockets count as solid")
            f2.addRow("Repair resolution", self.pitch)
            f2.addRow("Max wall thickness", self.wall)
            left.addLayout(f2)
            how = QLabel("SimCaste rebuilds every STL into a clean, closed surface before meshing. Walls that run "
                         "along the X, Y or Z axes keep their exact position; slanted surfaces follow the "
                         "resolution in small steps.")
            how.setWordWrap(True); how.setObjectName("dim"); left.addWidget(how)
            pr = QHBoxLayout()
            self.preview_btn = QPushButton("Preview repair"); self.preview_btn.setAutoDefault(False)
            self.preview_btn.setToolTip("Rebuild the surface now and show it")
            self.preview_btn.clicked.connect(self._preview_repair)
            self.show_orig = QRadioButton("Original"); self.show_rep = QRadioButton("Repaired")
            self.show_orig.setChecked(True); self.show_rep.setEnabled(False)
            grp = QButtonGroup(self); grp.addButton(self.show_orig); grp.addButton(self.show_rep)
            self.show_orig.toggled.connect(lambda _on: self._draw())
            pr.addWidget(self.preview_btn); pr.addSpacing(8); pr.addWidget(self.show_orig); pr.addWidget(self.show_rep)
            pr.addStretch(1)
            left.addLayout(pr)
            self.repair_note = QLabel(""); self.repair_note.setWordWrap(True); self.repair_note.setTextFormat(Qt.RichText)
            left.addWidget(self.repair_note)
            self.pitch.valueChanged.connect(self._invalidate_repair)
        eb = QLabel(("3" if self.kind == "stl" else "2") + " · ORIENTATION"); eb.setObjectName("eyebrow")
        left.addWidget(eb)
        tip = QLabel("The arrows stay put and your model turns. Turn it until its top is at <b>Y&nbsp;·&nbsp;UP</b> and its "
                     "front (baffle or horn mouth) faces <b>Z&nbsp;·&nbsp;FRONT</b>, where the listener is. "
                     "<b>X&nbsp;·&nbsp;RIGHT</b> is the right side as the listener sees it.")
        tip.setWordWrap(True); tip.setTextFormat(Qt.RichText); tip.setObjectName("dim")
        left.addWidget(tip)
        g = QGridLayout()
        for r, (axis, names) in enumerate(TURNS.items()):
            lab = QLabel(f"Around {axis.upper()}"); lab.setObjectName("dim"); g.addWidget(lab, r, 0)
            for c, (deg, (txt, what)) in enumerate(zip((-90, 90, 180), names)):
                b = QPushButton(txt); b.setAutoDefault(False)
                b.setToolTip(f"{what} ({'180' if deg == 180 else f'{deg:+d}'}° around {axis.upper()})")
                b.clicked.connect(lambda _=False, a=axis, d=deg: self._rotate(a, d))
                g.addWidget(b, r, c + 1)
        left.addLayout(g)
        rr = QHBoxLayout()
        reset = QPushButton("Reset orientation"); reset.setAutoDefault(False); reset.clicked.connect(self._reset)
        self.rot_label = QLabel("No rotation"); self.rot_label.setObjectName("dim")
        rr.addWidget(reset); rr.addWidget(self.rot_label, 1)
        left.addLayout(rr)
        nxt = QLabel("For a new model, the design wizard opens next to add and place the drivers.")
        nxt.setWordWrap(True); nxt.setObjectName("dim")
        left.addSpacing(8); left.addWidget(nxt)
        left.addStretch(1)
        row = QHBoxLayout(); row.addStretch(1)
        cancel = QPushButton("Cancel"); cancel.setAutoDefault(False); cancel.clicked.connect(self.reject)
        ok = QPushButton("Import"); ok.setObjectName("primary"); ok.setDefault(True); ok.clicked.connect(self.accept)
        row.addWidget(cancel); row.addWidget(ok)
        left.addLayout(row)
        # buttons stay visible; the settings above them scroll when the report and repair notes are long
        last = left.takeAt(left.count() - 1)          # the Cancel / Import row
        lw = QWidget(); lw.setLayout(left)
        from PySide6.QtWidgets import QFrame, QScrollArea
        sc = QScrollArea(); sc.setWidget(lw); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        col = QVBoxLayout(); col.setContentsMargins(0, 0, 0, 0); col.addWidget(sc, 1); col.addLayout(last.layout())
        cw = QWidget(); cw.setLayout(col); cw.setFixedWidth(420)
        root.addWidget(cw)
        # ---------------- right: preview
        from pyvistaqt import QtInteractor
        self.view = QtInteractor(self, auto_update=False)
        from ..nokeys import no_keys
        no_keys(self.view)  # no hidden VTK keys
        t = theme.current()
        self.view.set_background(t.view_bottom, top=t.view_top)
        from ..viewport.lighting import studio_lighting
        studio_lighting(self.view)
        root.addWidget(self.view.interactor, 1)
        self._pts = self._faces = None
        self._analyse()
        self.units.currentTextChanged.connect(self._show_size)
        if self.kind == "stl":
            self.units.currentTextChanged.connect(self._invalidate_repair)
        self._draw()

    # ------------------------------------------------------------------ reading
    def _analyse(self):
        t = theme.current()
        try:
            if self.kind == "stl":
                from speakersim.geometry import stl_repair
                from speakersim.geometry.stl_builder import load_stl
                m = load_stl(str(self.path), "m")  # raw file numbers
                self._mesh_raw = m
                r = stl_repair.check(m)
                self._slivers = stl_repair.sliver_faces(m)
                self._pts, self._faces = np.asarray(m.vertices, float), np.asarray(m.faces)
                head = f"<b>STL mesh</b>: {r['triangles']:,} triangles"
                if r["ok"]:
                    body = f"<span style='color:{t.ok}'>✓ Clean, closed mesh.</span>"
                else:
                    items = "".join(f"<li>{p}</li>" for p in r["problems"])
                    body = (f"<span style='color:{t.warn}'>! Found:</span><ul style='margin:2px 0 2px -24px'>"
                            f"{items}</ul>"
                            + ("Thin triangles are outlined in pink. " if len(self._slivers) else "")
                            + "SimCaste rebuilds the surface automatically; <b>Preview repair</b> shows the result.")
                self.report.setText(head + "<br>" + body)
            else:
                from speakersim.geometry import occ_builder as ob
                from speakersim.geometry.tessellate import tessellate_occ
                shape = ob._read_occ(self.path)
                n = len(list(shape.solids))
                sewn = 0
                if not n:                                   # IGES: often surfaces only; sew them like the import does
                    sewn = len(ob._sew_solids(shape))
                s = tessellate_occ(shape)
                self._pts, self._faces = s.points, s.tris
                fmt = "IGES" if self.path.suffix.lower() in (".iges", ".igs") else "STEP"
                if n:
                    msg = (f"<b>{fmt} model</b>: {n} solid bod{'y' if n == 1 else 'ies'}. "
                           f"<span style='color:{t.ok}'>✓ Exact geometry is used.</span>")
                elif sewn:
                    msg = (f"<b>{fmt} model</b>: surfaces only, sewn into {sewn} closed bod"
                           f"{'y' if sewn == 1 else 'ies'}. <span style='color:{t.ok}'>✓ Exact geometry is "
                           "used.</span>")
                else:
                    msg = (f"<b>{fmt} model</b>: <span style='color:{t.error}'>✖ No solids found, and the surfaces "
                           "do not close into one: export solid bodies, or close the gaps.</span>")
                self.report.setText(msg)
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
        repaired = getattr(self, "_repaired", None) is not None and getattr(self, "show_rep", None) is not None \
            and self.show_rep.isChecked()
        if repaired:
            # the rebuilt surface is in metres; show it in the file's own numbers like the original
            from speakersim.constants import UNIT_SCALE
            s_ = UNIT_SCALE[self._repaired_units]
            pts, tris = np.asarray(self._repaired.vertices) / s_, np.asarray(self._repaired.faces)
            ref = self._pts
        else:
            pts, tris, ref = self._pts, self._faces, self._pts
        # orient about the ORIGINAL model's centre so both views line up
        c0 = (ref.max(axis=0) + ref.min(axis=0)) / 2
        P = orient_points(pts - c0, self.rotations, recenter=False)
        size = float(np.ptp(P, axis=0).max())
        faces = np.hstack([np.full((len(tris), 1), 3), tris]).ravel()
        pd = pv.PolyData(P, faces)
        from ..viewport.lighting import CABINET
        v.add_mesh(pd, color=t.enclosure, opacity=0.75, smooth_shading=False, **CABINET)
        if repaired:
            v.add_mesh(pd.extract_all_edges(), color=t.edge, line_width=1, opacity=0.35)
        else:
            fe = pd.extract_feature_edges(35, boundary_edges=True, manifold_edges=False, non_manifold_edges=False)
            if fe.n_points:       # a smooth model (a sphere) has no sharp edges: nothing to outline
                v.add_mesh(fe, color=t.edge, line_width=1)
            sl = getattr(self, "_slivers", None)
            if sl is not None and len(sl):
                v.add_mesh(pd.extract_cells(sl).extract_all_edges(), color=theme.BRAND_RED, line_width=3)
        c = P.mean(axis=0)
        L = size * 0.75
        dirs = np.eye(3)
        for d, col in zip(dirs, (t.text_dim, "#ffffff", theme.BRAND_RED)):
            v.add_mesh(pv.Arrow(start=c, direction=d, scale=L, tip_length=0.18, shaft_radius=0.02, tip_radius=0.06),
                       color=col)
        v.add_point_labels(c + dirs * L * 1.05, ["X · RIGHT", "Y · UP", "Z · FRONT (listener)"], font_size=14,
                           text_color="#ffffff", shape_color="#000000", shape_opacity=0.7, show_points=False,
                           always_visible=True)
        v.camera_position = [tuple(c + np.array([1.1, 0.8, 1.6]) * size * 1.85), tuple(c), (0, 1, 0)]
        v.render()

    # ------------------------------------------------------------------ repair preview
    def _invalidate_repair(self, *_):
        if getattr(self, "_repaired", None) is not None:
            self._repaired = None
            self.show_rep.setEnabled(False)
            self.show_orig.setChecked(True)
            self.repair_note.setText("")
            self._draw()

    def _preview_repair(self):
        import threading

        from speakersim.constants import UNIT_SCALE
        from speakersim.geometry import stl_repair
        if getattr(self, "_mesh_raw", None) is None or getattr(self, "_job", None) is not None:
            return
        units = self.units.currentText()
        m = self._mesh_raw.copy()
        m.apply_scale(UNIT_SCALE[units])
        pitch = self.pitch.value() / 1000
        box = {}

        def work():
            try:
                box["out"] = stl_repair.rebuild(m, h=0.03, pitch=pitch, max_wall=self.wall.value() / 1000)
            except Exception as e:  # noqa: BLE001
                box["err"] = e
        self._job = (threading.Thread(target=work, daemon=True), box, units)
        self._job[0].start()
        self.preview_btn.setEnabled(False)
        self.preview_btn.setText("Rebuilding…")
        self.repair_note.setText("")
        QTimer.singleShot(150, self._poll_repair)

    def _poll_repair(self):
        job = getattr(self, "_job", None)
        if job is None:
            return
        th, box, units = job
        if th.is_alive():
            QTimer.singleShot(150, self._poll_repair)
            return
        self._job = None
        self.preview_btn.setEnabled(True)
        self.preview_btn.setText("Preview repair")
        t = theme.current()
        if "err" in box:
            self.repair_note.setText(f"<span style='color:{t.error}'>✖ {box['err']}</span>")
            return
        out, log = box["out"]
        self._repaired, self._repaired_units = out, units
        self.show_rep.setEnabled(True)
        self.show_rep.setChecked(True)
        lines = "".join(f"<li>{x[0].upper() + x[1:]}</li>" for x in log)
        self.repair_note.setText(f"<span style='color:{t.ok}'>✓ Rebuilt: closed surface, "
                                 f"{len(out.faces):,} well-shaped triangles.</span>"
                                 f"<ul style='margin:2px 0 2px -24px'>{lines}</ul>")
        self._draw()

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
