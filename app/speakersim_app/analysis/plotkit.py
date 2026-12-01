"""Branded plotting primitives shared by every analysis graph (pyqtgraph)."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont

from .. import theme

pg.setConfigOptions(antialias=True, imageAxisOrder="row-major")


class LogFreqAxis(pg.AxisItem):
    """Log frequency axis labelled 20, 50, 100, 200, 1k ... (values are log10 f)."""

    def tickValues(self, minVal, maxVal, size):
        major, minor = [], []
        for e in range(int(np.floor(minVal)), int(np.ceil(maxVal)) + 1):
            for m in range(1, 10):
                v = np.log10(m * 10.0 ** e)
                if minVal <= v <= maxVal:
                    (major if m in (1, 2, 5) else minor).append(v)
        if len(major) < 3:  # narrow spans: label every integer multiple
            major, minor = major + minor, []
        return [(1.0, major), (0.1, minor)]

    def tickStrings(self, values, scale, spacing):
        return [fmt_hz(10 ** v, short=True) for v in values]


class LinFreqAxis(pg.AxisItem):
    def tickStrings(self, values, scale, spacing):
        return [fmt_hz(v, short=True) for v in values]


def fmt_hz(f, short=False):
    if f >= 1000:
        return f"{f / 1000:.3g}k" if short else f"{f / 1000:.3g} kHz"
    return f"{f:.3g}" if short else f"{f:.3g} Hz"


def series_color(i: int) -> str:
    s = theme.current().series
    return s[i % len(s)]


def pen(i=0, width=2.0, style=None, color=None, alpha=255):
    c = QColor(color or series_color(i))
    c.setAlpha(alpha)
    p = pg.mkPen(c, width=width)
    if style == "dash":
        p.setStyle(Qt.DashLine)
    elif style == "dot":
        p.setStyle(Qt.DotLine)
    elif style == "dashdot":
        p.setStyle(Qt.DashDotLine)
    return p


def style_plot(pi: pg.PlotItem, title=None, xlabel=None, ylabel=None, yunit=None, xunit=None):
    t = theme.current()
    pi.showGrid(x=True, y=True, alpha=0.22)
    for ax in ("left", "bottom", "right", "top"):
        a = pi.getAxis(ax)
        a.setPen(pg.mkPen(t.plot_grid))
        a.setTextPen(pg.mkPen(t.text_dim))
        f = QFont(theme.SANS)
        f.setPointSizeF(8.5)
        a.setTickFont(f)
        a.enableAutoSIPrefix(False)  # keep the stated units (no "kV", "mHz" surprises)
    if xlabel:
        pi.setLabel("bottom", xlabel, units=xunit, color=t.text_dim)
    if ylabel:
        pi.setLabel("left", ylabel, units=yunit, color=t.text_dim)
    if title:
        pi.setTitle(f'<span style="font-family:{theme.SERIF};font-size:11pt;color:{t.text}">{title}</span>')
    pi.getViewBox().setBackgroundColor(t.plot_bg)
    return pi


def legend_brush():
    """See-through legend background: curves passing behind the legend stay visible."""
    c = QColor(theme.current().panel).darker(110)
    c.setAlpha(120)
    return pg.mkBrush(c)


def freq_plot(title=None, ylabel=None, yunit=None, log=True) -> pg.PlotWidget:
    t = theme.current()
    axis = LogFreqAxis(orientation="bottom") if log else LinFreqAxis(orientation="bottom")
    pw = pg.PlotWidget(background=t.plot_bg, axisItems={"bottom": axis})
    pi = pw.getPlotItem()
    pi.setLogMode(x=log, y=False)
    style_plot(pi, title, "Frequency", ylabel, yunit, "Hz" if not log else None)
    if log:
        pi.setLabel("bottom", "Frequency (Hz)", color=t.text_dim)
    pi.getViewBox().setMouseMode(pg.ViewBox.RectMode)
    legend = pi.addLegend(offset=(8, -8), labelTextColor=t.text, brush=legend_brush())
    legend.setLabelTextSize("8pt")
    return pw


def colormap(name="brand") -> pg.ColorMap:
    """Directivity / waterfall colour map: black -> deep brand -> brand pink -> peach -> white."""
    if name == "brand":
        pos = [0.0, 0.25, 0.5, 0.72, 0.88, 1.0]
        cols = ["#000000", theme.BRAND_DARK, theme.BRAND_DEEP, theme.BRAND_RED, "#ffb38a", "#ffffff"]
    elif name == "diverging":  # blue - black - red (signed quantities / differences)
        pos = [0.0, 0.5, 1.0]
        cols = ["#4f8fe6", "#0b0b0c", theme.BRAND_RED]
    else:
        return pg.colormap.get(name)
    return pg.ColorMap(pos, [QColor(c) for c in cols])


def add_xmax_line(pi, value, label, color=None):
    t = theme.current()
    line = pg.InfiniteLine(pos=value, angle=0, pen=pg.mkPen(color or t.error, width=1.2, style=Qt.DashLine),
                           label=label, labelOpts={"color": color or t.error, "position": 0.99,   # right end: legend is lower left
                                                   "anchors": [(1, 1), (1, 1)],     # right-aligned, just above
                                                   "fill": pg.mkBrush(0, 0, 0, 55)})
    pi.addItem(line)
    return line
