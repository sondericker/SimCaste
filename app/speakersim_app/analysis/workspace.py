"""Analysis workspace: graph catalogue | tiled graph panels | tools & drive sidebar."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSplitter,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import theme
from .drive_panel import DrivePanel
from .graph_panel import GraphPanel, catalog_layout
from .graphs import CATALOG, available
from .session import AnalysisSession

LAYOUTS = {"1": (1, 1), "2": (1, 2), "2v": (2, 1), "3": (1, 3), "4": (2, 2)}
PRESETS = {
    "Overview": ["dashboard", "spl", "z", "x"],
    "Frequency & phase": ["spl", "phase", "gd", "maxspl"],
    "Directivity": ["spin", "hmap", "vmap", "polar_h"],
    "Electrical & mechanical": ["z", "nyquist", "x", "eff"],
    "Ports & limits": ["port_v", "maxspl", "port_cone", "vmax"],
    "Time domain": ["impulse", "step", "csd", "etc"],
    "3D field": ["field", "balloon"],
    "3D graphs": ["csd3d", "hmap3d", "vmap3d", "balloon"],
}


def _section(title):
    lab = QLabel(title.upper())
    lab.setObjectName("eyebrow")
    lab.setContentsMargins(0, 10, 0, 2)
    return lab


class AnalysisWorkspace(QWidget):
    """Graph catalogue | tiled graph panels | tools. Subclasses (the Measure workspace) swap the session, the graph
    list, the presets, the left "source" section and the extra tools on the right."""
    driveChanged = Signal()
    SESSION = AnalysisSession
    PRESETS = PRESETS
    LAYOUT = None                     # [(category, [graph ids])]; None = the simulation catalogue
    DEFAULTS = ["spl", "z", "x", "maxspl"]
    FIRST_PRESET = "Overview"
    SHOW_CONTRIBUTIONS = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session = self.SESSION(self)
        self.panels: list[GraphPanel] = []
        self.focus: GraphPanel | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split)

        # ---------------- left: catalogue
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(10, 8, 6, 8)
        self._build_source(lv)
        lv.addWidget(_section("Graphs"))
        self.catalog = QTreeWidget()
        self.catalog.setHeaderHidden(True)
        self.catalog.setIndentation(12)
        self.catalog.itemDoubleClicked.connect(self._catalog_pick)
        self.catalog.itemClicked.connect(self._catalog_pick)
        lv.addWidget(self.catalog, 1)
        hint = QLabel("Click a graph to show it in the selected panel.")
        hint.setObjectName("dim"); hint.setWordWrap(True)
        lv.addWidget(hint)
        split.addWidget(left)

        # ---------------- centre: layout bar + grid of panels
        centre = QWidget()
        cv = QVBoxLayout(centre)
        cv.setContentsMargins(6, 8, 6, 8)
        bar = QHBoxLayout()
        lab = QLabel("Layout"); lab.setObjectName("dim")
        bar.addWidget(lab)
        self.layout_group = QButtonGroup(self)
        for key, txt in (("1", "1"), ("2", "1×2"), ("2v", "2×1"), ("3", "1×3"), ("4", "2×2")):
            b = QPushButton(txt); b.setCheckable(True); b.setMinimumWidth(58)
            b.setStyleSheet("QPushButton { padding: 4px 6px; } QPushButton:checked { border-color: %s; }"
                            % theme.BRAND_RED)
            b.clicked.connect(lambda _=False, k=key: self.set_layout(k))
            self.layout_group.addButton(b)
            bar.addWidget(b)
            if key == "4":
                b.setChecked(True)
        bar.addSpacing(16)
        lab = QLabel("Preset"); lab.setObjectName("dim")
        bar.addWidget(lab)
        self.preset = QComboBox()
        self.preset.addItems(list(self.PRESETS))
        self.preset.activated.connect(lambda i: self.apply_preset(self.preset.itemText(i)))
        bar.addWidget(self.preset)
        bar.addStretch(1)
        cv.addLayout(bar)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(8)
        cv.addWidget(self.grid_host, 1)
        split.addWidget(centre)

        # ---------------- right: tools
        right = QScrollArea()
        right.setWidgetResizable(True)
        right.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # fields shrink to fit instead of hiding off the edge
        right.setFrameShape(QFrame.NoFrame)
        tools = QWidget()
        tv = QVBoxLayout(tools)
        tv.setContentsMargins(10, 8, 10, 8)
        tv.addWidget(_section("Display"))
        form = QFormLayout()
        self.smooth = QComboBox()
        for txt, v in (("Off", 0.0), ("1/48 octave", 1 / 48), ("1/24 octave", 1 / 24), ("1/12 octave", 1 / 12),
                       ("1/6 octave", 1 / 6), ("1/3 octave", 1 / 3), ("1/2 octave", 0.5), ("1 octave", 1.0)):
            self.smooth.addItem(txt, v)
        self.smooth.currentIndexChanged.connect(lambda: self.session.set_view(smoothing_oct=self.smooth.currentData()))
        form.addRow("Smoothing", self.smooth)
        self.norm = QComboBox()
        self.norm.addItem("None", "none"); self.norm.addItem("To on-axis SPL", "on_axis")
        self.norm.addItem("At frequency", "at_freq")
        self.norm.currentIndexChanged.connect(self._norm_changed)
        form.addRow("Normalise", self.norm)
        self.norm_f = QDoubleSpinBox(); self.norm_f.setRange(1, 40000); self.norm_f.setValue(100); self.norm_f.setSuffix(" Hz")
        self.norm_f.setDecimals(0)
        self.norm_f.editingFinished.connect(self._norm_changed)
        form.addRow("  at", self.norm_f)
        self.range = QComboBox()
        for txt, v in (("Auto", 0.0), ("50 dB", 50.0), ("40 dB", 40.0), ("30 dB", 30.0), ("20 dB", 20.0)):
            self.range.addItem(txt, v)
        self.range.currentIndexChanged.connect(lambda: self.session.set_view(db_range=self.range.currentData()))
        form.addRow("dB span", self.range)
        tv.addLayout(form)
        from PySide6.QtWidgets import QSizePolicy
        for fld in (self.smooth, self.norm, self.norm_f, self.range):   # shrink with the panel instead of clipping
            fld.setMinimumWidth(50); fld.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        from ..wrapcheck import WrapCheckBox
        self.c_contrib = WrapCheckBox("Show each source (cone, ports)"); self.c_contrib.setChecked(True)
        self.c_contrib.setVisible(self.SHOW_CONTRIBUTIONS)
        self.c_contrib.toggled.connect(lambda v: self.session.set_view(show_contributions=v))
        tv.addWidget(self.c_contrib)
        self.c_diff = WrapCheckBox("Show overlays as differences")
        self.c_diff.toggled.connect(lambda v: self.session.set_view(difference=v))
        tv.addWidget(self.c_diff)

        self._build_tools(tv)

        tv.addWidget(_section("Markers"))
        self.marker_list = QListWidget()
        self.marker_list.setMaximumHeight(140)
        tv.addWidget(self.marker_list)
        mrow = QHBoxLayout()
        b = QPushButton("Clear all"); b.clicked.connect(lambda: self.session.clear_markers())
        self.b_clear_markers = b
        mrow.addWidget(b); mrow.addStretch(1)
        tv.addLayout(mrow)
        tips = QLabel("Tips: hover to read every curve (cursor is linked across graphs) · drag a rectangle to zoom · "
                      "right-click for more · double-click drops a marker · A|B, Peaks, Band and Ref "
                      "tools are on each graph.")
        tips.setObjectName("dim"); tips.setWordWrap(True)
        tv.addSpacing(8); tv.addWidget(tips)
        tv.addStretch(1)
        right.setWidget(tools)
        right.setMinimumWidth(300)
        split.addWidget(right)
        split.setSizes([240, 1100, 330])
        split.setStretchFactor(1, 1)

        from ..explain import tag
        for b in self.layout_group.buttons():
            tag(b, "view:layout")
        for w, k in ((self.preset, "view:preset"), (self.run_combo, "view:run"), (self.overlay_list, "view:compare"),
                     (self.marker_list, "view:markers"), (self.b_clear_markers, "view:markers")):
            tag(w, k)
        self._tag_source()
        for w, k in ((self.smooth, "view:smoothing"), (self.norm, "view:normalize"), (self.norm_f, "view:normalize_at"),
                     (self.range, "view:range"), (self.c_contrib, "view:contrib"), (self.c_diff, "view:diff"),
                     (self.catalog, "panel:catalog")):
            tag(w, k)
        self.session.markersChanged.connect(self._refresh_markers)
        self.session.changed.connect(self._refresh_catalog)
        self.set_layout("4")
        self.apply_preset(self.FIRST_PRESET)

    # ------------------------------------------------------------------ overridable sections
    def _build_source(self, lv):
        """Left, above the graph list: what is shown (the run) and what it's compared with."""
        lv.addWidget(_section("Run"))
        self.run_combo = QComboBox()
        self.run_combo.currentIndexChanged.connect(self._run_changed)
        lv.addWidget(self.run_combo)
        lv.addWidget(_section("Compare with"))
        self.overlay_list = QListWidget()
        self.overlay_list.setMaximumHeight(110)
        self.overlay_list.itemChanged.connect(self._overlays_changed)
        lv.addWidget(self.overlay_list)

    def _tag_source(self):
        pass

    def _build_tools(self, tv):
        """Right, below the display options."""
        tv.addWidget(_section("Drive & crossover"))
        self.drive = DrivePanel()
        self.drive.changed.connect(self._drive_changed)
        tv.addWidget(self.drive)

    def graph_layout(self):
        return self.LAYOUT or catalog_layout(CATALOG)

    # ------------------------------------------------------------------ document
    def set_document(self, doc, run_id=None):
        self.doc = doc
        self.run_combo.blockSignals(True)
        self.run_combo.clear()
        for r in doc.project.runs:
            self.run_combo.addItem(r.name, r.id)
        self.run_combo.blockSignals(False)
        self.drive.set_document(doc)
        self.session.set_document(doc, run_id)
        if self.session.primary:
            self.run_combo.setCurrentIndex(self.run_combo.findData(self.session.primary))
        self._fill_overlays()

    def _fill_overlays(self):
        self.overlay_list.blockSignals(True)
        self.overlay_list.clear()
        for r in self.doc.project.runs:
            if r.id == self.session.primary:
                continue
            it = QListWidgetItem(r.name)
            it.setData(Qt.UserRole, r.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if r.id in self.session.overlays else Qt.Unchecked)
            self.overlay_list.addItem(it)
        self.overlay_list.blockSignals(False)
        if not self.overlay_list.count():
            it = QListWidgetItem("(run more designs to compare)")
            it.setFlags(Qt.NoItemFlags)
            self.overlay_list.addItem(it)

    def _run_changed(self):
        rid = self.run_combo.currentData()
        if rid and rid != self.session.primary:
            self.session.set_primary(rid)
            self._fill_overlays()

    def _overlays_changed(self):
        ids = []
        for i in range(self.overlay_list.count()):
            it = self.overlay_list.item(i)
            if it.data(Qt.UserRole) and it.checkState() == Qt.Checked:
                ids.append(it.data(Qt.UserRole))
        self.session.set_overlays(ids)

    def _norm_changed(self):
        self.session.set_view(normalize=self.norm.currentData(), normalize_freq=self.norm_f.value())

    def _drive_changed(self):
        self.session.invalidate()
        self.driveChanged.emit()

    # ------------------------------------------------------------------ panels
    def set_layout(self, key):
        rows, cols = LAYOUTS[key]
        n = rows * cols
        ids = [p.graph_id for p in self.panels]
        defaults = self.DEFAULTS
        while len(self.panels) < n:
            gid = defaults[len(self.panels) % len(defaults)]
            p = GraphPanel(self.session, gid, layout=self.graph_layout())
            p.focused.connect(self._set_focus)
            self.panels.append(p)
        for p in self.panels:
            self.grid.removeWidget(p)
            p.hide()
        for i in range(n):
            p = self.panels[i]
            self.grid.addWidget(p, i // cols, i % cols)
            p.show()
        for r in range(2):
            self.grid.setRowStretch(r, 1 if r < rows else 0)
        for c in range(3):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)
        self._n = n
        if self.focus not in self.panels[:n]:
            self._set_focus(self.panels[0])
        for p in self.panels[:n]:
            p.redraw()

    def apply_preset(self, name):
        ids = self.PRESETS[name]
        self.set_layout({1: "1", 2: "2", 3: "3", 4: "4"}[len(ids)])
        for p, gid in zip(self.panels, ids):
            p.set_graph(gid)

    def _set_focus(self, panel):
        t = theme.current()
        self.focus = panel
        for p in self.panels:
            p.setStyleSheet(f"QFrame#card {{ border: 1px solid {t.accent if p is panel else t.border}; }}")

    def _catalog_pick(self, item, *_):
        gid = item.data(0, Qt.UserRole)
        if gid and self.focus is not None:
            self.focus.set_graph(gid)

    def _refresh_catalog(self):
        ds = self.session.primary_data()
        cur = None
        self.catalog.clear()
        t = theme.current()
        from .graphs import BY_ID
        for cur, ids in self.graph_layout():
            cat = QTreeWidgetItem([cur])
            f = cat.font(0); f.setBold(True); cat.setFont(0, f)
            cat.setFlags(Qt.ItemIsEnabled)
            self.catalog.addTopLevelItem(cat)
            for gid in ids:
                g = BY_ID[gid]
                it = QTreeWidgetItem(cat, [g.title])
                it.setData(0, Qt.UserRole, g.id)
                from ..explain_kb import brief
                it.setToolTip(0, brief(f"graph:{g.id}"))
                if not available(g, ds):
                    it.setForeground(0, Qt.gray)
        self.catalog.expandAll()

    def _refresh_markers(self):
        self.marker_list.clear()
        from ..analysis.graphs import BY_ID
        from . import plotkit as pk
        for m in self.session.markers:
            title = BY_ID[m["graph"]].title if m["graph"] in BY_ID else m["graph"]
            from .graph_panel import _with_unit
            xs = pk.fmt_hz(m["x"]) if m.get("xunit", "Hz") == "Hz" else _with_unit(m["x"], m.get("xunit", ""), "{:.4g}")
            self.marker_list.addItem(f"{m['label']}  {xs}  {_with_unit(m['y'], m.get('yunit', ''))}   ({title})")
