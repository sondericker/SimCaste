"""Analysis ▸ Driver tolerance study: the spread of the results over many driver samples (post/tolerance.py)."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QLabel, QPushButton, QSpinBox, QVBoxLayout)

from .. import theme
from . import plotkit

PARAMS = (("Fs", "Resonance Fs"), ("Qms", "Mechanical Q (Qms)"), ("Qes", "Electrical Q (Qes)"),
          ("Vas", "Compliance (Vas)"), ("Re", "Coil resistance (Re)"), ("Le", "Coil inductance (Le)"))
PARTS = (("C", "Capacitors"), ("L", "Coils"), ("R", "Resistors"))


def _pct(v, top=50.0):
    s = QDoubleSpinBox()
    s.setRange(0.0, top)
    s.setDecimals(1)
    s.setSingleStep(1.0)
    s.setSuffix(" %")
    s.setValue(100 * v)
    return s


class ToleranceDialog(QDialog):
    """Spreads on the left, the band on the right. The study re-evaluates the selected run (no new solve)."""

    def __init__(self, doc, run_id, lib, parent=None):
        super().__init__(parent)
        from speakersim.post import tolerance as tol
        self.tol = tol
        self.doc, self.run_id, self.lib = doc, run_id, lib
        rec = next(r for r in doc.project.runs if r.id == run_id)
        self.setWindowTitle(f"Driver tolerance study · {rec.name}")
        self.resize(1180, 680)
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job = None
        self._stop = False
        self._frac = 0.0
        self._res = None
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._check)

        left = QVBoxLayout()
        g = QGroupBox("Driver spread (±, sample to sample)")
        f = QFormLayout(g)
        self.spin = {}
        for k, lab in PARAMS:
            self.spin[k] = _pct(tol.SPREAD[k])
            f.addRow(lab, self.spin[k])
        self.dist = QComboBox()
        self.dist.addItem("Even within ± (uniform)", "uniform")
        self.dist.addItem("Bell curve, ± = 2 sigma (normal)", "normal")
        f.addRow("Distribution", self.dist)
        self.batch = QCheckBox("Same model, same batch (matched drivers)")
        self.batch.setToolTip("Drivers of one model share each sample's values")
        f.addRow(self.batch)
        left.addWidget(g)

        self.has_parts = any(ch.get("network") for ch in (doc.project.crossover or {}).get("channels", []) or [])
        g2 = QGroupBox("Crossover parts")
        f2 = QFormLayout(g2)
        self.parts = QCheckBox("Vary the passive parts too")
        self.parts.setEnabled(self.has_parts)
        if not self.has_parts:
            self.parts.setToolTip("Only for a passive crossover")
        f2.addRow(self.parts)
        self.pspin = {}
        for k, lab in PARTS:
            self.pspin[k] = _pct(tol.PART_SPREAD[k], 20.0)
            self.pspin[k].setEnabled(False)
            f2.addRow(lab, self.pspin[k])
        self.parts.toggled.connect(lambda on: [s.setEnabled(on) for s in self.pspin.values()])
        left.addWidget(g2)

        g3 = QGroupBox("Run")
        f3 = QFormLayout(g3)
        self.n = QSpinBox()
        self.n.setRange(20, 2000)
        self.n.setSingleStep(50)
        self.n.setValue(200)
        f3.addRow("Samples", self.n)
        self.seed = QSpinBox()
        self.seed.setRange(1, 99999)
        self.seed.setValue(1)
        self.seed.setToolTip("Same seed, same samples")
        f3.addRow("Seed", self.seed)
        self.run_btn = QPushButton("Run the study")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self._run_clicked)
        f3.addRow(self.run_btn)
        left.addWidget(g3)
        left.addStretch(1)
        self.status = QLabel("Each sample re-evaluates this run with the driver data varied: no new simulation.")
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(330)
        left.addWidget(self.status)

        right = QVBoxLayout()
        top = QHBoxLayout()
        top.addWidget(QLabel("Curve"))
        self.curve = QComboBox()
        self.curve.currentIndexChanged.connect(self._draw)
        top.addWidget(self.curve, 1)
        right.addLayout(top)
        self.plot = plotkit.freq_plot("Tolerance band")
        right.addWidget(self.plot, 1)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        right.addWidget(self.summary)

        lay = QHBoxLayout(self)
        lay.addLayout(left, 0)
        lay.addLayout(right, 1)
        from ..explain import tag
        tag(self, "act:tolerance")

    # ---------------------------------------------------------------- run
    def spec(self):
        t = self.tol
        return t.ToleranceSpec(spread={k: s.value() / 100 for k, s in self.spin.items()},
                               distribution=self.dist.currentData(), batch=self.batch.isChecked(),
                               parts=self.parts.isChecked() and self.has_parts,
                               part_spread={k: s.value() / 100 for k, s in self.pspin.items()},
                               n=self.n.value(), seed=self.seed.value())

    def _run_clicked(self):
        if self._job is not None:
            self._stop = True
            self.run_btn.setEnabled(False)
            self.run_btn.setText("Stopping…")
            return
        spec = self.spec()
        self._stop, self._frac, self._t0 = False, 0.0, time.monotonic()

        def work():
            return self.tol.study(self.doc, self.run_id, spec, lib=self.lib,
                                  progress=lambda x: setattr(self, "_frac", x), cancel=lambda: self._stop)
        self._job = self._pool.submit(work)
        self.run_btn.setText("Stop")
        self._poll.start(150)

    def _check(self):
        if self._job is None:
            self._poll.stop()
            return
        if not self._job.done():
            self.status.setText(f"Sampling… {100 * self._frac:.0f} % · {time.monotonic() - self._t0:.0f} s")
            return
        self._poll.stop()
        job, self._job = self._job, None
        self.run_btn.setText("Run the study")
        self.run_btn.setEnabled(True)
        try:
            res = job.result()
        except Exception as e:  # noqa: BLE001 - a failed study never closes the dialog
            self.status.setText(f"The study failed: {e}")
            return
        if not res["n"]:
            self.status.setText("Stopped before the first sample.")
            return
        self._res = res
        el = time.monotonic() - self._t0
        self.status.setText(f"{res['n']} samples in {el:.1f} s. The band holds the middle 80 % of the samples "
                            f"(10th to 90th percentile); the dashed line is the median.")
        keep = self.curve.currentText()
        self.curve.blockSignals(True)
        self.curve.clear()
        for k in res["bands"]:
            self.curve.addItem(k)
        i = self.curve.findText(keep)
        self.curve.setCurrentIndex(max(i, 0))
        self.curve.blockSignals(False)
        self._draw()

    # ---------------------------------------------------------------- plot
    def _draw(self, *_):
        r = self._res
        pi = self.plot.getPlotItem()
        pi.clear()
        if pi.legend is not None:
            pi.legend.clear()
        if r is None or not self.curve.currentText():
            return
        k = self.curve.currentText()
        f = r["f"]                      # the plot's x axis is in log mode: it takes log10 itself
        lo, mid, hi = r["bands"][k]
        nom = r["nominal"][k]
        t = theme.current()
        c = QColor(theme.BRAND_RED)
        c.setAlpha(70)
        a = pg.PlotDataItem(f, lo, pen=pg.mkPen(theme.BRAND_DEEP, width=1))
        b = pg.PlotDataItem(f, hi, pen=pg.mkPen(theme.BRAND_DEEP, width=1))
        pi.addItem(a)
        pi.addItem(b)
        pi.addItem(pg.FillBetweenItem(a, b, brush=pg.mkBrush(c)))
        pi.addItem(pg.PlotDataItem(f, mid, pen=plotkit.pen(color=theme.BRAND_RED, width=2.0, style="dash"),
                                   name="Median of the samples"))
        pi.addItem(pg.PlotDataItem(f, nom, pen=plotkit.pen(color=t.text, width=2.2), name="Datasheet values"))
        unit = "dB" if k.startswith("SPL") else "°" if k.startswith("Phase") else "Ω" if "mpedance" in k or \
            k.startswith("Amplifier") else "mm"
        pi.setLabel("left", f"{k} ({unit})", color=t.text_dim)
        pi.autoRange()
        width = hi - lo
        if np.isfinite(width).any():
            j = int(np.nanargmax(width))
            self.summary.setText(f"Widest spread: {width[j]:.2f} {unit} at {plotkit.fmt_hz(r['f'][j])} "
                                 f"(10–90 %). Median band width over the whole range: "
                                 f"{float(np.nanmedian(width)):.2f} {unit}.")

    def done(self, r):
        self._stop = True
        self._poll.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().done(r)
