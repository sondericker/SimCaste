"""Digitise a datasheet graph into a measured curve: open (or paste) a picture, pick two known frequencies and two
known levels on its axes, click the curve to trace it (or add points by hand), and the curve joins the project's
measured curves (post/digitize.py does the work)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from speakersim.post import digitize as dg

from .. import theme

KINDS = {"spl": ("SPL (dB)", "dB", (70.0, 100.0), False), "z": ("Impedance (Ω)", "Ω", (0.0, 40.0), False)}
PROMPTS = {
    "x1": "Click a labelled frequency on the frequency axis (its grid line or tick).",
    "x2": "Click a second labelled frequency, far from the first.",
    "y1": "Click a labelled level on the level axis (its grid line or tick).",
    "y2": "Click a second labelled level, far from the first.",
    "trace": "Click on the curve: it is followed left and right in its colour.",
    "add": "Click points on the curve; they join the traced ones.",
    "erase": "Click to erase the points near the click.",
}


def qimage_to_rgb(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    a = np.frombuffer(img.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)
    return a[:, : w * 3].reshape(h, w, 3).copy()


class DigitizeDialog(QDialog):
    def __init__(self, parent=None, kind: str = "spl"):
        super().__init__(parent)
        self.setWindowTitle("Digitise a datasheet graph")
        self.resize(1200, 760)
        self.rgb = None
        self.source = ""
        self.cal = {"x1": None, "x2": None, "y1": None, "y2": None}   # pixel position along the axis
        self.pts = np.zeros((0, 2))
        self.mode = None
        t = theme.current()

        root = QHBoxLayout(self)
        self.view = pg.GraphicsLayoutWidget()
        self.view.setBackground(t.plot_bg)
        self.vb = self.view.addViewBox(lockAspect=True, invertY=True)
        self.img = pg.ImageItem(axisOrder="row-major")
        self.vb.addItem(self.img)
        self.trace_item = pg.PlotDataItem([], [], pen=None, symbol="o", symbolSize=4,
                                          symbolBrush=pg.mkBrush(theme.BRAND_RED), symbolPen=None)
        self.vb.addItem(self.trace_item)
        self.lines = {}
        for k in self.cal:
            ln = pg.InfiniteLine(angle=90 if k[0] == "x" else 0, movable=False,
                                 pen=pg.mkPen(theme.BRAND_RED, width=1.5, style=Qt.DashLine),
                                 label=k, labelOpts={"color": theme.BRAND_RED, "position": 0.05})
            ln.setVisible(False)
            self.vb.addItem(ln)
            self.lines[k] = ln
        self.view.scene().sigMouseClicked.connect(self._clicked)
        self.view.scene().sigMouseMoved.connect(self._moved)
        root.addWidget(self.view, 1)

        side = QWidget()
        side.setFixedWidth(380)
        sv = QVBoxLayout(side)
        root.addWidget(side)
        intro = QLabel("Turn a picture of a datasheet graph into a measured curve. Open or paste the picture, "
                       "pick two known values on each axis, then click the curve.")
        intro.setWordWrap(True)
        sv.addWidget(intro)
        row = QHBoxLayout()
        b = QPushButton("Open a picture…"); b.clicked.connect(self.open_file); row.addWidget(b)
        b = QPushButton("Paste"); b.clicked.connect(self.paste)
        b.setToolTip("Paste a screenshot from the clipboard"); row.addWidget(b)
        sv.addLayout(row)

        form = QFormLayout()
        self.kind = QComboBox()
        for k, (txt, *_r) in KINDS.items():
            self.kind.addItem(txt, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(kind)))
        self.kind.currentIndexChanged.connect(self._kind_changed)
        form.addRow("Curve", self.kind)
        self.name = QLineEdit("Datasheet")
        form.addRow("Name", self.name)
        sv.addLayout(form)

        grid = QGridLayout()
        self.spins, self.picks = {}, {}
        heads = (("x1", "Frequency 1"), ("x2", "Frequency 2"), ("y1", "Level 1"), ("y2", "Level 2"))
        for i, (k, txt) in enumerate(heads):
            pb = QPushButton(f"Pick {txt.lower()}")
            pb.setCheckable(True)
            pb.clicked.connect(lambda _=False, k=k: self._set_mode(k))
            sp = QDoubleSpinBox()
            sp.setDecimals(2)
            sp.setRange(-1e6, 1e6)
            sp.valueChanged.connect(self._refresh)
            grid.addWidget(pb, i, 0)
            grid.addWidget(sp, i, 1)
            self.picks[k], self.spins[k] = pb, sp
        self.spins["x1"].setValue(100.0); self.spins["x2"].setValue(10000.0)
        for k in ("x1", "x2"):
            self.spins[k].setSuffix(" Hz")
        self.xlog = QCheckBox("Log frequency axis"); self.xlog.setChecked(True)
        self.ylog = QCheckBox("Log level axis")
        self.xlog.toggled.connect(self._refresh); self.ylog.toggled.connect(self._refresh)
        grid.addWidget(self.xlog, 4, 0, 1, 2)
        grid.addWidget(self.ylog, 5, 0, 1, 2)
        sv.addLayout(grid)

        row = QHBoxLayout()
        self.modes = {}
        for k, txt, tip in (("trace", "Trace", "Click the curve to follow it"),
                            ("add", "Add points", "Click points on the curve by hand"),
                            ("erase", "Erase", "Click to erase points near the click")):
            pb = QPushButton(txt); pb.setCheckable(True); pb.setToolTip(tip)
            pb.clicked.connect(lambda _=False, k=k: self._set_mode(k))
            row.addWidget(pb)
            self.modes[k] = pb
        b = QPushButton("Clear"); b.clicked.connect(self.clear_points); row.addWidget(b)
        sv.addLayout(row)
        form2 = QFormLayout()
        self.tol = QSpinBox(); self.tol.setRange(10, 200); self.tol.setValue(60)
        self.tol.setToolTip("How close a pixel's colour must be to the curve's")
        form2.addRow("Colour match", self.tol)
        sv.addLayout(form2)

        self.prompt = QLabel("")
        self.prompt.setWordWrap(True)
        sv.addWidget(self.prompt)
        self.readout = QLabel("")
        self.readout.setObjectName("dim")
        sv.addWidget(self.readout)
        sv.addStretch(1)
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText("Add the curve")
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        sv.addWidget(self.bb)
        self._kind_changed()

    # ---------------------------------------------------------------- the picture
    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a datasheet graph", "",
                                              "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff);;All files (*)")
        if path:
            try:
                self.set_image(dg.load_image(path), Path(path).name)
            except (OSError, ValueError) as e:
                self.prompt.setText(f"Couldn't open {Path(path).name}: {e}")

    def paste(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.prompt.setText("There is no picture on the clipboard. Copy a screenshot of the graph first.")
            return
        self.set_image(qimage_to_rgb(img), "pasted picture")

    def set_image(self, rgb: np.ndarray, source: str = ""):
        self.rgb = rgb
        self.source = source
        if self.name.text() in ("", "Datasheet") and source and source != "pasted picture":
            self.name.setText(Path(source).stem)
        self.img.setImage(rgb, levels=(0, 255))
        self.vb.autoRange(padding=0.02)
        self.cal = dict.fromkeys(self.cal)
        self.pts = np.zeros((0, 2))
        self._set_mode("x1")

    # ---------------------------------------------------------------- modes and clicks
    def _set_mode(self, mode):
        self.mode = mode
        for k, pb in {**self.picks, **self.modes}.items():
            pb.setChecked(k == mode)
        self._refresh()

    def _kind_changed(self, *_):
        _txt, unit, (v1, v2), log = KINDS[self.kind.currentData()]
        for k, v in (("y1", v1), ("y2", v2)):
            self.spins[k].setSuffix(f" {unit}")
            self.spins[k].setValue(v)
        self.ylog.setChecked(log)
        self._refresh()

    def _pixel(self, ev_pos):
        if self.rgb is None or not self.vb.sceneBoundingRect().contains(ev_pos):
            return None
        p = self.vb.mapSceneToView(ev_pos)
        return p.x() - 0.5, p.y() - 0.5          # pixel index coordinates (pixel centres at integers)

    def _clicked(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        p = self._pixel(ev.scenePos())
        if p is None or self.mode is None:
            return
        self.click(*p)

    def click(self, x: float, y: float):
        """A click at pixel (x, y) in the current mode."""
        m = self.mode
        if m in self.cal:
            self.cal[m] = x if m[0] == "x" else y
            nxt = {"x1": "x2", "x2": "y1", "y1": "y2", "y2": "trace"}[m]
            self._set_mode(nxt if self.cal.get(nxt) is None or nxt == "trace" else None)
        elif m == "trace":
            h, w, _ = self.rgb.shape
            if not (0 <= x < w and 0 <= y < h):
                return
            new = dg.trace(self.rgb, x, y, tol=float(self.tol.value()))
            if len(new):
                keep = (self.pts[:, 0] < new[0, 0]) | (self.pts[:, 0] > new[-1, 0])
                self.pts = np.r_[self.pts[keep], new]
            self._refresh()
        elif m == "add":
            self.pts = np.r_[self.pts, [[x, y]]]
            self._refresh()
        elif m == "erase":
            r = max(6.0, 0.01 * (self.rgb.shape[1] if self.rgb is not None else 600))
            self.pts = self.pts[np.hypot(self.pts[:, 0] - x, self.pts[:, 1] - y) > r]
            self._refresh()

    def clear_points(self):
        self.pts = np.zeros((0, 2))
        self._refresh()

    def _moved(self, pos):
        p = self._pixel(pos)
        ax = self.axes()
        if p is None or ax is None:
            self.readout.setText("")
            return
        f, v = float(ax[0].value(p[0])), float(ax[1].value(p[1]))
        self.readout.setText(f"Under the pointer: {f:,.0f} Hz, {v:.1f} {KINDS[self.kind.currentData()][1]}")

    # ---------------------------------------------------------------- result
    def axes(self):
        if any(v is None for v in self.cal.values()):
            return None
        ax = dg.Axis(self.cal["x1"], self.spins["x1"].value(), self.cal["x2"], self.spins["x2"].value(),
                     self.xlog.isChecked())
        ay = dg.Axis(self.cal["y1"], self.spins["y1"].value(), self.cal["y2"], self.spins["y2"].value(),
                     self.ylog.isChecked())
        try:
            ax.check()
            ay.check()
        except ValueError:
            return None
        return ax, ay

    def _refresh(self, *_):
        if not hasattr(self, "bb"):
            return                                  # still being built
        for k, ln in self.lines.items():
            v = self.cal[k]
            ln.setVisible(v is not None)
            if v is not None:
                ln.setValue(v + 0.5)
        self.trace_item.setData(self.pts[:, 0] + 0.5, self.pts[:, 1] + 0.5)
        ok = self.rgb is not None and self.axes() is not None and len(self.pts) >= 3
        self.bb.button(QDialogButtonBox.Ok).setEnabled(ok)
        if self.rgb is None:
            msg = "Open a picture of the graph, or copy a screenshot of it and press Paste."
        elif self.mode is not None:
            msg = PROMPTS[self.mode]
        elif self.axes() is None:
            msg = "Pick two values on each axis (two different values, apart from each other)."
        else:
            msg = "Click Trace, then the curve."
        if self.rgb is not None and len(self.pts):
            msg += f"  {len(self.pts)} points."
        self.prompt.setText(msg)

    def result_record(self) -> dict:
        ax, ay = self.axes()
        return dg.to_record(ax, ay, self.pts, self.kind.currentData(), self.name.text().strip(), self.source)

    def accept(self):
        try:
            self.record = self.result_record()
        except (TypeError, ValueError) as e:
            self.prompt.setText(f"Can't add the curve yet: {e}")
            return
        super().accept()
