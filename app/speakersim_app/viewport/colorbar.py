"""Pressure colour legend you can drag: black is zero in the middle, pink compression above, blue suction below.

Grab the bar anywhere and drag: the end of the scale moves with the mouse, so pulling toward the middle narrows the
range (weak pressures become visible, strong ones saturate) and pulling outward widens it. The mouse
wheel zooms too; double-click or the Auto button goes back to the automatic range. The range is symmetric about
zero so black always means "at rest".
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QToolButton, QVBoxLayout, QWidget

from .. import theme


def _fmt(v: float) -> str:
    a = abs(v)
    if a == 0:
        return "0"
    if a >= 100:
        return f"{v:.0f}"
    if a >= 1:
        return f"{v:.3g}"
    return f"{v:.2g}"


class _Bar(QWidget):
    """The gradient and its labels; reports drags as a new half-range."""
    dragged = Signal(float)
    reset = Signal()

    def __init__(self, owner):
        super().__init__(owner)
        self.o = owner
        self.setMinimumSize(76, 160)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.setCursor(Qt.SizeVerCursor)
        self.setToolTip("Drag toward the middle to narrow the range")
        self._drag = None

    # geometry of the gradient strip
    def _strip(self) -> QRectF:
        return QRectF(6, 24, 16, max(self.height() - 34, 40))

    def _frac(self, y: float) -> float:
        """-1 (bottom) .. +1 (top) of the strip at height y."""
        r = self._strip()
        return float((r.center().y() - y) / (r.height() / 2))

    def paintEvent(self, _e):
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._strip()
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        cmap = self.o.cmap
        for k in range(17):
            x = k / 16
            c = cmap(1.0 - x)
            g.setColorAt(x, QColor.fromRgbF(c[0], c[1], c[2]))
        p.fillRect(r, g)
        p.setPen(QPen(QColor(t.border), 1))
        p.drawRect(r)
        f = QFont(self.font()); f.setPointSizeF(8.5)
        p.setFont(f)
        R = self.o.half_range
        p.setPen(QColor(t.text_dim))
        p.drawText(QRectF(0, 2, self.width(), 18), Qt.AlignLeft | Qt.AlignVCenter, self.o.title)
        p.setPen(QColor(t.text))
        for frac in (1.0, 0.5, 0.0, -0.5, -1.0):
            y = r.center().y() - frac * r.height() / 2
            p.drawLine(QPointF(r.right(), y), QPointF(r.right() + 4, y))
            txt = ("+" if frac > 0 else "") + _fmt(frac * R) if frac else "0"
            p.drawText(QRectF(r.right() + 7, y - 9, self.width() - r.right() - 7, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       txt)
        # off-scale markers: the data goes beyond the range (it saturates to the end colours)
        pk = self.o.peak
        if pk and pk > R * 1.02:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.text))
            for top in (True, False):
                y = r.top() - 3 if top else r.bottom() + 3
                d = -5 if top else 5
                p.drawPolygon(QPolygonF([QPointF(r.left(), y), QPointF(r.right(), y),
                                         QPointF(r.center().x(), y + d)]))
        p.end()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        f0 = self._frac(e.position().y())
        self._drag = (f0, self.o.half_range, e.position().y())

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        f0, R0, y0 = self._drag
        y = e.position().y()
        if abs(f0) >= 0.12:
            # the scale stretches with the hand: grabbed at fraction f0, now at f -> the range scales by f / f0
            # (toward the middle = narrower, outward = wider), on either half of the bar
            f = self._frac(y)
            if np.sign(f) != np.sign(f0) or abs(f) < 0.04:
                f = 0.04 * np.sign(f0)
            R = R0 * f / f0
        else:   # grabbed near zero: drag up to widen, down to narrow
            R = R0 * 2 ** ((y0 - y) / 80)
        self.dragged.emit(float(R))

    def mouseReleaseEvent(self, _e):
        self._drag = None

    def mouseDoubleClickEvent(self, _e):
        self._drag = None
        self.reset.emit()

    def wheelEvent(self, e):
        step = e.angleDelta().y() / 120
        if step:
            self.dragged.emit(float(self.o.half_range * 0.8 ** step))


class ColorRangeBar(QWidget):
    """Draggable symmetric colour legend. rangeChanged(R) with R = the half-range (the colours span -R..+R);
    R = 0 means automatic. set_auto(R, peak) tells it the automatic range and the data's largest value."""
    rangeChanged = Signal(float)

    def __init__(self, title="Pressure (Pa)", parent=None):
        super().__init__(parent)
        from .field_overlay import diverging
        self.cmap = diverging()
        self.title = title
        self.auto_range = 1.0
        self.manual = 0.0       # 0 = automatic
        self.peak = 0.0
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(4)
        self.bar = _Bar(self)
        v.addWidget(self.bar, 1)
        self.b_auto = QToolButton()
        self.b_auto.setText("Auto")
        self.b_auto.setCheckable(True)
        self.b_auto.setChecked(True)
        self.b_auto.setToolTip("Automatic colour range")
        self.b_auto.clicked.connect(lambda: self.set_manual(0.0))
        v.addWidget(self.b_auto, 0, Qt.AlignHCenter)
        self.bar.dragged.connect(self.set_manual)
        self.bar.reset.connect(lambda: self.set_manual(0.0))
        from ..explain import tag
        tag(self, "field:range")
        self.setFixedWidth(96)

    @property
    def half_range(self) -> float:
        return self.manual or self.auto_range

    def set_title(self, title):
        self.title = title
        self.bar.update()

    def set_auto(self, R: float, peak: float = 0.0):
        """The view's automatic range for the data on screen (kept unless the user has set one)."""
        self.auto_range = float(R) if R and np.isfinite(R) and R > 0 else 1.0
        self.peak = float(peak) if peak and np.isfinite(peak) else 0.0
        self.bar.update()

    def set_manual(self, R: float):
        R = float(R)
        if R and self.peak:          # keep it sensible: from 1/10000 of the peak to 100x the peak
            R = float(np.clip(R, self.peak * 1e-4, self.peak * 100))
        self.manual = R if R > 0 else 0.0
        self.b_auto.setChecked(self.manual == 0.0)
        self.bar.update()
        self.rangeChanged.emit(self.half_range)
