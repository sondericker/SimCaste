"""New-design wizard: a visual, novice-friendly path from "what am I building" to a ready project.

Steps: 1 Type (the starting enclosure) · 2 Drivers (the element list: drivers, radiators, ports, each with its role,
panel and loading device; the crossover between the ways) · 3 Enclosure (box size, placement by dragging in 3D,
port lengths, radiator tunings, midrange chambers, damping; live prediction) · 4 Review
"""
from __future__ import annotations

import copy
import logging
import os
from types import SimpleNamespace

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QListWidget, QMessageBox, QPushButton, QScrollArea, QSlider, QSplitter,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout,
                               QWidget)

from speakersim.drivers import DriverLibrary
from speakersim.geometry import wizard, wizard_design as wd, wizard_elements as we
from speakersim.geometry import box_locks as bl
from speakersim.project import DriverInstance, EnclosureSpec, Project

from .. import theme
from ..theme.icons import icon
from ..analysis import plotkit as pk
from ..explain import tag
from ..units import LENGTH, fmt_hz, fmt_len, fmt_vol, plural, vol_unit
from .element_dialog import ElementDialog, driver_name
from .sketch import EXAMPLES, SectionView

log = logging.getLogger("speakersim.app.wizard")

TYPE_TEXT = {
    "sealed": ("Sealed enclosure",
               "An air-tight box. The trapped air acts like a spring that controls the cone.",
               "Tight, accurate bass · small enclosures · easiest to build",
               "Less deep bass per liter; needs more power down low"),
    "ported": ("Ported enclosure (bass reflex)",
               "A tuned port reuses the sound from the back of the cone to boost the deep bass.",
               "More output and deeper bass from a moderate-size enclosure",
               "Bigger enclosure; needs a high-pass filter below tuning; port noise if the port is too small"),
    "passive": ("Passive radiator",
                "A sealed box with a second, motorless cone. It is tuned by its mass, like a port with no air.",
                "Deep bass from a small box · no port noise · no port to fit",
                "Radiators add cost; the response falls fast below tuning"),
    "tl": ("Quarter-wave / transmission line",
           "A long folded channel behind the driver. Its quarter-wave resonance reinforces the bass.",
           "Deep, well-damped bass with low port noise · tower designs",
           "Large and complex to build; needs careful damping"),
    "bandpass4": ("4th-order bandpass enclosure",
                  "The driver sits between a sealed and a ported chamber; only the port radiates.",
                  "Very high output in a narrow bass band (subwoofers)",
                  "Everything above the band is filtered out; harder to get flat"),
    "paraflex": ("Para-flex (two quarter-wave lines)",
                 "The cone's front feeds a short line, its back a long folded line; both share one mouth.",
                 "Very high output over two tuned bands · deep bass from a compact sub",
                 "Complex to build; response ripple that wants DSP equalization"),
}
STEPS = ["Type", "Drivers", "Enclosure", "Review"]
ROLE_TEXT = {"woofer": "Woofer", "mid": "Midrange", "tweeter": "Tweeter", "radiator": "Radiator", "port": "Port"}
TRACE_ORDER = (4, 5, 6, 7, 3, 1)      # series colours for the element curves: bright, away from the pink total
DEFAULT_WOOFER = "generic-12-woofer"


def _scroll(w):
    """Wrap a wizard page so small screens scroll instead of cutting it off."""
    from PySide6.QtWidgets import QScrollArea
    sa = QScrollArea(); sa.setWidgetResizable(True); sa.setFrameShape(QScrollArea.NoFrame)
    sa.setWidget(w)
    return sa


def _h(text, obj="h2"):
    lab = QLabel(text)
    lab.setObjectName(obj)
    lab.setWordWrap(True)
    return lab


def _dim(text):
    lab = QLabel(text)
    lab.setObjectName("dim")
    lab.setWordWrap(True)
    return lab


CUSTOM_PROP = "Custom (your width / height / depth)"


class ValueSlider(QWidget):
    """Slider + spin box; log or linear; displays in `scale` units (value_si / scale)."""
    valueChanged = Signal(float)

    def __init__(self, lo, hi, value, suffix="", scale=1.0, log=True, decimals=1):
        super().__init__()
        self.lo, self.hi, self.scale, self.log = lo, hi, scale, log
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(0, 1000)
        self.spin = QDoubleSpinBox(); self.spin.setDecimals(decimals); self.spin.setSuffix(suffix)
        self.spin.setRange(lo / scale, hi / scale); self.spin.setKeyboardTracking(False); self.spin.setFixedWidth(110)
        h.addWidget(self.slider, 1); h.addWidget(self.spin)
        # while dragging only the number follows; the design updates when the slider is let go
        self.slider.setTracking(False)
        self.slider.sliderMoved.connect(self._show_drag)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self.set_value(value)

    def _pos(self, v):
        v = min(max(v, self.lo), self.hi)
        x = (np.log(v / self.lo) / np.log(self.hi / self.lo)) if self.log else (v - self.lo) / (self.hi - self.lo)
        return int(round(1000 * x))

    def _val(self, pos):
        x = pos / 1000
        return self.lo * (self.hi / self.lo) ** x if self.log else self.lo + x * (self.hi - self.lo)

    def set_value(self, v, emit=False):
        if v < self.lo or v > self.hi:      # a value from elsewhere (the box's real size): widen, never clamp
            self.lo, self.hi = min(self.lo, v), max(self.hi, v)
            self.spin.blockSignals(True); self.spin.setRange(self.lo / self.scale, self.hi / self.scale)
            self.spin.blockSignals(False)
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.slider.setValue(self._pos(v))
        self.spin.setValue(v / self.scale)
        for w in (self.slider, self.spin):
            w.blockSignals(False)
        if emit:
            self.valueChanged.emit(v)

    def set_range(self, lo, hi):
        """Limit the slider to [lo, hi] (what is reachable); the value moves inside it without a signal."""
        lo, hi = float(lo), float(max(hi, lo * 1.001 if lo > 0 else lo + 1e-6))
        v = min(max(self.value(), lo), hi)
        self.lo, self.hi = lo, hi
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.spin.setRange(lo / self.scale, hi / self.scale)
        self.spin.setValue(v / self.scale)
        self.slider.setValue(self._pos(v))
        for w in (self.slider, self.spin):
            w.blockSignals(False)

    def value(self):
        return self.spin.value() * self.scale

    def _show_drag(self, pos):
        self.spin.blockSignals(True); self.spin.setValue(self._val(pos) / self.scale); self.spin.blockSignals(False)

    def _from_slider(self, pos):
        v = self._val(pos)
        self.spin.blockSignals(True); self.spin.setValue(v / self.scale); self.spin.blockSignals(False)
        self.valueChanged.emit(v)

    def _from_spin(self, x):
        self.slider.blockSignals(True); self.slider.setValue(self._pos(x * self.scale)); self.slider.blockSignals(False)
        self.valueChanged.emit(x * self.scale)


class TypeCard(QPushButton):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.setCheckable(True)
        self.setObjectName("typecard")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(220, 290)
        title, desc, best, trade = TYPE_TEXT[kind]
        v = QVBoxLayout(self); v.setContentsMargins(14, 12, 14, 12); v.setSpacing(6)
        sk = SectionView(EXAMPLES[kind], compact=True); sk.setFixedHeight(170)
        v.addWidget(sk)
        v.addSpacing(6)
        t = QLabel(title); t.setFont(theme.display_font(13)); t.setWordWrap(True)
        d = _dim(desc)
        b = QLabel(f'<span style="color:{theme.current().ok}">●</span> {best}'); b.setWordWrap(True)
        c = QLabel(f'<span style="color:{theme.current().warn}">●</span> {trade}'); c.setWordWrap(True)
        for w in (t, d, b, c):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(w)
        v.addStretch(1)
        sk.setAttribute(Qt.WA_TransparentForMouseEvents)
        from ..explain import tag
        tag(self, f"type:{kind}")

    # A QPushButton sizes itself from its own (empty) text, not from the layout inside it, so the card got only
    # its minimum height and the wrapped text was squeezed up over the drawing. Report the layout's needs instead.
    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return max(self.minimumHeight(), self.layout().totalHeightForWidth(width))

    def sizeHint(self):
        s = self.layout().totalSizeHint()
        return QSize(max(s.width(), self.minimumWidth()), self.heightForWidth(max(s.width(), self.minimumWidth())))

    def minimumSizeHint(self):
        return QSize(self.minimumWidth(), self.heightForWidth(self.width() if self.width() > 0 else 300))


class _ModelSketch(QWidget):
    """Drawing for the 'own model' card: a wireframe box with a pink import arrow."""

    def paintEvent(self, _e):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPainter, QPen, QPolygonF
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        s = min(w, h) * 0.34
        s *= 0.85
        cx, cy = w / 2 + s * 0.2, h / 2 - 4
        dx, dy = s * 0.55, -s * 0.38                     # depth direction of the oblique view
        front = [QPointF(cx - s / 2, cy - s * 0.75), QPointF(cx + s / 2, cy - s * 0.75),
                 QPointF(cx + s / 2, cy + s * 0.75), QPointF(cx - s / 2, cy + s * 0.75)]
        back = [QPointF(q.x() + dx, q.y() + dy) for q in front]
        pen = QPen(QColor(theme.current().edge)); pen.setWidthF(5); p.setPen(pen)
        p.drawPolygon(QPolygonF(back))
        for a, b in zip(front, back):
            p.drawLine(a, b)
        pen.setColor(QColor("#5c5c66")); p.setPen(pen)
        p.drawPolygon(QPolygonF(front))
        pink = QColor(theme.BRAND_RED)
        p.setPen(Qt.NoPen); p.setBrush(pink)
        p.drawEllipse(QPointF(cx, cy - s * 0.2), s * 0.22, s * 0.22)
        p.drawEllipse(QPointF(cx, cy + s * 0.38), s * 0.12, s * 0.12)
        pen = QPen(pink); pen.setWidthF(4); pen.setStyle(Qt.DashLine); p.setPen(pen)
        x0 = cx - s * 1.45
        p.drawLine(QPointF(x0, cy), QPointF(cx - s * 0.65, cy))
        p.setPen(Qt.NoPen)
        tip = cx - s * 0.6
        p.drawPolygon(QPolygonF([QPointF(tip, cy), QPointF(tip - 14, cy - 8), QPointF(tip - 14, cy + 8)]))
        p.setPen(QColor(theme.current().text_dim))
        f = theme.display_font(11); p.setFont(f)
        from PySide6.QtCore import QRectF
        p.drawText(QRectF(0, h - 26, w, 24), Qt.AlignHCenter | Qt.AlignVCenter, "STL  ·  STEP")
        p.end()


class OwnModelCard(QPushButton):
    """Sixth card on the type page: start from a model drawn in CAD or SketchUp."""

    def __init__(self):
        super().__init__()
        self.setObjectName("typecard")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(220, 290)
        v = QVBoxLayout(self); v.setContentsMargins(14, 12, 14, 12); v.setSpacing(6)
        sk = _ModelSketch(); sk.setFixedHeight(170); v.addWidget(sk)
        v.addSpacing(6)
        t = QLabel("Your own model (STL / STEP)"); t.setFont(theme.display_font(13)); t.setWordWrap(True)
        d = _dim("Drew the box yourself in SketchUp, Fusion, Onshape or similar? Bring it in and place the "
                 "drivers on it in 3D.")
        b = QLabel(f'<span style="color:{theme.current().ok}">●</span> Any shape: folded horns, lines, '
                   'multi-chamber designs'); b.setWordWrap(True)
        c = QLabel(f'<span style="color:{theme.current().warn}">●</span> STL files are checked and repaired '
                   'automatically'); c.setWordWrap(True)
        for w in (sk, t, d, b, c):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            if w is not sk:
                v.addWidget(w)
        v.addStretch(1)
        from ..explain import tag
        tag(self, "wiz:own_model")

    hasHeightForWidth = TypeCard.hasHeightForWidth
    heightForWidth = TypeCard.heightForWidth
    sizeHint = TypeCard.sizeHint
    minimumSizeHint = TypeCard.minimumSizeHint



def _layout_widgets(item):
    """The widgets held by a layout item, nested layouts included."""
    if item is None:
        return []
    if item.widget() is not None:
        return [item.widget()]
    lay = item.layout()
    return [w for i in range(lay.count()) for w in _layout_widgets(lay.itemAt(i))] if lay is not None else []


def _clear_form(f: QFormLayout):
    """Empty a form. The old widgets go away once control is back in the event loop, never at once (as
    QFormLayout.removeRow does): a form is often rebuilt from a signal of one of its own widgets, and Qt still uses
    that widget after the signal. Deleting a drop-down while its list handled the click crashed the app."""
    while f.rowCount():
        row = f.takeRow(0)
        for w in _layout_widgets(row.labelItem) + _layout_widgets(row.fieldItem):
            for x in [w, *w.findChildren(QWidget)]:
                x.blockSignals(True)           # losing the focus must not send a last edit
            w.hide()
            w.deleteLater()


