"""Branded plotting primitives shared by every analysis graph (pyqtgraph)."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont

from .. import theme

pg.setConfigOptions(antialias=True, imageAxisOrder="row-major")


class LogFreqAxis(pg.AxisItem):
    """Log frequency axis labeled 20, 50, 100, 200, 1k ... (values are log10 f)."""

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


from ..units import fmt_hz  # noqa: E402,F401  (the app's one frequency format)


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


class CheckSample(pg.ItemSample):
    """Legend entry with a tick box in front of the line sample. It makes clear that a click hides or shows the
    trace. Hidden traces keep their entry: unticked box, faint line, dimmed name."""
    BOX, GAP, LINE = 14, 6, 22

    def __init__(self, item):
        super().__init__(item)
        w = self.BOX + self.GAP + self.LINE
        self.setFixedWidth(w)
        self._shown = None
        self.label = None   # set by CheckLegend

    def boundingRect(self):
        from PySide6.QtCore import QRectF
        return QRectF(0, 0, self.BOX + self.GAP + self.LINE, 20)

    def paint(self, p, *args):
        from PySide6.QtCore import QRectF
        visible = self.item.isVisible()
        theme.draw_check_box(p, QRectF(0, 3, self.BOX, self.BOX), visible)
        opts = self.item.opts
        pn = pg.mkPen(opts.get("pen"))
        if not visible:
            c = QColor(pn.color()); c.setAlpha(70); pn.setColor(c)
        p.setRenderHint(p.RenderHint.Antialiasing)
        p.setPen(pn)
        x0 = self.BOX + self.GAP
        p.drawLine(x0, 10, x0 + self.LINE, 10)
        if visible != self._shown:
            self._shown = visible
            self._sync_label()

    def _sync_label(self):
        if self.label is not None:
            t = theme.current()
            self.label.setText(self.label.text, color=t.text if self._shown else t.text_dim)

    def mouseClickEvent(self, event):
        super().mouseClickEvent(event)
        self._shown = self.item.isVisible()
        self._sync_label()


class CheckLegend(pg.LegendItem):
    """Legend whose entries carry tick boxes; a click on the name toggles too (a bigger target than the box)."""

    def __init__(self, **kw):
        kw.setdefault("sampleType", CheckSample)
        super().__init__(**kw)

    def addItem(self, item, name):
        super().addItem(item, name)
        sample, label = self.items[-1]
        if isinstance(sample, CheckSample):
            sample.label = label
            label.mouseClickEvent = sample.mouseClickEvent
            label.setCursor(Qt.PointingHandCursor)
            sample.setCursor(Qt.PointingHandCursor)
            sample.setToolTip("Click to hide or show this trace")
            label.setToolTip("Click to hide or show this trace")


def add_legend(pi: pg.PlotItem) -> pg.LegendItem:
    """The app's legend (lower left, see-through, tick boxes) on plot item `pi`."""
    t = theme.current()
    if pi.legend is None:
        pi.legend = CheckLegend(offset=(8, -8), labelTextColor=t.text, brush=legend_brush())
        pi.legend.setParentItem(pi.vb)
        pi.legend.setLabelTextSize("8pt")
    return pi.legend


def freq_plot(title=None, ylabel=None, yunit=None, log=True) -> pg.PlotWidget:
    t = theme.current()
    axis = LogFreqAxis(orientation="bottom") if log else LinFreqAxis(orientation="bottom")
    pw = pg.PlotWidget(background=t.plot_bg, axisItems={"bottom": axis})
    pi = pw.getPlotItem()
    pi.setLogMode(x=log, y=False)
    style_plot(pi, title, "Frequency", ylabel, yunit, "Hz" if not log else None)
    if log:
        pi.setLabel("bottom", "Frequency (Hz)", color=t.text_dim)
        # an empty graph (before a preview or run) shows the audio band, not bare "2 ... 9" ticks; the data's own
        # range takes over as soon as there is any
        pi.setXRange(np.log10(20.0), np.log10(20000.0), padding=0)
        pi.enableAutoRange(x=True)
    pi.getViewBox().setMouseMode(pg.ViewBox.RectMode)
    add_legend(pi)
    return pw


def colormap(name="brand") -> pg.ColorMap:
    """Directivity / waterfall color map: black -> deep brand -> brand pink -> peach -> white."""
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
