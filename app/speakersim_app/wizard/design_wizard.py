"""New-design wizard: a visual, novice-friendly path from "what am I building" to a ready project.

Steps: 1 Type · 2 Drivers · 3 Tune (box size and shape, live prediction) · 4 Box material & damping ·
5 Driver layout (to-scale drawing + 3D) · 6 Review
"""
from __future__ import annotations

from types import SimpleNamespace

import logging
import os

os.environ.setdefault("QT_API", "pyside6")

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QListWidget, QListWidgetItem, QPushButton, QSlider, QSplitter, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from speakersim.drivers import DriverLibrary
from speakersim.geometry import wizard, wizard_design as wd
from speakersim.project import DriverInstance, EnclosureSpec, Project

from .. import theme
from ..analysis import plotkit as pk
from ..units import LENGTH, fmt_len, fmt_vol
from .sketch import EXAMPLES, SectionView

log = logging.getLogger("speakersim.app.wizard")

KIND_NAMES = {"subwoofer": "Subwoofer", "woofer": "Woofer", "midbass": "Mid/bass", "midrange": "Midrange",
              "tweeter": "Tweeter", "fullrange": "Full range"}

TYPE_TEXT = {
    "sealed": ("Sealed enclosure",
               "An air-tight box. The trapped air acts like a spring that controls the cone.",
               "Tight, accurate bass · small enclosures · easiest to build",
               "Less deep bass per litre; needs more power down low"),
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
                 "Complex to build; response ripple that wants DSP equalisation"),
}
STEPS = ["Type", "Drivers", "Tune", "Material & damping", "Driver layout", "Review"]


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
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.slider.setValue(self._pos(v))
        self.spin.setValue(v / self.scale)
        for w in (self.slider, self.spin):
            w.blockSignals(False)
        if emit:
            self.valueChanged.emit(v)

    def value(self):
        return self.spin.value() * self.scale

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


