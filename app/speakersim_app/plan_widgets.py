"""Widgets of the Simulate page's plan designer.

* PlanBands: the frequency range as lanes (sound outside, inside the box, 3D pictures), one coloured block per
  engine, the blend zones between them, the smart-seam search zone, and draggable hand-over handles.
* PlanTile: one solver configuration as a card (mini band, time, fidelity, "recommended").
* AspectBars: how well the plan covers each piece of physics, plus the overall fidelity.
* PlanExplorer: every candidate plan as time vs fidelity, the best-in-class front, the current plan, the
  recommendation, and a draggable time budget.

Engine colours come from the brand tokens only (pink shades, white, greys).
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from . import theme

LANES = (("outside", "Sound outside"), ("inside", "Inside the box"), ("fields", "3D pictures"))
SHORT = {"fem": "3D FEM", "fdtd": "Transient", "line": "1D network", "line+piston": "1D network + piston",
         "line+bem": "1D network + BEM", "bem": "BEM", "piston": "Baffled piston"}


def engine_color(key: str) -> QColor:
    t = theme.current()
    base = {"fem": theme.BRAND_RED, "fdtd": theme.BRAND_HOVER, "line": theme.BRAND_DEEP,
            "line+piston": theme.BRAND_DEEP, "line+bem": t.text, "bem": t.text, "piston": t.text_dim}.get(key,
                                                                                                      t.text_dim)
    c = QColor(base)
    if key == "fdtd":
        c = QColor(theme.BRAND_RED).lighter(150)
    return c


PRESET_NAMES = {"instant": "Instant", "fast": "Fast", "lines": "Ports & lines", "detail": "Full detail",
                "fdtd": "Transient", "all3d": "All 3D"}


def preset_color(preset: str) -> QColor:
    t = theme.current()
    return {"instant": QColor(theme.BRAND_DEEP), "fast": QColor(t.text_dim),
            "lines": QColor(theme.BRAND_DEEP).lighter(175), "detail": QColor(t.text),
            "fdtd": QColor(theme.BRAND_RED).lighter(150), "all3d": QColor(theme.BRAND_RED)}.get(preset,
                                                                                            QColor(t.text_dim))


def _text_on(c: QColor) -> QColor:
    return QColor("#111113") if c.lightnessF() > 0.62 else QColor("#ffffff")


def fmt_hz(f: float) -> str:
    if f >= 1000:
        v = f / 1000
        return (f"{v:.0f}" if v >= 10 or abs(v - round(v)) < 0.05 else f"{v:.1f}") + " kHz"
    return f"{f:.0f} Hz"


def fmt_s(s: float) -> str:
    if s < 60:
        return f"{max(s, 1):.0f} s"
    if s < 3600:
        return f"{s / 60:.0f} min" if s >= 600 else f"{s / 60:.1f} min".replace(".0 min", " min")
    if s < 86400:
        return f"{s / 3600:.1f} h".replace(".0 h", " h")
    return "days"


def _snap(f: float) -> float:
    if f < 1000:
        return round(f / 10) * 10
    if f < 10000:
        return round(f / 100) * 100
    return round(f / 500) * 500


class PlanBands(QWidget):
    """The plan as lanes over log frequency, with draggable hand-overs."""
    handleMoved = Signal(str, float)      # key, frequency (on release)

    LEFT, RIGHT, TOP, BOTTOM, LANE, GAP = 118, 18, 30, 26, 30, 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(self.TOP + 3 * self.LANE + 2 * self.GAP + self.BOTTOM + 4)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.f_min, self.f_max = 20.0, 20000.0
        self.lanes = {"outside": [], "inside": [], "fields": []}
        self.handles = []          # dict(key, f, lo, hi, label)
        self.seam = None           # (lo, hi) smart-seam search zone
        self._drag = None
        self._live = None

    def set_plan(self, f_min, f_max, outside, inside, fields, handles=(), seam=None):
        self.f_min, self.f_max = float(f_min), float(max(f_max, f_min * 1.01))
        self.lanes = {"outside": list(outside), "inside": list(inside), "fields": list(fields)}
        self.handles = [dict(h) for h in handles]
        self.seam = seam
        self.update()

    # ---- geometry
    def _x(self, f):
        w = self.width() - self.LEFT - self.RIGHT
        return self.LEFT + w * (np.log(f) - np.log(self.f_min)) / (np.log(self.f_max) - np.log(self.f_min))

    def _f(self, x):
        w = self.width() - self.LEFT - self.RIGHT
        u = np.clip((x - self.LEFT) / max(w, 1), 0, 1)
        return float(np.exp(np.log(self.f_min) + u * (np.log(self.f_max) - np.log(self.f_min))))

    def _lane_y(self, i):
        return self.TOP + i * (self.LANE + self.GAP)

    # ---- painting
    def paintEvent(self, _e):
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        # frequency grid
        p.setFont(QFont(self.font().family(), 8))
        grid = QPen(QColor(t.border)); grid.setWidthF(1)
        y0, y1 = self._lane_y(0) - 4, self._lane_y(2) + self.LANE + 4
        for f in (20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000):
            if self.f_min <= f <= self.f_max * 1.001:
                x = self._x(f)
                p.setPen(grid)
                p.drawLine(QPointF(x, y0), QPointF(x, y1))
                p.setPen(QColor(t.text_dim))
                p.drawText(QRectF(x - 30, H - self.BOTTOM + 4, 60, 16), Qt.AlignCenter, fmt_hz(f).replace(" ", ""))
        # lanes
        for i, (key, title) in enumerate(LANES):
            y = self._lane_y(i)
            p.setPen(QColor(t.text_dim))
            p.drawText(QRectF(0, y, self.LEFT - 12, self.LANE), Qt.AlignRight | Qt.AlignVCenter, title)
            track = QPainterPath()
            track.addRoundedRect(QRectF(self.LEFT, y, W - self.LEFT - self.RIGHT, self.LANE), 6, 6)
            p.fillPath(track, QColor(t.panel))
            segs = self.lanes[key]
            for k, (eng, lo, hi) in enumerate(segs):
                lo, hi = max(lo, self.f_min), min(hi, self.f_max)
                if hi <= lo:
                    continue
                x0, x1 = self._x(lo), self._x(hi)
                c = engine_color(eng)
                path = QPainterPath()
                path.addRoundedRect(QRectF(x0 + 1, y + 1, max(x1 - x0 - 2, 1), self.LANE - 2), 5, 5)
                g = QLinearGradient(0, y, 0, y + self.LANE)
                g.setColorAt(0, c.lighter(112)); g.setColorAt(1, c.darker(108))
                p.fillPath(path, QBrush(g))
                label = SHORT.get(eng, eng)
                fm = p.fontMetrics()
                p.setFont(QFont(self.font().family(), 9, QFont.DemiBold))
                fm = p.fontMetrics()
                if fm.horizontalAdvance(label) > x1 - x0 - 10:
                    label = SHORT.get(eng, eng).split(" ")[0]
                if fm.horizontalAdvance(label) <= x1 - x0 - 8:
                    p.setPen(_text_on(c))
                    p.drawText(QRectF(x0, y, x1 - x0, self.LANE), Qt.AlignCenter, label)
                p.setFont(QFont(self.font().family(), 8))
                # blend into the next engine (x / 1.12 .. x * 1.12)
                if k + 1 < len(segs) and segs[k + 1][0] != eng:
                    xa, xb = self._x(max(hi / 1.12, self.f_min)), self._x(min(hi * 1.12, self.f_max))
                    gb = QLinearGradient(xa, 0, xb, 0)
                    gb.setColorAt(0, c); gb.setColorAt(1, engine_color(segs[k + 1][0]))
                    p.fillRect(QRectF(xa, y + 1, xb - xa, self.LANE - 2), QBrush(gb))
            if not segs:
                p.setPen(QColor(t.text_dim))
                p.drawText(QRectF(self.LEFT, y, W - self.LEFT - self.RIGHT, self.LANE), Qt.AlignCenter,
                           "none in this plan")
        # smart seam zone
        if self.seam:
            lo, hi = self.seam
            x0, x1 = self._x(max(lo, self.f_min)), self._x(min(hi, self.f_max))
            y = self._lane_y(0) - 9
            pen = QPen(QColor(t.text)); pen.setWidthF(1.2)
            p.setPen(pen)
            p.drawLine(QPointF(x0, y + 4), QPointF(x0, y)); p.drawLine(QPointF(x0, y), QPointF(x1, y))
            p.drawLine(QPointF(x1, y), QPointF(x1, y + 4))
            p.setPen(QColor(t.text_dim))
            p.drawText(QRectF(x0 - 60, y - 16, x1 - x0 + 120, 14), Qt.AlignCenter, "smart seam")
        # hand-over handles
        for h in self.handles:
            f = self._live[1] if (self._live and self._live[0] == h["key"]) else h["f"]
            x = self._x(f)
            pen = QPen(QColor(theme.BRAND_RED)); pen.setWidthF(2)
            p.setPen(pen)
            p.drawLine(QPointF(x, self._lane_y(0) - 2), QPointF(x, self._lane_y(1) + self.LANE + 2))
            p.setBrush(QColor(theme.BRAND_RED))
            p.setPen(QPen(QColor("#ffffff"), 1.5))
            p.drawEllipse(QPointF(x, self._lane_y(1) + self.LANE + 2), 6, 6)
            if not self.seam or h["key"] != "cut":
                p.setPen(QColor(t.text))
                p.setFont(QFont(self.font().family(), 8, QFont.DemiBold))
                p.drawText(QRectF(x - 50, self._lane_y(0) - 22, 100, 14), Qt.AlignCenter, fmt_hz(f))
                p.setFont(QFont(self.font().family(), 8))
        p.end()

    # ---- interaction
    def _handle_at(self, pos):
        for h in self.handles:
            if abs(self._x(h["f"]) - pos.x()) < 8 and self._lane_y(0) - 6 < pos.y() < self._lane_y(1) + self.LANE + 10:
                return h
        return None

    def mousePressEvent(self, e):
        h = self._handle_at(e.position())
        if h is not None and e.button() == Qt.LeftButton:
            self._drag = h
            self._live = (h["key"], h["f"])

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._drag is not None:
            f = _snap(float(np.clip(self._f(pos.x()), self._drag["lo"], self._drag["hi"])))
            self._live = (self._drag["key"], f)
            QToolTip.showText(e.globalPosition().toPoint(), f"{self._drag['label']}: {fmt_hz(f)}", self)
            self.update()
            return
        h = self._handle_at(pos)
        self.setCursor(Qt.SizeHorCursor if h is not None else Qt.ArrowCursor)
        if h is not None:
            QToolTip.showText(e.globalPosition().toPoint(), f"{h['label']}: {fmt_hz(h['f'])} (drag to move)", self)
            return
        for i, (key, _title) in enumerate(LANES):
            y = self._lane_y(i)
            if y <= pos.y() <= y + self.LANE:
                f = self._f(pos.x())
                for eng, lo, hi in self.lanes[key]:
                    if lo <= f <= hi:
                        from speakersim.project.simplan import ENGINES
                        base = eng.split("+")[0] if eng.startswith("line+") and key == "inside" else eng
                        names = [ENGINES[k]["name"] for k in eng.split("+") if k in ENGINES]
                        info = ENGINES.get(eng.split("+")[-1] if key == "outside" else base, {})
                        QToolTip.showText(e.globalPosition().toPoint(),
                                          f"<b>{' + '.join(names)}</b>  {fmt_hz(lo)} – {fmt_hz(hi)}<br>"
                                          f"{info.get('what', '')}", self)
                        return
        QToolTip.hideText()

    def mouseReleaseEvent(self, e):
        if self._drag is not None and self._live is not None:
            key, f = self._live
            self._drag = None
            self._live = None
            self.handleMoved.emit(key, float(f))
            self.update()


class MiniBand(QWidget):
    """A thin chain bar for a plan tile."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(8)
        self.chain, self.f_min, self.f_max = [], 20.0, 20000.0

    def set_chain(self, chain, f_min, f_max):
        self.chain, self.f_min, self.f_max = chain, f_min, f_max
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W = self.width()
        lmin, lmax = np.log(self.f_min), np.log(self.f_max)
        clip = QPainterPath(); clip.addRoundedRect(QRectF(0, 0, W, 8), 4, 4)
        p.setClipPath(clip)
        p.fillRect(QRectF(0, 0, W, 8), QColor(theme.current().panel))
        for eng, lo, hi in self.chain:
            x0 = W * (np.log(max(lo, self.f_min)) - lmin) / (lmax - lmin)
            x1 = W * (np.log(min(hi, self.f_max)) - lmin) / (lmax - lmin)
            p.fillRect(QRectF(x0, 0, max(x1 - x0, 1), 8), engine_color(eng))
        p.end()