def _hz_spin(val, lo=20.0, hi=20000.0):
    from ..freqspin import FreqSpin
    return FreqSpin(lo, hi, float(val))


def _db_spin(val):
    sp = QDoubleSpinBox(); sp.setDecimals(1); sp.setSuffix(" dB"); sp.setRange(-30.0, 12.0); sp.setValue(float(val))
    sp.setKeyboardTracking(False); sp.setSingleStep(0.5)
    return sp


class DesignWizard(QDialog):
    def __init__(self, units="in", parent=None, edit=None, start=None):
        """edit: an existing Project to change (same pages, box type locked, 'Apply changes' at the end);
        start: the page to open on in edit mode ("driver", "tune", "material" or "shape")."""
        super().__init__(parent)
        self.editing = edit
        self.edit_result = None
        self.setWindowTitle("Edit design" if edit is not None else "New design wizard")
        theme.fit_to_screen(self, 1340, 880)
        self.units = units
        self.lib = DriverLibrary()
        self.kind = "ported"
        self.c = None
        self.params = self.info = None
        self.insts = []
        self.pred = None
        self.rec_pred = None
        self.before = None
        self._wsig = None          # woofer model / count the box values were recommended for
        self._box_set = False      # the user set the box (volume, sides, tunings): a woofer swap keeps it
        self._pf_moved = None      # the para-flex side the user just moved (held for the next solve)
        self._esig = None          # element set the reference curve was made for
        self._cam = None
        self.project = None
        t = theme.current()
        self.setStyleSheet(f"""
            QPushButton#typecard {{ background: {t.panel}; border: 1px solid {t.border}; border-radius: 10px;
                                    text-align: left; }}
            QPushButton#typecard:hover {{ border-color: {t.text_dim}; }}
            QPushButton#typecard:checked {{ border: 2px solid {t.accent}; background: {t.raised}; }}
            QListWidget#steps {{ background: transparent; border: none; font-size: 11pt; }}
            QListWidget#steps::item {{ padding: 10px 8px; border-left: 3px solid transparent; color: {t.text_dim}; }}
            QListWidget#steps::item:selected {{ background: {t.raised}; color: {t.text};
                                               border-left: 3px solid {t.accent}; }}
        """)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        side = QFrame(); side.setFixedWidth(210)
        side.setStyleSheet(f"background: {t.bg}; border-right: 1px solid {t.border};")
        sv = QVBoxLayout(side); sv.setContentsMargins(14, 18, 10, 18)
        eb = QLabel("EDIT DESIGN" if edit is not None else "NEW DESIGN"); eb.setObjectName("eyebrow"); sv.addWidget(eb)
        self.steps = QListWidget(); self.steps.setObjectName("steps")
        for i, s in enumerate(STEPS):
            self.steps.addItem(f"  {i + 1}   {s}")
        self.steps.setCurrentRow(0)
        self.steps.currentRowChanged.connect(self._goto)
        sv.addWidget(self.steps, 1)
        sv.addWidget(_dim("Every step shows a live prediction. You can change anything later in the project."))
        root.addWidget(side)
        right = QVBoxLayout(); right.setContentsMargins(24, 18, 24, 16)
        self.pages = QStackedWidget()
        right.addWidget(self.pages, 1)
        nav = QHBoxLayout()
        self.b_back = QPushButton("Back"); self.b_back.clicked.connect(lambda: self._goto(self.pages.currentIndex() - 1))
        self.b_next = QPushButton("Next"); self.b_next.setObjectName("primary")
        self.b_next.clicked.connect(self._next)
        self.b_cancel = QPushButton("Cancel"); self.b_cancel.clicked.connect(self.reject)
        for b in (self.b_back, self.b_cancel):
            b.setAutoDefault(False)
        self.b_next.setDefault(True)
        self.b_next.setMinimumWidth(self.b_next.fontMetrics().horizontalAdvance("Create design") + 48)
        nav.addWidget(self.b_cancel); nav.addStretch(1); nav.addWidget(self.b_back); nav.addWidget(self.b_next)
        self.setProperty("eli5", "panel:wizard")
        for b in (self.b_back, self.b_next, self.b_cancel):
            tag(b, "panel:wizard")
        right.addLayout(nav)
        root.addLayout(right, 1)
        self._build_type_page()
        self._build_driver_page()
        self._build_enclosure_page()
        self._build_review_page()
        self._debounce = QTimer(self); self._debounce.setSingleShot(True); self._debounce.setInterval(300)
        self._debounce.timeout.connect(self._refresh_enclosure)
        self._dpre = QTimer(self); self._dpre.setSingleShot(True); self._dpre.setInterval(250)
        self._dpre.timeout.connect(self._refresh_driver_preview)
        if self.editing is not None:
            QTimer.singleShot(0, lambda: self._load_for_edit(start))
        self._goto(0)

    # ================================================================ navigation
    def keyPressEvent(self, ev):
        # Enter in a number or text field commits that value (as in the Properties panel); it must not also press
        # Next, which stepped on to Review after a couple of edits
        from PySide6.QtWidgets import QAbstractSpinBox, QLineEdit
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and isinstance(self.focusWidget(), (QAbstractSpinBox, QLineEdit)):
            ev.accept()
            return
        super().keyPressEvent(ev)

    def _goto(self, i):
        """Show step i. Preparing a step must never leave the wizard stuck: if it fails, the step still opens and
        says what went wrong."""
        try:
            self._goto_impl(i)
        except Exception as e:  # noqa: BLE001
            import traceback
            log.error("wizard step %s: %s", i, traceback.format_exc())
            i = max(1 if self.editing is not None else 0, min(i, len(STEPS) - 1))
            self.pages.setCurrentIndex(i)
            self.steps.blockSignals(True); self.steps.setCurrentRow(i); self.steps.blockSignals(False)
            self.b_back.setEnabled(i > (1 if self.editing is not None else 0))
            QMessageBox.warning(self, "Design wizard", f"This step could not be prepared: {e}. The details are in "
                                "the log. Change the design on an earlier step, or Cancel to keep the current one.")

    def _goto_impl(self, i):
        i = max(0, min(i, len(STEPS) - 1))
        if self.editing is not None and i == 0:
            i = 1
        self.b_next.setEnabled(True)
        if i >= 1:
            self._ensure_design()
        if i >= 2 and not we.ways(self.c):
            QMessageBox.information(self, "Design wizard", "Add at least one driver (woofer, midrange or tweeter) "
                                    "with Add driver… first.")
            i = 1
        if i == 1:
            self._enter_drivers()
        if i == 2:
            self._enter_enclosure()
        if i == 3:
            self._enter_review()
        self.pages.setCurrentIndex(i)
        self.steps.blockSignals(True); self.steps.setCurrentRow(i); self.steps.blockSignals(False)
        self.b_back.setEnabled(i > (1 if self.editing is not None else 0))
        last = "Apply changes" if self.editing is not None else "Create design"
        self.b_next.setText(last if i == len(STEPS) - 1 else "Next")

    def _next(self):
        i = self.pages.currentIndex()
        if i == len(STEPS) - 1:
            self._create()
        else:
            self._goto(i + 1)

    # ================================================================ 1 type
    def _build_type_page(self):
        w = QWidget(); v = QVBoxLayout(w)
        v.addWidget(_h("What kind of enclosure are you building?", "h1"))
        v.addWidget(_dim("Pick a starting point. On the next step you add or remove drivers, radiators and ports; "
                         "sealed, ported and passive-radiator boxes become whatever their parts make them."))
        v.addSpacing(18)
        g = QGridLayout(); g.setSpacing(14)
        self.type_group = QButtonGroup(self)
        for i, k in enumerate(TYPE_TEXT):
            card = TypeCard(k)
            card.clicked.connect(lambda _=False, k=k: self._pick_type(k))
            self.type_group.addButton(card)
            g.addWidget(card, i // 3, i % 3)
            if k == self.kind:
                card.setChecked(True)
        if getattr(self, "editing", None) is None:
            own = OwnModelCard()
            own.clicked.connect(self._own_model)
            n = len(TYPE_TEXT)
            g.addWidget(own, n // 3, n % 3)
        v.addLayout(g)
        v.addSpacing(16)
        pub = QHBoxLayout()
        b_pub = QPushButton("Start from a published design…"); b_pub.setAutoDefault(False)
        b_pub.clicked.connect(self._published)
        pub.addWidget(b_pub)
        pub.addWidget(_dim("Manufacturer-recommended enclosures and published kits (B&C, Eighteen Sound, Dayton "
                           "Audio, SB Acoustics), with their sources."), 1)
        v.addLayout(pub)
        tag(b_pub, "wiz:published")
        v.addStretch(1)
        self.pages.addWidget(_scroll(w))

    def _own_model(self):
        self.wants_import = True
        self.reject()

    def _published(self):
        """Load a published design: type, drivers, volume and tuning as published; continue on the Enclosure step."""
        from speakersim.project import published as pb
        from .published_dialog import PublishedDialog
        dlg = PublishedDialog(self.lib, self)
        if not dlg.exec() or dlg.chosen is None:
            return
        d = dlg.chosen
        self.kind = d.kind
        for b in self.type_group.buttons():
            b.setChecked(getattr(b, "kind", None) == d.kind)
        c = pb.choice_for(d, self.lib)
        if d.tweeter_id and wd.supports_multi(c.kind):
            c.tweeter_id = d.tweeter_id
        self.c = we.from_legacy(c, self.lib)
        we.recommend_crossover(self.c, self.lib)
        self._wsig = self._woofer_sig()
        self._box_set = False
        self.name.setText(d.title)
        self._published_note = d
        self._goto(2)

    def _pick_type(self, k):
        if k != self.kind:
            self.kind = k
            self.c = None

    def _ensure_design(self):
        if self.c is None or we.base_kind(self.c) != self.kind:
            try:
                drv = self.lib.get(DEFAULT_WOOFER)
            except KeyError:
                drv = self.lib.get(next(r["id"] for r in self.lib.records() if r.get("kind") == "woofer"))
            self.c = we.template(self.kind, drv, self.lib)
            we.recommend_crossover(self.c, self.lib)
            self._wsig = self._woofer_sig()
            self._esig = None
            self._box_set = False

    # ================================================================ 2 drivers
    def _build_driver_page(self):
        w = QWidget(); h = QHBoxLayout(w)
        left = QVBoxLayout()
        self.driver_title = _h("Drivers, radiators and ports", "h1")
        left.addWidget(self.driver_title)
        self.el_table = QTableWidget(0, 4)
        self.el_table.setHorizontalHeaderLabels(["Role", "Model / size", "Panel", "In front of it"])
        self.el_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.el_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.el_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.el_table.verticalHeader().setVisible(False)
        self.el_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.el_table.itemSelectionChanged.connect(self._sel_changed)
        self.el_table.cellDoubleClicked.connect(lambda *_: self._edit_el())
        tag(self.el_table, "wiz:elements")
        left.addWidget(self.el_table, 1)
        row = QHBoxLayout()
        self.b_add = QPushButton("Add driver…"); self.b_add.setObjectName("primary")
        self.b_addp = QPushButton("Add port…")
        self.b_addr = QPushButton("Add radiator…")
        self.b_addr.setToolTip("A passive radiator tunes the box like a port")
        self.b_edit = QPushButton("Edit…")
        self.b_dup = QPushButton("Duplicate")
        self.b_del = QPushButton("Remove")
        for b, fn, k in ((self.b_add, self._add_driver, "wiz:add_driver"), (self.b_addp, self._add_port, "wiz:add_port"),
                         (self.b_addr, self._add_radiator, "wiz:add_radiator"),
                         (self.b_edit, self._edit_el, "wiz:elements"), (self.b_dup, self._dup_el, "wiz:elements"),
                         (self.b_del, self._del_el, "wiz:elements")):
            b.setAutoDefault(False); b.clicked.connect(fn); tag(b, k)
            row.addWidget(b)
        row.addStretch(1)
        left.addLayout(row)
        self.el_note = _dim("")
        left.addWidget(self.el_note)
        h.addLayout(left, 3)
        rv = QVBoxLayout()
        rv.addWidget(_h("Crossover"))
        self.xo_card = QFrame(); self.xo_card.setObjectName("card")
        self.xo_form = QFormLayout(self.xo_card); self.xo_form.setContentsMargins(14, 10, 14, 10)
        self.xo_form.setHorizontalSpacing(12); self.xo_form.setVerticalSpacing(8)
        tag(self.xo_card, "wiz:ways")
        rv.addWidget(self.xo_card)
        rv.addSpacing(6)
        rv.addWidget(_dim("Predicted response, every way through its filter (in the auto-sized box)"))
        self.p_drv = pk.freq_plot(None, "SPL", "dB")
        self.p_drv.setMinimumHeight(240)
        tag(self.p_drv, "graph:spl")
        rv.addWidget(self.p_drv, 1)
        self.drv_traces = self._trace_strip()
        rv.addWidget(self.drv_traces)
        h.addLayout(rv, 2)
        self.pages.addWidget(w)

    def _enter_drivers(self):
        self._fill_elements()
        self._build_xo_controls()
        self._dpre.start()

    def _fill_elements(self):
        c = self.c
        names = we.labels(c)
        cur = self._selected_uid()
        tb = self.el_table
        tb.blockSignals(True)
        tb.setRowCount(0)
        from ..devices.loading_dialog import summary
        u = self.units
        for e in c.elements:
            r = tb.rowCount(); tb.insertRow(r)
            if e["role"] == "port":
                model = (f"Round, {fmt_len(e['diameter'], u)}" if e.get("shape", "round") == "round"
                         else f"Slot, {fmt_len(e['slot_w'], u)} × {fmt_len(e['slot_h'], u)}")
                front = "—"
            else:
                try:
                    model = driver_name(self.lib.get(e["driver_id"]))
                    from ..panels.driver_library import nominal_size_mm
                    rec = next((r for r in self.lib.records() if r.get("id") == e["driver_id"]), {})
                    mm = nominal_size_mm(rec)
                    if mm:
                        model += f" · {mm / 25.4:.1f} in" if u == "in" else f" · {mm:.0f} mm"
                except KeyError:
                    model = f"{e['driver_id']} (not in the library)"
                front = "—" if e["role"] == "radiator" else summary(SimpleNamespace(
                    horn=e.get("horn"), cover=e.get("cover"), device=e.get("device")))
            plays = names[e["uid"]] + ("  (fixed)" if e.get("locked") else "")
            for col, txt in enumerate((plays, model, wd.FACE_NAMES[e["face"]], front)):
                it = QTableWidgetItem(txt)
                it.setData(Qt.UserRole, e["uid"])
                if col == 0 and e.get("locked"):
                    it.setToolTip("Part of the enclosure type")
                tb.setItem(r, col, it)
        tb.blockSignals(False)
        tb.resizeColumnsToContents()
        tb.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for r in range(tb.rowCount()):
            if tb.item(r, 0).data(Qt.UserRole) == cur:
                tb.selectRow(r)
        ws = we.ways(c)
        bk = we.base_kind(c)
        if bk in we.LINE_KINDS:
            note = (f"A {TYPE_TEXT[bk][0].lower()} keeps its own driver; add midranges and tweeters on any panel "
                    "(they get their own space, clear of the line).")
        elif not ws:
            note = "Add at least one driver."
        else:
            note = (f"{len(ws)}-way speaker: " + " · ".join(we.ROLE_NAMES[r].lower() for r in ws) + ". The box on "
                    "the next step is sized to hold everything; drag the parts there to place them.")
        pr = we.radiator_area_note(we.radiator_area_ratio(c, self.lib))
        self.el_note.setText(note + (f"<br>{pr}" if pr else ""))
        self.b_addp.setVisible(bk not in we.LINE_KINDS)
        self.b_addr.setVisible(bk not in we.LINE_KINDS)
        self._sel_changed()

    def _selected_uid(self):
        rows = self.el_table.selectionModel().selectedRows() if self.el_table.selectionModel() else []
        return self.el_table.item(rows[0].row(), 0).data(Qt.UserRole) if rows else None

    def _el(self, uid):
        return next((e for e in self.c.elements if e["uid"] == uid), None)

    def _sel_changed(self):
        e = self._el(self._selected_uid()) if self.c is not None else None
        self.b_edit.setEnabled(e is not None)
        self.b_dup.setEnabled(e is not None and not e.get("locked"))
        self.b_del.setEnabled(e is not None and not e.get("locked"))

    def _woofer_sig(self):
        w = we.of_role(self.c, "woofer")
        return (w[0]["driver_id"] if w else None, len(w))

    def _rebox(self):
        """The woofers changed (model or count): the box values follow the recommendation for them. Another
        model in a box the user already has (editing a project, or a box they sized) keeps that box; it only
        grows where the new driver doesn't fit."""
        c = self.c
        sig = self._woofer_sig()
        if sig == self._wsig:
            return False
        old, self._wsig = self._wsig, sig
        bk = we.base_kind(c)
        if (old is not None and old[0] and sig[0] and old[1] == sig[1]
                and (self.before is not None or c.fixed_dims or self._box_set)
                and we.keep_box(c, old[0], self.lib)):
            return True
        if sig[0] is None:                   # no woofer: the box only as big as the drivers need
            c.volume, c.fixed_dims = 0.002, False
            return True
        r = wd.recommended(bk, self.lib.get(sig[0]))
        k = sig[1] if bk in wd.MULTI_KINDS else 1
        c.volume = r.volume * k
        c.fb = r.fb
        c.fixed_dims = False
        c.pf_locks, c.pf_free_dims = ["fb", "f_htr"], []
        c.proportions, c.prop_preset = r.proportions, None
        for f_ in ("line_length", "line_area_ratio", "rear_volume", "front_volume", "f_htr", "line_loss", "power_w"):
            setattr(c, f_, getattr(r, f_))
        if bk == "bandpass4":
            wd.fit_port(r, self.lib.get(sig[0]))
            for e in we.of_role(c, "port"):
                if e.get("locked"):
                    e["diameter"] = float(r.port_diameter)
        return True

    def _elements_changed(self, ways_before):
        woofer_changed = self._rebox()
        we.sync(self.c, self.lib)
        if we.ways(self.c) != ways_before:
            we.recommend_crossover(self.c, self.lib)
            self._match_levels(quiet=True, polarity=True)
        elif woofer_changed and len(we.ways(self.c)) > 1:
            self._match_levels(quiet=True)  # another woofer, another sensitivity: the other ways follow it
        self._fill_elements()
        self._build_xo_controls()
        self._dpre.start()

    def _add_driver(self):
        self._open_element("driver", None)

    def _add_port(self):
        self._open_element("port", None)

    def _add_radiator(self):
        self._open_element("radiator", None)

    def _edit_el(self):
        e = self._el(self._selected_uid())
        if e is not None:
            self._open_element({"port": "port", "radiator": "radiator"}.get(e["role"], "driver"), e)

    def _open_element(self, mode, e):
        dlg = ElementDialog(self.lib, self.c, self.units, self, mode=mode, element=e)
        if not dlg.exec():
            return
        self.lib = dlg.lib
        before = we.ways(self.c)
        new = dlg.result_elements()
        if e is None:
            self.c.elements += new
        else:
            i = self.c.elements.index(e)
            if new[0]["face"] != e["face"]:
                new[0]["pos"] = None
            self.c.elements[i] = new[0]
        self._elements_changed(before)

    def _dup_el(self):
        e = self._el(self._selected_uid())
        if e is None or e.get("locked"):
            return
        before = we.ways(self.c)
        n = copy.deepcopy(e)
        n["uid"], n["pos"] = we._uid(), None
        self.c.elements.insert(self.c.elements.index(e) + 1, n)
        self._elements_changed(before)

    def _del_el(self):
        e = self._el(self._selected_uid())
        if e is None or e.get("locked"):
            return
        before = we.ways(self.c)
        self.c.elements.remove(e)
        self._elements_changed(before)

    # ---------------------------------------------------------------- crossover
    def _build_xo_controls(self):
        f = self.xo_form
        _clear_form(f)
        c = self.c
        ws = we.ways(c)
        if not ws:
            f.addRow(_dim("No drivers yet."))
            return
        f.addRow(QLabel(f"<b>{len(ws)}-way</b>: " + " → ".join(we.ROLE_NAMES[r].lower() for r in ws)))
        xt = QComboBox()
        for k, name in wd.XO_NAMES.items():
            xt.addItem(name, k)
        xt.setCurrentIndex(max(xt.findData(c.xo_type), 0))
        xt.currentIndexChanged.connect(lambda i, w=xt: self._xo_set("xo_type", w.itemData(i)))
        tag(xt, "wiz:xo_type")
        if len(ws) > 1 or ws[0] != "woofer":
            f.addRow("Filter", xt)
        if ws[0] != "woofer":
            hp = _hz_spin(c.top_hp, 40, 20000)
            hp.valueChanged.connect(lambda v: self._xo_set("top_hp", v))
            f.addRow(f"{we.ROLE_NAMES[ws[0]]} high-pass", hp)
            tag(hp, "wiz:xo_freq")
        pts = we.xo_points(c)
        for i, (lo, hi) in enumerate(zip(ws[:-1], ws[1:])):
            sp = _hz_spin(pts[i], 40, 20000)
            sp.valueChanged.connect(lambda v, k=("xo_freq", "xo_freq2")[i]: self._xo_set(k, v))
            f.addRow(f"{we.ROLE_NAMES[lo]} → {we.ROLE_NAMES[hi].lower()}", sp)
            tag(sp, "wiz:xo_freq")
        for r in ws[1:]:
            key_l, key_p = ("mid_level_db", "mid_polarity") if r == "mid" else ("tweeter_level_db", "tweeter_polarity")
            row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
            lv = _db_spin(getattr(c, key_l))
            lv.valueChanged.connect(lambda v, k=key_l: self._xo_set(k, v))
            inv = QCheckBox("Invert"); inv.setChecked(getattr(c, key_p) < 0)
            inv.toggled.connect(lambda on, k=key_p: self._xo_set(k, -1 if on else 1))
            hl.addWidget(lv, 1); hl.addWidget(inv)
            f.addRow(f"{we.ROLE_NAMES[r]} level", row)
            tag(lv, "wiz:tweeter_level_db"); tag(inv, "wiz:tweeter_polarity")
        nw = len(we.of_role(c, "woofer"))
        if nw >= 2:
            opts = [("parallel", f"Parallel (impedance ÷ {nw})"), ("series", f"Series (impedance × {nw})")]
            if nw >= 4 and nw % 2 == 0:
                opts.append(("series_parallel", "Series-parallel"))
            if c.woofer_wiring not in [k for k, _ in opts]:
                c.woofer_wiring = "parallel"
            wir = QComboBox(); wir.addItems([t_ for _, t_ in opts])
            wir.setCurrentIndex([k for k, _ in opts].index(c.woofer_wiring))
            wir.currentIndexChanged.connect(lambda i, o=opts: self._xo_set("woofer_wiring", o[i][0]))
            f.addRow("Woofer wiring", wir)
            tag(wir, "wiz:woofer_wiring")
        if len(ws) > 1 or ws[0] != "woofer":
            row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
            b1 = QPushButton("Suggest crossover"); b1.setAutoDefault(False)
            b1.clicked.connect(self._suggest_xo)
            hl.addWidget(b1)
            if len(ws) > 1:
                b2 = QPushButton("Match levels"); b2.setAutoDefault(False)
                b2.clicked.connect(lambda: self._match_levels())
                hl.addWidget(b2)
                tag(b2, "wiz:tweeter_level_db")
            tag(b1, "wiz:xo_freq")
            hl.addStretch(1)
            f.addRow(row)

    def _xo_set(self, key, value):
        setattr(self.c, key, value)
        self._dpre.start()
        if self.pages.currentIndex() == 2:
            self._debounce.start()

    def _suggest_xo(self):
        we.recommend_crossover(self.c, self.lib)
        self._match_levels(quiet=True, polarity=True)
        self._build_xo_controls()
        self._dpre.start()

    def _match_levels(self, quiet=False, polarity=False):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)       # a waveguide's gain is solved once (~1-2 s)
        try:
            we.match_levels(self.c, self.lib, self.info)
            if polarity:                  # a new crossover: the polarity that keeps the sum smooth through it
                we.pick_polarity(self.c, self.lib, self.info)
        finally:
            QGuiApplication.restoreOverrideCursor()
        if not quiet:
            self._build_xo_controls()
            self._dpre.start()

    def _refresh_driver_preview(self):
        if self.c is None or not we.ways(self.c):
            self.p_drv.getPlotItem().clear()
            return
        try:
            p, _i, info = we.build(self.c, self.lib)
            fr = wizard.frame(p)
            pr = we.predict(self.c, self.lib, {**info, "outer_w": fr["outer"][0], "inner_w": p["inner"][0]})
        except Exception as e:  # noqa: BLE001
            log.info("driver preview: %s", e)
            return
        self._plot_bands(self.p_drv, pr, strip=self.drv_traces)

    # ---- one curve per driver, port and radiator, each with a check box under the graph
    def _trace_strip(self):
        w = QWidget()
        g = QGridLayout(w); g.setContentsMargins(4, 2, 4, 0); g.setHorizontalSpacing(14); g.setVerticalSpacing(2)
        w._keys = None
        return w

    @staticmethod
    def _trace_color(i):
        return pk.series_color(TRACE_ORDER[i % len(TRACE_ORDER)])

    def _trace_uids(self, pr):
        els = pr.get("spl_elements") or {}
        return [e["uid"] for e in self.c.elements if e["uid"] in els]

    def _fill_strip(self, strip, uids):
        names = we.labels(self.c)
        keys = tuple((u, names.get(u, "")) for u in uids) + (tuple(sorted(self._hidden_traces)),)
        if strip._keys == keys:
            return
        strip._keys = keys
        g = strip.layout()
        while g.count():
            it = g.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        items = [("total", "Total", theme.BRAND_RED)] + [(u, names.get(u, "?"), self._trace_color(i))
                                                         for i, u in enumerate(uids)]
        for k, (key, name, col) in enumerate(items):
            cb = QCheckBox(name)
            cb.setChecked(key not in self._hidden_traces)
            cb.setStyleSheet(f"QCheckBox {{ color: {col}; font-weight: 600; }}")
            cb.setToolTip("Show or hide this curve")
            cb.toggled.connect(lambda on, key=key: self._toggle_trace(key, on))
            g.addWidget(cb, k // 5, k % 5)
        strip.setVisible(len(uids) > 1)

    def _toggle_trace(self, key, on):
        (self._hidden_traces.discard if on else self._hidden_traces.add)(key)
        for args in list(self._last_bands.values()):
            self._plot_bands(*args[:4], strip=args[4])

    def _plot_bands(self, plot, pr, ref=None, ref_name=None, strip=None):
        t = theme.current()
        if not hasattr(self, "_hidden_traces"):
            self._hidden_traces, self._last_bands = set(), {}
        self._last_bands[id(plot)] = (plot, pr, ref, ref_name, strip)
        f = pr["f"]
        pi = plot.getPlotItem()
        pi.clear()
        if ref is not None:
            rs = np.interp(np.log(f), np.log(ref["f"]), ref["spl"], left=np.nan, right=np.nan)
            plot.plot(f, rs, pen=pk.pen(color=t.text_dim, width=1.4, style="dash"), name=ref_name, connect="finite")
        uids = self._trace_uids(pr)
        if strip is not None:
            self._fill_strip(strip, uids)
        if len(uids) > 1:
            names = we.labels(self.c)
            for i, uid in enumerate(uids):
                if uid in self._hidden_traces:
                    continue
                e = self._el(uid)
                vent = e is not None and e["role"] in ("port", "radiator")
                # with a tick-box strip under the graph the curves are named there; an in-plot legend would
                # only cover them (it keeps the reference curve, which has no box)
                plot.plot(f, pr["spl_elements"][uid], name=None if strip is not None else names.get(uid, ""),
                          pen=pk.pen(color=self._trace_color(i), width=1.9, style="dash" if vent else None))
        br = QColor(theme.BRAND_RED)
        if "total" not in self._hidden_traces:
            plot.plot(f, pr["spl"], pen=pk.pen(0, 2.6), name=None if strip is not None else "Total",
                      fillLevel=float(np.nanmin(pr["spl"])) - 30, brush=pg.mkBrush(br.red(), br.green(), br.blue(), 22))
        if pr.get("f3"):
            plot.addItem(pg.InfiniteLine(np.log10(pr["f3"]), 90, pen=pg.mkPen(t.text_dim, style=Qt.DotLine),
                                         label=f"F3 {fmt_hz(pr['f3'])}",
                                         labelOpts={"color": t.text, "position": 0.92, "fill": pg.mkBrush(0, 0, 0, 55)}))
        plot.setYRange(pr["ref"] - 30, max(pr["ref"] + 8, float(np.nanmax(pr["spl"])) + 3))
        pi.setXRange(np.log10(10 if pr.get("n_woofers") else 100), np.log10(20000), padding=0)

    # ================================================================ 3 enclosure
    def _build_enclosure_page(self):
        w = QWidget(); h = QHBoxLayout(w)
        left = QVBoxLayout()
        left.addWidget(_h("Enclosure", "h1"))
        self.enc_hint = _dim("Drag drivers and ports on the 3D model to place them. The box always holds "
                             "everything: it can grow, never shrink below what fits.")
        left.addWidget(self.enc_hint)
        self.enc_tabs = QTabWidget()
        self.f_box, self.f_tune, self.f_place = QFormLayout(), QFormLayout(), QFormLayout()
        for f_, name, k in ((self.f_box, "Box", "wiz:dims"), (self.f_tune, "Tuning", "wiz:port_length"),
                            (self.f_place, "Placement", "wiz:placement")):
            pg_ = QWidget(); f_.setParent(None); pg_.setLayout(f_)
            f_.setHorizontalSpacing(12); f_.setVerticalSpacing(8)
            self.enc_tabs.addTab(pg_, name)
            tag(pg_, k)
        self.enc_tabs.addTab(self._build_damping_tab(), "Damping")
        left.addWidget(self.enc_tabs)
        self.b_reset = QPushButton("Reset the box to the recommendation"); self.b_reset.setAutoDefault(False)
        self.b_reset.clicked.connect(self._reset_box)
        tag(self.b_reset, "wiz:reset")
        left.addWidget(self.b_reset)
        self.b_undo_edit = QPushButton("Back to the design as it was"); self.b_undo_edit.setAutoDefault(False)
        self.b_undo_edit.clicked.connect(self._restore_before)
        self.b_undo_edit.setVisible(False)
        left.addWidget(self.b_undo_edit)
        left.addWidget(_h("Checks"))
        self.checks = QLabel(""); self.checks.setWordWrap(True); self.checks.setTextFormat(Qt.RichText)
        left.addWidget(self.checks)
        self.dims = QLabel(""); self.dims.setTextFormat(Qt.RichText); self.dims.setWordWrap(True)
        left.addWidget(self.dims)
        left.addStretch(1)
        lw = QWidget(); lw.setLayout(left)
        lsa = QScrollArea(); lsa.setWidgetResizable(True); lsa.setFrameShape(QScrollArea.NoFrame)
        lsa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lsa.setWidget(lw); lsa.setMaximumWidth(500); lsa.setMinimumWidth(400)
        h.addWidget(lsa)
        rv = QVBoxLayout()
        self.big_numbers = QLabel(""); self.big_numbers.setTextFormat(Qt.RichText)
        rv.addWidget(self.big_numbers)
        views = QSplitter(Qt.Vertical)
        from pyvistaqt import QtInteractor
        box3d = QWidget(); b3 = QVBoxLayout(box3d); b3.setContentsMargins(0, 0, 0, 0)
        b3.addWidget(_dim("3D · drag a driver or port to move it on its panel · drag elsewhere to orbit"))
        self.view3d = QtInteractor(box3d, auto_update=False)
        from ..nokeys import no_keys
        no_keys(self.view3d)  # no hidden VTK keys
        self.view3d.set_background(theme.current().view_bottom, top=theme.current().view_top)
        from ..viewport.lighting import studio_lighting
        studio_lighting(self.view3d)
        b3.addWidget(self.view3d.interactor, 1)
        tag(box3d, "wiz:drag")
        from .drag3d import Drag3D
        self.drag = Drag3D(self.view3d)
        self.drag.dropped.connect(self._dropped)
        views.addWidget(box3d)
        self.tune_tabs = QTabWidget()
        self.p_spl = pk.freq_plot(None, "SPL", "dB")
        self.p_x = pk.freq_plot(None, "Cone excursion (peak)", "mm")
        self.p_v = pk.freq_plot(None, "Air speed (peak)", "m/s")
        self.p_z = pk.freq_plot(None, "|Z|", "Ω")
        self.section = SectionView()
        spl_box = QWidget(); sv = QVBoxLayout(spl_box); sv.setContentsMargins(0, 0, 0, 0)
        sv.addWidget(self.p_spl, 1)
        self.spl_traces = self._trace_strip()
        sv.addWidget(self.spl_traces)
        tag(self.p_spl, "graph:spl")
        for wdg, n, k in ((spl_box, "Response", "graph:spl"), (self.p_x, "Cone excursion", "graph:x"),
                          (self.p_v, "Port air velocity", "graph:port_v"), (self.p_z, "Impedance", "graph:z"),
                          (self.section, "Side cut", "wiz:preview")):
            self.tune_tabs.addTab(wdg, n)
            tag(wdg, k)
        views.addWidget(self.tune_tabs)
        views.setSizes([430, 330])
        rv.addWidget(views, 1)
        h.addLayout(rv, 1)
        self.pages.addWidget(w)

    def _build_damping_tab(self):
        from speakersim.materials import damping as D
        w = QWidget(); form = QFormLayout(w); form.setHorizontalSpacing(12); form.setVerticalSpacing(10)
        ls = LENGTH[self.units][0]
        self.wall = ValueSlider(0.009, 0.05, 0.019, f" {LENGTH[self.units][1]}", ls, log=False, decimals=2)
        self.wall.valueChanged.connect(lambda val: self._set("wall", val))
        form.addRow("Wall thickness", self.wall)
        tag(self.wall, "wiz:wall")
        self.m_walls = QComboBox()
        for k, (txt, _b) in D.WALLS.items():
            self.m_walls.addItem(txt, k)
        form.addRow("Panels", self.m_walls)
        tag(self.m_walls, "wiz:wall")
        self.m_lining = QComboBox()
        for k, (txt, _m, _d) in D.LININGS.items():
            self.m_lining.addItem(txt, k)
        form.addRow("Wall lining", self.m_lining)
        self.m_fill = QComboBox()
        for k, (txt, rho) in D.FILLS.items():
            self.m_fill.addItem(txt if not rho else f"{txt} ({rho:.0f} kg/m³ polyester)", k)
        form.addRow("Stuffing", self.m_fill)
        self.m_extent = QComboBox()
        for val, txt in D.EXTENTS.items():
            self.m_extent.addItem(txt, val)
        self.m_extent_label = QLabel("Stuffed part")
        form.addRow(self.m_extent_label, self.m_extent)
        for cb in (self.m_walls, self.m_lining, self.m_fill, self.m_extent):
            cb.currentIndexChanged.connect(self._material_changed)
        self.m_note = QLabel(""); self.m_note.setWordWrap(True); self.m_note.setTextFormat(Qt.RichText)
        self.m_note.setObjectName("dim")
        form.addRow(self.m_note)
        self.damping = dict(D.DEFAULT)
        if self.editing is not None:
            self.damping.update(getattr(self.editing.sweep, "damping", None) or {})
        return w

    def _enter_material(self):
        if self.c is not None and abs(self.wall.value() - self.c.wall) > 1e-6:
            self.wall.set_value(self.c.wall)
        lines = we.base_kind(self.c) in ("tl", "paraflex")
        for cb, key in ((self.m_walls, "walls"), (self.m_lining, "lining"), (self.m_fill, "fill"),
                        (self.m_extent, "fill_extent")):
            i = cb.findData(self.damping.get(key))
            cb.blockSignals(True); cb.setCurrentIndex(max(i, 0)); cb.blockSignals(False)
        self.m_extent.setVisible(lines); self.m_extent_label.setVisible(lines)
        self._material_changed()

    def _material_changed(self, *_):
        from speakersim.materials import damping as D
        t = theme.current()
        self.damping.update(walls=self.m_walls.currentData(), lining=self.m_lining.currentData(),
                            fill=self.m_fill.currentData(), fill_extent=float(self.m_extent.currentData() or 0.5))
        if self.c is not None and we.base_kind(self.c) == "tl":
            self.c.line_loss = {"none": 0.015, "loose": 0.015, "medium": 0.03, "tight": 0.06}[self.damping["fill"]]
        rho = D.FILLS[self.damping["fill"]][1]
        msg = ["The 3D simulation includes all of this: panel losses, a sound-absorbing lining on the inside walls "
               "and the stuffing as a porous fill in the air. Midrange chambers are stuffed too."]
        if rho:
            msg.append(f"{rho:.0f} kg/m³ is about {rho * 0.001 * 28.3:.2f} lb per cubic foot of box.")
        if self.c is not None and self.c.kind in ("ported", "bandpass4") and self.damping["fill"] == "tight":
            msg.append(f"<span style='color:{t.warn}'>Tight stuffing in a ported box also damps the port "
                       "resonance and lowers the bass output: loose or medium is usual.</span>")
        self.m_note.setText(" ".join(msg))

    def _elements_sig(self):
        return tuple((e["uid"], e["role"], e.get("driver_id"), e["face"]) for e in self.c.elements)

    def _enter_enclosure(self):
        self._enter_material()
        sig = self._elements_sig()
        if self.before is not None:
            self.rec_pred, self._ref_name = self.before["pred"], "Before this edit"
        else:
            self.rec_pred, self._ref_name = None, None
        self._esig = sig
        self._cam = None
        self._build_enclosure_controls()
        self._refresh_enclosure()

    # ---------------------------------------------------------------- controls
    def _build_enclosure_controls(self):
        self._build_box_controls()
        self._build_tune_controls()
        self._build_place_controls()

    def _slider(self, form, key, label, lo, hi, val, suffix, scale, tip, log_=True, dec=1, setter=None):
        sl = ValueSlider(lo, hi, val, suffix, scale, log=log_, decimals=dec)
        lab = QLabel(label); lab.setToolTip(tip); sl.setToolTip(tip)
        form.addRow(lab, sl)
        tag(sl, f"wiz:{key}"); tag(lab, f"wiz:{key}")
        sl.valueChanged.connect(setter or (lambda v, k=key: self._set(k, v)))
        return sl

    def _dim_rows(self, f):
        """Width / height / depth (outside), each with a lock (wiz:box_locks)."""
        ls, lu = LENGTH[self.units][0], LENGTH[self.units][1]
        for key, label in (("w", "Width"), ("h", "Height"), ("d", "Depth")):
            sl = ValueSlider(0.08, 2.5, 0.3, f" {lu}", ls, decimals=2 if self.units == "in" else 1)
            sl.setProperty("pf_key", key)
            sl.valueChanged.connect(lambda _v, k=key: self._dims_changed(k))
            self._pf_row(f, label, sl, key, "Outside dimension", "wiz:dims")
            self.dim_ctl[key] = sl

    def _lock_slider(self, f, key, label, lo, hi, val, suffix, scale, tip, log_=True, dec=1):
        sl = ValueSlider(lo, hi, val, suffix, scale, log=log_, decimals=dec)
        sl.setProperty("pf_key", key)
        sl.valueChanged.connect(self._lock_moved)
        self._pf_row(f, label, sl, key, tip, f"wiz:{key}")
        self.ctl[key] = sl
        return sl

    def _lock_moved(self, v, key=None):
        """A lockable box value moved: with locks set, the locked values stay and the others follow."""
        key = key or self.sender().property("pf_key")
        c = self.c
        if c is None:
            return
        self._box_set = True
        if key == "fb" or bl.active(c) or key in ("w", "h", "d"):
            try:
                bl.solve(c, self.lib, key, v)
            except Exception as e:  # noqa: BLE001
                log.info("box locks: %s", e)
            self._debounce.start()
        else:
            self._set(key, v)

    def _volume_moved(self, v):
        if bl.active(self.c):
            self._lock_moved(v, "volume")
        else:
            self._set("volume", v)

    def _build_box_controls(self):
        f = self.f_box
        _clear_form(f)
        c, u = self.c, self.units
        ls, lu = LENGTH[u][0], LENGTH[u][1]
        bk = we.base_kind(c)
        self.ctl = {}
        self.dim_ctl = {}
        self.vol_note = None
        if bk in wd.MULTI_KINDS:
            vs, vl, vd = vol_unit(u)
            sl = ValueSlider(max(c.volume / 8, 2e-5), max(c.volume * 10, 8.0), c.volume, f" {vl}", vs, decimals=vd)
            sl.setProperty("pf_key", "volume")
            sl.valueChanged.connect(self._volume_moved)
            self._pf_row(f, "Net volume", sl, "volume", "Air inside the box", "wiz:volume")
            self.ctl["volume"] = sl
            # the box grows to hold its parts: say so under the volume asked for (the header shows the built one)
            self.vol_note = QLabel(""); self.vol_note.setObjectName("dim"); self.vol_note.setWordWrap(True)
            self.vol_note.setVisible(False)
            f.addRow("", self.vol_note)
            self._dim_rows(f)
            prop = QComboBox(); prop.addItems(list(wd.PROPORTIONS))
            self.prop_box = prop
            prop.addItem(CUSTOM_PROP)
            prop.setToolTip("Named: one side moves the others. Custom: each stays")
            # Custom unless a named shape was picked: each side is set on its own
            prop.setCurrentText(c.prop_preset if getattr(c, "prop_preset", None) in wd.PROPORTIONS else CUSTOM_PROP)
            prop.currentTextChanged.connect(self._prop_changed)
            f.addRow("Proportions", prop)
            tag(prop, "wiz:proportions")
            if we.of_role(c, "port") or we.of_role(c, "radiator"):
                sl = ValueSlider(10, 200, c.fb, " Hz", 1)
                sl.setProperty("pf_key", "fb")
                sl.valueChanged.connect(self._lock_moved)
                self._pf_row(f, "Box tuning", sl, "fb", "Ports and radiators tune to this", "wiz:fb",
                             lock_tip="Locked: the ports retune as the box changes")
                self.ctl["fb"] = sl
        if bk == "tl":
            self._dim_rows(f)
            self._lock_slider(f, "line_length", "Line length", 0.4, 10.0, c.line_length, f" {lu}", ls,
                              "Along the folds")
            self._lock_slider(f, "line_area_ratio", "Line area", 0.5, 3.0, c.line_area_ratio, " × cone", 1,
                              "Line width vs cone area", log_=False, dec=2)
        if bk == "bandpass4":
            vs, vl, vd = vol_unit(u)
            self._dim_rows(f)
            self._lock_slider(f, "rear_volume", "Rear chamber", max(c.rear_volume / 8, 0.002),
                              max(c.rear_volume * 10, 0.6), c.rear_volume, f" {vl}", vs, "Sealed chamber volume",
                              dec=vd)
            self._lock_slider(f, "front_volume", "Front chamber", max(c.front_volume / 8, 0.002),
                              max(c.front_volume * 10, 0.6), c.front_volume, f" {vl}", vs, "Ported chamber volume",
                              dec=vd)
            self._slider(f, "fb", "Tuning", 20, 200, c.fb, " Hz", 1, "Port tuning frequency")
        if bk == "paraflex":
            # five values, each with a lock: locked ones stay, the others follow (wiz:pf_size)
            for key, label in (("w", "Width"), ("h", "Height"), ("d", "Depth")):
                sl = ValueSlider(0.08, 2.5, 0.3, f" {lu}", ls, decimals=2 if u == "in" else 1)
                sl.setProperty("pf_key", key)
                sl.valueChanged.connect(self._pf_dim_moved)
                self._pf_row(f, label, sl, key, "Outside dimension", "wiz:pf_size")
                self.dim_ctl[key] = sl
            for key, label, lo, hi, val, tip, dec in (
                    ("fb", "Low tuning", 12, 200, c.fb, "Long line (LTR) tuning", 1),
                    ("f_htr", "High tuning", 30, 600, c.f_htr, "Short line (HTR) tuning", 0)):
                sl = ValueSlider(lo, hi, val, " Hz", 1, decimals=dec)
                sl.setProperty("pf_key", key)
                sl.valueChanged.connect(self._pf_tuning_moved)
                self._pf_row(f, label, sl, key, tip, f"wiz:{key}")
                self.ctl[key] = sl
            self._slider(f, "line_area_ratio", "Line area", 0.8, 3.0, c.line_area_ratio, " × cone", 1,
                         "Line width vs cone area", log_=False, dec=2)
        if bk in ("tl", "paraflex"):
            folds = QComboBox(); folds.addItems(["Automatic"] + [str(i) for i in range(0, 7)])
            folds.setCurrentIndex(0 if c.folds is None else int(c.folds) + 1)
            folds.currentIndexChanged.connect(lambda i: self._set("folds", None if i == 0 else i - 1))
            f.addRow("Line folds", folds); tag(folds, "wiz:folds")
            cav = QComboBox()
            cav.addItems(["None", "Against the 3rd harmonic", "Against the 5th harmonic", "Against the 3rd and 5th"])
            cav.setCurrentIndex({(): 0, (3,): 1, (5,): 2, (3, 5): 3}.get(tuple(c.cavities or ()), 0))
            cav.currentIndexChanged.connect(lambda i: self._set("cavities", [[], [3], [5], [3, 5]][i]))
            f.addRow("Band-stop cavity", cav); tag(cav, "wiz:cavity")
        if bk == "paraflex":
            pf = QComboBox(); pf.addItems(["Horizontal shelves (classic)", "Vertical serpentine"])
            pf.setCurrentIndex(("horizontal", "vertical").index(c.pf_fold))
            pf.currentIndexChanged.connect(lambda i: self._set("pf_fold", ("horizontal", "vertical")[i]))
            f.addRow("Long-line folding", pf); tag(pf, "wiz:pf_fold")
            po = QComboBox(); po.addItems(["Driver fires down · mouth at the bottom", "Driver fires up · mouth at the top"])
            po.setCurrentIndex(("down", "up").index(c.pf_orientation))
            po.currentIndexChanged.connect(lambda i: self._set("pf_orientation", ("down", "up")[i]))
            f.addRow("Orientation", po); tag(po, "wiz:pf_orientation")
        self._slider(f, "power_w", "Amplifier power", 1, 5000, c.power_w, " W", 1,
                     "Continuous amplifier power into the rated impedance", dec=0)

    def _build_tune_controls(self):
        f = self.f_tune
        _clear_form(f)
        c, u = self.c, self.units
        ls, lu = LENGTH[u][0], LENGTH[u][1]
        names = we.labels(c)
        self.port_ctl = {}
        self.rad_ctl = {}
        bk = we.base_kind(c)
        any_ = False
        for e in we.of_role(c, "port"):
            any_ = True
            f.addRow(QLabel(f"<b>{names[e['uid']]}</b> · {wd.FACE_NAMES[e['face']].lower()}"))
            if e.get("shape", "round") == "round":
                self._slider(f, "port_diameter", "Diameter", 0.015, 0.4, e["diameter"], f" {lu}", ls, "Inside diameter",
                             dec=2, setter=lambda v, e=e: self._el_set(e, "diameter", v))
            else:
                self._slider(f, "slot_height", "Slot width", 0.01, 1.5, e["slot_w"], f" {lu}", ls, "Opening width",
                             dec=2, setter=lambda v, e=e: self._el_set(e, "slot_w", v))
                self._slider(f, "slot_height", "Slot height", 0.005, 0.5, e["slot_h"], f" {lu}", ls, "Opening height",
                             dec=2, setter=lambda v, e=e: self._el_set(e, "slot_h", v))
            row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
            auto = QCheckBox("Tuned"); auto.setChecked(e.get("length") is None)
            auto.setToolTip("Length set by the box tuning")
            ln = ValueSlider(0.02, 1.5, e.get("length") or 0.15, f" {lu}", ls, decimals=2)
            ln.setEnabled(e.get("length") is not None)
            auto.toggled.connect(lambda on, e=e, ln=ln: self._port_auto(e, on, ln))
            ln.valueChanged.connect(lambda v, e=e: self._el_set(e, "length", v))
            hl.addWidget(auto); hl.addWidget(ln, 1)
            lab = QLabel("Length"); f.addRow(lab, row)
            tag(auto, "wiz:port_length"); tag(lab, "wiz:port_length"); tag(ln, "wiz:port_length")
            if e.get("locked") and bk == "bandpass4":
                auto.setEnabled(False); ln.setEnabled(False)
            self.port_ctl[e["uid"]] = (auto, ln)
        for e in we.of_role(c, "radiator"):
            any_ = True
            f.addRow(QLabel(f"<b>{names[e['uid']]}</b> · {wd.FACE_NAMES[e['face']].lower()}"))
            row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
            same = QCheckBox("Box tuning"); same.setChecked(e.get("fb") is None)
            same.setToolTip("Tune it like the box")
            sl = ValueSlider(10, 200, e.get("fb") or c.fb, " Hz", 1, decimals=1)
            sl.setEnabled(e.get("fb") is not None)
            same.toggled.connect(lambda on, e=e, sl=sl: self._rad_same(e, on, sl))
            sl.valueChanged.connect(lambda v, e=e: self._el_set(e, "fb", v))
            hl.addWidget(same); hl.addWidget(sl, 1)
            lab = QLabel("Tuning"); f.addRow(lab, row)
            mass = _dim("")
            f.addRow("", mass)
            for w_ in (same, sl, lab):
                tag(w_, "wiz:radiator_fb")
            self.rad_ctl[e["uid"]] = (same, sl, mass)
        for e in we.of_role(c, "mid"):
            any_ = True
            d = self.lib.get(e["driver_id"])
            f.addRow(QLabel(f"<b>{names[e['uid']]}</b> chamber"))
            if d.kind not in ("tweeter", "compression"):
                own = QCheckBox("Own sealed chamber")
                own.setChecked(we.has_chamber(e))
                own.setToolTip("Off: the mid opens into the main box")
                tag(own, "wiz:mid_chamber")
                f.addRow(own)
            else:
                own = None
            row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
            auto = QCheckBox("Automatic"); auto.setChecked(e.get("chamber") is None)
            auto.setToolTip("Sized for a Qtc of about 0.7")
            vol = we.mid_chamber_volume(e, d)
            vs, vl, vd = vol_unit(self.units)
            sl = ValueSlider(0.0003, 0.03, vol, f" {vl}", vs, decimals=vd + 1)
            sl.setEnabled(e.get("chamber") is not None)
            auto.toggled.connect(lambda on, e=e, sl=sl: self._mid_auto(e, on, sl))
            sl.valueChanged.connect(lambda v, e=e: self._el_set(e, "chamber", v))
            hl.addWidget(auto); hl.addWidget(sl, 1)
            lab = QLabel("Volume"); f.addRow(lab, row)
            if own is not None:
                def _own(on, e=e, w=(row, lab)):
                    e["own_chamber"] = bool(on)
                    for x in w:
                        x.setVisible(on)
                    self._debounce.start()
                own.toggled.connect(_own)
                for x in (row, lab):
                    x.setVisible(we.has_chamber(e))
            for w_ in (auto, sl, lab):
                tag(w_, "wiz:mid_chamber")
        if not any_:
            f.addRow(_dim("No ports, radiators or midrange chambers to tune. Add them on the Drivers step."))

    def _build_place_controls(self):
        f = self.f_place
        _clear_form(f)
        c, u = self.c, self.units
        s, lab, dec = LENGTH[u]
        names = we.labels(c)
        self.place_ctl = {}
        bk = we.base_kind(c)
        if bk in wd.MULTI_KINDS:
            arr = QComboBox(); arr.addItem("Tweeters on top", "tweeter_top"); arr.addItem("Woofer · tweeter · woofer (MTM)", "mtm")
            arr.setCurrentIndex(max(0, arr.findData(c.arrangement)))
            arr.currentIndexChanged.connect(lambda i, a=arr: self._arrangement(a.itemData(i)))
            f.addRow("Arrangement", arr)
            tag(arr, "wiz:layout")
        f.addRow(_dim("Across and up are measured on the outside of the panel from its left and bottom edges "
                      "(side panels: from the back; top and bottom: from the back)."))
        for e in c.elements:
            if e.get("locked") and bk in we.LINE_KINDS:
                continue
            f.addRow(QLabel(f"<b>{names[e['uid']]}</b>"))
            row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
            face = QComboBox()
            for f_ in wd.FACES:
                face.addItem(wd.FACE_NAMES[f_], f_)
            face.setCurrentIndex(max(0, face.findData(e["face"])))
            face.currentIndexChanged.connect(lambda i, e=e, w=face: self._face(e, w.itemData(i)))
            sx, sy = QDoubleSpinBox(), QDoubleSpinBox()
            for sp, tip in ((sx, "Across"), (sy, "Up")):
                sp.setDecimals(dec); sp.setRange(0, 5 / s); sp.setSuffix(f" {lab}"); sp.setKeyboardTracking(False)
                sp.setToolTip(tip); sp.setSingleStep(0.25 if u == "in" else 5)
                sp.valueChanged.connect(lambda _v, e=e: self._pos_typed(e))
            b = QPushButton("Auto"); b.setAutoDefault(False); b.setToolTip("Let the wizard place it")
            b.clicked.connect(lambda _=False, e=e: self._pos_auto(e))
            hl.addWidget(face); hl.addWidget(sx); hl.addWidget(sy); hl.addWidget(b)
            f.addRow(row)
            for w_ in (face, sx, sy, b):
                tag(w_, "wiz:placement")
            self.place_ctl[e["uid"]] = (sx, sy)
        rb = QPushButton("Place everything automatically"); rb.setAutoDefault(False)
        rb.clicked.connect(self._pos_all_auto)
        f.addRow(rb)
        tag(rb, "wiz:placement")

    # ---------------------------------------------------------------- control actions
    def _set(self, key, value):
        if self.c is None:
            return
        setattr(self.c, key, value)
        self._box_set = True
        if key == "volume":            # a new volume: the box scales again (keeping its proportions)
            self.c.fixed_dims = False
        self._debounce.start()

    def _el_set(self, e, key, value):
        e[key] = value
        self._debounce.start()

    def _port_auto(self, e, on, ln):
        ln.setEnabled(not on)
        e["length"] = None if on else ln.value()
        self._debounce.start()

    def _rad_same(self, e, on, sl):
        sl.setEnabled(not on)
        e["fb"] = None if on else sl.value()
        self._debounce.start()

    def _mid_auto(self, e, on, sl):
        sl.setEnabled(not on)
        e["chamber"] = None if on else sl.value()
        self._debounce.start()

    def _prop_changed(self, text):
        if text.startswith("Custom"):     # keep the box as it is now; from here each side is set on its own
            self.c.prop_preset = None
            if self.dim_ctl:
                try:
                    we.set_outer_dims(self.c, tuple(self.dim_ctl[k].value() for k in ("w", "h", "d")), self.lib)
                except Exception:  # noqa: BLE001
                    pass
            return
        self.c.proportions = text
        self.c.prop_preset = text
        self.c.fixed_dims = False
        self._debounce.start()

    def _pf_row(self, form, label, sl, key, tip, topic, lock_tip="Locked: the wizard keeps this value"):
        """A box value's slider row with its lock button (locked values stay, the others follow)."""
        lab = QLabel(label); lab.setToolTip(tip); sl.setToolTip(tip)
        lock = QToolButton(); lock.setCheckable(True); lock.setAutoRaise(True)
        lock.setProperty("pf_key", key)
        lock.setChecked(key in (self.c.pf_locks or []))
        lock.setToolTip(lock_tip)
        lock.setIconSize(QSize(18, 18))
        self._pf_lock_icon(lock)
        lock.toggled.connect(self._pf_lock_toggled)
        row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(4)
        h.addWidget(sl, 1); h.addWidget(lock)
        form.addRow(lab, row)
        for w_ in (lab, sl, lock):
            tag(w_, topic)
        tag(lock, "wiz:pf_size" if we.base_kind(self.c) == "paraflex" else "wiz:box_locks")

    def _pf_lock_icon(self, b):
        on = b.isChecked()
        b.setIcon(icon("lock" if on else "unlock", theme.BRAND_RED if on else theme.current().text_dim, 18))

    def _pf_lock_toggled(self, on):
        b = self.sender()
        key = b.property("pf_key")
        if we.base_kind(self.c) == "paraflex":
            self.c.pf_locks = [k for k in (self.c.pf_locks or []) if k != key] + ([key] if on else [])
        else:
            bl.set_lock(self.c, self.lib, key, on)
            if on and getattr(self, "prop_box", None) is not None and bl.active(self.c):
                try:                                    # locks and a named shape don't mix: from here, Custom
                    self.prop_box.blockSignals(True); self.prop_box.setCurrentText(CUSTOM_PROP)
                    self.prop_box.blockSignals(False)
                    self.c.prop_preset = None
                except RuntimeError:
                    pass
        self._pf_lock_icon(b)
        self._debounce.start()

    def _pf_dim_moved(self, v):
        """A para-flex side moved: it is held at this size for the next solve; unlocked sides follow."""
        key = self.sender().property("pf_key")
        c, t = self.c, self.c.wall
        if self.params and self.params.get("type") == "paraflex":
            inner = [float(x) for x in self.params["inner"]]
        else:
            inner = [max(self.dim_ctl[k].value() - 2 * t, 0.05) for k in ("w", "h", "d")]
        inner["whd".index(key)] = max(v - 2 * t, 0.05)
        c.proportions, c.fixed_dims = inner, True
        self._pf_moved = key
        self._debounce.start()

    def _pf_tuning_moved(self, v):
        self._set(self.sender().property("pf_key"), v)

    def _pf_prepare(self):
        """Before a para-flex solve: which sides are held (locked, or just moved) and which may scale."""
        c = self.c
        locks = set(c.pf_locks or [])
        moved, self._pf_moved = self._pf_moved, None
        held = {k for k in ("w", "h", "d") if k in locks} | ({moved} if moved else set())
        cur = self.params if self.params and self.params.get("type") == "paraflex" else None
        if moved is None:
            if not (c.fixed_dims or held):
                return                               # never sized: the tunings size the box
            if cur is not None:
                c.proportions = [float(x) for x in cur["inner"]]
            elif not (isinstance(c.proportions, (list, tuple)) and len(c.proportions) == 3):
                c.fixed_dims = False
                return
        c.fixed_dims = True
        c.pf_free_dims = [k for k in ("w", "h", "d") if k not in held]

    def _dims_changed(self, key="w"):
        """Custom: the side you set stays exactly, the others don't move. Named proportions: the other two follow
        so the shape keeps its proportions. Either way the box never goes below what holds every part."""
        keys = ("w", "h", "d")
        self._box_set = True
        if bl.active(self.c) or we.base_kind(self.c) not in wd.MULTI_KINDS:
            self._lock_moved(self.dim_ctl[key].value(), key)
            return
        outer = [self.dim_ctl[k].value() for k in keys]
        preset = getattr(self.c, "prop_preset", None)
        if preset in wd.PROPORTIONS:
            r = wd.PROPORTIONS[preset]
            i = keys.index(key)
            t = self.c.wall
            s = (outer[i] - 2 * t) / r[i]
            outer = [r[j] * s + 2 * t if j != i else outer[i] for j in range(3)]
        try:
            we.set_outer_dims(self.c, tuple(outer), self.lib)
        except Exception as e:  # noqa: BLE001
            self.checks.setText(f"<span style='color:{theme.current().error}'>{e}</span>")
            return
        self.c.prop_preset = preset if preset in wd.PROPORTIONS else None
        try:
            we.set_outer_dims(self.c, outer, self.lib)
        except Exception as e:  # noqa: BLE001
            self.checks.setText(f"<span style='color:{theme.current().error}'>{e}</span>")
            return
        if "volume" in self.ctl:
            self.ctl["volume"].set_value(self.c.volume)
        self._debounce.start()

    def _arrangement(self, a):
        self.c.arrangement = a
        for e in self.c.elements:
            if e["face"] == "front":
                e["pos"] = None
        self._refresh_enclosure()

    def _face(self, e, face):
        if face == e["face"]:
            return
        e["face"], e["pos"] = face, None
        self._build_tune_controls()
        self._refresh_enclosure()

    def _pos_typed(self, e):
        sx, sy = self.place_ctl[e["uid"]]
        s = LENGTH[self.units][0]
        e["pos"] = [sx.value() * s, sy.value() * s]
        self._debounce.start()

    def _pos_auto(self, e):
        e["pos"] = None
        self._refresh_enclosure()

    def _pos_all_auto(self):
        for e in self.c.elements:
            e["pos"] = None
        self._refresh_enclosure()

    def _dropped(self, uid, u, v):
        e = self._el(uid)
        if e is None:
            return
        e["pos"] = [u, v]
        self._refresh_enclosure()

    def _reset_box(self):
        self._wsig, self._box_set = None, False
        self._rebox()
        for e in self.c.elements:
            if e["role"] == "port":
                e["length"] = None
            if e["role"] == "radiator":
                e["fb"] = None
            if e["role"] == "mid":
                e["chamber"] = None
        self._build_enclosure_controls()
        self._refresh_enclosure()

    # ---------------------------------------------------------------- refresh
    def _refresh_enclosure(self):
        if self.c is None:
            return
        if we.base_kind(self.c) == "paraflex":
            self._pf_prepare()
        t = theme.current()
        try:
            self.params, self.insts, self.info = we.build(self.c, self.lib)
        except Exception as e:  # noqa: BLE001
            log.info("enclosure build: %s", e)
            self.checks.setText(f"<span style='color:{t.error}'>Could not size the enclosure: {e}</span>")
            return
        p, info = self.params, self.info
        fr = wizard.frame(p)
        self.info_pred = {**info, "outer_w": fr["outer"][0], "inner_w": p["inner"][0]}
        try:
            pr = we.predict(self.c, self.lib, self.info_pred)
        except Exception as e:  # noqa: BLE001
            self.checks.setText(f"<span style='color:{t.error}'>{e}</span>")
            return
        self.pred = pr
        self._update_graphs(pr)
        self._show_checks(we.checks(self.c, self.lib, pr, info))
        self._update_dims_text(p, info, fr)
        self._sync_controls(p, info, fr)
        self.section.set(p, self._main_radius(), self.units, self._sketch_drivers(self.insts))
        self._update_3d()

    def _main_radius(self):
        try:
            return self.lib.get(self.c.driver_id).piston_radius
        except Exception:  # noqa: BLE001
            return 0.1

    def _sync_controls(self, p, info, fr):
        """Show what the box really is: dimensions, tuned port lengths, radiator masses, positions."""
        vn = getattr(self, "vol_note", None)
        if vn is not None:
            nv = info.get("net_volume") or 0.0
            grew = nv > 1.05 * self.c.volume and not self.c.fixed_dims
            try:
                vn.setText(f"Built: {fmt_vol(nv, self.units)}, bigger to fit the parts (see Checks)" if grew else "")
                vn.setVisible(bool(grew))
            except RuntimeError:          # the form was rebuilt
                self.vol_note = None
        for k, v in zip(("w", "h", "d"), fr["outer"]):
            if k in getattr(self, "dim_ctl", {}):
                self.dim_ctl[k].set_value(v)
        if p.get("type") == "paraflex":
            # a sized box: the tuning sliders span what it can reach; unlocked tunings show what it gives
            rng = info.get("pf_range") if wd.pf_fixed_size(self.c) is not None else None
            if rng:
                self.c.proportions = [float(x) for x in p["inner"]]
            for key, got, full in (("fb", info.get("fb"), (12, 200)), ("f_htr", info.get("f_quarter"), (30, 600))):
                sl = getattr(self, "ctl", {}).get(key)
                if sl is None:
                    continue
                sl.set_range(*(rng[key] if rng else full))
                if rng and key not in (self.c.pf_locks or []) and got is not None and np.isfinite(got):
                    setattr(self.c, key, float(got))
                if not rng or key not in (self.c.pf_locks or []):
                    sl.set_value(getattr(self.c, key))
        if "volume" in getattr(self, "ctl", {}) and abs(self.ctl["volume"].value() - self.c.volume) > 1e-6:
            self.ctl["volume"].set_value(self.c.volume)
        bk = we.base_kind(self.c)
        got = {"line_length": info.get("line_length"), "line_area_ratio": self.c.line_area_ratio,
               "rear_volume": info.get("rear_volume"), "front_volume": info.get("front_volume")}
        if bk in wd.MULTI_KINDS and info.get("fb") is not None and np.isfinite(info["fb"]):
            got["fb"] = info["fb"]
        for k, v in got.items():
            sl = getattr(self, "ctl", {}).get(k)
            if sl is not None and v is not None and np.isfinite(v):
                try:
                    sl.set_value(float(v))
                except RuntimeError:
                    pass
        if bk in wd.MULTI_KINDS and bl.active(self.c):
            try:
                rng = bl.ranges(self.c, self.lib)
            except Exception:  # noqa: BLE001
                rng = {}
            for k, r in rng.items():
                sl = self.dim_ctl.get(k) if k in ("w", "h", "d") else getattr(self, "ctl", {}).get(k)
                if sl is not None and k not in bl.locks(self.c):
                    try:
                        sl.set_range(*r)
                    except RuntimeError:
                        pass
        elif bk in wd.MULTI_KINDS:
            for sl in self.dim_ctl.values():
                if sl.lo != 0.08 or sl.hi != 2.5:
                    try:
                        sl.set_range(min(0.08, sl.value()), max(2.5, sl.value()))
                    except RuntimeError:
                        pass
        L = dict(zip(info.get("port_uids", []), info.get("port_lengths", [])))
        for uid, (auto, ln) in getattr(self, "port_ctl", {}).items():
            if auto.isChecked() and uid in L and np.isfinite(L[uid]):
                ln.set_value(L[uid])
        for uid, (same, sl, mass) in getattr(self, "rad_ctl", {}).items():
            e = self._el(uid)
            if e is None:
                continue
            if same.isChecked():
                sl.set_value(self.c.fb)
            m = we.radiator_mass(self.c, e, self.lib, info.get("net_volume"))
            mass.setText(f"Adds {m * 1e3:.0f} g to the cone" if m >= 0 else "Too heavy for this tuning already")
        s = LENGTH[self.units][0]
        for uid, (sx, sy) in getattr(self, "place_ctl", {}).items():
            pos = info.get("positions", {}).get(uid)
            if pos is None:
                continue
            for sp, val in ((sx, pos[0]), (sy, pos[1])):
                sp.blockSignals(True); sp.setValue(val / s); sp.blockSignals(False)

    def _update_dims_text(self, p, info, fr):
        t = theme.current()
        u = self.units
        rows = [("Outside (W × H × D)", " × ".join(fmt_len(x, u) for x in fr["outer"])),
                ("Net volume", fmt_vol(info["net_volume"], u))]
        if info.get("fb") and np.isfinite(info.get("fb", np.nan)):
            rows.append(("Tuning", f"{info['fb']:.1f} Hz"))
        if p["type"] == "tl":
            rows += [("Line length", fmt_len(info["line_length"], u)), ("Quarter-wave", f"{info['f_quarter']:.0f} Hz")]
        elif p["type"] == "paraflex":
            rows += [("Long line", f"{fmt_len(info['ltr_length'], u)} · {info['fb']:.0f} Hz"),
                     ("Short line", f"{fmt_len(info['htr_length'], u)} · {info['f_quarter']:.0f} Hz")]
        for ch in info.get("chambers") or []:
            rows.append((ch["name"], fmt_vol(ch["volume"], u)))
        for cv in info.get("cavities") or []:
            rows.append((cv["label"], f"{cv['f']:.0f} Hz · {fmt_vol(cv['volume'], u)} pod"))
        self.dims.setText("<table cellspacing='4'>" + "".join(
            f"<tr><td style='color:{t.text_dim};padding-right:14px'>{a}</td><td><b>{b}</b></td></tr>" for a, b in rows)
            + "</table>")

    def _update_graphs(self, pr):
        t = theme.current()
        self._plot_bands(self.p_spl, pr, self.rec_pred, getattr(self, "_ref_name", None), strip=self.spl_traces)
        f = pr["f"]
        c = self.c
        self.p_x.getPlotItem().clear()
        self.p_x.plot(f, pr["x_mm"], pen=pk.pen(0, 2.4), name=f"At {c.power_w:.0f} W")
        woof = we.of_role(c, "woofer")
        if woof:
            d = self.lib.get(woof[0]["driver_id"])
            if d.Xmax:
                pk.add_xmax_line(self.p_x.getPlotItem(), d.Xmax * 1e3, f"Xmax {d.Xmax * 1e3:.1f} mm")
        if pr.get("pr_x_mm") is not None:
            self.p_x.plot(f, pr["pr_x_mm"], pen=pk.pen(color=theme.BRAND_HOVER, width=1.8, style="dash"),
                          name="Radiator")
        self.p_v.getPlotItem().clear()
        if pr.get("port_v") is not None:
            self.p_v.plot(f, pr["port_v"], pen=pk.pen(0, 2.4), name=f"At {c.power_w:.0f} W")
            pk.add_xmax_line(self.p_v.getPlotItem(), wd.PORT_NOISE, "noise onset ≈ 17 m/s")
        has_port = pr.get("port_v") is not None
        if not has_port and self.tune_tabs.currentIndex() == 2:      # no port: its graph goes, not just greys out
            self.tune_tabs.setCurrentIndex(0)
        self.tune_tabs.setTabVisible(2, has_port)
        self.p_z.getPlotItem().clear()
        self.p_z.plot(f, np.abs(pr["Z"]), pen=pk.pen(0, 2.2), name="|Z|")
        f3 = fmt_hz(pr["f3"]) if pr.get("f3") else "—"
        size = fmt_vol(self.info.get("net_volume", c.volume), self.units) if self.info else "—"
        ways = len(we.ways(c))
        w1 = (f'<br><span style="color:{t.text_dim}">{pr["ref_1w"]:.1f} dB at 1 W ({pr["z_rated"]:g} Ω rated)</span>'
              if pr.get("ref_1w") is not None and abs(pr.get("z_rated", 8.0) - 8.0) > 0.1 else "")
        self.big_numbers.setText(
            f'<table cellspacing="18"><tr>'
            f'<td><span style="color:{t.text_dim}">F3 (−3 dB)</span><br>'
            f'<span style="font-family:{theme.SERIF};font-size:22pt">{f3}</span></td>'
            f'<td><span style="color:{t.text_dim}">SENSITIVITY · 2.83 V / 1 m</span><br>'
            f'<span style="font-family:{theme.SERIF};font-size:22pt">{pr.get("sens", pr["ref"]):.1f} dB</span>{w1}</td>'
            f'<td><span style="color:{t.text_dim}">NET VOLUME</span><br>'
            f'<span style="font-family:{theme.SERIF};font-size:22pt">{size}</span></td>'
            f'<td><span style="color:{t.text_dim}">WAYS</span><br>'
            f'<span style="font-family:{theme.SERIF};font-size:22pt">{ways}</span></td></tr></table>')

    def _show_checks(self, items):
        from speakersim.project.preflight import _units     # the engine's "N mm" in the user's units
        items = [(l, _units(m, self.units)) for l, m in items]
        rank = {"error": 0, "warn": 1}           # problems first, so they're not below the fold under the ✓ lines
        items = sorted(items, key=lambda x: rank.get(x[0], 2))
        t = theme.current()
        sym = {"ok": (t.ok, "✓"), "warn": (t.warn, "!"), "error": (t.error, "✖")}
        self.checks.setText("<br>".join(f'<span style="color:{sym[l][0]};font-weight:700">{sym[l][1]}</span>&nbsp; {m}'
                                        for l, m in items))
        self._errors = [m for l, m in items if l == "error"]

    def _sketch_drivers(self, insts):
        out = []
        for i in insts or []:
            try:
                d = self.lib.get(i["driver_id"])
            except Exception:  # noqa: BLE001
                continue
            out.append((i["center"], i["axis"], d.piston_radius, d.kind in ("tweeter", "compression"),
                        d.kind == "passive"))
        return out or None

    def _update_3d(self):
        import pyvista as pv
        from speakersim.geometry import occ_builder as ob
        from speakersim.geometry.tessellate import tessellate_occ
        t = theme.current()
        v = self.view3d
        keep_cam = v.camera_position if self._cam is not None else None
        v.clear_actors()
        try:
            solid = wizard.build_solid(self.params)
            for ins in self.insts:
                dd = self.lib.get(ins["driver_id"])
                solid = ob.cut_hole(solid, np.array(ins["center"], float), np.array(ins["axis"], float),
                                    wd.seal_radius(dd) - 0.005, 0.03 if dd.kind == "tweeter" else 0.06)
            s = tessellate_occ(solid)
        except Exception as e:  # noqa: BLE001
            v.add_text(f"Preview unavailable: {e}", font_size=10, color=t.warn)
            v.render()
            return
        faces = np.hstack([np.full((len(s.tris), 1), 3), s.tris]).ravel()
        pd = pv.PolyData(s.points, faces).compute_normals(split_vertices=True, feature_angle=30)
        from ..viewport.lighting import CABINET
        v.add_mesh(pd, color=t.enclosure, opacity=0.6, smooth_shading=True, pickable=False, **CABINET)
        fe = pd.extract_feature_edges(35, boundary_edges=True, manifold_edges=False, non_manifold_edges=False)
        if fe.n_points:
            v.add_mesh(fe, color=t.edge, line_width=1.2, pickable=False)
        fr = wizard.frame(self.params)
        outer = fr["outer"]
        pos = (self.info or {}).get("positions", {})
        groups = {}
        for ins in self.insts:
            dd = self.lib.get(ins["driver_id"])
            a = dd.piston_radius
            ax = np.array(ins["axis"], float)
            front = np.array(ins["center"], float) + 0.005 * ax
            acts = [v.add_mesh(pv.Disc(center=front, inner=a * 0.86, outer=a, normal=ax, c_res=64),
                               color=theme.BRAND_RED)]
            if dd.kind in ("tweeter", "compression") and not ins.get("horn"):
                acts.append(v.add_mesh(pv.Sphere(radius=a * 0.86, center=front - ax * a * 0.55, phi_resolution=24,
                                                 theta_resolution=24), color=t.cone))
            if ins.get("horn"):
                from speakersim.geometry import horn as hm
                face = np.array(ins["center"], float) + 0.5 * float(self.params.get("wall", 0.019)) * ax
                V, F = hm.surface_mesh(hm.from_record(ins["horn"]), face, ax, 96)
                acts.append(v.add_mesh(pv.PolyData(V, np.c_[np.full(len(F), 3), F].ravel()), color="#2b2b2f",
                                       specular=0.5))
            else:
                acts.append(v.add_mesh(pv.Cone(center=front - ax * a * 0.1, direction=-ax, height=a * 0.2,
                                               radius=a * 0.86, resolution=64, capping=False), color=t.cone))
            uid = ins.get("id")
            e = self._el(uid)
            if e is not None and uid in pos:
                groups[uid] = (e["face"], outer, acts, tuple(pos[uid]))
        for e, pt in zip(we.of_role(self.c, "port"), self.params.get("ports") or []):
            c3 = np.array(pt["center"], float) + 0.002 * np.array(pt["axis"], float)
            n = np.array(pt["axis"], float)
            if pt.get("shape", "round") == "round":
                mesh = pv.Disc(center=c3, inner=pt["radius"] * 0.9, outer=pt["radius"] + wizard.PORT_TUBE_WALL,
                               normal=n, c_res=48)
            else:
                a_, uax, vax = wizard._gp_axes(pt)
                du = np.zeros(3); du[uax] = 1.0
                dv = np.zeros(3); dv[vax] = 1.0
                pts = np.array([c3 + du * sx * (pt["width"] / 2 + 0.004) + dv * sy * (pt["height"] / 2 + 0.004)
                                for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
                mesh = pv.PolyData(pts, np.array([4, 0, 1, 2, 3]))
            acts = [v.add_mesh(mesh, color=theme.BRAND_HOVER, opacity=0.9)]
            if pt.get("shape", "round") == "round":      # the opening itself: something to grab in the middle
                acts.append(v.add_mesh(pv.Disc(center=c3 - 0.001 * n, inner=0.0, outer=pt["radius"] * 0.9,
                                               normal=n, c_res=48), color=t.bg))
            if e["uid"] in pos:
                groups[e["uid"]] = (e["face"], outer, acts, tuple(pos[e["uid"]]))
        self.drag.set_targets(groups)
        if keep_cam is not None:
            v.camera_position = keep_cam
        else:
            b = pd.bounds
            ctr = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])
            v.camera_position = [tuple(ctr + np.array([0.75, 0.55, 1.25])), tuple(ctr), (0, 1, 0)]
            v.reset_camera()
            self._cam = True
        v.render()

    # ================================================================ 4 review
    def _build_review_page(self):
        w = QWidget(); v = QVBoxLayout(w)
        self.review_title = _h("Review & create", "h1")
        v.addWidget(self.review_title)
        form = QFormLayout()
        self.name = QLineEdit()
        form.addRow("Project name", self.name)
        v.addLayout(form)
        self.review_hint = _dim("After you create the design: with more than one driver, tune the crossover under "
                                "Filters & crossover in the Design list; then Simulation (the bar at the top), "
                                "where you set the frequency range and run the 3D simulation.")
        v.addWidget(self.review_hint)
        tag(self.name, "wiz:project_name")
        v.addSpacing(10)
        self.summary = QLabel(""); self.summary.setTextFormat(Qt.RichText); self.summary.setWordWrap(True)
        v.addWidget(self.summary)
        v.addStretch(1)
        self.pages.addWidget(_scroll(w))

    def _drivers_text(self):
        names = we.labels(self.c)
        rows = []
        for e in self.c.elements:
            if e["role"] == "port":
                what = (f"round {fmt_len(e['diameter'], self.units)}" if e.get("shape", "round") == "round"
                        else f"slot {fmt_len(e['slot_w'], self.units)} × {fmt_len(e['slot_h'], self.units)}")
            else:
                what = driver_name(self.lib.get(e["driver_id"]))
            rows.append(f"{names[e['uid']]}: {what} ({wd.FACE_NAMES[e['face']].lower()})")
        return "<br>".join(rows)

    def _enter_review(self):
        self._enter_material()
        self._refresh_enclosure()
        t = theme.current()
        bk = we.base_kind(self.c)
        main = self.lib.get(self.c.driver_id)
        if not self.name.text():
            self.name.setText(f"{TYPE_TEXT[bk][0]} · {main.model}")
        errors = list(getattr(self, "_errors", []))
        self.b_next.setEnabled(not errors)
        if self.before is not None:
            err = ("<p style='color:%s'>Fix these before applying:<br>%s</p>" % (t.error, "<br>".join(errors))
                   if errors else "")
            self.summary.setText(err + self._review_edit(t))
            return
        kind_txt = {"sealed": "Sealed box", "ported": "Ported box", "passive": "Passive-radiator box"}.get(
            self.c.kind, TYPE_TEXT[bk][0])
        self.summary.setText(
            f"<p><b>{kind_txt}</b>, {len(we.ways(self.c))}-way:<br>{self._drivers_text()}</p>"
            + self.dims.text() + self._role_text()
            + ("<p style='color:%s'>Fix these before creating:<br>%s</p><p>Use <b>Back</b> (or click a step on the "
               "left) to change the design.</p>" % (t.error, "<br>".join(errors)) if errors else
               ("<p>Next, tune the crossover under <b>Filters &amp; crossover</b> in the Design list (the wizard's "
                "filters are already in it). Then the 3D simulation on the <b>Simulation</b> page computes the real "
                "acoustic behavior.</p>"
                if len(self.insts or []) > 1 else
                "<p>Next, on the <b>Simulation</b> page, the 3D simulation computes the real acoustic behavior "
                "(enclosure resonances, baffle and port effects, directivity).</p>")))

    def _role_text(self) -> str:
        try:
            from speakersim.project import role as R
            insts = [DriverInstance(**i) for i in (self.insts or [])]
            p = Project(enclosure=EnclosureSpec(kind="wizard", params=self.params or {}), drivers=insts)
            p.crossover = we.crossover(self.c, insts) or {}
            r, why = R.infer_role(p, self.lib)
        except Exception:  # noqa: BLE001
            return ""
        return (f"<p>Speaker role: <b>{R.LABEL[r]}</b> ({why}). It picks the key metrics and graphs in Analysis "
                "and the simulated frequency range; change it any time under <b>Speaker role</b> in the Design "
                "panel.</p>")

    # ================================================================ editing an existing design
    def _load_for_edit(self, start):
        p = self.editing
        enc = p.enclosure
        ids = [d.driver_id for d in p.drivers]
        if enc.wizard_choice and enc.wizard_choice.get("elements"):
            c = wd.choice_from_dict(enc.wizard_choice)
            ref = copy.deepcopy(c)                    # as the wizard last built it
            # a horn, cover or plug edited outside the wizard (Design panel) lives on the project's driver: the
            # project is the truth, the wizard's stored copy may be older
            insts = {d.id: d for d in p.drivers}
            for e in c.elements:
                d = insts.get(e.get("uid"))
                if d is not None:
                    for k in ("horn", "cover", "device"):
                        e[k] = copy.deepcopy(getattr(d, k, None))
        else:
            lc = (wd.choice_from_dict(enc.wizard_choice) if enc.wizard_choice
                  else wd.choice_from_design(enc.params, ids, self.lib))
            c = we.from_legacy(lc, self.lib)
            # keep each driver's identity (drive, delay, channel) and its loading device: match by role, in order
            pools = {}
            for d in p.drivers:
                try:
                    k = self.lib.get(d.driver_id).kind
                except KeyError:
                    k = "woofer"
                pools.setdefault("radiator" if k == "passive" else ("tweeter" if k in we.HF_KINDS else "woofer"),
                                 []).append(d)
            matched = []
            for e in c.elements:
                pool = pools.get(e["role"]) or []
                if pool:
                    d = pool.pop(0)
                    e["uid"] = d.id
                    matched.append((e, d))
            ref = None        # an older design: today's layout differs from its stored one, so a move can't be told
            for e, d in matched:
                for k in ("horn", "cover", "device"):
                    e[k] = copy.deepcopy(getattr(d, k, None))
        # a driver moved outside the wizard (Properties, 3D view) keeps its spot: the project is the truth
        self._adopted = we.adopt_positions(c, p.drivers, self.lib, ref=ref) if ref is not None else []
        self.kind = we.base_kind(c)
        for card in self.findChildren(TypeCard):
            card.setChecked(card.kind == self.kind)
            card.setEnabled(card.kind == self.kind)
        it = self.steps.item(0)
        if it is not None:
            it.setText("  1   Type (fixed)")
            it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
        self.c = c
        we.sync(c, self.lib)
        self._wsig = self._woofer_sig()
        self.name.setText(p.name)
        fr_ = None
        try:
            pp, _i, info = we.build(copy.deepcopy(c), self.lib)
            fr_ = wizard.frame(pp)
            pred = we.predict(copy.deepcopy(c), self.lib, {**info, "outer_w": fr_["outer"][0], "inner_w": pp["inner"][0]})
        except Exception:  # noqa: BLE001
            pred, info = None, {}
        self.before = {"c": copy.deepcopy(c), "pred": pred,
                       "rows": self._key_numbers(c, enc.params, wizard.describe(enc.params), pred)}
        self.driver_title.setText("Change the drivers, radiators and ports")
        self.b_undo_edit.setVisible(True)
        self.review_title.setText("Review your changes")
        self.review_hint.setText("Apply changes updates the box and drivers of the open project. Everything else you "
                                 "set up stays: drive levels, room placement, probes and simulation settings; the "
                                 "crossover follows the wizard only where its settings changed.")
        self._goto({"driver": 1, "tune": 2, "material": 2, "shape": 2}.get(start or "tune", 2))

    def _key_numbers(self, c, params, info, pred) -> list:
        u = self.units
        names = we.labels(c)
        drivers = ", ".join(f"{names[e['uid']]}" for e in c.elements if e["role"] != "port")
        rows = [("Elements", drivers + (f", {plural(len(we.of_role(c, 'port')), 'port')}" if we.of_role(c, "port") else "")),
                ("Outside (W × H × D)", " × ".join(fmt_len(x, u) for x in wizard.frame(params)["outer"])),
                ("Net volume", fmt_vol(info["net_volume"], u))]
        if "fb" in info and np.isfinite(info.get("fb", np.nan)):
            rows.append(("Tuning", f"{info['fb']:.1f} Hz"))
        if pred is not None:
            rows += [("F3 (−3 dB)", fmt_hz(pred["f3"]) if pred.get("f3") else "—"),
                     ("Sensitivity (2.83 V / 1 m)", f"{pred.get('sens', pred['ref']):.1f} dB SPL")]
            if pred.get("ref_1w") is not None:
                rows.append(("Sensitivity (1 W / 1 m)", f"{pred['ref_1w']:.1f} dB SPL ({pred['z_rated']:g} Ω rated, "
                                                           f"minimum {pred.get('z_min', 0):.1f} Ω)"))
        if len(we.ways(c)) > 1:
            rows.append(("Crossover", f"{c.xo_type.upper()} at " + ", ".join(f"{x:.0f}" for x in we.xo_points(c))
                         + " Hz"))
        return rows

    def _restore_before(self):
        self.c = copy.deepcopy(self.before["c"])
        self._wsig = self._woofer_sig()
        self._build_enclosure_controls()
        self._refresh_enclosure()

    def _review_edit(self, t):
        after = dict(self._key_numbers(self.c, self.params, self.info, self.pred))
        rows = []
        for label, old in self.before["rows"]:
            new = after.pop(label, "—")
            col = theme.BRAND_RED if new != old else t.text
            rows.append(f"<tr><td style='color:{t.text_dim};padding-right:18px'>{label}</td>"
                        f"<td style='padding-right:18px'>{old}</td><td style='color:{col}'><b>{new}</b></td></tr>")
        for label, new in after.items():
            rows.append(f"<tr><td style='color:{t.text_dim};padding-right:18px'>{label}</td><td>—</td>"
                        f"<td style='color:{theme.BRAND_RED}'><b>{new}</b></td></tr>")
        html = (f"<table cellspacing='4'><tr><td></td><td style='color:{t.text_dim};padding-right:18px'>BEFORE</td>"
                f"<td style='color:{t.text_dim}'>AFTER</td></tr>" + "".join(rows) + "</table>")
        try:
            trial = copy.deepcopy(self.editing)
            notes = we.apply_edit(trial, {"params": self.params, "insts": list(self.insts), "name": "",
                                          "choice": wd.choice_to_dict(self.c)}, self.lib)
        except Exception:  # noqa: BLE001
            notes = []
        html += "<p><b>Crossover:</b> " + ("; ".join(notes) if notes else "unchanged") + ".</p>"
        nruns = len(self.editing.runs)
        if nruns:
            html += (f"<p>Your {nruns} simulation run{'s' if nruns > 1 else ''} stay in the project for comparison, "
                     "but show the design before this edit: run the simulation again on the <b>Simulation</b> page "
                     "to see the change.</p>")
        return html

    # ================================================================ create
    def _create(self):
        if getattr(self, "_errors", None):
            return
        choice = wd.choice_to_dict(self.c)
        if self.editing is not None:
            self.edit_result = {"params": self.params, "insts": list(self.insts), "name": self.name.text().strip(),
                                "choice": choice, "damping": dict(self.damping)}
            self.accept()
            return
        insts = [DriverInstance(**i) for i in self.insts]
        p = Project(name=self.name.text() or "New design", units=self.units,
                    enclosure=EnclosureSpec(kind="wizard", params=self.params), drivers=insts)
        xo = we.crossover(self.c, insts)
        if xo:
            from ..panels.preferences import default_drive_voltage
            xo["voltage"] = default_drive_voltage()      # Settings ▸ General ▸ Drive level
            p.crossover = xo
        from speakersim.project import estimate
        from speakersim.project.pipeline import fem_top
        from ..panels.preferences import fem_fmax_default
        sg = estimate.suggested(p, self.lib, fem_fmax_default(p))
        p.sweep.f_min, p.sweep.f_max, p.sweep.fem_fmax = sg["f_min"], sg["f_max"], sg["fem_fmax"]
        p.sweep.points_per_octave = sg["points_per_octave"]
        p.mesh.elements_per_wavelength = sg["elements_per_wavelength"]
        p.mesh.f_max = fem_top(p)
        bk = we.base_kind(self.c)
        p.notes = f"Created with the design wizard ({TYPE_TEXT[bk][0]})."
        pubd = getattr(self, "_published_note", None)
        if pubd is not None and pubd.kind == bk:
            p.notes += f" Started from a published design: {pubd.published} Source: {pubd.source}"
        p.enclosure.wizard_choice = choice
        p.sweep.damping = dict(self.damping)
        self.project = p
        self.accept()

    def closeEvent(self, e):
        self.view3d.close()
        super().closeEvent(e)

    def done(self, r):
        try:
            self.view3d.close()
        except Exception:  # noqa: BLE001
            pass
        super().done(r)
