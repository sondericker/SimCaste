"""ELI5 help: press F1 (or the ELI5 button) to get a plain-language explanation of whatever is
selected (or, if nothing explainable is selected, whatever is under the mouse).

Widgets carry a topic key in the Qt property "eli5" (see explain_kb.py); a widget without one
inherits its nearest tagged ancestor, so tagging a panel covers everything inside it.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFormLayout, QFrame, QLabel, QPushButton, QToolButton, QVBoxLayout,
                               QWidget)

from . import theme
from .explain_kb import T, brief, topic_for_label

PROP = "eli5"


def tag(widget, key):
    """Attach a topic to a widget (and, implicitly, everything inside it)."""
    if widget is not None and key:
        widget.setProperty(PROP, key)
        # brief, non-intrusive tooltip on controls and labels only (never on whole panels/cards)
        if key.split(":")[0] in LEAF and not widget.toolTip() and key in T:
            widget.setToolTip(brief(key) + "  ·  F1 explains")
    return widget


LEAF = {"param", "wiz", "metric", "view", "drive", "tool", "sweep", "mesh", "place", "type", "act"}


def tag_form(form: QFormLayout, prefix_map=None):
    """Tag each field of a form from its label text (for pages built generically)."""
    try:
        n = form.rowCount()
    except RuntimeError:  # the page was replaced before this ran
        return
    for r in range(n):
        lab = form.itemAt(r, QFormLayout.LabelRole)
        fld = form.itemAt(r, QFormLayout.FieldRole)
        if lab is None or fld is None or lab.widget() is None:
            continue
        key = topic_for_label(lab.widget().text())
        if key:
            w = fld.widget()
            if w is not None and w.property(PROP) is None:
                tag(w, key)
                if isinstance(w, QLabel):
                    w.setFocusPolicy(Qt.ClickFocus)
            tag(lab.widget(), key)


def topic_of(widget):
    w = widget
    while w is not None:
        k = w.property(PROP)
        if k and k in T:
            return k
        w = w.parentWidget()
    return None


class ExplainCard(QFrame):
    """The pop-up: a soft card that gently explains one topic."""

    def __init__(self, key, anchor: QPoint | None = None):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        t = theme.current()
        title, plain, why, typical = T[key]
        self.setObjectName("eli5card")
        self.setStyleSheet(f"""
            QFrame#eli5card {{ background: {t.panel}; border: 1px solid {t.accent}; border-radius: 12px; }}
            QLabel {{ background: transparent; }}
            QLabel#k {{ color: {t.accent}; font-size: 8pt; font-weight: 700; letter-spacing: 2px; }}
            QLabel#h {{ font-family: "{theme.SERIF}"; font-size: 16pt; color: {t.text}; }}
            QLabel#b {{ font-size: 10.5pt; color: {t.text}; }}
            QLabel#s {{ font-size: 9.5pt; color: {t.text_dim}; }}
        """)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(8)
        k = QLabel("EXPLAIN LIKE I'M FIVE"); k.setObjectName("k"); v.addWidget(k)
        h = QLabel(title); h.setObjectName("h"); h.setWordWrap(True); v.addWidget(h)
        b = QLabel(plain); b.setObjectName("b"); b.setWordWrap(True); v.addWidget(b)
        for head, text in (("Why it matters", why), ("Good to know", typical)):
            if text:
                lab = QLabel(f"<b style='color:{t.text}'>{head}.</b> {text}")
                lab.setObjectName("s"); lab.setWordWrap(True); lab.setTextFormat(Qt.RichText)
                v.addWidget(lab)
        close = QPushButton("Got it"); close.setObjectName("primary"); close.clicked.connect(self.close)
        v.addWidget(close, 0, Qt.AlignRight)
        self.setFixedWidth(430)
        self.adjustSize()
        pos = anchor or QCursor.pos()
        scr = QApplication.screenAt(pos) or QApplication.primaryScreen()
        g = scr.availableGeometry()
        x = min(max(pos.x() + 16, g.left() + 8), g.right() - self.width() - 8)
        y = min(max(pos.y() + 16, g.top() + 8), g.bottom() - self.height() - 8)
        self.move(x, y)


class ExplainManager(QObject):
    """Tracks what is explainable, drives the ELI5 button and opens cards on F1."""
    topicChanged = Signal(object)  # key or None

    def __init__(self, window, button: QToolButton):
        super().__init__(window)
        self.window = window
        self.button = button
        self.key = None
        self._flash_n = 0
        self._flash = QTimer(self); self._flash.setInterval(130); self._flash.timeout.connect(self._flash_step)
        self._hover = QTimer(self); self._hover.setInterval(350); self._hover.timeout.connect(self._poll_hover)
        self._hover.start()
        QApplication.instance().focusChanged.connect(self._focus_changed)
        QApplication.instance().installEventFilter(self)
        sc = QShortcut(QKeySequence(Qt.Key_F1), window)
        sc.setContext(Qt.ApplicationShortcut)
        sc.activated.connect(self.explain)
        button.clicked.connect(self.explain)
        self._style(False)

    # ---------------------------------------------------------------- tracking
    def _focus_changed(self, _old, new):
        k = topic_of(new) if new is not None else None
        if k and k != self.key:
            self._set(k, flash=True)

    def eventFilter(self, obj, ev):
        # a click on any tagged (even non-focusable) widget counts as "picking" it
        if ev.type() == QEvent.MouseButtonPress and isinstance(obj, QWidget) and obj.window() is self.window:
            k = topic_of(obj)
            if k and k != self.key:
                self._set(k, flash=True)
        return False

    def _poll_hover(self):
        if self.key is None:
            w = QApplication.widgetAt(QCursor.pos())
            k = topic_of(w) if w is not None and w.window() is self.window else None
            self._style(bool(k), hover=True)

    def _set(self, key, flash=False):
        self.key = key
        self.button.setToolTip(f"Explain: {T[key][0]}  (F1)" if key else "Explain the selected thing (F1)")
        self.topicChanged.emit(key)
        if flash and key:
            self._flash_n = 6
            self._flash.start()
        else:
            self._style(bool(key))

    def _flash_step(self):
        self._flash_n -= 1
        self._style(True, lit=self._flash_n % 2 == 1)
        if self._flash_n <= 0:
            self._flash.stop()
            self._style(True)

    def _style(self, available, lit=False, hover=False):
        t = theme.current()
        if lit:
            css = f"background: {theme.BRAND_HOVER}; color: #fff; border: 1px solid #fff;"
        elif available:
            css = f"background: {theme.BRAND_DARK}; color: #fff; border: 1px solid {t.accent};"
        else:
            css = "background: transparent; color: #6a6a70; border: 1px solid #2a2a2e;"
        self.button.setStyleSheet(f"QToolButton {{ {css} border-radius: 5px; padding: 5px 12px; font-weight: 700; "
                                  f"letter-spacing: 1px; }}")

    # ---------------------------------------------------------------- explaining
    def current_key(self):
        w = QApplication.focusWidget()
        k = topic_of(w) if w is not None else None
        if not k:
            h = QApplication.widgetAt(QCursor.pos())
            k = topic_of(h) if h is not None else None
        return k or self.key

    def explain(self):
        k = self.current_key()
        if not k:
            k = "act:explain"
        ExplainCard(k).show()