class PlanTile(QFrame):
    """One solver configuration as a clickable card."""
    clicked = Signal(str)

    def __init__(self, preset: str, title: str, blurb: str, parent=None):
        super().__init__(parent)
        self.preset = preset
        self.setObjectName("plantile")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(150)
        v = QVBoxLayout(self); v.setContentsMargins(12, 9, 12, 10); v.setSpacing(5)
        self.badge = QLabel(""); self.badge.setObjectName("eyebrow")
        self.title = QLabel(title)
        f = QFont(theme.SERIF); f.setPointSizeF(12.5); self.title.setFont(f)
        self.band = MiniBand()
        self.meta = QLabel(""); self.meta.setObjectName("dim")
        self.blurb = blurb
        for w in (self.badge, self.title, self.band, self.meta):
            v.addWidget(w)
        self.setToolTip(blurb)
        self._selected = False
        self._available = True
        self._style()

    def set_state(self, chain, f_min, f_max, seconds, score, recommended, available, reason, selected):
        self.band.set_chain(chain, f_min, f_max)
        self._available, self._selected = available, selected
        if available:
            self.meta.setText(f"≈ {fmt_s(seconds)} · fidelity {score:.0f}")
        else:
            self.meta.setText("not available")
        self.badge.setText("RECOMMENDED" if recommended else (" " if available else "—"))
        self.setToolTip(self.blurb + (f"\n\nNot available: {reason}" if (reason and not available) else
                                      (f"\n\n{reason}" if reason else "")))
        self._style()

    def _style(self):
        t = theme.current()
        if self._selected:
            css = f"QFrame#plantile {{ background: {theme.BRAND_DARK}; border: 2px solid {theme.BRAND_RED}; " \
                  "border-radius: 10px; }"
        else:
            css = f"QFrame#plantile {{ background: {t.panel}; border: 1px solid {t.border}; border-radius: 10px; }}" \
                  f"QFrame#plantile:hover {{ border: 1px solid {theme.BRAND_HOVER}; }}"
        self.setStyleSheet(css)
        self.title.setStyleSheet(f"color: {t.text if self._available else t.text_dim};")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._available:
            self.clicked.emit(self.preset)


