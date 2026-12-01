"""Baffle layout editor for the design wizard: a to-scale front (or back) view of the box where drivers and the
port can be dragged into place, with snapping, alignment tools, exact X/Y entry and live clearance checks.

Positions are in metres from the OUTER left and bottom edges of the box, seen from the front (the back view shows
the same coordinates mirrored, as you would see the back panel from behind)."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QTransform
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QGraphicsEllipseItem, QGraphicsItem, QGraphicsRectItem,
                               QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from .. import theme
from ..units import LENGTH

MM = 1000.0          # scene units are millimetres
GAP, EDGE = 0.015, 0.012


class _Hole(QGraphicsEllipseItem):
    def __init__(self, editor, key, r, label):
        super().__init__(-r * MM, -r * MM, 2 * r * MM, 2 * r * MM)
        self.editor, self.key, self.r, self.label = editor, key, r, label
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable |
                      QGraphicsItem.ItemSendsGeometryChanges)
        self.setCursor(Qt.OpenHandCursor)
        self.text = QGraphicsSimpleTextItem(label, self)
        f = QFont(theme.SANS); f.setPointSizeF(10); f.setBold(True); self.text.setFont(f)
        self.text.setBrush(QBrush(QColor("#ffffff")))
        # constant on-screen size whatever the zoom: ignore the view scale, centre in device pixels
        self.text.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        br = self.text.boundingRect()
        self.text.setTransform(QTransform.fromTranslate(-br.width() / 2, -br.height() / 2))
        self.setZValue(2)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.editor._snap_on_move:
            return self.editor._snap(self, value)
        if change == QGraphicsItem.ItemPositionHasChanged:
            self.editor._moved(self)
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self.editor._commit()


class _View(QGraphicsView):
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.scene() is not None and self.scene().sceneRect().isValid():
            self.fitInView(self.scene().sceneRect(), Qt.KeepAspectRatio)


class BaffleEditor(QWidget):
    layoutChanged = Signal(dict)       # {key: [x, y]} in metres (outer coordinates, seen from the front)
    arrangementChanged = Signal(str)   # "tweeter_top" | "mtm"
    resetRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.units = "in"
        self.W = self.H = 0.3
        self.t = 0.019
        self.items, self.pos = [], {}
        self.rear = None              # (key, r, label) for a rear port, or None
        self.face = "front"
        self._holes = {}
        self._snap_on_move = True
        self._sel = None
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(4)
        bar = QHBoxLayout(); bar.setSpacing(6)
        self.arr = QComboBox(); self.arr.addItems(["Tweeter on top", "Tweeter between woofers (MTM)"])
        self.arr.currentIndexChanged.connect(
            lambda i: self.arrangementChanged.emit(("tweeter_top", "mtm")[i]))
        bar.addWidget(self.arr)
        self.view_face = QComboBox(); self.view_face.addItems(["Front", "Back (rear port)"])
        self.view_face.currentIndexChanged.connect(self._set_face)
        bar.addWidget(self.view_face)
        self.snap = QComboBox()
        bar.addWidget(QLabel("Snap"))
        bar.addWidget(self.snap)
        bar.addStretch(1)
        v.addLayout(bar)
        tools = QHBoxLayout(); tools.setSpacing(6)
        for txt, fn, tip in (("Centre", self._centre, "Line everything up on the centre line"),
                             ("Space evenly", self._space, "Equal gaps top to bottom"),
                             ("Mirror", self._mirror, "Flip left/right (for the other speaker of a pair)"),
                             ("Reset", lambda: self.resetRequested.emit(), "Back to the arrangement's layout")):
            b = QPushButton(txt); b.setToolTip(tip); b.clicked.connect(fn); b.setAutoDefault(False); tools.addWidget(b)
        tools.addSpacing(12)
        self.sel_label = QLabel("Drag a driver or the port"); self.sel_label.setObjectName("dim")
        tools.addWidget(self.sel_label)
        self.sx, self.sy = QDoubleSpinBox(), QDoubleSpinBox()
        for sp, name in ((self.sx, "X"), (self.sy, "Y")):
            sp.setDecimals(2); sp.setRange(0, 9999); sp.setKeyboardTracking(False); sp.setEnabled(False)
            sp.setToolTip(f"{name}: centre of the selected hole, from the outer {'left' if name == 'X' else 'bottom'} edge")
            sp.valueChanged.connect(self._typed)
            tools.addWidget(QLabel(name)); tools.addWidget(sp)
        tools.addStretch(1)
        v.addLayout(tools)
        self.scene = QGraphicsScene(self)
        self.scene.selectionChanged.connect(self._selection)
        self.view = _View(self.scene)
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setMinimumHeight(220)
        v.addWidget(self.view, 1)
        self.msg = QLabel(""); self.msg.setWordWrap(True); self.msg.setObjectName("dim")
        v.addWidget(self.msg)
        from ..explain import tag
        tag(self, "wiz:layout")

    # ---------------------------------------------------------------- data in
    def set_data(self, W, H, t, items, pos, units="in", rear=None, arrangement="tweeter_top", two_way=False):
        self.W, self.H, self.t, self.units = W, H, t, units
        self.items = [it for it in items]
        self.pos = {k: list(v) for k, v in pos.items()}
        self.rear = rear
        self.arr.blockSignals(True)
        self.arr.setCurrentIndex(1 if arrangement == "mtm" else 0)
        self.arr.setEnabled(two_way and sum(1 for k, _, _ in items if k.startswith("W")) == 2)
        self.arr.blockSignals(False)
        self.view_face.blockSignals(True)
        self.view_face.setVisible(rear is not None)
        if rear is None and self.face == "back":
            self.face = "front"
            self.view_face.setCurrentIndex(0)
        self.view_face.blockSignals(False)
        cur = self.snap.currentIndex()
        self.snap.blockSignals(True)
        self.snap.clear()
        steps = ([("Off", 0), ('1/8"', 0.0254 / 8), ('1/4"', 0.0254 / 4), ('1/2"', 0.0127)] if units == "in"
                 else [("Off", 0), ("1 mm", 0.001), ("5 mm", 0.005), ("10 mm", 0.01)])
        for name, val in steps:
            self.snap.addItem(name, val)
        self.snap.setCurrentIndex(cur if 0 <= cur < len(steps) else 2)
        self.snap.blockSignals(False)
        ls = LENGTH[units][0]
        for sp in (self.sx, self.sy):
            sp.blockSignals(True); sp.setSuffix(f" {LENGTH[units][1]}"); sp.setSingleStep(0.125 if units == "in" else 1)
            sp.setRange(0, max(W, H) / ls); sp.blockSignals(False)
        self._draw()

    # ---------------------------------------------------------------- drawing
    def _shown_items(self):
        if self.face == "back":
            return [self.rear] if self.rear else []
        return self.items

    def _to_scene(self, x, y):
        sx = (self.W - x) if self.face == "back" else x     # the back panel seen from behind: mirrored
        return QPointF(sx * MM, -y * MM)

    def _from_scene(self, p):
        x = p.x() / MM
        return ((self.W - x) if self.face == "back" else x), -p.y() / MM

    def _draw(self):
        t_ = theme.current()
        self.scene.clear()
        self._holes = {}
        W, H, t = self.W, self.H, self.t
        outer = QGraphicsRectItem(0, -H * MM, W * MM, H * MM)
        outer.setBrush(QBrush(QColor("#5b5b62"))); outer.setPen(QPen(Qt.NoPen))
        self.scene.addItem(outer)
        inner = QGraphicsRectItem(t * MM, -(H - t) * MM, (W - 2 * t) * MM, (H - 2 * t) * MM)
        inner.setBrush(QBrush(QColor(t_.panel).darker(115)))
        inner.setPen(QPen(QColor(t_.text_dim), 0.8, Qt.DashLine))
        self.scene.addItem(inner)
        cl = self.scene.addLine(W / 2 * MM, 0, W / 2 * MM, -H * MM, QPen(QColor(t_.text_dim), 0.6, Qt.DotLine))
        cl.setZValue(1)
        cap = QGraphicsSimpleTextItem("BACK (seen from behind)" if self.face == "back" else "FRONT")
        cap.setBrush(QBrush(QColor(t_.text_dim))); cap.setPos(0, -H * MM - 4)
        cap.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        cap.setTransform(QTransform.fromTranslate(0, -cap.boundingRect().height()))
        self.scene.addItem(cap)
        self._snap_on_move = False
        for key, r, label in self._shown_items():
            h = _Hole(self, key, r, label)
            h.setPos(self._to_scene(*self.pos.get(key, [W / 2, H / 2])))
            self.scene.addItem(h)
            self._holes[key] = h
        self._snap_on_move = True
        self.scene.setSceneRect(QRectF(-20, -H * MM - 26, W * MM + 40, H * MM + 46))
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)
        self._check()

    def _set_face(self, i):
        self.face = "back" if i == 1 else "front"
        self._draw()

    # ---------------------------------------------------------------- snapping + checks
    def _snap(self, item, value):
        x, y = self._from_scene(value)
        step = self.snap.currentData() or 0
        if step:
            x, y = round(x / step) * step, round(y / step) * step
        if abs(x - self.W / 2) < 0.006:          # magnetic centre line
            x = self.W / 2
        r = item.r
        x = float(np.clip(x, r, self.W - r))
        y = float(np.clip(y, r, self.H - r))
        return self._to_scene(x, y)

    def _moved(self, item):
        self.pos[item.key] = list(self._from_scene(item.pos()))
        if item is self._sel:
            self._show_sel()
        self._check()

    def _problems(self):
        out, bad = [], set()
        t = self.t
        shown = self._shown_items()
        for key, r, label in shown:
            x, y = self.pos[key]
            if x - r < t + EDGE - 1e-6 or x + r > self.W - t - EDGE + 1e-6 or \
                    y - r < t + EDGE - 1e-6 or y + r > self.H - t - EDGE + 1e-6:
                out.append(f"{label} is too close to an edge.")
                bad.add(key)
        for i in range(len(shown)):
            for j in range(i + 1, len(shown)):
                (ka, ra, la), (kb, rb, lb) = shown[i], shown[j]
                d = float(np.hypot(self.pos[ka][0] - self.pos[kb][0], self.pos[ka][1] - self.pos[kb][1]))
                if d < ra + rb + GAP - 1e-6:
                    out.append(f"{la} and {lb} are too close ({max(d - ra - rb, 0) * 1000:.0f} mm of wood).")
                    bad |= {ka, kb}
        return out, bad

    def _check(self):
        t_ = theme.current()
        probs, bad = self._problems()
        for key, h in self._holes.items():
            col = QColor(t_.error) if key in bad else (QColor(theme.BRAND_RED) if key.startswith(("W", "T"))
                                                        else QColor("#9a9aa2"))
            h.setBrush(QBrush(col.darker(140)))
            h.setPen(QPen(col, 2.0))
        self.msg.setText(("  ·  ".join(probs)) if probs else
                         "Drag to place. Holes snap to the grid and to the centre line; red means too close.")

    # ---------------------------------------------------------------- selection + typed values
    def _selection(self):
        sel = [i for i in self.scene.selectedItems() if isinstance(i, _Hole)]
        self._sel = sel[0] if sel else None
        for sp in (self.sx, self.sy):
            sp.setEnabled(self._sel is not None)
        self._show_sel()

    def _show_sel(self):
        if self._sel is None:
            self.sel_label.setText("Drag a driver or the port")
            return
        ls = LENGTH[self.units][0]
        x, y = self.pos[self._sel.key]
        self.sel_label.setText(f"{self._sel.label}:")
        for sp, v in ((self.sx, x), (self.sy, y)):
            sp.blockSignals(True); sp.setValue(v / ls); sp.blockSignals(False)

    def _typed(self, *_):
        if self._sel is None:
            return
        ls = LENGTH[self.units][0]
        self.pos[self._sel.key] = [self.sx.value() * ls, self.sy.value() * ls]
        self._snap_on_move = False
        self._sel.setPos(self._to_scene(*self.pos[self._sel.key]))
        self._snap_on_move = True
        self._commit()

    # ---------------------------------------------------------------- tools
    def _front_keys(self):
        return [k for k, _, _ in self.items]

    def _rows(self):
        from speakersim.geometry.wizard_design import layout_rows
        return layout_rows([tuple(it) for it in self.items])

    def _centre(self):
        if self.face == "front" and any(len(rw) > 1 for rw in self._rows()):
            for rw in self._rows():         # a grid: centre each row as a whole, keeping its spacing
                mid = np.mean([self.pos[k][0] for k, _, _ in rw])
                for k, _, _ in rw:
                    self.pos[k][0] += self.W / 2 - mid
            self._draw(); self._commit()
            return
        for k in (self._front_keys() if self.face == "front" else ([self.rear[0]] if self.rear else [])):
            self.pos[k][0] = self.W / 2
        self._draw(); self._commit()

    def _space(self):
        if self.face != "front" or len(self.items) < 2:
            return
        if any(len(rw) > 1 for rw in self._rows()):     # a grid (big subwoofer): the default rows, evenly spread
            from speakersim.geometry.wizard_design import default_positions
            new = default_positions([tuple(it) for it in self.items], self.W, self.H, self.t)
            for k, xy in new.items():
                self.pos[k] = list(xy)
            self._draw(); self._commit()
            return
        order = sorted(self.items, key=lambda it: -self.pos[it[0]][1])
        lo, hi = self.t + EDGE, self.H - self.t - EDGE
        diam = sum(2 * r for _, r, _ in order)
        gap = max(GAP, (hi - lo - diam) / (len(order) + 1))
        margin = max(0.0, (hi - lo - diam - gap * (len(order) - 1)) / 2)
        y = hi - margin
        for k, r, _ in order:
            y -= r
            self.pos[k][1] = y
            y -= r + gap
        self._draw(); self._commit()

    def _mirror(self):
        keys = self._front_keys() if self.face == "front" else ([self.rear[0]] if self.rear else [])
        for k in keys:
            self.pos[k][0] = self.W - self.pos[k][0]
        self._draw(); self._commit()

    def _commit(self):
        self.layoutChanged.emit({k: [float(v[0]), float(v[1])] for k, v in self.pos.items()})
