"""Driver library ▸ Large-signal data: Bl(x), Kms(x), Le(x) curves and the coil's thermal constants
(drivers/large_signal.py). Import a CSV table or polynomial coefficients, or estimate generic shapes (ESTIMATED)."""
from __future__ import annotations

import copy
from dataclasses import replace

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from .. import theme
from ..analysis import plotkit

PLOTS = (("Bl", "Force factor Bl(x)", "T·m", 1.0), ("Kms", "Stiffness Kms(x)", "N/mm", 1e-3),
         ("Le", "Inductance Le(x)", "mH", 1e3))
THERMAL = (("Rtv", "Coil to magnet Rtv", "K/W"), ("Ctv", "Coil heat capacity Ctv", "J/K"),
           ("Rtm", "Magnet to air Rtm", "K/W"), ("Ctm", "Magnet heat capacity Ctm", "J/K"))


class LargeSignalDataDialog(QDialog):
    """Edit a copy of a driver's large-signal record; .record holds the result after OK (None = no data)."""

    def __init__(self, drv, record=None, read_only=False, parent=None):
        super().__init__(parent)
        from speakersim.drivers import large_signal as dls
        self.dls = dls
        self.drv = drv
        self.record = copy.deepcopy(record) if record else None
        self.read_only = read_only
        self.setWindowTitle(f"Large-signal data · {drv.manufacturer} {drv.model}".strip())
        self.resize(1100, 640)

        left = QVBoxLayout()
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.summary.setMinimumWidth(330)
        left.addWidget(self.summary)
        g = QGroupBox("Curves")
        gl = QVBoxLayout(g)
        self.b_csv = QPushButton("Import a CSV table…")
        self.b_csv.setToolTip("x [mm] with Bl, Kms or Cms, Le columns")
        self.b_csv.clicked.connect(self._import_csv)
        self.b_poly = QPushButton("Enter polynomial coefficients…")
        self.b_poly.setToolTip("Klippel-style coefficients, ascending powers")
        self.b_poly.clicked.connect(self._enter_poly)
        self.b_est = QPushButton("Estimate from Xmax (ESTIMATED)")
        self.b_est.setToolTip("Generic shapes: not this driver's own data")
        self.b_est.clicked.connect(self._estimate)
        self.b_clear = QPushButton("Remove all large-signal data")
        self.b_clear.clicked.connect(self._clear)
        self.b_table = QPushButton("Export the curves as a table…")
        self.b_table.clicked.connect(self._export)
        for b in (self.b_csv, self.b_poly, self.b_est, self.b_clear, self.b_table):
            b.setAutoDefault(False)
            gl.addWidget(b)
        left.addWidget(g)
        g2 = QGroupBox("Heating")
        f2 = QFormLayout(g2)
        self.th = {}
        for k, lab, unit in THERMAL:
            w = QLineEdit()
            w.setPlaceholderText("—")
            w.textEdited.connect(self._thermal_edited)
            self.th[k] = w
            f2.addRow(f"{lab} ({unit})", w)
        self.coil = QComboBox()
        self.coil.addItems(["copper", "aluminium"])
        self.coil.currentTextChanged.connect(self._thermal_edited)
        f2.addRow("Coil wire", self.coil)
        left.addWidget(g2)
        left.addStretch(1)
        self.warn = QLabel("")
        self.warn.setWordWrap(True)
        left.addWidget(self.warn)

        right = QVBoxLayout()
        self.plots = {}
        for k, title, unit, _s in PLOTS:
            pw = pg.PlotWidget(background=theme.current().plot_bg)
            plotkit.style_plot(pw.getPlotItem(), title, "Excursion", f"{k}", unit, "mm")
            self.plots[k] = pw
            right.addWidget(pw, 1)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        if read_only:
            bb.button(QDialogButtonBox.Ok).setText("Save as my version")
        outer = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addLayout(left, 0)
        row.addLayout(right, 1)
        outer.addLayout(row, 1)
        outer.addWidget(bb)
        from ..explain import tag
        tag(self, "ls:data")
        self._load_thermal()
        self._refresh()

    # ---------------------------------------------------------------- data
    def _rec(self):
        if self.record is None:
            self.record = {"curves": {}, "scale_to_ts": True}
        self.record.setdefault("curves", {})
        return self.record

    def _load_thermal(self):
        th = (self.record or {}).get("thermal") or {}
        for k, w in self.th.items():
            v = th.get(k)
            w.setText("" if v is None else f"{v:.4g}")
        self.coil.blockSignals(True)
        self.coil.setCurrentText(th.get("coil", "copper"))
        self.coil.blockSignals(False)

    def _thermal_edited(self, *_):
        vals = {}
        for k, w in self.th.items():
            try:
                if w.text().strip():
                    vals[k] = float(w.text().replace(",", "."))
            except ValueError:
                return
        rec = self._rec()
        if len(vals) == 4 and all(v > 0 for v in vals.values()):
            old = rec.get("thermal") or {}
            same = all(abs(old.get(k, -1) - v) <= 1e-9 * max(1.0, abs(v)) for k, v in vals.items())
            rec["thermal"] = {**vals, "coil": self.coil.currentText(),
                              "label": old.get("label", "measured") if same else "entered",
                              "source": old.get("source", "") if same else "entered by hand"}
        elif not vals:
            rec.pop("thermal", None)
        self._refresh()

    def _merge(self, new):
        self.record = self.dls.merge(self.record, new)
        self._load_thermal()
        self._refresh()

    def _import_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Large-signal curves", "", "Tables (*.csv *.txt);;All files (*)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                new = self.dls.parse_csv(fh.read(), source=path.replace("\\", "/").split("/")[-1])
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Import curves", str(e))
            return
        self._merge(new)

    def _enter_poly(self):
        txt, ok = QInputDialog.getMultiLineText(
            self, "Polynomial coefficients",
            "One curve per line, ascending powers of x in mm, and the valid range:\n"
            "range: -12, 12\nBl: 7.8, -0.12, -0.034\nKms [N/mm]: 2.1, 0.05, 0.012\nLe [mH]: 1.2, -0.04")
        if not ok or not txt.strip():
            return
        src, ok = QInputDialog.getText(self, "Polynomial coefficients", "Where are they from (report, review)?")
        try:
            new = self.dls.parse_poly(txt, "mm", source=src.strip() if ok else "")
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Polynomial coefficients", str(e))
            return
        self._merge(new)

    def _estimate(self):
        try:
            new = self.dls.estimate(self.drv)
        except ValueError as e:
            QMessageBox.warning(self, "Estimate", f"{e} (enter Xmax in the driver's data first)")
            return
        have = set((self.record or {}).get("curves") or {})
        if have and QMessageBox.question(
                self, "Estimate", "Replace the curves you have with generic ESTIMATED shapes?") != \
                QMessageBox.StandardButton.Yes:
            return
        self.record = new
        self._load_thermal()
        self._refresh()

    def _clear(self):
        self.record = None
        self._load_thermal()
        self._refresh()

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export curves", f"{self.drv.model or 'driver'}_large_signal.csv",
                                              "CSV (*.csv)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.dls.table_text(self._drv()))

    def _drv(self):
        return replace(self.drv, large_signal=self.record)

    # ---------------------------------------------------------------- view
    def _refresh(self):
        dls = self.dls
        d = self._drv()
        cs = dls.curve_set(d)
        t = theme.current()
        xr = dls.excursion_range(d) or (-(d.Xmax or 0.01) * 1.5, (d.Xmax or 0.01) * 1.5)
        x = np.linspace(xr[0], xr[1], 201)
        for k, title, unit, sc in PLOTS:
            pi = self.plots[k].getPlotItem()
            pi.clear()
            c = cs.get(k)
            if c is None:
                continue
            y = dls.eval_poly(c["c"], c["range"], x, c["floor"]) * sc
            col = t.text if not c["given"] else (t.warn if c["label"] == "estimated" else theme.BRAND_RED)
            pi.addItem(pg.PlotDataItem(x * 1e3, y, pen=plotkit.pen(color=col, width=2.2)))
            for xm in ([d.Xmax] if d.Xmax else []):
                for s_ in (-1, 1):
                    pi.addItem(pg.InfiniteLine(pos=s_ * xm * 1e3, angle=90,
                                               pen=pg.mkPen(t.error, width=1, style=Qt.DashLine),
                                               label="Xmax" if s_ > 0 else None,
                                               labelOpts={"color": t.error, "position": 0.92}))
            tag = c["label"] if c["given"] else "constant (T/S value: no curve)"
            pi.setTitle(f'<span style="color:{t.text}">{title}: {tag}</span>')
            pi.autoRange()
        lines = [f"<b>Data:</b> {dls.describe(d)}"]
        rec = self.record or {}
        for k in dls.CURVES:
            cur = (rec.get("curves") or {}).get(k)
            if cur and cur.get("source"):
                lines.append(f"{k}: {cur.get('label', 'measured')} ({cur['source']})")
        if not (rec.get("curves") or rec.get("thermal")):
            lines.append("Without curves this driver behaves linearly in the large-signal analysis (its force "
                         "factor, stiffness and inductance stay at the T/S values).")
        self.summary.setText("<br>".join(lines))
        ws = dls.warnings(d)
        self.warn.setText("<br>".join(f"<span style='color:{t.warn}'>! {w}</span>" for w in ws))
        for b in (self.b_csv, self.b_poly, self.b_est, self.b_clear):
            b.setEnabled(True)
        self.b_table.setEnabled(bool(rec.get("curves")))

    def accept(self):
        rec = self.record
        if rec is not None and not rec.get("curves") and not rec.get("thermal"):
            self.record = None
        super().accept()
