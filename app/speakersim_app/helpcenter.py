"""The Help Center: one large, non-modal window with every ELI5 page, the theory guides and the glossary.

The ELI5 button and F1 open it on the topic that was picked; Help ▸ Help Center opens the start page.
Pages are built from explain_kb.T (title, plain words, why, typical), eli5.TIP/DEEP (tooltip and long
text with images and [[links]]), eli5.IMAGES and eli5.RELATED, plus a real screenshot for every graph.
"""
from __future__ import annotations

import html
from collections import OrderedDict

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QSplitter, QTextBrowser, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import theme
from .eli5 import DEEP, IMAGES, RELATED, TIP, figure_html, image_path, to_html
from .explain_kb import T

ROLE = Qt.UserRole

# (prefix, section title) in display order; graphs are split by their catalogue category
SECTIONS = [
    ("guide", "Start here"),
    ("graph", "Graphs"),
    ("param", "Driver parameters"),
    ("type", "Enclosure types"),
    ("view", "Display options & Analysis"),
    ("meas", "Measurement"),
    ("cap", "Measurement"),
    ("tool", "Graph tools"),
    ("drive", "Drive & crossover"),
    ("xo", "Crossover"),
    ("metric", "Key metrics"),
    ("field", "3D pressure field"),
    ("balloon", "3D pressure field"),
    ("setup", "Setup checklist"),
    ("place", "Room placement"),
    ("mesh", "Simulation settings"),
    ("sweep", "Simulation settings"),
    ("wiz", "Design wizard"),
    ("lib", "Driver library"),
    ("act", "Toolbar & commands"),
    ("panel", "Windows & panels"),
    ("item", "Project tree"),
]
GUIDE_ORDER = ["guide:start", "guide:quickstart", "guide:acoustics", "guide:drivers", "guide:enclosures",
               "guide:reading", "guide:theory", "guide:fem", "guide:accuracy", "guide:crossover", "guide:mls", "guide:glossary"]
PARAM_ORDER = ["Fs_Hz", "Qts", "Qes", "Qms", "Vas_L", "Re_ohm", "Le_mH", "Bl_Tm", "Sd_cm2", "Mms_g", "Mmd_g",
               "Cms_mm_per_N", "Rms_kg_s", "Xmax_mm", "Xmech_mm", "EBP", "sensitivity_dB", "power_aes_W",
               "nominal_impedance_ohm"]


def _graph_categories():
    try:
        from .analysis.graphs import CATALOG
        from .analysis.mgraphs import MEASURE_CATALOG
    except Exception:  # noqa: BLE001
        return {}, []
    cats = OrderedDict()
    for g in CATALOG:
        cats.setdefault(g.category, []).append(f"graph:{g.id}")
    for g in MEASURE_CATALOG:
        cats.setdefault(f"Measurement · {g.category}", []).append(f"graph:{g.id}")
    return cats, [f"graph:{g.id}" for g in CATALOG + MEASURE_CATALOG]


def _section_keys():
    """OrderedDict: section title -> [keys] (graphs: title -> OrderedDict category -> keys)."""
    out = OrderedDict()
    cats, graph_keys = _graph_categories()
    for prefix, title in SECTIONS:
        keys = [k for k in T if k.split(":", 1)[0] == prefix]
        if not keys:
            continue
        if prefix == "guide":
            keys = [k for k in GUIDE_ORDER if k in T] + [k for k in keys if k not in GUIDE_ORDER]
        elif prefix == "graph":
            out[title] = cats or OrderedDict([("All", keys)])
            continue
        elif prefix == "param":
            first = [f"param:{p}" for p in PARAM_ORDER if f"param:{p}" in T]
            keys = first + sorted((k for k in keys if k not in first), key=lambda k: T[k][0].lower())
        else:
            keys = sorted(keys, key=lambda k: T[k][0].lower())
        out.setdefault(title, [])
        out[title] += keys
    return out


def section_of(key):
    prefix = key.split(":", 1)[0]
    if prefix == "graph":
        cats, _ = _graph_categories()
        for c, ks in cats.items():
            if key in ks:
                return f"GRAPHS · {c.upper()}"
        return "GRAPHS"
    return next((t.upper() for p, t in SECTIONS if p == prefix), "HELP")


