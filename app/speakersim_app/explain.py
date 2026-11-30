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
from .eli5 import DEEP, TIP, to_html

PROP = "eli5"


def tag(widget, key):
    """Attach a topic to a widget (and, implicitly, everything inside it)."""
    if widget is not None and key:
        widget.setProperty(PROP, key)
        # informative, non-intrusive tooltip on controls and labels only (never on whole panels/cards):
        # a topic's TIP always wins, because it says something ABOUT the item, not just its name
        if key.split(":")[0] in LEAF and key in T:
            shown = (widget.text() if hasattr(widget, "text") and callable(widget.text) else "") or ""
            current = widget.toolTip() or ""
            if key in TIP or not current or _same(current, shown):
                widget.setToolTip(tooltip_for(key, shown))
    return widget


def _same(a, b):
    norm = lambda s: "".join(ch for ch in s.lower() if ch.isalnum())  # noqa: E731
    na, nb = norm(a), norm(b)
    return bool(na) and bool(nb) and (na == nb or abs(len(na) - len(nb)) <= 3 and (na.startswith(nb) or nb.startswith(na)))


def tooltip_for(key, shown=""):
    """A tooltip that ADDS something: the topic's informative one-liner (eli5.TIP), else the decoded
    short form, or the first idea of the explanation when that would just repeat the control's text."""
    if key in TIP:
        return TIP[key] + "  ·  F1 for the full story"
    tip = brief(key)
    if _same(tip, shown) or _same(tip.split(" = ")[0], shown) and " = " not in tip:
        plain = T[key][1]
        first = plain.split(". ")[0].rstrip(".")
        tip = first if len(first) <= 80 else first[:77].rsplit(" ", 1)[0] + "…"
    return tip + "  ·  F1 explains"


LEAF = {"param", "wiz", "metric", "view", "drive", "tool", "sweep", "mesh", "place", "type", "act", "field", "setup"}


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
    """The pop-up: a calm, scrollable reading card with the full explanation of one topic."""

    def __init__(self, key, anchor: QPoint | None = None, parent=None):
        # parented so Qt (not Python's garbage collector) owns it; Qt.Popup keeps it a top-level window
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        from PySide6.QtWidgets import QTextBrowser
        t = theme.current()
        title, plain, why, typical = T[key]
        self.setObjectName("eli5card")
        self.setStyleSheet(f"""
            QFrame#eli5card {{ background: {t.panel}; border: 1px solid {t.accent}; border-radius: 12px; }}
            QLabel {{ background: transparent; }}
            QLabel#k {{ color: {t.accent}; font-size: 8pt; font-weight: 700; letter-spacing: 2px; }}
            QLabel#h {{ font-family: "{theme.SERIF}"; font-size: 17pt; color: {t.text}; }}
            QTextBrowser {{ background: transparent; border: none; color: {t.text}; font-size: 10.5pt; }}
        """)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 16, 22, 14)
        v.setSpacing(6)
        k = QLabel("EXPLAIN LIKE I'M FIVE"); k.setObjectName("k"); v.addWidget(k)
        h = QLabel(title); h.setObjectName("h"); h.setWordWrap(True); v.addWidget(h)
        body = [f"<p style='font-size:11.5pt'>{plain}</p>"]
        if TIP.get(key):
            body.append(f"<p style='color:{t.text_dim}'><i>In one line:</i> {TIP[key]}</p>")
        if key in DEEP:
            body.append(to_html(DEEP[key], t.accent, t.text_dim))
        extra = [(hd, tx) for hd, tx in (("Why it matters", why), ("Good to know", typical)) if tx]
        if extra:
            body.append(f"<h3 style='color:{t.accent}; margin-top:14px'>In short</h3>")
            body += [f"<p><b>{hd}.</b> {tx}</p>" for hd, tx in extra]
        self.text = QTextBrowser(); self.text.setOpenExternalLinks(True)
        self.text.setHtml("".join(body))
        v.addWidget(self.text, 1)
        row = QHBoxLayout_()
        hint = QLabel("Scroll for more · Esc closes"); hint.setStyleSheet(f"color:{t.text_dim}; font-size:8.5pt")
        row.addWidget(hint); row.addStretch(1)
        close = QPushButton("Got it"); close.setObjectName("primary"); close.clicked.connect(self.close)
        row.addWidget(close)
        v.addLayout(row)
        pos = anchor or QCursor.pos()
        scr = QApplication.screenAt(pos) or QApplication.primaryScreen()
        g = scr.availableGeometry()
        w = int(min(660, g.width() * 0.9))
        self.setFixedWidth(w)
        # height: the text's natural height, capped to 80 % of the screen (then it scrolls)
        self.text.document().setTextWidth(w - 60)
        natural = int(self.text.document().size().height()) + 150
        self.resize(w, int(min(natural, g.height() * 0.8)))
        x = min(max(pos.x() + 16, g.left() + 8), g.right() - self.width() - 8)
        y = min(max(pos.y() + 16, g.top() + 8), g.bottom() - self.height() - 8)
        self.move(x, y)


def QHBoxLayout_():
    from PySide6.QtWidgets import QHBoxLayout
    return QHBoxLayout()


class ExplainManager(QObject):
    """Tracks what is explainable, drives the ELI5 button and opens cards on F1."""
    topicChanged = Signal(object)  # key or None

    def __init__(self, window, button: QToolButton):
        super().__init__(window)
        self.window = window
        self.button = button
        self.key = None
        self._card = None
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
        if k and k != "act:explain" and k != self.key:
            self._set(k, flash=True)

    def eventFilter(self, obj, ev):
        # a click on any tagged (even non-focusable) widget counts as "picking" it
        if ev.type() == QEvent.MouseButtonPress and isinstance(obj, QWidget) and obj.window() is self.window \
                and obj is not self.button:
            k = topic_of(obj)
            if k and k != "act:explain" and k != self.key:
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
    def current_key(self, from_button=False):
        """F1: what has focus, else what is under the mouse, else the last pick.
        ELI5 button: the last pick (the mouse is on the button itself)."""
        if from_button and self.key:
            return self.key
        w = QApplication.focusWidget()
        k = topic_of(w) if w is not None else None
        if not k or k == "act:explain":
            h = QApplication.widgetAt(QCursor.pos())
            k = topic_of(h) if h is not None else None
        if not k or k == "act:explain":
            k = self.key
        return k

    def _card_gone(self, n):
        if n == getattr(self, "_card_n", 0):   # only the newest card clears the reference
            self._card = None

    def explain(self, *_):
        from_button = self.sender() is self.button
        k = self.current_key(from_button) or "act:explain"
        if self._card is not None:
            try:
                self._card.close()
            except RuntimeError:
                pass
        anchor = None
        if from_button:
            anchor = self.button.mapToGlobal(self.button.rect().bottomLeft())
        # keep a reference: an unparented popup with no Python owner is collected (and vanishes) at once
        card = ExplainCard(k, anchor, self.window)
        self._card_n = getattr(self, "_card_n", 0) + 1
        card.destroyed.connect(lambda *_, n=self._card_n: self._card_gone(n))
        self._card = card
        self._card.show()
        self._card.raise_()
        self._card.activateWindow()