class DesignWizard(QDialog):
    def __init__(self, units="in", parent=None, edit=None, start=None):
        """edit: an existing Project to change (same pages, box type locked, 'Apply changes' at the end);
        start: the page to open on in edit mode ("driver", "tune" or "shape")."""
        super().__init__(parent)
        self.editing = edit
        self.edit_result = None
        self.setWindowTitle("Edit design" if edit is not None else "New design wizard")
        from .. import theme as _th
        _th.fit_to_screen(self, 1320, 860)
        self.units = units
        self.lib = DriverLibrary()
        self.kind = "ported"
        self.drv = None
        self.c = None
        self.params = self.inst = self.info = None
        self.insts = []
        self.multi = {"n": 1, "tweeter": None, "nt": 1, "npr": 1, "pr": None, "faces": {}}   # drivers in the box
        self._sig = None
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
        # ---- step sidebar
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
        # ---- pages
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
        # wide enough for its longest label ("Create design") so the text never clips when it changes
        self.b_next.setMinimumWidth(self.b_next.fontMetrics().horizontalAdvance("Create design") + 48)
        nav.addWidget(self.b_cancel); nav.addStretch(1); nav.addWidget(self.b_back); nav.addWidget(self.b_next)
        from ..explain import tag as _tag
        self.setProperty("eli5", "panel:wizard")   # anything untagged in the wizard explains the wizard itself
        for b in (self.b_back, self.b_next, self.b_cancel):
            _tag(b, "panel:wizard")
        right.addLayout(nav)
        root.addLayout(right, 1)
        self._build_type_page()
        self._build_driver_page()
        self._build_tune_page()
        self._build_material_page()
        self._build_shape_page()
        self._build_review_page()
        self._debounce = QTimer(self); self._debounce.setSingleShot(True); self._debounce.setInterval(350)
        self._debounce.timeout.connect(self._update_shape)
        if self.editing is not None:
            QTimer.singleShot(0, lambda: self._load_for_edit(start))
        self._goto(0)

    # ================================================================ navigation
    def _goto(self, i):
        """Show step i. Preparing a step (the prediction, the 3D model) must never leave the wizard stuck: if it
        fails, the step still opens and says what went wrong (before, Next and the step list silently did nothing)."""
        try:
            self._goto_impl(i)
        except Exception as e:  # noqa: BLE001
            import logging
            import traceback
            logging.getLogger("speakersim.app").error("wizard step %s: %s", i, traceback.format_exc())
            i = max(1 if self.editing is not None else 0, min(i, len(STEPS) - 1))
            self.pages.setCurrentIndex(i)
            self.steps.blockSignals(True); self.steps.setCurrentRow(i); self.steps.blockSignals(False)
            self.b_back.setEnabled(i > (1 if self.editing is not None else 0))
            QMessageBox.warning(self, "Design wizard", f"This step could not be prepared: {e}. The details are in "
                                "the log. Change the design on an earlier step, or Cancel to keep the current one.")

    def _goto_impl(self, i):
        i = max(0, min(i, len(STEPS) - 1))
        if self.editing is not None and i == 0:   # the box type is fixed once a design exists
            i = 1
        # Next is only ever blocked on the Review step (by errors there); re-check every time a step is shown,
        # so fixing a problem on an earlier step and coming back unblocks it
        self.b_next.setEnabled(True)
        if i >= 1 and self.kind is None:
            return
        if i >= 2 and wd.supports_multi(self.kind) and self.multi.get("n", 1) == 0 and not self.multi.get("tweeter"):
            QMessageBox.information(self, "Design wizard", "With no woofer, pick a tweeter or compression driver "
                                    "in the list (or set at least one woofer).")
            return
        if i >= 2 and self.drv is None:
            self._select_default_driver()
        if i == 2 or (i > 2 and self._needs_tune()):
            self._enter_tune()
        if i == 3:
            self._enter_material()
        if i == 4:
            self._update_shape()
        if i == 5:
            self._enter_review()
        self.pages.setCurrentIndex(i)
        self.steps.blockSignals(True); self.steps.setCurrentRow(i); self.steps.blockSignals(False)
        self.b_back.setEnabled(i > (1 if self.editing is not None else 0))   # editing: step 1 (type) is fixed
        last = "Apply changes" if self.editing is not None else "Create design"
        self.b_next.setText(last if i == len(STEPS) - 1 else "Next")

    def _needs_tune(self):
        """True when the design doesn't match the type / drivers chosen (e.g. a step was skipped)."""
        multi = wd.supports_multi(self.kind)
        sig = (self.kind, self.drv.id) + ((self.multi["n"], self.multi["tweeter"]) if multi else ())
        return self.c is None or sig != self._sig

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
        v.addWidget(_dim("Not sure? Ported is the most popular choice for subwoofers and bookshelf speakers; "
                         "sealed is the simplest and most forgiving."))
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
        from ..explain import tag as _tp
        _tp(b_pub, "wiz:published")
        v.addStretch(1)
        self.pages.addWidget(_scroll(w))

    def _own_model(self):
        """Leave the wizard; the main window opens its CAD import for a new project."""
        self.wants_import = True
        self.reject()

    def _published(self):
        """Load a published design: type, drivers, volume and tuning as published; continue on the Tune step."""
        import copy
        from speakersim.project import published as pb
        from .published_dialog import PublishedDialog
        dlg = PublishedDialog(self.lib, self)
        if not dlg.exec() or dlg.chosen is None:
            return
        d = dlg.chosen
        self.kind = d.kind
        for b in self.type_group.buttons():
            b.setChecked(getattr(b, "kind", None) == d.kind)
        self.drv = self.lib.get(d.driver_id)
        self._tweeter_id = d.tweeter_id
        self.n_woof.blockSignals(True); self.n_woof.setCurrentIndex(1); self.n_woof.blockSignals(False)
        self._multi_changed()
        self.c = pb.choice_for(d, self.lib)
        multi = wd.supports_multi(self.kind)
        self._sig = (self.kind, self.drv.id) + ((self.multi["n"], self.multi["tweeter"]) if multi else ())
        self.rec = copy.deepcopy(self.c)
        self.rec_pred = wd.predict(self.rec, self.drv, tw=self.tw)
        self.name.setText(d.title)
        self._published_note = d
        self._update_driver_verdict()
        self._fill_drivers()
        self._goto(2)

    def _pick_type(self, k):
        self.kind = k
        self.c = None
        self._update_driver_verdict()
        if hasattr(self, "n_woof"):
            self._multi_changed()

    # ================================================================ 2 driver
    def _build_driver_page(self):
        w = QWidget(); h = QHBoxLayout(w)
        left = QVBoxLayout()
        self.driver_title = _h("Choose your drivers", "h1")
        left.addWidget(self.driver_title)
        left.addWidget(_dim("Click a woofer to use it. In a sealed or ported enclosure you can also click a tweeter to add "
                            "it (a 2-way speaker). Search by name or size."))
        srow = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search drivers…")
        self.search.textChanged.connect(self._fill_drivers)
        self.type_filter = QComboBox()
        self.type_filter.addItems(["All drivers", "Woofers & subwoofers", "Tweeters & compression drivers"])
        self.type_filter.currentIndexChanged.connect(self._fill_drivers)
        srow.addWidget(self.search, 1); srow.addWidget(self.type_filter)
        left.addLayout(srow)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(["Driver", "Type", "Size", "Fs (Hz)", "Qts", "Vas (L)", "Xmax (mm)", "EBP",
                                              "Data"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._driver_selected)
        left.addWidget(self.table, 1)
        lib_btn = QPushButton("Add or edit drivers in the library…")
        lib_btn.setAutoDefault(False)
        lib_btn.clicked.connect(self._open_library)
        from ..explain import tag as _tag
        _tag(lib_btn, "act:library"); _tag(self.search, "wiz:driver_search")
        left.addWidget(lib_btn)
        h.addLayout(left, 3)
        right = QVBoxLayout()
        self.verdict = QLabel(""); self.verdict.setWordWrap(True); self.verdict.setTextFormat(Qt.RichText)
        self.verdict.setObjectName("card"); self.verdict.setMargin(14)
        right.addWidget(_h("Is it a good match?"))
        right.addWidget(self.verdict)
        right.addSpacing(10)
        # drivers in the box: the woofer (1 or 2 of it) and, in sealed / ported boxes, an optional tweeter
        right.addWidget(_h("Drivers in this enclosure"))
        box = QFrame(); box.setObjectName("card")
        bf = QGridLayout(box); bf.setContentsMargins(14, 10, 14, 10); bf.setHorizontalSpacing(10)
        bf.addWidget(QLabel("Woofer"), 0, 0)
        self.woof_name = QLabel("—"); self.woof_name.setWordWrap(True)
        bf.addWidget(self.woof_name, 0, 1)
        self.n_woof = QComboBox(); self.n_woof.addItems(["× 0 (no woofer)"] + [f"× {k}" for k in range(1, wd.MAX_WOOFERS + 1)])
        self.n_woof.setToolTip("How many of this woofer (identical)")
        bf.addWidget(self.n_woof, 0, 2)
        self.tw_label = QLabel("Tweeter")
        bf.addWidget(self.tw_label, 1, 0)
        self.tw_name = QLabel(""); self.tw_name.setWordWrap(True)
        bf.addWidget(self.tw_name, 1, 1)
        self.n_tw = QComboBox(); self.n_tw.addItems([f"× {k}" for k in range(1, wd.MAX_TWEETERS + 1)])
        self.n_tw.setToolTip("How many of this tweeter (identical)")
        bf.addWidget(self.n_tw, 1, 2)
        self.tw_remove = QPushButton("Remove"); self.tw_remove.setAutoDefault(False)
        self.tw_remove.clicked.connect(lambda: self._set_tweeter(None))
        bf.addWidget(self.tw_remove, 1, 3)
        self.pr_label = QLabel("Radiator")
        bf.addWidget(self.pr_label, 2, 0)
        self.pr_combo = QComboBox()
        for rec in self.lib.records():
            if rec.get("kind") == "passive":
                self.pr_combo.addItem(f"{rec.get('manufacturer', '')} {rec.get('model', '')}".strip(), rec["id"])
        self.pr_combo.setToolTip("Passive radiator model")
        bf.addWidget(self.pr_combo, 2, 1)
        self.n_pr_c = QComboBox(); self.n_pr_c.addItems([f"× {k}" for k in range(1, wd.MAX_RADIATORS + 1)])
        self.n_pr_c.setToolTip("How many radiators (identical)")
        bf.addWidget(self.n_pr_c, 2, 2)
        bf.setColumnStretch(1, 1)
        right.addWidget(box)
        right.addWidget(_h("Which panel is each driver on?"))
        self.face_box = QFrame(); self.face_box.setObjectName("card")
        self.face_grid = QGridLayout(self.face_box)
        self.face_grid.setContentsMargins(14, 10, 14, 10); self.face_grid.setHorizontalSpacing(10)
        self._face_combos = {}
        right.addWidget(self.face_box)
        self._pr_user = False
        self.box_note = _dim("")
        right.addWidget(self.box_note)
        right.addSpacing(10)
        self._tweeter_id = None
        self.n_woof.currentIndexChanged.connect(self._multi_changed)
        self.n_tw.currentIndexChanged.connect(self._multi_changed)
        self.n_pr_c.currentIndexChanged.connect(self._pr_ui_changed)
        self.pr_combo.currentIndexChanged.connect(self._pr_ui_changed)
        from ..explain import tag as _tag3
        _tag3(self.n_woof, "wiz:n_woofers"); _tag3(self.n_tw, "wiz:tweeter"); _tag3(self.face_box, "wiz:faces")
        _tag3(self.pr_combo, "type:passive"); _tag3(self.n_pr_c, "type:passive"); _tag3(self.pr_label, "type:passive")
        _tag3(self.tw_name, "wiz:tweeter"); _tag3(self.tw_remove, "wiz:tweeter")
        _tag3(self.tw_label, "wiz:tweeter"); _tag3(self.type_filter, "wiz:driver_search")
        right.addWidget(_h("What the numbers mean"))
        gl = QLabel(
            "<b>Fs</b>: the driver's natural resonance. Lower usually means deeper bass is possible.<br><br>"
            "<b>Qts</b>: how strongly the driver controls that resonance. 0.2–0.4 suits ported enclosures; "
            "0.4–0.7 suits sealed enclosures.<br><br>"
            "<b>Vas</b>: the air volume as springy as the cone suspension. Bigger Vas usually means a bigger box.<br><br>"
            "<b>Xmax</b>: how far the cone can travel cleanly. More Xmax means more deep-bass output.<br><br>"
            "<b>EBP</b> (Fs/Qes): below ~50 prefers sealed, above ~90 prefers ported.")
        gl.setWordWrap(True); gl.setObjectName("dim")
        right.addWidget(gl)
        right.addStretch(1)
        h.addLayout(right, 2)
        self.pages.addWidget(_scroll(w))
        from ..explain import tag
        tag(self.table, "panel:driver_table")
        self._fill_drivers()

    def _fill_drivers(self):
        q = self.search.text().lower()
        self.table.setRowCount(0)
        want = self.type_filter.currentIndex() if hasattr(self, "type_filter") else 0
        keep = self.table.blockSignals(True)
        for rec in self.lib.records():
            kind = rec.get("kind")
            if kind == "passive":   # radiators are chosen on the Tune step
                continue
            hf = kind in ("tweeter", "compression")
            if (want == 1 and hf) or (want == 2 and not hf):
                continue
            name = f"{rec.get('manufacturer', '')} {rec.get('model', '')}".strip()
            if q and q not in name.lower() and q not in rec["id"]:
                continue
            try:
                d = self.lib.get(rec["id"])
            except Exception:
                continue
            r = self.table.rowCount()
            self.table.insertRow(r)
            if d.kind in ("tweeter", "compression"):   # dome / throat size, not the faceplate
                size = f"{2 * d.piston_radius / 0.0254:.0f}\"" if d.piston_radius else "—"
            else:
                size = f"{d.nominal_diameter / 0.0254:.0f}\"" if d.nominal_diameter else "—"
            in_box = d.id == (self.drv.id if self.drv else None) or d.id == self._tweeter_id
            vals = [("●  " if in_box else "") + name, KIND_NAMES.get(d.kind, d.kind.title()), size,
                    f"{d.Fs:.1f}" if d.Fs else "—", f"{d.Qts:.2f}" if d.Qts else "—",
                    f"{d.Vas * 1e3:.1f}" if d.Vas and d.Vas > 5e-5 else "—",
                    f"{d.Xmax * 1e3:.1f}" if d.Xmax else "—",
                    f"{d.Fs / d.Qes:.0f}" if (d.Qes and d.Fs and d.kind == "woofer") else "—",
                    "placeholder" if d.generic else "datasheet"]
            for col, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.UserRole, d.id)
                if col == 0:
                    it.setToolTip(name)
                if col == 8 and d.generic:
                    it.setForeground(QColor(theme.current().warn))
                if in_box:
                    it.setForeground(QColor(theme.BRAND_RED)) if col == 0 else None
                self.table.setItem(r, col, it)
        self.table.blockSignals(keep)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)

    def _set_tweeter(self, tid):
        self._tweeter_id = tid
        self._multi_changed()
        self._fill_drivers()

    def _sync_multi_ui(self):
        if not hasattr(self, "n_woof"):
            return
        multi = wd.supports_multi(self.kind)
        self.n_woof.setEnabled(multi)
        item0 = self.n_woof.model().item(0)
        if item0 is not None:                 # no woofer: a sealed top only (a port or radiator needs a woofer)
            item0.setEnabled(self.kind == "sealed")
        if (not multi and self.n_woof.currentIndex() != 1) or (self.kind != "sealed" and self.n_woof.currentIndex() == 0):
            self.n_woof.setCurrentIndex(1)
        d = self.drv
        self.woof_name.setText(f"<b>{d.manufacturer} {d.model}</b>" if d else "click a woofer in the list")
        tw = self.lib.get(self._tweeter_id) if (self._tweeter_id and multi) else None
        for wdg in (self.tw_label, self.tw_name):
            wdg.setVisible(multi)
        self.tw_remove.setVisible(tw is not None)
        self.n_tw.setVisible(multi)
        self.n_tw.setEnabled(tw is not None)
        self.n_tw.setToolTip("How many of this tweeter (identical)" if tw else "Pick a tweeter first")
        pas = self.kind == "passive"
        for wdg in (self.pr_label, self.pr_combo, self.n_pr_c):
            wdg.setVisible(pas)
        if pas and d is not None and not self._pr_user:
            pid, npr = wd.recommended_radiator(d)
            if pid:
                self.multi["pr"], self.multi["npr"] = pid, max(1, min(wd.MAX_RADIATORS, int(npr)))
                self._set_counts_ui()
        self._rebuild_faces()
        self.tw_name.setText(f"<b>{tw.manufacturer} {tw.model}</b>" + (" (placeholder)" if tw.generic else "")
                             if tw else "none: click a tweeter in the list to add one (2-way)")
        if not multi:
            note = "Tweeters and more woofers can be added to sealed, ported and passive-radiator enclosures."
        elif tw:
            note = ("Put each driver on any panel below: the box always grows to hold them all. You set the "
                    "crossover on the Tune step and fine-tune the front layout on the Driver layout step.")
        else:
            note = "Tip: choose “Tweeters” in the list filter to see just the tweeters."
        self.box_note.setText(note)

    def _multi_changed(self, *_):
        multi = wd.supports_multi(self.kind)
        faces = dict(self.multi.get("faces", {}))
        self.multi = {"n": self.n_woof.currentIndex() if multi else 1,
                      "tweeter": self._tweeter_id if multi else None,
                      "nt": self.n_tw.currentIndex() + 1, "npr": self.n_pr_c.currentIndex() + 1,
                      "pr": self.pr_combo.currentData() if self._pr_user else self.multi.get("pr"), "faces": faces}
        self._sync_multi_ui()

    def _pr_ui_changed(self, *_):
        self._pr_user = True
        self._multi_changed()

    def _set_counts_ui(self):
        """Put the multi state into the count / radiator controls (no signals)."""
        m = self.multi
        for wdg, i in ((self.n_woof, m.get("n", 1)), (self.n_tw, m.get("nt", 1) - 1),
                       (self.n_pr_c, m.get("npr", 1) - 1)):
            wdg.blockSignals(True); wdg.setCurrentIndex(max(0, i)); wdg.blockSignals(False)
        if m.get("pr"):
            self.pr_combo.blockSignals(True)
            self.pr_combo.setCurrentIndex(max(0, self.pr_combo.findData(m["pr"])))
            self.pr_combo.blockSignals(False)

    def _rebuild_faces(self):
        """One panel choice per driver in the box."""
        g = self.face_grid
        while g.count():
            it = g.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self._face_combos = {}
        multi = wd.supports_multi(self.kind)
        self.face_box.setVisible(multi and self.drv is not None)
        if not multi or self.drv is None:
            return
        m = self.multi
        keys = [(f"W{k + 1}", "Woofer" if m["n"] == 1 else f"Woofer {k + 1}") for k in range(m["n"])]
        if m.get("tweeter"):
            nt = m.get("nt", 1)
            keys += [(f"T{k + 1}", "Tweeter" if nt == 1 else f"Tweeter {k + 1}") for k in range(nt)]
        if self.kind == "passive":
            npr = m.get("npr", 1)
            keys += [(f"R{k + 1}", "Radiator" if npr == 1 else f"Radiator {k + 1}") for k in range(npr)]
        faces = m.setdefault("faces", {})
        for k in list(faces):
            if k not in dict(keys):
                del faces[k]
        cols = 2
        for i, (key, label) in enumerate(keys):
            cb = QComboBox()
            for f_ in wd.FACES:
                cb.addItem(wd.FACE_NAMES[f_], f_)
            cb.setCurrentIndex(wd.FACES.index(faces.get(key, "front")))
            cb.setToolTip(f"The panel {label.lower()} is mounted on")
            cb.currentIndexChanged.connect(lambda _i, k=key, w=cb: self._face_changed(k, w.currentData()))
            r, c0 = divmod(i, cols)
            g.addWidget(QLabel(label), r, 2 * c0)
            g.addWidget(cb, r, 2 * c0 + 1)
            self._face_combos[key] = cb
        g.setColumnStretch(1, 1); g.setColumnStretch(3, 1)

    def _face_changed(self, key, face):
        faces = self.multi.setdefault("faces", {})
        if face == "front":
            faces.pop(key, None)
        else:
            faces[key] = face

    def _apply_counts(self, c):
        """Counts, radiator and panels chosen on step 2 into the wizard choice."""
        if c is None or not wd.supports_multi(self.kind):
            return
        m = self.multi
        c.n_tweeters = int(m.get("nt", 1))
        c.faces = dict(m.get("faces", {}))
        if self.kind == "passive":
            if m.get("pr"):
                c.pr_id = m["pr"]
            c.n_pr = int(m.get("npr", c.n_pr))

    @property
    def tw(self):
        tid = self.c.tweeter_id if (self.c is not None and wd.is_two_way(self.c)) else None
        return self.lib.get(tid) if tid else None

    def _open_library(self):
        from ..panels.driver_library import DriverLibraryDialog
        dlg = DriverLibraryDialog(self, select_id=self.drv.id if self.drv else None)
        if dlg.exec() and dlg.chosen_id:
            self.lib = DriverLibrary()
            # the chosen driver must be in the list to be used: clear a search or type filter that hides it
            for wdg, clear in ((self.search, lambda: self.search.setText("")),
                               (self.type_filter, lambda: self.type_filter.setCurrentIndex(0))):
                wdg.blockSignals(True); clear(); wdg.blockSignals(False)
            self._fill_drivers()
            for r in range(self.table.rowCount()):
                if self.table.item(r, 0).data(Qt.UserRole) == dlg.chosen_id:
                    self.table.clearSelection()          # re-selecting the current driver must still apply it
                    self.table.selectRow(r)
                    self.table.scrollToItem(self.table.item(r, 0))
                    break
        else:
            self.lib = DriverLibrary()
            self._fill_drivers()

    def _select_default_driver(self):
        if self.table.rowCount():
            for r in range(self.table.rowCount()):
                if self.table.item(r, 0).data(Qt.UserRole) == "generic-12-woofer":
                    self.table.selectRow(r)
                    return
            for r in range(self.table.rowCount()):
                if self.lib.get(self.table.item(r, 0).data(Qt.UserRole)).kind != "tweeter":
                    self.table.selectRow(r)
                    return
        if self.drv is None:    # nothing in the (filtered) list: fall back to the library
            self.drv = self.lib.get(next(r["id"] for r in self.lib.records() if r.get("kind") not in
                                         ("tweeter", "compression", "passive")))

    def _driver_selected(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        did = self.table.item(rows[0].row(), 0).data(Qt.UserRole)
        d = self.lib.get(did)
        if d.kind in ("tweeter", "compression"):   # same gesture as a woofer: click to put it in the box
            if wd.supports_multi(self.kind):
                self._tweeter_id = d.id
                self._multi_changed()
                self._update_tweeter_verdict(d)
            else:
                self.verdict.setText(f"<b>{d.manufacturer} {d.model}</b> is a high-frequency driver. Tweeters and "
                                     "compression drivers can be added to sealed, ported and passive-radiator "
                                     "enclosures: pick one of those on step 1 to build a 2-way.")
            QTimer.singleShot(0, self._fill_drivers)
            return
        self.drv = d
        if self.editing is None:
            self.c = None
        elif self.c is not None:     # editing: same box, new driver (Reset to recommended re-sizes for it)
            self.c.driver_id = d.id
        self._multi_changed()
        self._update_driver_verdict()
        QTimer.singleShot(0, self._fill_drivers)

    def _update_tweeter_verdict(self, tw):
        t = theme.current()
        if tw.kind == "compression":
            msg = (f'<span style="color:{t.ok};font-size:12pt">●  Compression driver added</span><br><br>'
                   f"<b>{tw.manufacturer} {tw.model}</b> plays the highs above the crossover, on a waveguide "
                   "(a compression driver always needs a horn; the Tune step sets it, and the horn designer can "
                   f"shape it).<br>Rated from {tw.f_low or 500:.0f} Hz · keep the crossover above about "
                   f"<b>{2 * (tw.f_low or 500):.0f} Hz</b>")
        else:
            msg = (f'<span style="color:{t.ok};font-size:12pt">●  Tweeter added</span><br><br>'
                   f"<b>{tw.manufacturer} {tw.model}</b> plays the highs above the crossover.<br>"
                   f"Fs {tw.Fs:.0f} Hz · keep the crossover above about <b>{2 * tw.Fs:.0f} Hz</b>")
        if self.drv is not None:
            msg += f"; suggested with this woofer: <b>{wd.recommended_xo(self.drv, tw):.0f} Hz</b>"
        msg += "."
        if tw.generic:
            msg += f'<br><br><span style="color:{t.warn}">Placeholder data (not a real product).</span>'
        self.verdict.setText(msg)

    def _update_driver_verdict(self):
        if not hasattr(self, "verdict"):
            return
        d = self.drv
        if d is None:
            self.verdict.setText("Select a driver to see how well it suits a "
                                 f"{TYPE_TEXT[self.kind][0].lower()}.")
            return
        t = theme.current()
        eb = d.Fs / d.Qes
        good = {"sealed": eb < 100 and d.Qts > 0.3, "ported": 50 < eb and d.Qts < 0.55, "tl": d.Qts < 0.5,
                "passive": 50 < eb and d.Qts < 0.55,
                "bandpass4": d.Qts < 0.6, "paraflex": d.Qts < 0.5}[self.kind]
        s = wd.recommended(self.kind, d)
        size = (fmt_len(s.line_length, self.units) + " long line" if self.kind in ("tl", "paraflex")
                else fmt_vol(s.volume, self.units))
        col = t.ok if good else t.warn
        msg = (f'<span style="color:{col};font-size:12pt">{"●  Good match" if good else "●  Possible, with compromises"}</span>'
               f"<br><br><b>{d.manufacturer} {d.model}</b> in a {TYPE_TEXT[self.kind][0].lower()}:<br>"
               f"suggested size <b>{size}</b>")
        if self.kind in ("ported", "bandpass4", "passive"):
            msg += f", tuned to <b>{s.fb:.0f} Hz</b>"
        if self.kind == "passive" and s.pr_id:
            try:
                prd = self.lib.get(s.pr_id)
                msg += f" with {s.n_pr} × {prd.manufacturer} {prd.model}"
            except KeyError:
                pass
        if self.kind == "paraflex":
            msg += f", tuned to <b>{s.fb:.0f} Hz</b> and <b>{s.f_htr:.0f} Hz</b>"
        msg += f".<br>Qts {d.Qts:.2f} · EBP {eb:.0f}"
        if d.generic:
            msg += f'<br><br><span style="color:{t.warn}">This entry uses placeholder data (not a real product).</span>'
        self.verdict.setText(msg)

    # ================================================================ 3 tune
    def _build_tune_page(self):
        w = QWidget(); h = QHBoxLayout(w)
        left = QVBoxLayout()
        self.tune_title = _h("Tune the design", "h1")
        left.addWidget(self.tune_title)
        self.tune_hint = _dim("Start from the recommendation, then move the sliders and watch the prediction. "
                              "The dashed curve is the recommendation, kept for comparison.")
        left.addWidget(self.tune_hint)
        self.tune_form_host = QWidget()
        self.tune_form = QFormLayout(self.tune_form_host)
        self.tune_form.setHorizontalSpacing(14); self.tune_form.setVerticalSpacing(10)
        left.addWidget(self.tune_form_host)
        self._tune_left = left          # the box shape controls (built with the layout page) go in below
        b = QPushButton("Reset to the recommended design"); b.clicked.connect(self._reset_recommended)
        from ..explain import tag as _tag
        _tag(b, "wiz:reset")
        left.addWidget(b)
        # editing: back to the design as it was when the wizard opened (drivers too)
        self.b_undo_edit = QPushButton("Back to the design as it was"); self.b_undo_edit.setAutoDefault(False)
        self.b_undo_edit.clicked.connect(self._restore_before)
        self.b_undo_edit.setVisible(False)
        _tag(self.b_undo_edit, "wiz:reset")
        left.addWidget(self.b_undo_edit)
        left.addSpacing(8)
        left.addWidget(_h("Checks"))
        self.checks = QLabel(""); self.checks.setWordWrap(True); self.checks.setTextFormat(Qt.RichText)
        left.addWidget(self.checks)
        left.addStretch(1)
        lw = QWidget(); lw.setLayout(left)
        # the controls and checks scroll on their own, so the page always fits the window and the graphs on the
        # right use exactly the visible height (a long 2-way list used to push the graph off the bottom)
        from PySide6.QtWidgets import QScrollArea
        lsa = QScrollArea(); lsa.setWidgetResizable(True); lsa.setFrameShape(QScrollArea.NoFrame)
        lsa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lsa.setWidget(lw); lsa.setMaximumWidth(490); lsa.setMinimumWidth(380)
        h.addWidget(lsa)
        self.tune_tabs = QTabWidget()
        self.p_spl = pk.freq_plot(None, "SPL", "dB")
        self.p_x = pk.freq_plot(None, "Cone excursion (peak)", "mm")
        self.p_v = pk.freq_plot(None, "Air speed (peak)", "m/s")
        self.p_z = pk.freq_plot(None, "|Z|", "Ω")
        from ..explain import tag
        for wdg, n, k in ((self.p_spl, "Response", "graph:spl"), (self.p_x, "Cone excursion", "graph:x"),
                          (self.p_v, "Port air speed", "graph:port_v"), (self.p_z, "Impedance", "graph:z")):
            self.tune_tabs.addTab(wdg, n)
            tag(wdg, k)
        rv = QVBoxLayout()
        top = QHBoxLayout()
        self.big_numbers = QLabel(""); self.big_numbers.setTextFormat(Qt.RichText)
        top.addWidget(self.big_numbers, 1)
        # live, to-scale side cut of the design: redrawn on every slider move (the same drawing as the
        # Shape & size page, from the real wizard geometry)
        pv = QVBoxLayout(); pv.setSpacing(2)
        pv.addWidget(_dim("Live preview · side cut, front on the right"))
        self.tune_section = SectionView(compact=True)
        self.tune_section.setFixedSize(260, 190)
        pv.addWidget(self.tune_section)
        self.tune_size = QLabel(""); self.tune_size.setObjectName("dim")
        self.tune_size.setWordWrap(True); self.tune_size.setMaximumWidth(260)
        pv.addWidget(self.tune_size)
        top.addLayout(pv)
        rv.addLayout(top)
        self.tune_tabs.setMinimumHeight(260)
        rv.addWidget(self.tune_tabs, 1)
        from ..explain import tag as _tag2
        _tag2(self.tune_section, "wiz:preview")
        h.addLayout(rv, 1)
        self.pages.addWidget(w)   # not wrapped in a scroll area: the left column scrolls, the graphs always fit

    def _enter_tune(self):
        multi = wd.supports_multi(self.kind)
        sig = (self.kind, self.drv.id) + ((self.multi["n"], self.multi["tweeter"]) if multi else ())
        if self.editing is not None and self.c is not None and sig != self._sig:
            # editing: keep every box setting, follow the new driver / woofer count / tweeter
            self.c.driver_id = self.drv.id
            if multi:
                self.c.n_woofers = self.multi["n"]
                new_tw = self.multi["tweeter"]
                if new_tw and new_tw != self.c.tweeter_id:
                    tw = self.lib.get(new_tw)
                    self.c.tweeter_id = tw.id
                    wd.ensure_cd_horn(self.c, tw)
                    self.c.xo_freq = (wd.recommended_xo(self.drv, tw) if self.multi["n"]
                                      else wd.recommended_hp(tw))
                    self.c.tweeter_level_db = wd.match_tweeter_level(self.c, self.drv, tw)
                elif not new_tw:
                    self.c.tweeter_id = None
            self._apply_counts(self.c)
            self._set_recommended_for_edit()
            self._sig = sig
        if self.c is None or sig != self._sig:
            self.c = wd.recommended(self.kind, self.drv)
            tw = None
            if multi:
                wd.scale_for_woofers(self.c, self.multi["n"])
                if self.multi["tweeter"]:
                    tw = self.lib.get(self.multi["tweeter"])
                    self.c.tweeter_id = tw.id
                    wd.ensure_cd_horn(self.c, tw)
                    self.c.xo_freq = (wd.recommended_xo(self.drv, tw) if self.multi["n"]
                                      else wd.recommended_hp(tw))
                if tw is not None:
                    self.c.tweeter_level_db = wd.match_tweeter_level(self.c, self.drv, tw)
            self._apply_counts(self.c)
            if self.kind in ("ported", "bandpass4"):   # the recommended port must fit in the enclosure
                wd.fit_port(self.c, self.drv)
            import copy
            self.rec = copy.deepcopy(self.c)
            self.rec_pred = wd.predict(self.rec, self.drv, tw=tw)
            self._sig = sig
        self._apply_counts(self.c)                # panels / counts changed on step 2 with the same drivers
        self.tune_title.setText("Tune the box")      # the same for every type (radiators are tuned here too)
        self._update_shape()              # the box-shape controls on this page: show the ones for this type
        self._build_tune_controls()
        self._update_tune()

    def _build_tune_controls(self):
        f = self.tune_form
        while f.rowCount():
            f.removeRow(0)
        c, u = self.c, self.units
        ls = LENGTH[u][0]
        lu = LENGTH[u][1]
        self.ctl = {}

        def add(key, label, widget, tip):
            lab = QLabel(label); lab.setToolTip(tip); widget.setToolTip(tip)
            f.addRow(lab, widget)
            self.ctl[key] = widget
            from ..explain import tag
            tag(widget, f"wiz:{key}"); tag(lab, f"wiz:{key}")
            if isinstance(widget, ValueSlider):
                widget.valueChanged.connect(lambda v, k=key: self._ctl_changed(k, v))

        if c.kind in ("sealed", "ported", "passive"):
            add("volume", "Enclosure size", ValueSlider(max(c.volume / 8, 0.002), max(c.volume * 10, 8.0), c.volume, " L", 1e-3),
                "Internal air volume")
            # the box's own outside dimensions: moving one changes the volume (and so the tuning port)
            self.dim_ctl = {}
            try:
                dims = wd.outer_dims(c, self.drv, self.tw)
            except Exception:  # noqa: BLE001
                dims = None
            if dims:
                from ..explain import tag as _tg
                for key, label, val in (("w", "Width", dims[0]), ("h", "Height", dims[1]), ("d", "Depth", dims[2])):
                    sl = ValueSlider(0.10, 2.5, val, f" {lu}", ls, decimals=2 if self.units == "in" else 1)
                    lab = QLabel(label); f.addRow(lab, sl)
                    lab.setToolTip("Outside dimension"); sl.setToolTip("Outside dimension")
                    _tg(sl, "wiz:dims"); _tg(lab, "wiz:dims")
                    sl.valueChanged.connect(self._dims_changed)
                    self.dim_ctl[key] = sl
        if c.kind == "ported":
            add("fb", "Tuning", ValueSlider(10, 150, c.fb, " Hz", 1, decimals=1),
                "Port tuning frequency")
            shp = QComboBox(); shp.addItems(["Round tube", "Slot along the bottom"])
            shp.setCurrentIndex(0 if c.port_shape == "round" else 1)
            shp.currentIndexChanged.connect(lambda i: self._ctl_changed("port_shape", "round" if i == 0 else "slot"))
            lab_shape = QLabel("Port style"); f.addRow(lab_shape, shp)
            from ..explain import tag as _tag
            _tag(shp, "wiz:port_shape"); _tag(lab_shape, "wiz:port_shape")
            add("port_diameter", "Port diameter", ValueSlider(0.02, 0.50, c.port_diameter, f" {lu}", ls, decimals=2),
                f"Quiet minimum: {fmt_len(wd.min_port_diameter(c, self.drv), u)}")
            add("slot_height", "Slot height", ValueSlider(0.01, 0.40, c.slot_height, f" {lu}", ls, decimals=2),
                "Slot opening height")
        if c.kind == "passive":
            add("fb", "Tuning", ValueSlider(10, 150, c.fb, " Hz", 1, decimals=1),
                "Box tuning; sets the add-on mass")
        if c.kind == "tl":
            add("line_length", "Line length", ValueSlider(0.4, 10.0, c.line_length, f" {lu}", ls, decimals=1),
                "Length along the folds")
            add("line_area_ratio", "Line area", ValueSlider(0.5, 3.0, c.line_area_ratio, " × cone", 1, log=False, decimals=2),
                "Line width vs cone area")
        if c.kind == "bandpass4":
            add("rear_volume", "Rear chamber", ValueSlider(max(c.rear_volume / 8, 0.002), max(c.rear_volume * 10, 0.6), c.rear_volume, " L", 1e-3),
                "Sealed chamber volume")
            add("front_volume", "Front chamber", ValueSlider(max(c.front_volume / 8, 0.002), max(c.front_volume * 10, 0.6), c.front_volume, " L", 1e-3),
                "Ported chamber volume")
            add("fb", "Tuning", ValueSlider(20, 200, c.fb, " Hz", 1), "Port tuning frequency")
            add("port_diameter", "Port diameter", ValueSlider(0.02, 0.50, c.port_diameter, f" {lu}", ls, decimals=2),
                "Port tube diameter")
        if c.kind == "paraflex":
            add("fb", "Low tuning", ValueSlider(12, 200, c.fb, " Hz", 1, decimals=1),
                "Long line (LTR) tuning")
            add("f_htr", "High tuning", ValueSlider(30, 600, c.f_htr, " Hz", 1, decimals=0),
                "Short line (HTR) tuning")
            add("line_area_ratio", "Line area", ValueSlider(0.8, 3.0, c.line_area_ratio, " × cone", 1, log=False,
                                                             decimals=2), "Line width vs cone area")
        add("power_w", "Power", ValueSlider(1, 5000, c.power_w, " W", 1, decimals=0),
            "Amplifier power for the checks")
        if wd.supports_multi(c.kind) and c.n_woofers >= 2:
            n = c.n_woofers
            opts = [("parallel", f"Parallel (impedance ÷ {n})"), ("series", f"Series (impedance × {n})")]
            if n >= 4 and n % 2 == 0:
                opts.append(("series_parallel", "Series-parallel (about one woofer's impedance)"))
            if c.woofer_wiring not in [k for k, _ in opts]:
                c.woofer_wiring = "parallel"
            wir = QComboBox(); wir.addItems([t for _, t in opts])
            wir.setCurrentIndex([k for k, _ in opts].index(c.woofer_wiring))
            wir.currentIndexChanged.connect(lambda i, o=opts: self._ctl_changed("woofer_wiring", o[i][0]))
            lab = QLabel("Woofer wiring"); f.addRow(lab, wir)
            from ..explain import tag as _t4
            _t4(wir, "wiz:woofer_wiring"); _t4(lab, "wiz:woofer_wiring")
        if wd.is_two_way(c):
            top = wd.hf_only(c)
            add("xo_freq", "High-pass" if top else "Crossover", ValueSlider(300, 8000, c.xo_freq, " Hz", 1, decimals=0),
                "Where the driver's high-pass starts" if top else "Where the woofers hand over to the tweeter")
            xt = QComboBox()
            for k, name in wd.XO_NAMES.items():
                xt.addItem(name, k)
            xt.setCurrentIndex(max(xt.findData(c.xo_type), 0))
            xt.currentIndexChanged.connect(lambda i, w=xt: self._ctl_changed("xo_type", w.itemData(i)))
            lab = QLabel("Filter"); f.addRow(lab, xt)
            add("tweeter_level_db", "Tweeter level", ValueSlider(-20, 6, c.tweeter_level_db, " dB", 1, log=False,
                                                                 decimals=1), "Trim to match the woofers")
            pol = QCheckBox("Invert tweeter polarity"); pol.setChecked(c.tweeter_polarity < 0)
            pol.toggled.connect(lambda on: self._ctl_changed("tweeter_polarity", -1 if on else 1))
            f.addRow(QLabel(""), pol)
            match = QPushButton("Match tweeter level"); match.setAutoDefault(False)
            match.clicked.connect(self._match_level)
            f.addRow(QLabel(""), match)
            if top:                         # nothing to level against or to invert relative to
                for w_ in (self.ctl["tweeter_level_db"], pol, match):
                    w_.setVisible(False)
                    lb_ = f.labelForField(w_)
                    if lb_ is not None:
                        lb_.setVisible(False)
            hz = QComboBox()
            cd = self.tw.kind == "compression"
            for k, name in wd.TWEETER_HORNS.items():
                if not (cd and k == "none"):          # a compression driver always needs its horn
                    hz.addItem(name, k)
            cur = wd.tweeter_horn_key(c.tweeter_horn, self.tw)
            if cur == "custom":
                hz.addItem("Your own (from the horn designer)", "custom")
            hz.setCurrentIndex(max(hz.findData(cur), 0))
            hz.setToolTip("A waveguide narrows and lifts the tweeter")
            hz.currentIndexChanged.connect(lambda i, w=hz: self._set_tweeter_horn(w.itemData(i)))
            hlab = QLabel("Horn / waveguide" if cd else "Tweeter waveguide"); f.addRow(hlab, hz)
            from ..devices.loading_dialog import summary as _ld_sum
            hd = self._front_row(f, "Tweeter front", _ld_sum(SimpleNamespace(horn=c.tweeter_horn,
                                                                              cover=c.tweeter_cover,
                                                                              device=c.tweeter_plug)), "tweeter")
            from ..explain import tag as _t8; _t8(hd, "device:horn")
            from ..explain import tag as _t6
            _t6(hz, "device:horn"); _t6(hlab, "device:horn")
            from ..explain import tag as _t5
            for wdg, k in ((xt, "wiz:xo_type"), (lab, "wiz:xo_type"), (pol, "wiz:tweeter_polarity"),
                           (match, "wiz:tweeter_level_db")):
                _t5(wdg, k)
        if wd.supports_multi(c.kind) and self.drv is not None and self.drv.kind == "woofer" and not wd.hf_only(c):
            from ..devices.loading_dialog import summary as _ld_sum2
            wb = self._front_row(f, "Woofer front", _ld_sum2(SimpleNamespace(horn=c.woofer_horn, cover=c.woofer_cover,
                                                                             device=c.woofer_plug)), "woofer")
            from ..explain import tag as _t7
            _t7(wb, "device:phase_plug")
        self._sync_port_rows()

    def _front_row(self, form, label: str, text: str, which: str):
        """A compact row: what sits in front of the drivers, and a button to change it."""
        row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
        lab = QLabel(text); lab.setObjectName("dim"); lab.setWordWrap(True)
        b = QPushButton("Change…"); b.setAutoDefault(False)
        b.setToolTip("Horn, waveguide, slotted horn or phase plug")
        b.clicked.connect(lambda: self._loading_dialog(which))
        hl.addWidget(lab, 1); hl.addWidget(b)
        form.addRow(QLabel(label), row)
        return b

    def _loading_dialog(self, which: str):
        """Horn / waveguide / slotted horn and phase plug for the tweeters or the woofers (all of them alike)."""
        from ..devices.loading_dialog import LoadingDialog
        c = self.c
        d = self.tw if which == "tweeter" else self.drv
        if d is None or c is None:
            return
        if which == "tweeter":
            inst = SimpleNamespace(label="Tweeter" if d.kind != "compression" else "Compression driver",
                                   driver_id=d.id, center=[0, 0, 0], axis=[0, 0, 1], horn=c.tweeter_horn,
                                   device=c.tweeter_plug, cover=c.tweeter_cover)
        else:
            inst = SimpleNamespace(label="Woofer", driver_id=d.id, center=[0, 0, 0], axis=[0, 0, 1],
                                   horn=c.woofer_horn, device=c.woofer_plug, cover=c.woofer_cover)
        dlg = LoadingDialog(d, inst, self.units, self, f_low=c.xo_freq if which == "tweeter" else None,
                            need_front=d.kind == "compression")
        if not dlg.exec():
            return
        r = dlg.records()
        if which == "tweeter":
            if r.get("driver_id"):                       # a newly designed compression driver
                self.lib = DriverLibrary()
                c.tweeter_id = r["driver_id"]
                self._tweeter_id = c.tweeter_id
                self.multi["tweeter"] = c.tweeter_id
                d = self.lib.get(c.tweeter_id)
                multi = wd.supports_multi(self.kind)
                self._sig = (self.kind, self.drv.id) + ((self.multi["n"], self.multi["tweeter"]) if multi else ())
            c.tweeter_horn, c.tweeter_cover, c.tweeter_plug = r["horn"], r["cover"], r["device"]
            if c.tweeter_horn is None and d.kind == "compression":
                c.tweeter_horn = wd.tweeter_horn_preset("rect", d)
            c.tweeter_level_db = wd.match_tweeter_level(c, self.drv, d)
        else:
            c.woofer_horn, c.woofer_plug, c.woofer_cover = r["horn"], r["device"], r["cover"]
        self._build_tune_controls()
        self._update_tune()

    def _horn_designer(self):
        """The full horn designer on the high-frequency driver's waveguide (profile, mouth, coverage)."""
        from types import SimpleNamespace
        from ..devices.horn_dialog import HornDialog
        tw = self.tw
        if tw is None:
            return
        inst = SimpleNamespace(label="Tweeter" if tw.kind != "compression" else "Compression driver",
                               horn=self.c.tweeter_horn, driver_id=tw.id, center=[0, 0, 0], axis=[0, 0, 1])
        dlg = HornDialog(tw, inst, self.units, self, f_low=self.c.xo_freq)
        if not dlg.exec():
            return
        rec = dlg.result_record()
        if rec is None and tw.kind == "compression":
            rec = wd.tweeter_horn_preset("rect", tw)
        self.c.tweeter_horn = rec
        self.c.tweeter_level_db = wd.match_tweeter_level(self.c, self.drv, tw)
        self._build_tune_controls()
        self._update_tune()

    def _set_tweeter_horn(self, key):
        """Fit (or remove) a waveguide on the tweeter and re-level it: the waveguide's gain (often 6-10 dB in the
        crossover region) would otherwise leave the tweeter far too loud."""
        if key == "custom" or self.tw is None:
            return
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)     # the waveguide's gain is solved once (~1-2 s)
        try:
            self.c.tweeter_horn = wd.tweeter_horn_preset(key, self.tw)
            self.c.tweeter_level_db = wd.match_tweeter_level(self.c, self.drv, self.tw)
        finally:
            QGuiApplication.restoreOverrideCursor()
        if "tweeter_level_db" in self.ctl:
            self.ctl["tweeter_level_db"].set_value(self.c.tweeter_level_db)
        self._update_tune()

    def _match_level(self):
        if self.tw is not None:
            self.c.tweeter_level_db = wd.match_tweeter_level(self.c, self.drv, self.tw)
            if "tweeter_level_db" in self.ctl:
                self.ctl["tweeter_level_db"].set_value(self.c.tweeter_level_db)
            self._update_tune()

    def _sync_port_rows(self):
        if "slot_height" in self.ctl:
            slot = self.c.port_shape == "slot"
            for key, show in (("slot_height", slot), ("port_diameter", not slot)):
                self.ctl[key].setVisible(show)
                self.tune_form.labelForField(self.ctl[key]).setVisible(show)

    def _dims_changed(self, *_):
        """Width / height / depth moved: the box becomes exactly that size; volume (and port) follow."""
        outer = tuple(self.dim_ctl[k].value() for k in ("w", "h", "d"))
        try:
            wd.set_outer_dims(self.c, self.drv, self.tw, outer)
        except Exception as e:  # noqa: BLE001
            self.checks.setText(f"<span style='color:{theme.current().error}'>{e}</span>")
            return
        if "volume" in self.ctl:
            self.ctl["volume"].set_value(self.c.volume)
        self._update_tune()
        self._refresh_dims()

    def _refresh_dims(self):
        """Show the dimensions the box really has (a driver or port may need more room than asked for)."""
        if not getattr(self, "dim_ctl", None):
            return
        try:
            dims = wd.outer_dims(self.c, self.drv, self.tw)
        except Exception:  # noqa: BLE001
            return
        for k, v in zip(("w", "h", "d"), dims):
            self.dim_ctl[k].set_value(v)

    def _ctl_changed(self, key, value):
        setattr(self.c, key, value)
        if key in ("volume", "n_pr", "pr_face", "pr_id"):
            QTimer.singleShot(0, self._refresh_dims)      # the dimensions scale with the volume (and radiators)
        if key == "port_shape":
            wd.fit_port(self.c, self.drv)        # the new port style must fit too
            QTimer.singleShot(0, self._build_tune_controls)   # sliders show the fitted size
        self._update_tune()

    def _reset_recommended(self):
        import copy
        self.c = copy.deepcopy(self.rec)
        self._apply_counts(self.c)
        self._build_tune_controls()
        self._update_tune()

    def _sketch_drivers(self, insts):
        """Every driver at its real position for the side-section sketch."""
        out = []
        for i in insts or []:
            try:
                d = self.lib.get(i["driver_id"])
            except Exception:  # noqa: BLE001
                continue
            out.append((i["center"], i["axis"], d.piston_radius, d.kind == "tweeter", d.kind == "passive"))
        return out or None

    def _update_tune_preview(self):
        """Redraw the live side-cut preview for the current slider values."""
        try:
            params, insts, info = wd.build(self.c, self.drv, self.tw)
        except Exception as e:  # noqa: BLE001  (the design doesn't fit yet: say so, keep the last drawing)
            self.tune_size.setText(f"Can't draw this yet: {e}")
            return
        self.tune_section.set(params, self.drv.piston_radius, None, self._sketch_drivers(insts))
        fr = wizard.frame(params)
        self.tune_size.setText("Outside " + " × ".join(fmt_len(x, self.units) for x in fr["outer"])
                               + f" · net {fmt_vol(info['net_volume'], self.units)}")

    def _update_tune(self):
        t = theme.current()
        c, d = self.c, self.drv
        self._update_tune_preview()
        try:
            pr = wd.predict(c, d, tw=self.tw)
        except Exception as e:  # noqa: BLE001
            self.checks.setText(f"<span style='color:{t.error}'>{e}</span>")
            return
        self.pred = pr
        f = pr["f"]
        before = getattr(self, "before", None)
        rp = before["pred"] if before is not None else self.rec_pred
        self.p_spl.getPlotItem().clear()
        rspl = rp["spl"]
        if len(rp["f"]) != len(f) or not np.allclose(rp["f"], f):   # e.g. one is a 2-way (to 20 kHz), one not
            rspl = np.interp(np.log(f), np.log(rp["f"]), rspl, left=np.nan, right=np.nan)
        self.p_spl.plot(f, rspl, pen=pk.pen(color=t.text_dim, width=1.4, style="dash"),
                        name="Before this edit" if before is not None else "Recommended", connect="finite")
        self.p_spl.plot(f, pr["spl"], pen=pk.pen(0, 2.6), name="Your design",
                        fillLevel=float(pr["spl"].min()) - 30, brush=pg.mkBrush(QColor(theme.BRAND_RED).red(), QColor(theme.BRAND_RED).green(), QColor(theme.BRAND_RED).blue(), 22))
        if pr["f3"]:
            self.p_spl.addItem(pg.InfiniteLine(np.log10(pr["f3"]), 90, pen=pg.mkPen(t.text_dim, style=Qt.DotLine),
                                               label=f"F3 {pr['f3']:.0f} Hz",
                                               labelOpts={"color": t.text, "position": 0.92, "fill": pg.mkBrush(0, 0, 0, 55)}))
        self.p_spl.setYRange(pr["ref"] - 30, max(pr["ref"] + 8, float(np.nanmax(pr["spl"])) + 3))
        self.p_x.getPlotItem().clear()
        self.p_x.plot(f, pr["x_mm"], pen=pk.pen(0, 2.4), name=f"At {c.power_w:.0f} W")
        if d.Xmax:
            pk.add_xmax_line(self.p_x.getPlotItem(), d.Xmax * 1e3, f"Xmax {d.Xmax * 1e3:.1f} mm")
        if pr.get("pr_x_mm") is not None:   # the passive radiators move too, often more than the woofer
            self.p_x.plot(f, pr["pr_x_mm"], pen=pk.pen(color=theme.BRAND_HOVER, width=1.8, style="dash"),
                          name="Radiator")
        self.p_v.getPlotItem().clear()
        if pr["port_v"] is not None:
            self.p_v.plot(f, pr["port_v"], pen=pk.pen(0, 2.4), name=f"At {c.power_w:.0f} W")
            pk.add_xmax_line(self.p_v.getPlotItem(), wd.PORT_NOISE, "noise onset ≈ 17 m/s")
        self.tune_tabs.setTabEnabled(2, pr["port_v"] is not None)
        self.p_z.getPlotItem().clear()
        self.p_z.plot(f, pr["Z"], pen=pk.pen(0, 2.2), name="|Z|")
        if c.kind in ("sealed", "ported", "passive"):
            size = fmt_vol(c.volume, self.units)
        elif c.kind == "tl":
            size = fmt_len(c.line_length, self.units) + " line"
        elif c.kind == "paraflex":
            size = fmt_len(pr["params"]["line_length"], self.units) + " line"
        else:
            size = fmt_vol(c.rear_volume + c.front_volume, self.units)
        f3 = f"{pr['f3']:.0f} Hz" if pr["f3"] else "—"
        self.big_numbers.setText(
            f'<table cellspacing="18"><tr>'
            f'<td><span style="color:{t.text_dim}">{'PLAYS DOWN TO' if pr.get('top_only') else 'BASS DOWN TO'} (−3 dB)</span><br>'
            f'<span style="font-family:{theme.SERIF};font-size:22pt">{f3}</span></td>'
            f'<td><span style="color:{t.text_dim}">SENSITIVITY</span><br>'
            f'<span style="font-family:{theme.SERIF};font-size:22pt">{pr["ref"]:.1f} dB</span></td>'
            f'<td><span style="color:{t.text_dim}">SIZE</span><br>'
            f'<span style="font-family:{theme.SERIF};font-size:22pt">{size}</span></td></tr></table>')
        if pr.get("two_way"):    # the woofer and tweeter shares, and the whole audio range
            self.p_spl.plot(f, pr["spl_woofer"], pen=pk.pen(color=theme.current().text_dim, width=1.2), name="Woofers")
            self.p_spl.plot(f, pr["spl_tweeter"], pen=pk.pen(color=theme.BRAND_HOVER, width=1.2, style="dash"), name="Tweeter")
            self.p_spl.getPlotItem().setXRange(np.log10(20), np.log10(20000), padding=0)
            if pr.get("Z_tweeter") is not None:
                self.p_z.plot(f, pr["Z_tweeter"], pen=pk.pen(color=theme.BRAND_HOVER, width=1.4, style="dash"), name="|Z| tweeter")
        else:
            self.p_spl.getPlotItem().enableAutoRange(axis="x")
        self._show_checks(wd.checks(c, d, pr, None, self.tw))

    def _show_checks(self, items):
        t = theme.current()
        sym = {"ok": (t.ok, "✓"), "warn": (t.warn, "!"), "error": (t.error, "✖")}
        self.checks.setText("<br>".join(f'<span style="color:{sym[l][0]};font-weight:700">{sym[l][1]}</span>&nbsp; {m}'
                                        for l, m in items))

    # ================================================================ 4 shape
    def _build_material_page(self):
        """Step 4: what the box is made of and how it is damped (wall thickness and panel losses, lining, stuffing)."""
        from speakersim.materials import damping as D
        from ..explain import tag
        w = QWidget(); v = QVBoxLayout(w)
        v.addWidget(_h("Box material & damping", "h1"))
        v.addWidget(_dim("What the box is made of and what goes inside it. Thicker, braced walls flex less; lining "
                         "on the walls soaks up the midrange reflections inside the box; stuffing (polyester fibre) "
                         "calms the box and line resonances and makes a sealed box act a little larger."))
        form = QFormLayout(); form.setHorizontalSpacing(14); form.setVerticalSpacing(12)
        ls = LENGTH[self.units][0]
        self.wall = ValueSlider(0.009, 0.05, 0.019, f" {LENGTH[self.units][1]}", ls, log=False, decimals=2)
        self.wall.valueChanged.connect(lambda val: self._shape_changed("wall", val))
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
        fw = QWidget(); fw.setLayout(form); fw.setMaximumWidth(760)
        v.addWidget(fw)
        self.m_note = QLabel(""); self.m_note.setWordWrap(True); self.m_note.setTextFormat(Qt.RichText)
        self.m_note.setMaximumWidth(760)
        v.addWidget(self.m_note)
        v.addStretch(1)
        self.damping = dict(D.DEFAULT)
        if self.editing is not None:
            self.damping.update(getattr(self.editing.sweep, "damping", None) or {})
        self.pages.addWidget(_scroll(w))

    def _enter_material(self):
        self._update_shape()       # the design as tuned (drivers, waveguide, port) is built from here on
        if self.c is not None and abs(self.wall.value() - self.c.wall) > 1e-6:
            self.wall.set_value(self.c.wall)
        lines = self.kind in ("tl", "paraflex")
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
        if self.c is not None and self.c.kind == "tl":   # the line model's loss follows the stuffing
            self.c.line_loss = {"none": 0.015, "loose": 0.015, "medium": 0.03, "tight": 0.06}[self.damping["fill"]]
        rho = D.FILLS[self.damping["fill"]][1]
        msg = ["The 3D simulation includes all of this: panel losses damp the box resonances, the lining is a sound "
               "absorbing surface on the inside walls and the stuffing a porous fill in the air (its flow resistance "
               "from the fibre density)."]
        if rho:
            msg.append(f"{rho:.0f} kg/m³ is about {rho * 0.001 * 28.3:.2f} lb per cubic foot of box.")
        if self.kind in ("ported", "bandpass4") and self.damping["fill"] == "tight":
            msg.append(f"<span style='color:{t.warn}'>Tight stuffing in a ported box also damps the port "
                       "resonance and lowers the bass output: loose or medium is usual.</span>")
        self.m_note.setText(" ".join(msg))

    def _build_shape_page(self):
        w = QWidget(); h = QHBoxLayout(w)
        left = QVBoxLayout()
        left.addWidget(_h("Driver layout", "h1"))
        left.addWidget(_dim("Drag the drivers and the port on the baffle, or pick an arrangement. The box size and "
                            "shape are set on the Tune step, its walls and damping on the step before this one. "
                            "Drivers you put on other panels (step 2) are centred there automatically."))
        form = QFormLayout()
        self.prop = QComboBox(); self.prop.addItems(list(wd.PROPORTIONS))
        self.prop.currentTextChanged.connect(lambda s: self._shape_changed("proportions", s))
        form.addRow("Proportions", self.prop)
        self._shape_form = form
        from ..explain import tag
        tag(self.prop, "wiz:proportions")
        self.folds = QComboBox(); self.folds.addItems(["Automatic"] + [str(i) for i in range(0, 7)])
        self.folds.currentIndexChanged.connect(lambda i: self._shape_changed("folds", None if i == 0 else i - 1))
        self.folds_label = QLabel("Line folds")
        form.addRow(self.folds_label, self.folds)
        tag(self.folds, "wiz:folds")
        self.pf_fold = QComboBox()
        self.pf_fold.addItems(["Horizontal shelves (classic)", "Vertical serpentine"])
        self.pf_fold.currentIndexChanged.connect(
            lambda i: self._shape_changed("pf_fold", ("horizontal", "vertical")[i]))
        self.pf_fold_label = QLabel("Long-line folding")
        form.addRow(self.pf_fold_label, self.pf_fold)
        tag(self.pf_fold, "wiz:pf_fold"); tag(self.pf_fold_label, "wiz:pf_fold")
        self.pf_orient = QComboBox()
        self.pf_orient.addItems(["Driver fires down · mouth at the bottom", "Driver fires up · mouth at the top"])
        self.pf_orient.currentIndexChanged.connect(
            lambda i: self._shape_changed("pf_orientation", ("down", "up")[i]))
        self.port_face = QComboBox(); self.port_face.addItems(["Front (baffle)", "Back (rear panel)"])
        self.port_face.currentIndexChanged.connect(
            lambda i: self._shape_changed("port_face", ("front", "back")[i]))
        self.port_face_label = QLabel("Port position")
        form.addRow(self.port_face_label, self.port_face)
        from ..explain import tag as _t6
        _t6(self.port_face, "wiz:port_face"); _t6(self.port_face_label, "wiz:port_face")
        self.pf_orient_label = QLabel("Orientation")
        form.addRow(self.pf_orient_label, self.pf_orient)
        tag(self.pf_orient, "wiz:pf_orientation"); tag(self.pf_orient_label, "wiz:pf_orientation")
        self.cav = QComboBox()
        self.cav.addItems(["None", "Against the 3rd harmonic", "Against the 5th harmonic", "Against the 3rd and 5th"])
        self.cav.currentIndexChanged.connect(
            lambda i: self._shape_changed("cavities", [[], [3], [5], [3, 5]][i]))
        self.cav_label = QLabel("Band-stop cavity")
        form.addRow(self.cav_label, self.cav)
        tag(self.cav, "wiz:cavity"); tag(self.cav_label, "wiz:cavity")
        # the box shape (proportions, port position, line folds...) is part of tuning: shown on the Tune step
        shape_box = QWidget(); sbx = QVBoxLayout(shape_box); sbx.setContentsMargins(0, 6, 0, 0)
        sbx.addWidget(_h("Box shape"))
        sbx.addLayout(form)
        self.fix_btn = QPushButton("Make the port fit automatically"); self.fix_btn.setObjectName("primary")
        self.fix_btn.clicked.connect(self._fix_port)
        sbx.addWidget(self.fix_btn)
        self.dims = QLabel(""); self.dims.setTextFormat(Qt.RichText); self.dims.setWordWrap(True)
        sbx.addWidget(self.dims)
        self._tune_left.insertWidget(3, shape_box)
        self.shape_checks = QLabel(""); self.shape_checks.setTextFormat(Qt.RichText); self.shape_checks.setWordWrap(True)
        left.addWidget(self.shape_checks)
        left.addStretch(1)
        lw = QWidget(); lw.setLayout(left); lw.setMaximumWidth(420)
        h.addWidget(lw)
        views = QSplitter(Qt.Vertical)
        from PySide6.QtWidgets import QTabWidget
        from .baffle_editor import BaffleEditor
        self.shape_tabs = QTabWidget()
        self.baffle = BaffleEditor()
        self.baffle.layoutChanged.connect(self._layout_changed)
        self.baffle.arrangementChanged.connect(self._arrangement_changed)
        self.baffle.resetRequested.connect(self._layout_reset)
        self.shape_tabs.addTab(self.baffle, "Baffle layout (drag to place)")
        sec_box = QWidget(); sb = QVBoxLayout(sec_box); sb.setContentsMargins(0, 0, 0, 0)
        self.section = SectionView()
        sb.addWidget(self.section, 1)
        self.shape_tabs.addTab(sec_box, "Side section (to scale)")
        views.addWidget(self.shape_tabs)
        from pyvistaqt import QtInteractor
        box3d = QWidget(); b3 = QVBoxLayout(box3d); b3.setContentsMargins(0, 0, 0, 0)
        b3.addWidget(_dim("3D PREVIEW (drag to orbit)"))
        self.view3d = QtInteractor(box3d, auto_update=False)
        self.view3d.set_background(theme.current().view_bottom, top=theme.current().view_top)
        from ..viewport.lighting import studio_lighting
        studio_lighting(self.view3d)
        b3.addWidget(self.view3d.interactor, 1)
        views.addWidget(box3d)
        views.setSizes([560, 340]); views.setStretchFactor(0, 3); views.setStretchFactor(1, 2)
        h.addWidget(views, 1)
        self.pages.addWidget(_scroll(w))

    def _layout_changed(self, pos):
        if self.c is not None:
            self.c.layout = dict(pos)
            self._debounce.start()

    def _arrangement_changed(self, arr):
        if self.c is not None:
            self.c.arrangement = arr
            self.c.layout = {}
            self._update_shape()

    def _layout_reset(self):
        if self.c is not None:
            self.c.layout = {}
            self._update_shape()

    def _shape_changed(self, key, value):
        if self.c is None:
            return
        if key == "proportions":
            if value.startswith("Custom"):
                return
            self.c.fixed_dims = False          # a preset: back to automatic sizing
        setattr(self.c, key, value)
        self._debounce.start()
        if self.pages.currentIndex() == 2:     # the shape controls sit on the Tune step: update its prediction
            self._update_tune()

    def _fix_port(self):
        wd.fit_port(self.c, self.drv)
        self._update_shape()

    def _update_shape(self):
        if self.c is None or self.drv is None:
            return
        t = theme.current()
        u = self.units
        lines = self.c.kind in ("tl", "paraflex")
        self.prop.setVisible(not lines)
        self._shape_form.labelForField(self.prop).setVisible(not lines)
        custom = "Custom (your width / height / depth)"
        self.prop.blockSignals(True)
        if isinstance(self.c.proportions, (list, tuple)):
            if self.prop.findText(custom) < 0:
                self.prop.addItem(custom)
            self.prop.setCurrentText(custom)
        else:
            i = self.prop.findText(custom)
            if i >= 0:
                self.prop.removeItem(i)
            self.prop.setCurrentText(self.c.proportions)
        self.prop.blockSignals(False)
        self.folds.setVisible(lines)
        self.folds_label.setVisible(lines)
        pf = self.c.kind == "paraflex"
        for wdg in (self.pf_fold, self.pf_fold_label, self.pf_orient, self.pf_orient_label):
            wdg.setVisible(pf)
        for wdg in (self.cav, self.cav_label):
            wdg.setVisible(lines)
        want = {(): 0, (3,): 1, (5,): 2, (3, 5): 3}.get(tuple(self.c.cavities or ()), 0)
        if self.cav.currentIndex() != want:
            self.cav.blockSignals(True); self.cav.setCurrentIndex(want); self.cav.blockSignals(False)
        rp = self.c.kind == "ported" and self.c.port_shape == "round"
        for wdg in (self.port_face, self.port_face_label):
            wdg.setVisible(rp)
        if rp and self.port_face.currentIndex() != (1 if self.c.port_face == "back" else 0):
            self.port_face.blockSignals(True)
            self.port_face.setCurrentIndex(1 if self.c.port_face == "back" else 0)
            self.port_face.blockSignals(False)
        if pf:
            for combo, val in ((self.pf_fold, ("horizontal", "vertical").index(self.c.pf_fold)),
                               (self.pf_orient, ("down", "up").index(self.c.pf_orientation))):
                if combo.currentIndex() != val:
                    combo.blockSignals(True); combo.setCurrentIndex(val); combo.blockSignals(False)
        try:
            self.params, self.insts, self.info = wd.build(self.c, self.drv, self.tw)
            self.inst = self.insts[0]
        except Exception as e:  # noqa: BLE001
            self.shape_checks.setText(f"<span style='color:{t.error}'>Could not size the enclosure: {e}</span>")
            return
        p, info = self.params, self.info
        fr = wizard.frame(p)
        rows = [("Outside (W × H × D)", " × ".join(fmt_len(x, u) for x in fr["outer"])),
                ("Inside (W × H × D)", " × ".join(fmt_len(x, u) for x in p["inner"])),
                ("Net volume", fmt_vol(info["net_volume"], u))]
        if "port_length" in info:
            ok = np.isfinite(info["port_length"]) and np.isfinite(info["fb"])
            rows.append(("Port length", fmt_len(info["port_length"], u) if ok else "too big for the box"))
            rows.append(("Tuning", f"{info['fb']:.1f} Hz" if ok else "—"))
        if p["type"] == "tl":
            rows += [("Line length", fmt_len(info["line_length"], u)), ("Line folds", str(p["tl"]["folds"])),
                     ("Quarter-wave", f"{info['f_quarter']:.0f} Hz"), ("Mouth", info["mouth"])]
        elif p["type"] == "paraflex":
            rows += [("Long line (LTR)", f"{fmt_len(info['ltr_length'], u)} · {info['fb']:.0f} Hz"),
                     ("Short line (HTR)", f"{fmt_len(info['htr_length'], u)} · {info['f_quarter']:.0f} Hz"),
                     ("Shared to the mouth", fmt_len(info["shared_length"], u)),
                     ("Folds", f"{info['folds']} ({'vertical' if info['fold'] == 'vertical' else 'horizontal'})"),
                     ("Mouth", "top of the front" if info["orientation"] == "up" else "bottom of the front")]
        for cv in info.get("cavities") or []:
            rows.append((cv["label"], f"{cv['f']:.0f} Hz · {fmt_vol(cv['volume'], u)} pod on the side"))
        for prob in info.get("cavity_problems") or []:
            rows.append(("Cavity", f"<span style='color:{t.warn}'>{prob}</span>"))
        self.dims.setText("<table cellspacing='4'>" + "".join(
            f"<tr><td style='color:{t.text_dim};padding-right:14px'>{a}</td><td><b>{b}</b></td></tr>" for a, b in rows)
            + "</table>")
        pred = wd.predict(self.c, self.drv, p["inner"][0], info={**info, "outer_w": fr["outer"][0]}, tw=self.tw)
        items = [x for x in wd.checks(self.c, self.drv, pred, info, self.tw) if x[0] != "ok" or "Bass" in x[1]]
        self._show_checks_into(self.shape_checks, items)
        self.fix_btn.setVisible(info.get("port_fits") is False)
        self.section.set(p, self.drv.piston_radius, u, self._sketch_drivers(self.insts))
        self._update_baffle(p, info)
        self._update_3d()

    def _update_baffle(self, p, info):
        """Feed the baffle editor: drivers + front port from the layout, or the rear port on the back view."""
        multi = wd.supports_multi(self.c.kind)
        self.shape_tabs.setTabVisible(0, multi)
        if not multi:
            self.shape_tabs.setCurrentIndex(1)
            return
        fr = wizard.frame(p)
        W, H, _ = fr["outer"]
        items = [tuple(it) for it in info.get("layout_items", [])]
        pos = dict(info.get("layout", {}))
        rear = None
        port = p.get("port") or {}
        if port.get("shape") == "round" and port.get("face") == "back":
            r_out = port["radius"] + wizard.PORT_TUBE_WALL
            rear = ("P", r_out, "Port")
            pos["P"] = [port["x"], port["y"]]
        self.baffle.set_data(W, H, p.get("wall", 0.019), items, pos, self.units, rear, self.c.arrangement,
                             wd.is_two_way(self.c))

    def _show_checks_into(self, lab, items):
        t = theme.current()
        sym = {"ok": (t.ok, "✓"), "warn": (t.warn, "!"), "error": (t.error, "✖")}
        lab.setText("<br>".join(f'<span style="color:{sym[l][0]};font-weight:700">{sym[l][1]}</span>&nbsp; {m}'
                                for l, m in items))

    def _update_3d(self):
        import pyvista as pv
        from speakersim.geometry.tessellate import tessellate_occ
        from speakersim.geometry import occ_builder as ob
        t = theme.current()
        v = self.view3d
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
        v.add_mesh(pd, color=t.enclosure, opacity=0.72, smooth_shading=True, **CABINET)
        v.add_mesh(pd.extract_feature_edges(35, boundary_edges=True, manifold_edges=False, non_manifold_edges=False),
                   color=t.edge, line_width=1.2)
        for ins in self.insts:
            dd = self.lib.get(ins["driver_id"])
            a = dd.piston_radius
            ax = np.array(ins["axis"], float)
            front = np.array(ins["center"], float) + 0.005 * ax
            v.add_mesh(pv.Disc(center=front, inner=a * 0.86, outer=a, normal=ax, c_res=64), color=theme.BRAND_RED)
            if dd.kind == "tweeter":   # a dome, not a cone
                v.add_mesh(pv.Sphere(radius=a * 0.86, center=front - ax * a * 0.55, phi_resolution=24,
                                     theta_resolution=24), color=t.cone)
            if ins.get("horn"):        # the waveguide on the baffle's front face
                from speakersim.geometry import horn as hm
                face = np.array(ins["center"], float) + 0.5 * float(self.params.get("wall", 0.019)) * ax
                V, F = hm.surface_mesh(hm.from_record(ins["horn"]), face, ax, 96)
                v.add_mesh(pv.PolyData(V, np.c_[np.full(len(F), 3), F].ravel()), color="#2b2b2f", specular=0.5)
            else:
                v.add_mesh(pv.Cone(center=front - ax * a * 0.1, direction=-ax, height=a * 0.2, radius=a * 0.86,
                                   resolution=64, capping=False), color=t.cone)
        b = pd.bounds
        ctr = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])
        v.camera_position = [tuple(ctr + np.array([0.75, 0.55, 1.25])), tuple(ctr), (0, 1, 0)]
        v.reset_camera()
        v.render()

    # ================================================================ 5 review
    def _build_review_page(self):
        w = QWidget(); v = QVBoxLayout(w)
        self.review_title = _h("Review & create", "h1")
        v.addWidget(self.review_title)
        form = QFormLayout()
        self.name = QLineEdit()
        form.addRow("Project name", self.name)
        v.addLayout(form)
        self.review_hint = _dim("After you create the design, the next steps follow the bar at the top: Crossover "
                                "(when the speaker has more than one driver), then Simulation, where you set the "
                                "frequency range and run the 3D simulation.")
        v.addWidget(self.review_hint)
        from ..explain import tag as _tag
        _tag(self.name, "wiz:project_name")
        v.addSpacing(10)
        self.summary = QLabel(""); self.summary.setTextFormat(Qt.RichText); self.summary.setWordWrap(True)
        v.addWidget(self.summary)
        v.addStretch(1)
        self.pages.addWidget(_scroll(w))

    def _drivers_text(self):
        n = self.c.n_woofers if (self.c is not None and wd.supports_multi(self.kind)) else 1
        txt = (f"{n} × " if n > 1 else "") + f"{self.drv.manufacturer} {self.drv.model}"
        if self.tw is not None:
            txt += f" + {self.tw.manufacturer} {self.tw.model} tweeter"
        return txt

    def _enter_review(self):
        self._update_shape()
        t = theme.current()
        if not self.name.text():
            self.name.setText(f"{TYPE_TEXT[self.kind][0]} · {self.drv.model}")
        pr = wd.predict(self.c, self.drv, self.params["inner"][0], info=self.info, tw=self.tw) if self.params \
            else self.pred
        items = wd.checks(self.c, self.drv, pr, self.info, self.tw)
        errors = [m for l, m in items if l == "error"]
        self.b_next.setEnabled(not errors)
        if getattr(self, "before", None) is not None:
            err = ("<p style='color:%s'>Fix these before applying:<br>%s</p>" % (t.error, "<br>".join(errors))
                   if errors else "")
            self.summary.setText(err + self._review_edit(t))
            return
        self.summary.setText(
            f"<p><b>{TYPE_TEXT[self.kind][0]}</b> with <b>{self._drivers_text()}</b>.</p>"
            + self.dims.text() + self._role_text()
            + ("<p style='color:%s'>Fix these before creating:<br>%s</p><p>Use <b>Back</b> (or click a step on the "
               "left) to change the design; on <b>Shape &amp; size</b>, <b>Make the port fit automatically</b> fixes a "
               "round port that is too long.</p>" % (t.error, "<br>".join(errors)) if errors else
               # same rule as the Setup checklist: more than one driver -> the Crossover step comes next
               ("<p>Next, set up the crossover on the <b>Crossover</b> page: how the drivers share the frequency "
                "range (templates, active or passive, every part adjustable). Then the 3D simulation on the "
                "<b>Simulation</b> page computes the real acoustic behaviour.</p>" if len(self.insts or []) > 1 else
                "<p>Next, on the <b>Simulation</b> page, the 3D simulation computes the real acoustic behaviour "
                "(enclosure resonances, baffle and port effects, directivity). A single driver needs no crossover; "
                "you can still add a low-pass or high-pass filter on the <b>Crossover</b> page.</p>")))

    def _role_text(self) -> str:
        """The speaker role the new design will get (project/role.py), worked out like the app does."""
        try:
            from speakersim.project import role as R
            from speakersim.project.design_edit import wizard_crossover
            insts = [DriverInstance(**i) for i in (self.insts or [])]
            p = Project(enclosure=EnclosureSpec(kind="wizard", params=self.params or {}), drivers=insts)
            p.crossover = wizard_crossover(self.c, insts, self.lib) or {}
            r, why = R.infer_role(p, self.lib)
        except Exception:  # noqa: BLE001
            return ""
        return (f"<p>Speaker role: <b>{R.LABEL[r]}</b> ({why}). It picks the key metrics and graphs in Analysis "
                "and the simulated frequency range; change it any time under <b>Speaker role</b> in the Design "
                "panel.</p>")

    def _load_for_edit(self, start):
        """Open the wizard on an existing design: its choices, drivers and name; the box type locked."""
        p = self.editing
        enc = p.enclosure
        ids = [d.driver_id for d in p.drivers]
        if enc.wizard_choice:
            c = wd.choice_from_dict(enc.wizard_choice)
        else:
            c = wd.choice_from_design(enc.params, ids, self.lib)
        self.kind = c.kind
        for card in self.findChildren(TypeCard):
            card.setChecked(card.kind == self.kind)
            card.setEnabled(card.kind == self.kind)
        it = self.steps.item(0)
        if it is not None:
            it.setText("  1   Type (fixed)")
            it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
        self.drv = self.lib.get(c.driver_id) if c.driver_id else self.lib.get(ids[0])
        c.driver_id = self.drv.id
        # what sits in front of the drivers, as edited in their properties, is the one to keep
        for d in p.drivers:
            if c.tweeter_id and d.driver_id == c.tweeter_id:
                c.tweeter_horn = dict(d.horn) if d.horn else None
                c.tweeter_cover = dict(d.cover) if getattr(d, "cover", None) else None
                c.tweeter_plug = dict(d.device) if getattr(d, "device", None) else None
                break
        for d in p.drivers:
            if d.driver_id == c.driver_id:
                c.woofer_horn = dict(d.horn) if d.horn else None
                c.woofer_cover = dict(d.cover) if getattr(d, "cover", None) else None
                c.woofer_plug = dict(d.device) if getattr(d, "device", None) else None
                break
        self.c = c
        multi = wd.supports_multi(self.kind)
        self._tweeter_id = c.tweeter_id if multi else None
        if hasattr(self, "n_woof"):
            self.n_woof.blockSignals(True); self.n_woof.setCurrentIndex(max(0, int(c.n_woofers)))
            self.n_woof.blockSignals(False)
        self.multi = {"n": int(c.n_woofers) if multi else 1, "tweeter": self._tweeter_id,
                      "nt": wd.n_tweeters(c), "npr": max(1, int(c.n_pr)), "pr": c.pr_id, "faces": dict(c.faces or {})}
        if self.kind == "passive" and c.pr_face != "front":
            for k in range(max(1, int(c.n_pr))):
                self.multi["faces"].setdefault(f"R{k + 1}", c.pr_face)
        self._pr_user = bool(c.pr_id)
        if hasattr(self, "n_tw"):
            self._set_counts_ui()
        self._sig = (self.kind, self.drv.id) + ((self.multi["n"], self.multi["tweeter"]) if multi else ())
        self._set_recommended_for_edit()
        self._fill_drivers()
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).data(Qt.UserRole) == self.drv.id:
                self.table.blockSignals(True); self.table.selectRow(r); self.table.blockSignals(False)
                break
        if hasattr(self, "_sync_multi_ui"):
            self._sync_multi_ui()
        self._update_driver_verdict()
        self.name.setText(p.name)
        import copy
        self.before = {"c": copy.deepcopy(c), "drv": self.drv, "tw": self.tw, "multi": dict(self.multi),
                       "pred": wd.predict(c, self.drv, tw=self.tw)}
        self.before["rows"] = self._key_numbers(c, self.drv, self.tw, enc.params, wizard.describe(enc.params),
                                                self.before["pred"])
        self.driver_title.setText("Change the drivers")
        self.tune_hint.setText("Move the sliders and watch the prediction. The dashed curve is your design as it was "
                               "before this edit.")
        self.b_undo_edit.setVisible(True)
        self.review_title.setText("Review your changes")
        self.review_hint.setText("Apply changes updates the box and drivers of the open project. Everything else you "
                                 "set up stays: the crossover parts, drive levels, room placement, probes and "
                                 "simulation settings.")
        self._goto({"driver": 1, "tune": 2, "material": 3, "shape": 4}.get(start or "tune", 2))

    def _key_numbers(self, c, drv, tw, params, info, pred) -> list:
        """[(label, text)]: the numbers the edit review compares before and after."""
        u = self.units
        n = c.n_woofers if wd.supports_multi(c.kind) else 1
        drivers = (f"{n} × " if n > 1 else "") + f"{drv.manufacturer} {drv.model}"
        if tw is not None:
            drivers += f" + {tw.manufacturer} {tw.model}"
        rows = [("Drivers", drivers),
                ("Outside (W × H × D)", " × ".join(fmt_len(x, u) for x in wizard.frame(params)["outer"])),
                ("Net volume", fmt_vol(info["net_volume"], u))]
        if "fb" in info and np.isfinite(info.get("fb", np.nan)):
            rows.append(("Tuning", f"{info['fb']:.1f} Hz"))
        rows += [("Bass down to (−3 dB)", f"{pred['f3']:.0f} Hz" if pred.get("f3") else "—"),
                 ("Sensitivity", f"{pred['ref']:.1f} dB")]
        if tw is not None and wd.is_two_way(c):
            rows.append(("Crossover", f"{c.xo_type.upper()} at {c.xo_freq:.0f} Hz, tweeter {c.tweeter_level_db:+.1f} dB"
                         + (", inverted" if c.tweeter_polarity < 0 else "")))
        return rows

    def _restore_before(self):
        """Editing: put the design back as it was when the wizard opened (box, drivers, crossover settings)."""
        import copy
        b = self.before
        self.c = copy.deepcopy(b["c"])
        self.drv = b["drv"]
        self.multi = copy.deepcopy(b["multi"])
        self._tweeter_id = self.multi.get("tweeter")
        self._set_counts_ui()
        self.n_woof.blockSignals(True); self.n_woof.setCurrentIndex(max(0, self.multi["n"]))
        self.n_woof.blockSignals(False)
        multi = wd.supports_multi(self.kind)
        self._sig = (self.kind, self.drv.id) + ((self.multi["n"], self.multi["tweeter"]) if multi else ())
        self._set_recommended_for_edit()
        self._sync_multi_ui()
        self._update_driver_verdict()
        self._fill_drivers()
        self._build_tune_controls()
        self._update_tune()

    def _review_edit(self, t):
        """The edit review: before / after of the key numbers, and what Apply changes does to the project."""
        import copy

        from speakersim.project.design_edit import apply_wizard_edit
        pr = wd.predict(self.c, self.drv, self.params["inner"][0], info=self.info, tw=self.tw)
        after = dict(self._key_numbers(self.c, self.drv, self.tw, self.params, self.info, pr))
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
        try:     # what happens to the crossover: the same function Apply changes uses, on a copy
            trial = copy.deepcopy(self.editing)
            notes = apply_wizard_edit(trial, {"params": self.params, "insts": list(self.insts), "name": "",
                                              "choice": wd.choice_to_dict(self.c)}, self.lib)
        except Exception:  # noqa: BLE001
            notes = []
        if notes:
            html += "<p><b>Crossover:</b> " + "; ".join(n.replace("crossover ", "", 1) for n in notes) + ".</p>"
        else:
            html += "<p><b>Crossover:</b> unchanged.</p>"
        nruns = len(self.editing.runs)
        if nruns:
            html += (f"<p>Your {nruns} simulation run{'s' if nruns > 1 else ''} stay in the project for comparison, "
                     "but show the design before this edit: run the simulation again on the <b>Simulation</b> page "
                     "to see the change.</p>")
        return html

    def _set_recommended_for_edit(self):
        """The recommendation to compare an edited design with: the recommended box for the same drivers (woofer
        count and tweeter too, so both curves cover the same range)."""
        multi = wd.supports_multi(self.kind)
        rec = wd.recommended(self.kind, self.drv)
        tw = self.tw
        if multi:
            wd.scale_for_woofers(rec, self.multi["n"])
            if tw is not None:
                rec.tweeter_id = tw.id
                wd.ensure_cd_horn(rec, tw)
                rec.xo_freq = wd.recommended_xo(self.drv, tw) if self.multi["n"] else wd.recommended_hp(tw)
                rec.tweeter_level_db = wd.match_tweeter_level(rec, self.drv, tw)
        if self.kind in ("ported", "bandpass4"):
            wd.fit_port(rec, self.drv)
        self.rec = rec
        self.rec_pred = wd.predict(rec, self.drv, tw=tw)

    def _create(self):
        if self.editing is not None:   # apply to the open project instead of making a new one
            self.edit_result = {"params": self.params, "insts": list(self.insts), "name": self.name.text().strip(),
                                "choice": wd.choice_to_dict(self.c), "damping": dict(self.damping)}
            self.accept()
            return
        insts = [DriverInstance(**i) for i in self.insts]
        p = Project(name=self.name.text() or "New design", units=self.units,
                    enclosure=EnclosureSpec(kind="wizard", params=self.params), drivers=insts)
        from speakersim.project.design_edit import wizard_crossover
        xo = wizard_crossover(self.c, insts, self.lib)
        if xo:
            p.crossover = xo
        # simulation settings: the suggested ones (the Simulation page edits them)
        from speakersim.project import estimate
        from speakersim.project.pipeline import fem_top
        from ..panels.preferences import fem_fmax_default
        sg = estimate.suggested(p, self.lib, fem_fmax_default(p))
        p.sweep.f_min, p.sweep.f_max, p.sweep.fem_fmax = sg["f_min"], sg["f_max"], sg["fem_fmax"]
        p.sweep.points_per_octave = sg["points_per_octave"]
        p.mesh.elements_per_wavelength = sg["elements_per_wavelength"]
        p.mesh.f_max = fem_top(p)
        p.notes = f"Created with the design wizard ({TYPE_TEXT[self.kind][0]})."
        pubd = getattr(self, "_published_note", None)
        if pubd is not None and pubd.driver_id == self.drv.id and pubd.kind == self.kind:
            p.notes += f" Started from a published design: {pubd.published} Source: {pubd.source}"
        p.enclosure.wizard_choice = wd.choice_to_dict(self.c)
        p.sweep.damping = dict(self.damping)
        self.project = p
        self.accept()

    def closeEvent(self, e):
        self.view3d.close()
        super().closeEvent(e)

    def done(self, r):
        try:
            self.view3d.close()
        except Exception:
            pass
        super().done(r)