# ---------------------------------------------------------------------------------------------- pages
def page_html(key: str, img_width: int) -> str:
    t = theme.current()
    accent, dim = t.accent, t.text_dim
    if key == "guide:glossary":
        return _glossary_html(accent, dim)
    if key == "guide:quickstart":
        from .help import GUIDE
        g = GUIDE.format(serif=theme.SERIF, dim=dim, accent=accent)
        # the guide carries its own H1; drop it (the window shows the title)
        return g.split("</h1>", 1)[-1]
    title, plain, why, typical = T[key]
    body = [f"<p style='font-size:12.5pt; line-height:135%'>{html.escape(plain)}</p>"]
    if TIP.get(key) and not key.startswith("guide:"):
        body.append(f"<p style='color:{dim}'><i>In one line:</i> {html.escape(TIP[key])}</p>")
    # main picture: the real graph screenshot for graphs, else the first registered image
    figs = []
    if key.startswith("graph:"):
        gid = key.split(":", 1)[1]
        if image_path(f"graph_{gid}"):
            figs.append((f"graph_{gid}", f"The {title} graph in SimCaste (from a bundled example project)."))
    figs += IMAGES.get(key, [])
    inline = set()
    if key in DEEP:
        import re
        inline = {m.strip() for m in re.findall(r"^\s*@img\s+([^|]+)", DEEP[key], re.M)}
    figs = [f for f in figs if f[0] not in inline]
    if figs:
        body.append(figure_html(figs[0][0], figs[0][1], img_width, dim))
    if key in DEEP:
        body.append(to_html(DEEP[key], accent, dim, img_width))
    for name, cap in figs[1:]:
        body.append(figure_html(name, cap, img_width, dim))
    extra = [(hd, tx) for hd, tx in (("Why it matters", why), ("Good to know", typical)) if tx]
    if extra:
        body.append(f"<h3 style='color:{accent}; margin-top:16px'>In short</h3>")
        body += [f"<p><b>{hd}.</b> {html.escape(tx)}</p>" for hd, tx in extra]
    rel = [r for r in RELATED.get(key, []) if r in T]
    if rel:
        links = " &nbsp;·&nbsp; ".join(f"<a href='topic:{r}'>{html.escape(T[r][0])}</a>" for r in rel)
        body.append(f"<h3 style='color:{accent}; margin-top:18px'>See also</h3><p>{links}</p>")
    return "\n".join(body)


def _glossary_html(accent, dim):
    from .eli5.theory import GLOSSARY
    terms = sorted(GLOSSARY.items(), key=lambda kv: kv[0].lower())
    letters = sorted({k[0].upper() for k, _ in terms})
    out = [f"<p style='font-size:12.5pt'>{html.escape(T['guide:glossary'][1])}</p>",
           "<p>" + " ".join(f"<a href='#L{c}'>{c}</a>" for c in letters) + "</p>"]
    cur = None
    for term, (definition, key) in terms:
        c = term[0].upper()
        if c != cur:
            cur = c
            out.append(f"<h3 style='color:{accent}; margin-top:14px'><a name='L{c}'></a>{c}</h3>")
        more = f" <a href='topic:{key}'>More →</a>" if key and key in T else ""
        out.append(f"<p style='margin-top:2px; margin-bottom:6px'><b>{html.escape(term)}</b>: "
                   f"{html.escape(definition)}{more}</p>")
    return "\n".join(out)


def search_text(key: str) -> str:
    title, plain, why, typical = T[key]
    s = " ".join((key, title, plain, why, typical, TIP.get(key, ""), DEEP.get(key, "")))
    if key == "guide:glossary":
        from .eli5.theory import GLOSSARY
        s += " ".join(f"{k} {d}" for k, (d, _) in GLOSSARY.items())
    return s.lower()


