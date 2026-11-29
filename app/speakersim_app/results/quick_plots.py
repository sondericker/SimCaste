"""Early results view: SPL, impedance, excursion for a selected run.

This is the seed of the Phase 3 graph workspace (which adds polars, phase, GD,
impulse/step, CSD, port velocity, power response, overlays and export).
"""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QTabWidget, QVBoxLayout, QWidget

from speakersim.drivers import DriverLibrary
from speakersim.post.response import spl
from speakersim.project.pipeline import evaluate_run

from .. import theme


class LogFreqAxis(pg.AxisItem):
    """Log frequency axis labelled 20, 50, 100, 200, 1k, 2k ... instead of 2·10¹."""
    NICE = (1, 2, 5)

    def tickValues(self, minVal, maxVal, size):
        lo, hi = np.floor(minVal), np.ceil(maxVal)
        major, minor = [], []
        for e in range(int(lo), int(hi) + 1):
            for m in range(1, 10):
                v = np.log10(m * 10.0 ** e)
                if minVal <= v <= maxVal:
                    (major if m in self.NICE else minor).append(v)
        return [(1.0, major), (0.1, minor)]

    def tickStrings(self, values, scale, spacing):
        out = []
        for v in values:
            f = 10 ** v
            out.append(f"{f / 1000:g}k" if f >= 1000 else f"{f:.4g}")
        return out


def _plot(title, ylabel, yunit=None):
    t = theme.current()
    pw = pg.PlotWidget(background=t.plot_bg, axisItems={"bottom": LogFreqAxis(orientation="bottom")})
    pi = pw.getPlotItem()
    pi.setLogMode(x=True, y=False)
    pi.showGrid(x=True, y=True, alpha=0.25)
    pi.setLabel("bottom", "Frequency", units="Hz")
    pi.setLabel("left", ylabel, units=yunit)
    pi.addLegend(offset=(-10, 10), labelTextColor=t.text)
    for ax in ("left", "bottom"):
        a = pi.getAxis(ax)
        a.setPen(pg.mkPen(t.plot_grid)); a.setTextPen(pg.mkPen(t.text_dim))
    pi.setTitle(f'<span style="font-family:{theme.SERIF}">{title}</span>', color=t.text, size="11pt")
    vb = pi.getViewBox()
    vb.setMouseMode(pg.ViewBox.RectMode)
    return pw


class QuickPlots(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        pg.setConfigOptions(antialias=True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout(); bar.setContentsMargins(8, 6, 8, 0)
        lab = QLabel("Run"); lab.setObjectName("dim")
        self.combo = QComboBox(); self.combo.setMinimumWidth(220)
        self.combo.currentIndexChanged.connect(self._refresh)
        self.info = QLabel(""); self.info.setObjectName("dim")
        bar.addWidget(lab); bar.addWidget(self.combo); bar.addSpacing(12); bar.addWidget(self.info, 1)
        lay.addLayout(bar)
        self.tabs = QTabWidget(); lay.addWidget(self.tabs)
        self.p_spl = _plot("On-axis SPL, 1 m", "SPL", "dB")
        self.p_z = _plot("Electrical impedance", "|Z|", "Ω")
        self.p_x = _plot("Cone excursion (peak)", "Excursion", "mm")
        for w, n in ((self.p_spl, "SPL"), (self.p_z, "Impedance"), (self.p_x, "Excursion")):
            self.tabs.addTab(w, n)
        self.doc = None
        self._lib = DriverLibrary()

    def set_document(self, doc, select_run=None):
        self.doc = doc
        self.combo.blockSignals(True)
        self.combo.clear()
        for r in doc.project.runs:
            self.combo.addItem(r.name, r.id)
        self.combo.blockSignals(False)
        if doc.project.runs:
            idx = [r.id for r in doc.project.runs].index(select_run) if select_run else len(doc.project.runs) - 1
            self.combo.setCurrentIndex(idx)
        self._refresh()

    def _refresh(self):
        for pw in (self.p_spl, self.p_z, self.p_x):
            pw.getPlotItem().clear()
        if not self.doc or self.combo.currentIndex() < 0:
            self.info.setText("No results yet. Press Run to simulate.")
            return
        t = theme.current()
        run_id = self.combo.currentData()
        res = evaluate_run(self.doc, run_id, self._lib)
        f = res["freqs"]
        pen = lambda i, w=2, style=None: pg.mkPen(t.series[i % len(t.series)], width=w, style=style)  # noqa: E731
        self.p_spl.plot(f, spl(res["on_axis"]), pen=pen(0, 2.6), name="Total",
                        fillLevel=float(spl(res["on_axis"]).min()) - 3, brush=pg.mkBrush(230, 13, 11, 28))
        if len(res["contrib_on_axis"]) > 1:
            for i, (lab, p) in enumerate(res["contrib_on_axis"].items()):
                self.p_spl.plot(f, spl(p), pen=pen(i + 1, 1.4), name=lab)
        xmax_drawn = False
        for i, (lab, d) in enumerate(res["drivers"].items()):
            self.p_z.plot(f, np.abs(d["impedance"]), pen=pen(i, 2), name=lab)
            self.p_x.plot(f, np.abs(d["excursion"]) * 1e3 * np.sqrt(2), pen=pen(i, 2), name=lab)
            inst = next((x for x in self.doc.project.drivers if x.label == lab), None)
            if inst and not xmax_drawn:
                try:
                    xm = self._lib.get(inst.driver_id).Xmax
                    if xm:
                        line = pg.InfiniteLine(pos=xm * 1e3, angle=0, pen=pg.mkPen(t.error, width=1.2, style=pg.QtCore.Qt.DashLine),
                                               label=f"Xmax {xm * 1e3:g} mm", labelOpts={"color": t.error, "position": 0.95})
                        self.p_x.addItem(line)
                        xmax_drawn = True
                except KeyError:
                    pass
        r = next(x for x in self.doc.project.runs if x.id == run_id)
        self.info.setText(f"{r.timings.get('ndofs', 0):,} unknowns · {len(f)} frequencies · "
                          f"{r.timings.get('wall_s', 0):.0f} s")