class AspectBars(QWidget):
    """Fidelity number and one bar per physics aspect (0..1)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []      # (label, value, weight)
        self.score = 0.0
        self.setMinimumHeight(7 * 19 + 8)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_values(self, score, aspects, weights):
        from speakersim.project.simplan import ASPECTS
        self.score = score
        self.rows = [(ASPECTS[a][0], ASPECTS[a][1], aspects.get(a, 0.0), weights.get(a, 0.0)) for a in ASPECTS]
        self.setMinimumHeight(len(self.rows) * 19 + 8)
        self.update()

    def paintEvent(self, _e):
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W = self.width()
        # the big number
        f = QFont(theme.SERIF); f.setPointSizeF(30)
        p.setFont(f)
        p.setPen(QColor(theme.BRAND_RED))
        p.drawText(QRectF(0, 4, 110, 54), Qt.AlignCenter, f"{self.score:.0f}")
        p.setFont(QFont(self.font().family(), 8))
        p.setPen(QColor(t.text_dim))
        p.drawText(QRectF(0, 56, 110, 16), Qt.AlignCenter, "fidelity of 100")
        x0 = 128
        lw = 150
        for i, (label, _tip, v, w) in enumerate(self.rows):
            y = 4 + i * 19
            on = w > 0
            p.setPen(QColor(t.text if on else t.text_dim))
            p.setFont(QFont(self.font().family(), 9))
            p.drawText(QRectF(x0, y, lw, 16), Qt.AlignLeft | Qt.AlignVCenter, label + ("" if on else "  (n/a)"))
            bx, bw = x0 + lw, max(W - x0 - lw - 48, 40)
            track = QPainterPath(); track.addRoundedRect(QRectF(bx, y + 4, bw, 8), 4, 4)
            p.fillPath(track, QColor(t.panel))
            if on:
                fill = QPainterPath(); fill.addRoundedRect(QRectF(bx, y + 4, max(bw * v, 4), 8), 4, 4)
                c = QColor(theme.BRAND_RED)
                if v < 0.5:
                    c = QColor(theme.BRAND_DEEP).lighter(130)
                p.fillPath(fill, c)
            p.setPen(QColor(t.text_dim))
            p.drawText(QRectF(bx + bw + 6, y, 42, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       f"{100 * v:.0f}%" if on else "")
        p.end()

    def event(self, e):
        if e.type() == e.Type.ToolTip:
            y = e.pos().y()
            i = int((y - 4) // 19)
            if 0 <= i < len(self.rows):
                QToolTip.showText(e.globalPos(), f"<b>{self.rows[i][0]}</b>: {self.rows[i][1]}", self)
            return True
        return super().event(e)


class PlanExplorer(QWidget):
    """Every candidate plan as run time (log) vs fidelity; draggable time budget."""
    planPicked = Signal(object)
    budgetChanged = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        import pyqtgraph as pg
        self.pg = pg
        t = theme.current()
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0)

        class TimeAxis(pg.AxisItem):
            def tickValues(self, minVal, maxVal, size):
                vals = [np.log10(x) for x in (5, 10, 30, 60, 120, 300, 600, 1800, 3600, 7200, 21600, 86400)
                        if minVal <= np.log10(x) <= maxVal]
                return [(1.0, vals)]

            def tickStrings(self, values, scale, spacing):
                return [fmt_s(10 ** x) for x in values]
        self.plot = pg.PlotWidget(axisItems={"bottom": TimeAxis("bottom")}, background=t.plot_bg)
        self.plot.setMinimumHeight(250)
        pi = self.plot.getPlotItem()
        pi.showGrid(x=True, y=True, alpha=0.18)
        pi.setLabel("bottom", "estimated run time on this computer")
        pi.setLabel("left", "fidelity")
        pi.setMenuEnabled(False)
        pi.hideButtons()
        self.plot.setMouseEnabled(False, False)
        for ax in ("left", "bottom"):
            pi.getAxis(ax).setTextPen(t.text_dim)
            pi.getAxis(ax).setPen(t.border)
        v.addWidget(self.plot)
        leg = " &nbsp; ".join(f"<span style='color:{preset_color(k).name()}'>●</span> {n}" for k, n in PRESET_NAMES.items())
        self.legend = QLabel(leg + " &nbsp; <span style='color:#ffffff'>★</span> recommended &nbsp; "
                             f"<span style='color:{theme.BRAND_RED}'>◯</span> your plan")
        self.legend.setObjectName("dim")
        v.addWidget(self.legend)
        self.front = pg.PlotCurveItem(pen=pg.mkPen(t.text_dim, width=1.4, style=Qt.DashLine))
        pi.addItem(self.front)
        self.scatter = pg.ScatterPlotItem(hoverable=True, tip=self._tip, hoverSize=14,
                                          hoverPen=pg.mkPen("#ffffff", width=1.5))
        self.scatter.sigClicked.connect(self._clicked)
        pi.addItem(self.scatter)
        self.cur = pg.ScatterPlotItem(size=22, pen=pg.mkPen(theme.BRAND_RED, width=2.5), brush=pg.mkBrush(0, 0, 0, 0))
        pi.addItem(self.cur)
        self.rec = pg.ScatterPlotItem(size=17, symbol="star", pen=pg.mkPen("#000000", width=1),
                                      brush=pg.mkBrush("#ffffff"))
        pi.addItem(self.rec)
        self.budget = pg.InfiniteLine(angle=90, movable=True, pen=pg.mkPen(theme.BRAND_RED, width=1.5,
                                                                            style=Qt.DotLine),
                                      label="budget {value}", labelOpts={"color": theme.BRAND_RED, "position": 0.08})
        self.budget.label.setFormat("")
        self.budget.sigPositionChangeFinished.connect(lambda ln: self.budgetChanged.emit(float(10 ** ln.value())))
        self.budget.sigPositionChanged.connect(self._budget_label)
        pi.addItem(self.budget)
        self.plans = []

    def _budget_label(self, ln):
        ln.label.setFormat(f"wait up to {fmt_s(10 ** ln.value())}")

    def _tip(self, x, y, data):
        pl = data
        if pl is None:
            return ""
        chain = " → ".join(SHORT.get(k, k) + f" {fmt_hz(lo)}–{fmt_hz(hi)}" for k, lo, hi in pl.chain)
        note = "" if pl.practical else f"\nnot practical here: {pl.reason}"
        return f"{pl.title}  ·  ≈ {fmt_s(pl.seconds)}  ·  fidelity {pl.score:.0f}\n{chain}{note}"

    def set_plans(self, plans, current_key, rec_key, budget_s, front):
        pg = self.pg
        self.plans = plans
        spots = []
        for pl in plans:
            if not pl.available:
                continue
            c = preset_color(pl.preset)
            if not pl.practical:
                c = QColor(c); c.setAlphaF(0.25)
            spots.append({"pos": (np.log10(max(pl.seconds, 1.0)), pl.score), "data": pl, "size": 10,
                          "brush": pg.mkBrush(c), "pen": pg.mkPen("#000000", width=0.6)})
        self.scatter.setData(spots)
        fx = [np.log10(max(p.seconds, 1.0)) for p in front]
        self.front.setData(fx, [p.score for p in front])
        cur = [p for p in plans if p.key == current_key]
        self.cur.setData([np.log10(max(p.seconds, 1.0)) for p in cur], [p.score for p in cur])
        rec = [p for p in plans if p.key == rec_key]
        self.rec.setData([np.log10(max(p.seconds, 1.0)) for p in rec], [p.score + 0.0 for p in rec])
        xs = [s["pos"][0] for s in spots] or [1, 3]
        lo, hi = min(min(xs), np.log10(budget_s)) - 0.15, max(max(xs), np.log10(budget_s)) + 0.15
        hi = min(hi, np.log10(4 * 86400))
        self.plot.setXRange(lo, hi, padding=0)
        ys = [s["pos"][1] for s in spots] or [0, 100]
        self.plot.setYRange(max(0, min(ys) - 6), 102, padding=0)
        self.budget.blockSignals(True)
        self.budget.setValue(np.log10(budget_s))
        self.budget.blockSignals(False)
        self._budget_label(self.budget)

    def _clicked(self, _item, points, *_):
        if len(points):
            pl = points[0].data()
            if pl is not None:
                self.planPicked.emit(pl)
