"""File ▸ Export for other tools ▸ SOFA / CLF: the directivity of a run for room-acoustics and research tools, with a
check of what the run holds (full sphere of directions, frequency range, free space) in words."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLabel, QLineEdit,
                               QMessageBox, QVBoxLayout)

from speakersim.post import directivity as dv

from .. import theme


def _dim(text):
    lab = QLabel(text)
    lab.setObjectName("dim")
    lab.setWordWrap(True)
    return lab


def run_summary(res: dict) -> dict:
    """What a run holds for a directivity export: sphere points, their spacing, frequency range, orbit step."""
    sph = res.get("sphere")
    n = 0 if sph is None else len(sph)
    f = np.asarray(res["freqs"], float)
    ang = np.asarray(res.get("angles", []), float)
    step = float(np.min(np.diff(np.sort(ang)))) if len(ang) > 1 else 0.0
    return {"n_sphere": n, "spacing": dv.sphere_spacing_deg(n) if n else None, "f_lo": float(f[0]),
            "f_hi": float(f[-1]), "n_freq": len(f), "orbit_step": step, "room": bool(res.get("planes"))}


class DirectivityExportDialog(QDialog):
    """SOFA (kind 'sofa') or CLF2 text (kind 'clf') export of the shown run."""

    def __init__(self, doc, run_id: str, kind: str, lib=None, parent=None, start_dir: str = ""):
        super().__init__(parent)
        from speakersim.project.pipeline import evaluate_run
        self.doc, self.run_id, self.kind, self.lib, self.start_dir = doc, run_id, kind, lib, start_dir
        self.res = evaluate_run(doc, run_id, lib)
        s = run_summary(self.res)
        t = theme.current()
        sofa = kind == "sofa"
        self.setWindowTitle("Export SOFA directivity" if sofa else "Export CLF balloon (text)")
        self.resize(560, 0)
        v = QVBoxLayout(self)
        if sofa:
            v.addWidget(_dim("AES69 SOFA, convention FreeFieldDirectivityTF: the complex pressure at 1 m in every "
                             "direction the run computed, at every simulated frequency, nothing interpolated. "
                             "Room-acoustics programs and research tools (MATLAB / Python SOFA APIs) read it."))
        else:
            v.addWidget(_dim("CLF2 (Common Loudspeaker Format), text version 2: a 5° balloon in 1/3-octave bands from "
                             "50 Hz, with sensitivity for 2.83 V, impedance and phase. Room-acoustics programs import "
                             "it. Open it in the free CLF reader/viewer to see the balloon; only the measuring "
                             "author can turn it into a binary CF2, so it stays marked as simulated."))
        ok_col, warn_col = t.text, t.error
        lines = []
        if s["room"]:
            lines.append((warn_col, "This run has a floor or walls (Simulation ▸ placement). Directivity files "
                                    "describe a speaker in free space: run it in free space first."))
        if s["n_sphere"]:
            lines.append((ok_col, f"Full sphere: {s['n_sphere']} directions, about {s['spacing']:.0f}° apart."))
        else:
            lines.append((warn_col if not sofa else ok_col,
                          "No full-sphere directions in this run, only the horizontal and vertical orbits."
                          + (" A CLF balloon needs the whole sphere." if not sofa else
                             " The SOFA file holds the orbits only.")))
        lines.append((ok_col, f"Orbits every {s['orbit_step']:g}°; {s['n_freq']} frequencies from {s['f_lo']:.0f} "
                              f"to {s['f_hi']:.0f} Hz."))
        if not sofa:
            for m in dv.clf_check(self.res):
                if "room boundaries" not in m and "no full-sphere" not in m:
                    lines.append((warn_col, m))
        if s["n_sphere"] == 0 or (not sofa and s["n_sphere"] < 600):
            lines.append((ok_col, "To add or refine the sphere: Simulation page ▸ More options ▸ Full-sphere points "
                                  "(1000 or more for CLF), then run again."))
        self.check = QLabel("<br>".join(f"<span style='color:{c}'>{m}</span>" for c, m in lines))
        self.check.setWordWrap(True)
        self.check.setTextFormat(Qt.RichText)
        v.addWidget(self.check)
        form = QFormLayout()
        self.per_driver = QCheckBox("Also each driver alone (2.83 V, no filters)")
        self.per_driver.setToolTip("One extra measurement per driver")
        self.phase = QCheckBox("Include phase balloons")
        self.phase.setChecked(True)
        self.phase.setToolTip("CLF2 v2 phase data, for summing speakers")
        self.maker = QLineEdit()
        self.maker.setPlaceholderText("optional")
        if sofa:
            form.addRow("", self.per_driver)
            form.addRow("Organization", self.maker)
        else:
            form.addRow("", self.phase)
            form.addRow("Manufacturer", self.maker)
        v.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.save_btn = bb.addButton("Save…", QDialogButtonBox.AcceptRole)
        self.save_btn.setEnabled(not s["room"] and (sofa or s["n_sphere"] > 0) and (sofa or s["f_hi"] > 56))
        self.save_btn.clicked.connect(self._save)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        from ..explain import tag
        tag(self, "act:export_sofa" if sofa else "act:export_clf")
        self.path = None

    def _save(self):
        from speakersim.project.io import safe_filename
        name = safe_filename(self.doc.project.name)
        if self.kind == "sofa":
            start = str(Path(self.start_dir) / f"{name}.sofa")
            path, _ = QFileDialog.getSaveFileName(self, "Export SOFA", start, "SOFA (*.sofa)")
        else:
            start = str(Path(self.start_dir) / f"{name} CLF2.txt")
            path, _ = QFileDialog.getSaveFileName(self, "Export CLF text", start, "CLF text (*.txt *.tab)")
        if not path:
            return
        try:
            if self.kind == "sofa":
                dv.write_sofa_run(self.doc, self.run_id, path, lib=self.lib, per_driver=self.per_driver.isChecked(),
                                  organization=self.maker.text().strip())
            else:
                dv.write_clf_run(self.doc, self.run_id, path, lib=self.lib, phase=self.phase.isChecked(),
                                 manufacturer=self.maker.text().strip())
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Export failed", str(e))
            return
        self.path = path
        self.accept()
