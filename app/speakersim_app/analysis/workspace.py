"""Analysis workspace: graph catalog | tiled graph panels | tools & drive sidebar."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSplitter,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import theme
from .drive_panel import DrivePanel
from .graph_panel import GraphPanel, catalog_layout
from .graphs import CATALOG, available, offered
from .session import AnalysisSession

# presets that change with the speaker's role (project/role.py); the rest are the same for every role
ROLE_PRESETS = {
    "sub": {"Overview": ["dashboard", "spl", "maxspl", "x"],
            "Directivity": ["polar_h", "hmap", "vmap", "di"]},
    "full": {},
    "bassmid": {"Directivity": ["beam", "hmap", "vmap", "di"]},
    "mid": {"Overview": ["dashboard", "spl", "beam", "maxspl"],
            "Directivity": ["beam", "hmap", "vmap", "di"]},
    "top": {"Overview": ["dashboard", "spl", "beam", "hmap"],
            "Directivity": ["beam", "hmap", "vmap", "di"]},
}

LAYOUTS = {"1": (1, 1), "2": (1, 2), "2v": (2, 1), "3": (1, 3), "4": (2, 2)}
PRESETS = {
    "Overview": ["dashboard", "spl", "z", "x"],
    "Frequency & phase": ["spl", "phase", "gd", "maxspl"],
    "Directivity": ["spin", "hmap", "vmap", "polar_h"],
    "Electrical & mechanical": ["z", "load", "x", "eff"],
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
    """Graph catalog | tiled graph panels | tools. A subclass can swap the session, the graph list, the presets,
    the left "source" section and the extra tools on the right."""
    driveChanged = Signal()
    editCrossover = Signal()          # the Levels panel's "Edit filters & crossover in Design"
    runAction = Signal(str, str)      # (rename | delete, run id): the main window asks and updates the project
    deepAnalysis = Signal(str)        # "tolerance" | "large_signal": open that study on the shown run
    DEEP = True                       # the "Deeper analysis" buttons under the graph list
    SESSION = AnalysisSession
    PRESETS = PRESETS
    LAYOUT = None                     # [(category, [graph ids])]; None = the simulation catalogue
    DEFAULTS = ["spl", "z", "x", "maxspl"]
    FIRST_PRESET = "Overview"
    START_GRAPH = "spl"               # shown alone when the workspace opens; None = keep the first preset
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
        if self.DEEP:
            from ..explain import tag
            lv.addWidget(_section("Deeper analysis"))
            for key, txt, tip, help_key in (
                    ("tolerance", "Driver tolerance study…", "How much real drivers vary the response",
                     "act:tolerance"),
                    ("large_signal", "Large-signal behavior…", "Distortion and compression at high level",
                     "act:large_signal")):
                b = QPushButton(txt); b.setToolTip(tip); b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, k=key: self.deepAnalysis.emit(k))
                tag(b, help_key)
                lv.addWidget(b)
        split.addWidget(left)

        # ---------------- centre: layout bar + grid of panels
        centre = QWidget()
        cv = QVBoxLayout(centre)
        cv.setContentsMargins(6, 8, 6, 8)
        bar = QHBoxLayout()
        lab = QLabel("Layout"); lab.setObjectName("dim")
        bar.addWidget(lab)
        self.layout_group = QButtonGroup(self)
        self.layout_btns = {}
        for key, txt in (("1", "1"), ("2", "1×2"), ("2v", "2×1"), ("3", "1×3"), ("4", "2×2")):
            b = QPushButton(txt); b.setCheckable(True); b.setMinimumWidth(58)
            b.setStyleSheet("QPushButton { padding: 4px 6px; } QPushButton:checked { border-color: %s; }"
                            % theme.BRAND_RED)
            b.clicked.connect(lambda _=False, k=key: self.set_layout(k))
            self.layout_group.addButton(b)
            self.layout_btns[key] = b
            bar.addWidget(b)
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
        i = min(range(self.smooth.count()),
                key=lambda k: abs(self.smooth.itemData(k) - self.session.view.smoothing_oct))
        self.smooth.setCurrentIndex(i)       # as the view starts (Preferences ▸ Graph smoothing)
        self.smooth.currentIndexChanged.connect(lambda: self.session.set_view(smoothing_oct=self.smooth.currentData()))
        form.addRow("Smoothing", self.smooth)
        self.norm = QComboBox()
        self.norm.addItem("None", "none"); self.norm.addItem("To on-axis SPL", "on_axis")
        self.norm.addItem("At frequency", "at_freq")
        self.norm.currentIndexChanged.connect(self._norm_changed)
        form.addRow("Normalize", self.norm)
        from ..freqspin import FreqSpin
        self.norm_f = FreqSpin(1, 40000, 100)
        self.norm_f.setEnabled(False)          # only for "At frequency"
        self.norm_f.editingFinished.connect(self._norm_changed)
        form.addRow("  at", self.norm_f)
        self.range = QComboBox()
        for txt, v in (("Auto", 0.0), ("50 dB", 50.0), ("40 dB", 40.0), ("30 dB", 30.0), ("20 dB", 20.0)):
            self.range.addItem(txt, v)
        self.range.currentIndexChanged.connect(lambda: self.session.set_view(db_range=self.range.currentData()))
        form.addRow("dB span", self.range)
        # absolute levels: the run's far-field response, scaled by 1/r (no near-field data exists to show instead)
        self.dist = QComboBox()
        for txt, v in (("1 m (far field, scaled)", 1.0), ("2 m (far field, scaled)", 2.0)):
            self.dist.addItem(txt, v)
        self.dist.setToolTip("Far-field SPL scaled by 1/r to this distance")
        self.dist.currentIndexChanged.connect(lambda: self.session.set_view(ref_distance=self.dist.currentData()))
        form.addRow("SPL at", self.dist)
        self.phase_ref = QComboBox()
        self.phase_ref.addItem("Time of flight removed", "tof")
        self.phase_ref.addItem("Raw (with flight time)", "raw")
        self.phase_ref.setToolTip("Take the travel time out of phase and group delay")
        self.phase_ref.currentIndexChanged.connect(
            lambda: self.session.set_view(phase_ref=self.phase_ref.currentData()))
        form.addRow("Phase", self.phase_ref)
        tv.addLayout(form)
        from PySide6.QtWidgets import QSizePolicy
        for fld in (self.smooth, self.norm, self.norm_f, self.range, self.dist, self.phase_ref):   # shrink, never clip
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
        for w, k in ((self.preset, "view:preset"), (self.run_list, "view:run"),
                     (self.marker_list, "view:markers"), (self.b_clear_markers, "view:markers")):
            tag(w, k)
        self._tag_source()
        for w, k in ((self.smooth, "view:smoothing"), (self.norm, "view:normalize"), (self.norm_f, "view:normalize_at"),
                     (self.range, "view:range"), (self.c_contrib, "view:contrib"), (self.c_diff, "view:diff"),
                     (self.dist, "view:distance"), (self.phase_ref, "view:phase_ref"),
                     (self.catalog, "panel:catalog")):
            tag(w, k)
        self.session.markersChanged.connect(self._refresh_markers)
        self.role = ""
        self.session.changed.connect(self._refresh_catalog)
        self.apply_preset(self.FIRST_PRESET)
        self.start_single()

    def start_single(self):
        """Open on one big graph (SPL). The other panels are ready behind it: 1×2 or 2×2 adds the overview
        graphs (key metrics, impedance, excursion) without repeating SPL."""
        if self.START_GRAPH is None or len(self.panels) < 2:
            return
        ids = [p.graph_id for p in self.panels]
        if self.START_GRAPH in ids and ids.index(self.START_GRAPH) > 0:
            k = ids.index(self.START_GRAPH)
            self.panels[k].set_graph(ids[0])
        self.panels[0].set_graph(self.START_GRAPH)
        self.set_layout("1")
        self.preset.setCurrentIndex(-1)     # no preset is showing

    # ------------------------------------------------------------------ overridable sections
    def _build_source(self, lv):
        """Left, above the graph list: the runs. Click one to show it, tick others to overlay (compare) them;
        rename and delete them here."""
        lv.addWidget(_section("Runs"))
        self.run_list = QListWidget()
        self.run_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.run_list.customContextMenuRequested.connect(self._run_menu)
        self.run_list.currentItemChanged.connect(self._run_changed)
        self.run_list.itemChanged.connect(self._overlays_changed)
        lv.addWidget(self.run_list)
        row = QHBoxLayout(); row.setSpacing(6)
        self.b_rename = QPushButton("Rename…"); self.b_rename.setAutoDefault(False)
        self.b_rename.clicked.connect(lambda: self._act_on_current("rename"))
        self.b_delete = QPushButton("Delete…"); self.b_delete.setAutoDefault(False)
        self.b_delete.clicked.connect(lambda: self._act_on_current("delete"))
        row.addWidget(self.b_rename); row.addWidget(self.b_delete); row.addStretch(1)
        lv.addLayout(row)
        self.runs_hint = QLabel("Click a run to show it. Tick the box of another run to overlay it for comparison.")
        self.runs_hint.setObjectName("dim"); self.runs_hint.setWordWrap(True)
        lv.addWidget(self.runs_hint)

    def _act_on_current(self, action):
        if self.session.primary:
            self.runAction.emit(action, self.session.primary)

    def _run_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        it = self.run_list.itemAt(pos)
        rid = it.data(Qt.UserRole) if it else None
        if not rid:
            return
        m = QMenu(self)
        if rid != self.session.primary:
            m.addAction("Show this run", lambda: self.run_list.setCurrentItem(it))
            m.addAction("Compare with the shown run" if it.checkState() != Qt.Checked else "Stop comparing",
                        lambda: it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked))
            m.addSeparator()
        m.addAction("Compare with all other runs", lambda: self.compare_all(rid))
        m.addSeparator()
        m.addAction("Rename…", lambda: self.runAction.emit("rename", rid))
        m.addAction("Delete…", lambda: self.runAction.emit("delete", rid))
        m.exec(self.run_list.viewport().mapToGlobal(pos))

    def compare_all(self, rid):
        """Show run `rid` with every other run overlaid."""
        self.session.set_primary(rid)
        self.session.set_overlays([r.id for r in self.doc.project.runs if r.id != rid])
        self._fill_overlays()

    def _tag_source(self):
        pass

    def _build_tools(self, tv):
        """Right, below the display options."""
        tv.addWidget(_section("Levels"))
        self.drive = DrivePanel()
        self.drive.changed.connect(self._drive_changed)
        self.drive.editCrossover.connect(lambda: self.editCrossover.emit())
        tv.addWidget(self.drive)

    def graph_layout(self):
        return self.LAYOUT or catalog_layout(CATALOG)

    # ------------------------------------------------------------------ document
    def set_document(self, doc, run_id=None):
        self.doc = doc
        self.drive.set_document(doc)
        self.session.set_document(doc, run_id)
        self._fill_overlays()

    def _fill_overlays(self):
        """The run list: the shown run selected and in bold (no tick box), the others tickable for overlay."""
        from .. import theme as _th
        lst = self.run_list
        lst.blockSignals(True)
        lst.clear()
        runs = list(self.doc.project.runs) if getattr(self, "doc", None) else []
        cur = None
        for r in reversed(runs):          # newest first
            tm = r.timings or {}
            it = QListWidgetItem(r.name)
            it.setData(Qt.UserRole, r.id)
            it.setToolTip(f"{r.name}\n{r.created[:16].replace('T', ' ')} · {tm.get('ndofs', 0):,} unknowns · "
                          f"{tm.get('wall_s', 0) or 0:.0f} s · {str(tm.get('backend', 'cpu')).upper()}")
            if r.id == self.session.primary:
                f = it.font(); f.setBold(True); it.setFont(f)
                it.setText("▸ " + r.name)
                cur = it
            else:
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if r.id in self.session.overlays else Qt.Unchecked)
            lst.addItem(it)
        if cur is not None:
            lst.setCurrentItem(cur)
        if not runs:
            it = QListWidgetItem("(no runs yet: run a simulation)")
            it.setFlags(Qt.NoItemFlags)
            lst.addItem(it)
        lst.blockSignals(False)
        lst.setFixedHeight(min(max(lst.count(), 1), 6) * max(lst.sizeHintForRow(0), 22) + 8)
        for b in (self.b_rename, self.b_delete):
            b.setEnabled(bool(runs))
        self.runs_hint.setVisible(len(runs) > 1)

    def _run_changed(self, item, _prev=None):
        rid = item.data(Qt.UserRole) if item is not None else None
        if rid and rid != self.session.primary:
            self.session.set_primary(rid)
            self.session.set_overlays([o for o in self.session.overlays if o != rid])
            self._fill_overlays()

    def _overlays_changed(self, *_):
        ids = []
        for i in range(self.run_list.count()):
            it = self.run_list.item(i)
            rid = it.data(Qt.UserRole)
            if rid and rid != self.session.primary and (it.flags() & Qt.ItemIsUserCheckable) \
                    and it.checkState() == Qt.Checked:
                ids.append(rid)
        self.session.set_overlays(ids)

    def _norm_changed(self):
        self.norm_f.setEnabled(self.norm.currentData() == "at_freq")
        self.session.set_view(normalize=self.norm.currentData(), normalize_freq=self.norm_f.value())

    def _drive_changed(self):
        self.session.invalidate()
        self.driveChanged.emit()

    # ------------------------------------------------------------------ panels
    def set_layout(self, key):
        rows, cols = LAYOUTS[key]
        b = getattr(self, "layout_btns", {}).get(key)
        if b is not None:
            b.setChecked(True)
        n = rows * cols
        defaults = self.DEFAULTS
        while len(self.panels) < n:
            gid = defaults[len(self.panels) % len(defaults)]
            p = GraphPanel(self.session, gid, layout=self.graph_layout())
            p.set_role(self.role)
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

    def presets(self) -> dict:
        """The presets for the current role, each without the graphs that mean nothing for it."""
        from .graphs import BY_ID
        out = {}
        for name, ids in self.PRESETS.items():
            ids = ROLE_PRESETS.get(self.role, {}).get(name, ids) if self.PRESETS is PRESETS else ids
            ids = [g for g in ids if g not in BY_ID or offered(BY_ID[g], self.role)]
            if ids:
                out[name] = ids
        return out

    def _set_role(self, role):
        """The speaker's role changed (or a run of another kind was opened): offer only the graphs that suit it."""
        if role == self.role:
            return
        self.role = role
        self.preset.blockSignals(True)
        cur = self.preset.currentText()
        self.preset.clear()
        self.preset.addItems(list(self.presets()))
        i = self.preset.findText(cur)
        self.preset.setCurrentIndex(max(i, 0) if cur else -1)
        self.preset.blockSignals(False)
        for p in self.panels:
            p.set_role(role)

    def apply_preset(self, name):
        ids = self.presets().get(name) or self.PRESETS[name]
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
        from .graphs import role_of
        if ds is not None:
            self._set_role(role_of(ds))
        cur = None
        self.catalog.clear()
        from .graphs import BY_ID
        for cur, ids in self.graph_layout():
            cat = QTreeWidgetItem([cur])
            f = cat.font(0); f.setBold(True); cat.setFont(0, f)
            cat.setFlags(Qt.ItemIsEnabled)
            self.catalog.addTopLevelItem(cat)
            ids = [gid for gid in ids if offered(BY_ID[gid], self.role)]
            if not ids:
                self.catalog.takeTopLevelItem(self.catalog.indexOfTopLevelItem(cat))
                continue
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
