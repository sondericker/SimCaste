"""ELI5 help: hovering shows a brief, informative tooltip; F1 (or the ELI5 button) opens the Help Center
(helpcenter.py), a large window with the full illustrated explanation of whatever is selected (or, if
nothing explainable is selected, whatever is under the mouse).

Widgets carry a topic key in the Qt property "eli5" (see explain_kb.py); a widget without one
inherits its nearest tagged ancestor, so tagging a panel covers everything inside it.
"""
from __future__ import annotations

import shiboken6
from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFormLayout, QLabel, QToolButton, QWidget

from . import theme
from .explain_kb import T, brief, topic_for_label
from .eli5 import TIP

PROP = "eli5"


def eli5_flash_enabled() -> bool:
    from PySide6.QtCore import QSettings
    from .theme import COMPANY, PRODUCT
    v = QSettings(COMPANY, PRODUCT).value("ui/eli5_flash", True)
    return v is True or str(v).lower() in ("true", "1", "yes")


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
        return TIP[key] + "  (F1: more)"
    tip = brief(key)
    if _same(tip, shown) or _same(tip.split(" = ")[0], shown) and " = " not in tip:
        plain = T[key][1]
        first = plain.split(". ")[0].rstrip(".")
        tip = first if len(first) <= 80 else first[:77].rsplit(" ", 1)[0] + "…"
    return tip + "  (F1: more)"


LEAF = {"param", "wiz", "metric", "view", "drive", "tool", "sweep", "mesh", "place", "type", "act", "field", "setup",
        "lib", "balloon"}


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


def tagged_owner(widget):
    """The nearest widget (itself or an ancestor) that carries a known topic."""
    w = widget
    while w is not None:
        k = w.property(PROP)
        if k and k in T:
            return w
        w = w.parentWidget()
    return None


def topic_of(widget):
    w = widget
    while w is not None:
        k = w.property(PROP)
        if k and k in T:
            return k
        w = w.parentWidget()
    return None


class ExplainManager(QObject):
    """Tracks what is explainable, drives the ELI5 button and opens cards on F1."""
    topicChanged = Signal(object)  # key or None

    def __init__(self, window, button: QToolButton):
        super().__init__(window)
        self.window = window
        self.button = button
        self.key = None
        import time as _time
        self._started = _time.monotonic()   # the button only flashes during the first minute (then it just lights)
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
        # Only the innermost receiver counts: an unused press is re-delivered to each parent in turn, and the
        # outer containers (the Analysis workspace, a dock) must not overwrite the specific pick (a graph pane).
        if ev.type() == QEvent.MouseButtonPress and isinstance(obj, QWidget) and obj.window() is self.window \
                and obj is not self.button and ev.timestamp() != getattr(self, "_press_ts", None):
            self._press_ts = ev.timestamp()
            k = topic_of(obj)
            if k and k != "act:explain":
                self._picked = tagged_owner(obj)   # re-read at ELI5 time: a pane's graph may change meanwhile
                if k != self.key:
                    self._set(k, flash=True)
        # F1 in other windows (the wizard, the driver library, other dialogs): a modal dialog blocks the main
        # window's shortcut, so catch the key here. The Help Center itself is left alone.
        if ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_F1 and ev.modifiers() == Qt.NoModifier \
                and isinstance(obj, QWidget) and obj.window() is not self.window \
                and obj.window().objectName() != "helpcenter":
            k = topic_of(obj)
            if not k:
                h = QApplication.widgetAt(QCursor.pos())
                k = topic_of(h) if h is not None and h.window() is obj.window() else None
            from .helpcenter import HelpCenter
            HelpCenter.open(self.window, k or topic_of(obj.window()) or "guide:start")
            return True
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
        import time as _time
        if flash and key and _time.monotonic() - self._started > 60:
            flash = False
        if flash and not eli5_flash_enabled():   # Settings > General: never flash
            flash = False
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
            w = getattr(self, "_picked", None)
            k = topic_of(w) if w is not None and shiboken6.isValid(w) else None
            return k if k and k != "act:explain" else self.key
        w = QApplication.focusWidget()
        k = topic_of(w) if w is not None else None
        if not k or k == "act:explain":
            h = QApplication.widgetAt(QCursor.pos())
            k = topic_of(h) if h is not None else None
        if not k or k == "act:explain":
            k = self.key
        return k

    def explain(self, *_):
        """Open the Help Center on the picked topic (it stays open; picking something else and pressing
        F1 again turns its page)."""
        from .helpcenter import HelpCenter
        from_button = self.sender() is self.button
        k = self.current_key(from_button) or "act:explain"
        HelpCenter.open(self.window, k)
