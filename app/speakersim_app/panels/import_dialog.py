"""Import an enclosure from CAD (STEP exact, STL repaired by voxelisation), with a report."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout)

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
        self.setWindowTitle(f"Import {self.path.name}")
        self.resize(560, 460)
        v = QVBoxLayout(self)
        h = QLabel(f"Import enclosure: {self.path.name}"); h.setObjectName("h2"); v.addWidget(h)
        self.report = QLabel("Reading…"); self.report.setWordWrap(True); self.report.setTextFormat(Qt.RichText)
        v.addWidget(self.report)
        form = QFormLayout()
        self.units = QComboBox(); self.units.addItems(["mm", "cm", "in", "m", "ft"])
        form.addRow("File units", self.units)
        self.size = QLabel(""); form.addRow("Size", self.size)
        self.pitch = QDoubleSpinBox(); self.pitch.setRange(1, 20); self.pitch.setValue(4); self.pitch.setSuffix(" mm")
        self.pitch.setToolTip("STL repair resolution: smaller is more detailed but slower. Keep it under half the "
                              "thinnest wall.")
        self.wall = QDoubleSpinBox(); self.wall.setRange(3, 100); self.wall.setValue(30); self.wall.setSuffix(" mm")
        self.wall.setToolTip("Enclosed pockets thinner than this are treated as solid panel material; thicker ones "
                             "as sealed air chambers.")
        if self.kind == "stl":
            form.addRow("Repair resolution", self.pitch)
            form.addRow("Max wall thickness", self.wall)
        v.addLayout(form)
        note = QLabel("After importing, click a panel in the 3D view to mount each driver "
                      "(Design ▸ Add driver).")
        note.setObjectName("dim"); note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        row = QHBoxLayout(); row.addStretch(1)
        cancel = QPushButton("Cancel"); cancel.setAutoDefault(False); cancel.clicked.connect(self.reject)
        ok = QPushButton("Import"); ok.setObjectName("primary"); ok.setDefault(True); ok.clicked.connect(self.accept)
        row.addWidget(cancel); row.addWidget(ok)
        v.addLayout(row)
        self._analyse()
        self.units.currentTextChanged.connect(self._show_size)

    def _analyse(self):
        t = theme.current()
        try:
            if self.kind == "stl":
                from speakersim.geometry.stl_builder import load_stl, stl_report
                m = load_stl(str(self.path), "m")  # raw file numbers
                r = stl_report(m)
                self.raw_extent = np.array(r["bounds_max"]) - np.array(r["bounds_min"])
                ok = r["watertight"]
                self.report.setText(
                    f"<b>STL mesh</b>: {r['triangles']:,} triangles in {r['bodies']} bodies · "
                    f"{'watertight' if ok else 'not watertight'} · {r['open_edges']} open edges · "
                    f"{r['non_manifold_edges']} non-manifold edges.<br>"
                    + (f"<span style='color:{t.ok}'>✓ Clean mesh.</span>" if ok else
                       f"<span style='color:{t.warn}'>! The mesh has gaps or overlaps. SpeakerSim repairs it by "
                       "voxelising the surfaces, so the result is accurate to about the repair resolution.</span>"))
            else:
                import netgen.occ as occ
                shape = occ.OCCGeometry(str(self.path)).shape
                bb = shape.bounding_box
                self.raw_extent = np.array([bb[1].x - bb[0].x, bb[1].y - bb[0].y, bb[1].z - bb[0].z])
                n = len(list(shape.solids))
                self.report.setText(f"<b>STEP model</b>: {n} solid bod{'y' if n == 1 else 'ies'}. "
                                    + (f"<span style='color:{t.ok}'>✓ Exact geometry is used.</span>" if n else
                                       f"<span style='color:{t.error}'>✖ No solids found. Export solid bodies, "
                                       "not surfaces.</span>"))
        except Exception as e:  # noqa: BLE001
            self.raw_extent = np.array([1.0, 1.0, 1.0])
            self.report.setText(f"<span style='color:{t.error}'>Could not read the file: {e}</span>")
        self.units.setCurrentText(guess_units(float(self.raw_extent.max())))
        self._show_size()

    def _show_size(self, *_):
        from speakersim.constants import UNIT_SCALE
        s = UNIT_SCALE[self.units.currentText()]
        e = self.raw_extent * s
        self.size.setText(f"{e[0] * 1000:.0f} × {e[1] * 1000:.0f} × {e[2] * 1000:.0f} mm  "
                          f"({e[0] / 0.0254:.1f} × {e[1] / 0.0254:.1f} × {e[2] / 0.0254:.1f} in)")

    def result_spec(self):
        return dict(kind=self.kind, units=self.units.currentText(),
                    voxel_pitch=self.pitch.value() / 1000 if self.kind == "stl" else None,
                    max_wall_thickness=self.wall.value() / 1000)
