"""The A/B preview graph shared by the plug, horn and cover designers: the curves as the level the driver makes at
2.83 V and 1 m on a flat baffle (pressure per unit cone acceleration from the 2D solver x the driver's acceleration
from its T/S data), or as the change from the bare driver; with one of the project's measured SPL curves over the
level view."""
from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel

from .. import theme
from ..analysis import plotkit

VOLTS = 2.83
VIEWS = {"spl": f"Level at {VOLTS} V, 1 m", "delta": "Change from the bare driver"}


def drive_acceleration(drv, f):
    """The cone's acceleration (m/s^2, complex) at VOLTS on a flat baffle, or None when the driver's data can't give
    it (a missing T/S value)."""
    try:
        from speakersim.lumped.reference import infinite_baffle
        a = infinite_baffle(drv, np.asarray(f, float), VOLTS)["a"]
    except Exception:  # noqa: BLE001 - incomplete T/S data: the graph falls back to relative levels
        return None
    return a if np.all(np.isfinite(a)) and np.all(np.abs(a) > 0) else None


class PreviewView:
    """A row with the view choice (+ the measured curve) and the drawing of the preview curves into a graph."""

    def __init__(self, graph, drv, references=None, parent=None):
        self.graph, self.drv = graph, drv
        self.refs = [r for r in (references or []) if r.get("kind") == "spl"]
        self.row = QHBoxLayout()
        self.view = QComboBox(parent)
        for k, txt in VIEWS.items():
            self.view.addItem(txt, k)
        self.view.setToolTip("Absolute level, or the change the device makes")
        self.measured = QComboBox(parent)
        self.measured.addItem("No measured curve", None)
        for k, r in enumerate(self.refs):
            self.measured.addItem(f"Measured: {r['name']}", k)
        self.measured.setToolTip("A measured curve of this project, over the level")
        self.row.addWidget(QLabel("Show"))
        self.row.addWidget(self.view)
        self.row.addWidget(self.measured, 1)
        self.measured.setVisible(bool(self.refs))
        if self.refs:
            self.measured.setCurrentIndex(1)
        self.view.currentIndexChanged.connect(self.draw)
        self.measured.currentIndexChanged.connect(self.draw)
        self._data = None

    def widgets(self):
        return (self.view, self.measured)

    def set_curves(self, f, curves):
        """curves: [(H [n] complex: pressure per unit acceleration at 1 m, H of the bare driver at the same angle,
        name, colour, width, style, is_bare)]."""
        self._data = (np.asarray(f, float), curves)
        self.draw()

    def clear(self):
        self._data = None
        self.graph.getPlotItem().clear()

    def draw(self, *_):
        pi = self.graph.getPlotItem()
        pi.clear()
        if self._data is None:
            return
        f, curves = self._data
        delta = self.view.currentData() == "delta"
        self.measured.setEnabled(not delta)
        a = None if delta else drive_acceleration(self.drv, f)
        if delta:
            unit = "dB re bare"
        elif a is not None:
            unit = "dB SPL"
        else:
            unit = "dB re bare at the bottom"
        pi.setLabel("left", f"Level ({unit})", color=theme.current().text_dim)
        ref0 = None
        for H, Hb, name, col, width, style, is_bare in curves:
            if delta:
                if is_bare:
                    continue
                y = 20 * np.log10(np.abs(H) / np.abs(Hb))
            elif a is not None:
                y = 20 * np.log10(np.abs(H * a) / 2e-5)
            else:
                ref0 = ref0 if ref0 is not None else np.abs(Hb[0])
                y = 20 * np.log10(np.abs(H) / ref0)
            pi.plot(f, y, pen=plotkit.pen(color=col, width=width, style=style), name=name)
        if delta:
            pi.addLine(y=0, pen=plotkit.pen(color=theme.current().text_dim, width=1, style="dot"))
        k = self.measured.currentData()
        if not delta and a is not None and k is not None:
            from speakersim.post import reference
            r = self.refs[k]
            fr, yr = reference.curve(r)
            sel = (fr >= f[0] / 1.05) & (fr <= f[-1] * 1.05)
            if sel.sum() >= 2:
                pi.plot(fr[sel], yr[sel], pen=plotkit.pen(color=theme.current().text, width=1.8, style="dashdot"),
                        name=f"Measured: {r['name']}")

    def note(self) -> str:
        """A line for the dialog's status: what the level view is (empty in the delta view)."""
        if self.view.currentData() == "delta" or self._data is None:
            return ""
        if drive_acceleration(self.drv, self._data[0]) is None:
            return "Levels relative (the driver's T/S data is incomplete). "
        return f"Level from the driver's T/S data at {VOLTS} V on an endless flat baffle. "
