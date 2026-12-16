"""Parameter sweep dialog: pick one design value, a range and a number of steps.

Each step is a full 3D FEM simulation of a variant of the project; when they finish the runs open
overlaid in the analysis workspace so the effect of the parameter is visible at a glance."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QSpinBox,
                               QVBoxLayout)

from speakersim.project import param_sweep as ps

from ..units import LENGTH


class SweepDialog(QDialog):
    def __init__(self, project, last_wall_s: float | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Parameter sweep")
        self.setMinimumWidth(520)
        self.project = project
        self.units = project.units
        self.last_wall_s = last_wall_s
        self.params = ps.sweepable(project)
        v = QVBoxLayout(self)
        intro = QLabel("Run the design several times while stepping one value. The results open overlaid in "
                       "Analysis, so you can see what the value does.")
        intro.setWordWrap(True); intro.setObjectName("dim")
        v.addWidget(intro)
        form = QFormLayout(); form.setHorizontalSpacing(14)
        self.param = QComboBox()
        for x in self.params:
            self.param.addItem(f"{x['label']}  (now {ps.format_value(x['value'], x['kind'], self.units)})")
        self.lo, self.hi = QDoubleSpinBox(), QDoubleSpinBox()
        for sp in (self.lo, self.hi):
            sp.setRange(-1e6, 1e6); sp.setKeyboardTracking(False)
        self.steps = QSpinBox(); self.steps.setRange(2, 12); self.steps.setValue(4)
        form.addRow("Parameter", self.param)
        form.addRow("From", self.lo)
        form.addRow("To", self.hi)
        form.addRow("Steps", self.steps)
        v.addLayout(form)
        self.preview = QLabel(""); self.preview.setWordWrap(True); self.preview.setTextFormat(Qt.RichText)
        v.addWidget(self.preview)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Run sweep")
        bb.button(QDialogButtonBox.Ok).setObjectName("primary")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._ok = bb.button(QDialogButtonBox.Ok)
        from ..explain import tag
        tag(self.param, "sweep:param"); tag(self.steps, "sweep:steps")
        self.param.currentIndexChanged.connect(self._param_changed)
        for w in (self.lo, self.hi):
            w.valueChanged.connect(self._update)
        self.steps.valueChanged.connect(self._update)
        if not self.params:
            self.preview.setText("This project has no sweepable values. Sweeps work on wizard-made enclosures and "
                                 "on placement distances.")
            self._ok.setEnabled(False)
        else:
            self._param_changed(0)

    # display units: lengths in the project's units, everything else as is
    def _scale(self, kind):
        return LENGTH[self.units][0] if kind == "length" else 1.0

    def _param_changed(self, i):
        x = self.params[i]
        s = self._scale(x["kind"])
        suffix = {"length": f" {LENGTH[self.units][1]}", "freq": " Hz"}.get(x["kind"], "")
        dec = {"length": LENGTH[self.units][2], "freq": 1, "count": 0, "ratio": 2}[x["kind"]]
        cur = x["value"] / s
        lo, hi = (max(1, cur - 2), cur + 2) if x["kind"] == "count" else (cur * 0.8, cur * 1.2)
        for sp, val in ((self.lo, lo), (self.hi, hi)):
            sp.blockSignals(True)
            sp.setDecimals(dec); sp.setSuffix(suffix)
            sp.setSingleStep(1 if x["kind"] == "count" else max(10 ** -dec, abs(cur) * 0.05))
            sp.setValue(val)
            sp.blockSignals(False)
        self._update()

    def selection(self):
        """(path, label, values in SI, run names)"""
        x = self.params[self.param.currentIndex()]
        s = self._scale(x["kind"])
        vals = ps.values(self.lo.value() * s, self.hi.value() * s, self.steps.value(), x["kind"])
        names = [f"{x['label']} = {ps.format_value(val, x['kind'], self.units)}" for val in vals]
        return x["path"], x["label"], vals, names

    def _update(self):
        if not self.params:
            return
        path, label, vals, names = self.selection()
        bad = []
        if path.startswith("enclosure.params"):
            from speakersim.geometry import wizard
            for val, n in zip(vals, names):
                try:
                    p = ps.variant(self.project, path, val).enclosure.params
                    info = wizard.describe(p)
                    if info.get("port_fits") is False or (p["type"] == "paraflex" and not wizard._pf_geom(p)["ok"]):
                        bad.append(n)
                except Exception:  # noqa: BLE001
                    bad.append(n)
        txt = "<b>Runs:</b> " + ", ".join(n.split(" = ")[1] for n in names)
        if self.last_wall_s:
            txt += f"<br><b>Time:</b> about {len(vals) * self.last_wall_s / 60:.0f} min (from your last run)"
        if bad:
            txt += ("<br><span style='color:#e0a030'>These steps do not fit and will be skipped: "
                    + ", ".join(n.split(" = ")[1] for n in bad) + "</span>")
        self.preview.setText(txt)
        self._ok.setEnabled(len(bad) < len(vals))