# ---------------------------------------------------------------------------------------------- window
class HelpCenter(QDialog):
    _instance = None

    @classmethod
    def open(cls, parent=None, key: str | None = None):
        """Show the (single) Help Center, on `key` if given. Non-modal: the app stays usable.

        While a modal dialog is open (the wizard, the driver library) any other window is blocked, so the
        Help Center is then parented to that dialog; it moves back to the main window afterwards."""
        from PySide6.QtWidgets import QApplication
        owner = QApplication.activeModalWidget() or parent
        inst = cls._instance
        try:
            alive = inst is not None and inst.isVisible() is not None
        except RuntimeError:  # deleted on the C++ side (its modal owner closed)
            alive = False
        if alive and inst.parent() is not owner:
            state = (inst._current, inst._back, inst._fwd, inst.geometry())
            inst.close()
            inst.deleteLater()
            alive = False
        else:
            state = None
        if not alive:
            inst = cls(owner)
            cls._instance = inst
            anchor = owner.window() if owner is not None else None
            if anchor is not None and QApplication.activeModalWidget() is None:
                # a tool window floats above the main window and keeps the size/place we give it (an ordinary
                # window would be forced full-screen when the app is in macOS full screen)
                inst.setWindowFlags(Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint |
                                    Qt.WindowMinMaxButtonsHint)
                inst.setAttribute(Qt.WA_MacAlwaysShowToolWindow, True)
            if anchor is not None and not state:
                theme.align_with(inst, anchor)   # left-justified with the app, same top and height
            if state:
                inst._current, inst._back, inst._fwd, geo = state
                inst.setGeometry(geo)
        inst.show_topic(key or inst._current or "guide:start")
        inst.show()
        inst.raise_()
        inst.activateWindow()
        return inst

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("SimCaste Help Center: explain like I'm five")
        self.setObjectName("helpcenter")
        theme.fit_to_screen(self, 1240, 860)
        self._current = None
        self._back: list[str] = []
        self._fwd: list[str] = []
        self._items: dict[str, QTreeWidgetItem] = {}
        t = theme.current()
        self.setStyleSheet(f"""
            QDialog#helpcenter {{ background: {t.bg}; }}
            QLabel#k {{ color: {t.accent}; font-size: 8.5pt; font-weight: 700; letter-spacing: 2px; }}
            QLabel#h {{ font-family: "{theme.SERIF}"; font-size: 21pt; color: {t.text}; }}
            QTextBrowser {{ background: {t.panel}; border: 1px solid {t.border}; border-radius: 8px;
                            color: {t.text}; font-size: 11pt; padding: 10px 18px; }}
            QTreeWidget {{ font-size: 10pt; }}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # ---- left: search + topics
        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 6, 0)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search help (e.g. port, Qts, phase)…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        lv.addWidget(self.search)
        self.tree = QTreeWidget(); self.tree.setHeaderHidden(True)
        self.tree.itemClicked.connect(self._tree_clicked)
        self.tree.itemActivated.connect(self._tree_clicked)
        lv.addWidget(self.tree, 1)
        self.count = QLabel(""); self.count.setObjectName("dim"); lv.addWidget(self.count)
        split.addWidget(left)

        # ---- right: header + page
        right = QWidget(); rv = QVBoxLayout(right); rv.setContentsMargins(6, 0, 0, 0)
        bar = QHBoxLayout()
        self.b_back = QToolButton(); self.b_back.setText("◀"); self.b_back.setToolTip("Back (Alt+Left)")
        self.b_fwd = QToolButton(); self.b_fwd.setText("▶"); self.b_fwd.setToolTip("Forward (Alt+Right)")
        self.b_home = QToolButton(); self.b_home.setText("Start"); self.b_home.setToolTip("Help Center start page")
        self.b_back.clicked.connect(self.back); self.b_fwd.clicked.connect(self.forward)
        self.b_home.clicked.connect(lambda: self.show_topic("guide:start"))
        for b in (self.b_back, self.b_fwd, self.b_home):
            bar.addWidget(b)
        bar.addSpacing(10)
        self.eyebrow = QLabel(""); self.eyebrow.setObjectName("k")
        bar.addWidget(self.eyebrow); bar.addStretch(1)
        for txt, key in (("Theory", "guide:theory"), ("How FEM works", "guide:fem"), ("Glossary", "guide:glossary")):
            b = QToolButton(); b.setText(txt); b.clicked.connect(lambda _=False, k=key: self.show_topic(k))
            bar.addWidget(b)
        rv.addLayout(bar)
        self.title = QLabel(""); self.title.setObjectName("h"); self.title.setWordWrap(True)
        rv.addWidget(self.title)
        self.page = QTextBrowser()
        self.page.setOpenLinks(False)
        self.page.anchorClicked.connect(self._link)
        rv.addWidget(self.page, 1)
        split.addWidget(right)
        split.setSizes([300, 940])
        split.setStretchFactor(1, 1)

        QShortcut(QKeySequence("Alt+Left"), self, self.back)
        QShortcut(QKeySequence("Alt+Right"), self, self.forward)
        QShortcut(QKeySequence.Find, self, lambda: (self.search.setFocus(), self.search.selectAll()))
        self._resize_timer = QTimer(self); self._resize_timer.setSingleShot(True); self._resize_timer.setInterval(150)
        self._resize_timer.timeout.connect(self._rerender)
        self._last_w = 0
        self._build_tree()

    # ------------------------------------------------------------------ tree
    def _add_leaf(self, parent, key):
        it = QTreeWidgetItem(parent, [T[key][0]])
        it.setData(0, ROLE, key)
        tip = TIP.get(key) or T[key][1]
        it.setToolTip(0, tip)
        self._items[key] = it
        return it

    def _build_tree(self):
        self.tree.clear()
        self._items.clear()
        for title, content in _section_keys().items():
            sec = QTreeWidgetItem(self.tree, [title])
            f = sec.font(0); f.setBold(True); sec.setFont(0, f)
            sec.setFlags(sec.flags() & ~Qt.ItemIsSelectable)
            if isinstance(content, dict):
                for cat, keys in content.items():
                    sub = QTreeWidgetItem(sec, [cat])
                    sub.setFlags(sub.flags() & ~Qt.ItemIsSelectable)
                    for k in keys:
                        if k in T:
                            self._add_leaf(sub, k)
            else:
                for k in content:
                    self._add_leaf(sec, k)
            sec.setExpanded(title == "Start here")
        self.count.setText(f"{len(self._items)} topics")

    def _tree_clicked(self, item, _col=0):
        key = item.data(0, ROLE)
        if key:
            self.show_topic(key)
        else:
            item.setExpanded(not item.isExpanded())

    def _filter(self, text):
        words = [w for w in text.lower().split() if w]
        shown = 0

        def visit(item):
            nonlocal shown
            key = item.data(0, ROLE)
            if key:
                ok = not words or all(w in search_text(key) for w in words)
                item.setHidden(not ok)
                shown += ok
                return ok
            any_child = False
            for i in range(item.childCount()):
                any_child |= visit(item.child(i))
            item.setHidden(not any_child)
            if words:
                item.setExpanded(any_child)
            return any_child

        for i in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(i))
        if not words:
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                top.setExpanded(top.text(0) == "Start here" or self._contains_current(top))
        self.count.setText(f"{shown} of {len(self._items)} topics" if words else f"{len(self._items)} topics")

    def _contains_current(self, item):
        it = self._items.get(self._current)
        while it is not None:
            if it is item:
                return True
            it = it.parent()
        return False

    # ------------------------------------------------------------------ navigation
    def show_topic(self, key, _history=True):
        if key not in T:
            key = "guide:start"
        if _history and self._current and self._current != key:
            self._back.append(self._current)
            self._fwd.clear()
        self._current = key
        self.eyebrow.setText(section_of(key) + "  ·  EXPLAIN LIKE I'M FIVE")
        self.title.setText(T[key][0])
        self._render()
        it = self._items.get(key)
        if it is not None:
            p = it.parent()
            while p is not None:
                p.setExpanded(True)
                p = p.parent()
            self.tree.blockSignals(True)
            self.tree.setCurrentItem(it)
            self.tree.scrollToItem(it)
            self.tree.blockSignals(False)
        self.b_back.setEnabled(bool(self._back))
        self.b_fwd.setEnabled(bool(self._fwd))

    def back(self):
        if self._back:
            self._fwd.append(self._current)
            self.show_topic(self._back.pop(), _history=False)
            self.b_fwd.setEnabled(True)

    def forward(self):
        if self._fwd:
            self._back.append(self._current)
            self.show_topic(self._fwd.pop(), _history=False)

    def _link(self, url: QUrl):
        s = url.toString()
        if s.startswith("topic:"):
            self.show_topic(s[len("topic:"):])
        elif s.startswith("#"):
            self.page.scrollToAnchor(s[1:])
        else:
            QDesktopServices.openUrl(url)

    # ------------------------------------------------------------------ rendering
    def _img_width(self):
        return max(320, min(760, self.page.viewport().width() - 60))

    def _render(self):
        self._last_w = self._img_width()
        self.page.setHtml(page_html(self._current, self._last_w))
        self.page.verticalScrollBar().setValue(0)

    def _rerender(self):
        if self._current and abs(self._img_width() - self._last_w) > 20:
            pos = self.page.verticalScrollBar().value()
            self._last_w = self._img_width()
            self.page.setHtml(page_html(self._current, self._last_w))
            self.page.verticalScrollBar().setValue(pos)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._resize_timer.start()
