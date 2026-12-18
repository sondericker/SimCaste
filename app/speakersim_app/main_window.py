"""Main window: dock layout, menus/toolbar, document lifecycle, running simulations."""
from __future__ import annotations

import logging

import numpy as np
from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QDockWidget, QFileDialog, QLabel, QMainWindow, QMessageBox,
                               QSizePolicy, QStackedWidget, QToolButton, QWidget)

from speakersim.project import Project, ProjectDocument, example_ported_sub
from speakersim.project.io import safe_filename

from . import __version__, theme
from .brand_ui import AboutDialog, WelcomePage
from .theme import COMPANY, PRODUCT, brand_path
from .jobs import JobRunner
from .panels.inspector import Inspector
from .panels.log_panel import LogPanel
from .panels.project_tree import ProjectTree
from .analysis.workspace import AnalysisWorkspace
from .theme.icons import icon
from .units import fmt_hz, plural
from .viewport import Viewport

log = logging.getLogger("speakersim.app")
MAX_RECENT = 8
LAYOUT_VERSION = 4  # bump when docks change so stale saved layouts are ignored



def _is_example(path) -> bool:
    """True for a file inside the shipped examples folder (read-only for the user)."""
    from .panels.examples_gallery import EXAMPLES_DIR
    try:
        return Path(path).resolve().is_relative_to(EXAMPLES_DIR.resolve())
    except (OSError, ValueError):
        return False


def _new_driver_label(driver_id: str, taken: set) -> str:
    """A placed driver's name from the job it's bought for ("Woofer", "Midrange", "Tweeter"...), numbered when that
    name is taken ("Woofer 2"), as the wizard names them; "Driver n" if the library doesn't know it."""
    from speakersim.drivers import DriverLibrary
    from speakersim.drivers.library import typical_role
    names = {"sub": "Subwoofer", "woofer": "Woofer", "midbass": "Mid-bass", "mid": "Midrange", "tweeter": "Tweeter",
             "horn": "Compression driver", "radiator": "Radiator"}
    rec = next((r for r in DriverLibrary().records() if r.get("id") == driver_id), None)
    base = names.get(typical_role(rec), "Driver") if rec else "Driver"
    if base != "Driver" and base not in taken:
        return base
    return next(f"{base} {k}" for k in range(2 if base != "Driver" else 1, 500) if f"{base} {k}" not in taken)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings(COMPANY, PRODUCT)
        self.doc: ProjectDocument | None = None
        self.dirty = False
        self.runner = JobRunner(self)
        self.runner.progress.connect(self._on_progress)
        self.runner.log.connect(lambda lvl, m: self.log_panel.append(lvl, m))
        self.runner.log.connect(lambda lvl, m: self.simulate.console_line(lvl, m))
        self.runner.finished.connect(self._on_run_finished)
        self.runner.failed.connect(self._on_run_failed)
        self.runner.sweepFinished.connect(self._on_sweep_finished)

        self.setWindowTitle(f"{PRODUCT} — {COMPANY}")
        theme.fit_to_screen(self, 1500, 920)
        self.setDockNestingEnabled(True)
        self.setCorner(Qt.BottomLeftCorner, Qt.LeftDockWidgetArea)
        self.setCorner(Qt.BottomRightCorner, Qt.RightDockWidgetArea)

        self.viewport = Viewport(self)
        self.welcome = WelcomePage()
        self.welcome.exampleRequested.connect(self.examples_gallery)
        self.welcome.wizardRequested.connect(self.design_wizard)
        self.welcome.openRequested.connect(self.open_dialog)
        self.welcome.recentRequested.connect(self.open_path)
        self.stack = QStackedWidget()
        # hidden pages must not force the window size (the stack's minimum is the max over ALL pages)
        self.stack.setMinimumSize(420, 300)
        from PySide6.QtWidgets import QScrollArea
        welcome_scroll = QScrollArea(); welcome_scroll.setWidgetResizable(True); welcome_scroll.setFrameShape(QScrollArea.NoFrame)
        welcome_scroll.setWidget(self.welcome)
        self._welcome_page = welcome_scroll
        self.stack.addWidget(welcome_scroll)
        self.analysis = AnalysisWorkspace()
        self.analysis.driveChanged.connect(self._mark_dirty)
        self.analysis.session.projectEdited.connect(self._mark_dirty)
        self.analysis.driveChanged.connect(lambda *_: self.viewport.field.invalidate_drive())
        self.analysis.runAction.connect(lambda act, rid: self._run_action(act, rid))
        self.analysis.deepAnalysis.connect(lambda k: self.tolerance_study() if k == "tolerance" else self.large_signal())
        self.analysis.editCrossover.connect(lambda: self.set_mode("crossover"))
        from .simulate_page import SimulatePage
        self.simulate = SimulatePage()
        self.simulate.runRequested.connect(self.run_simulation)
        self.simulate.cancelRequested.connect(self.cancel_simulation)
        self.simulate.sweepRequested.connect(self.parameter_sweep)
        self.simulate.designRequested.connect(lambda: (self.set_mode("design"), self.d_setup.raise_()))
        self.simulate.changed.connect(self._sim_settings_changed)
        self.simulate.analyzeRequested.connect(lambda rid: self._run_action("analyse", rid))
        from .crossover.workspace import CrossoverWorkspace
        self.crossover = CrossoverWorkspace()
        self.crossover.changed.connect(self._crossover_changed)
        self.crossover.navigate.connect(self.set_mode)
        self._build_areas()
        self._xo_stale = False
        self.setCentralWidget(self.stack)
        self.mode = "design"
        self.design_view = "3d"        # Design area: "3d" (the model) or "crossover" (the crossover editor)
        self.tree = ProjectTree()
        self.tree.selected.connect(self._on_tree_select)
        self.inspector = Inspector()
        self.inspector.changed.connect(self._inspector_changed)
        self.inspector.deleteDriver.connect(self._delete_driver)
        self.inspector.requestAction.connect(lambda a: self._setup_action(a))
        self.inspector.placementChanged.connect(lambda pl: self._placement_changed(pl))
        self.inspector.dampingChanged.connect(lambda d: self._damping_changed(d))
        self.inspector.roleChanged.connect(lambda r, b: self._role_changed(r, b))
        self.viewport.facePicked.connect(self._face_picked)
        self.viewport.stateChanged.connect(self._sync_view_actions)
        self.log_panel = LogPanel()
        from PySide6.QtWidgets import QPushButton as _QPB, QVBoxLayout as _QVB, QWidget as _QW
        tree_box = _QW(); tv = _QVB(tree_box); tv.setContentsMargins(0, 0, 0, 0); tv.setSpacing(6)
        tv.addWidget(self.tree, 1)
        self.b_edit_design = _QPB("Edit design…"); self.b_edit_design.setAutoDefault(False)
        self.b_edit_design.setToolTip("Reopen the wizard: drivers and box (type fixed)")
        self.b_edit_design.clicked.connect(lambda: self.edit_design("tune"))
        from .explain import tag as _tag_ed
        _tag_ed(self.b_edit_design, "act:edit_design")
        self.b_next_sim = _QPB("Next: Simulation ▸"); self.b_next_sim.setObjectName("primary")
        self.b_next_sim.setAutoDefault(False)
        self.b_next_sim.clicked.connect(lambda: self.set_mode("simulate"))
        tv.addWidget(self.b_edit_design); tv.addWidget(self.b_next_sim)
        self.d_tree = self._dock("Design", tree_box, Qt.LeftDockWidgetArea)
        self.tree.itemDoubleClicked.connect(self._tree_double_clicked)
        from PySide6.QtWidgets import QStackedWidget as _QSW
        self.insp_stack = _QSW()
        self.insp_stack.addWidget(self.inspector)
        self.xo_controls = self.crossover.embed_controls()   # Filters & crossover: its inspector lives here
        self.insp_stack.addWidget(self.xo_controls)
        self.d_insp = self._dock("Properties", self.insp_stack, Qt.RightDockWidgetArea)
        self.d_insp.setMinimumWidth(340)   # the driver page (fields with nudge / rotate buttons) needs this much
        self.d_log = self._dock("Log", self.log_panel, Qt.BottomDockWidgetArea)
        from .panels.setup_panel import SetupPanel
        self.setup = SetupPanel()
        self.setup.action.connect(self._setup_action)
        self.setup.placementChanged.connect(self._placement_changed)
        self.d_setup = self._dock("Setup", self.setup, Qt.LeftDockWidgetArea)
        self.tabifyDockWidget(self.d_tree, self.d_setup)
        self.tree.setMinimumWidth(240)
        self.setup.setMinimumWidth(340)  # Windows fonts: "Mark a port opening" needs ~285 px + card margins
        self.inspector.setMinimumWidth(270)
        self.tree.runAction.connect(self._run_action)
        self.resizeDocks([self.d_tree, self.d_insp], [350, 360], Qt.Horizontal)
        self.resizeDocks([self.d_log], [190], Qt.Vertical)
        self.d_log.hide()   # the Simulate console shows the solver's progress; View ▸ Log brings this back
        self._default_state = self.saveState()

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()
        self._restore_window()
        from .explain import ExplainManager, tag
        self.eli5 = ExplainManager(self, self.eli5_btn)
        tag(self.eli5_btn, "act:explain")
        tag(self.viewport, "panel:viewport"); tag(self.tree, "panel:tree"); tag(self.inspector, "panel:properties")
        tag(self.log_panel, "panel:log"); tag(self.analysis, "panel:analysis")
        from .explain import tooltip_for
        for a, k in ((self.a_run, "act:run"), (self.a_xray, "act:xray"), (self.a_clip, "act:section"),
                     (self.a_wizard, "act:wizard"), (self.a_new, "act:new"), (self.a_open, "act:open"),
                     (self.a_save, "act:save"), (self.a_iso, "act:iso"), (self.a_front, "act:front"),
                     (self.a_top, "act:top"), (self.a_side, "act:side"), (self.a_fit, "act:fit"),
                     (self.a_add_driver, "act:add_driver"), (self.a_cancel, "act:cancel")) + tuple(
                     (getattr(self, n), k) for n, k in (("a_example", "act:examples"), ("a_report", "act:report"), ("a_plans", "act:plans"),
                                                         ("a_vcad", "act:export_vituixcad"),
                                                         ("a_spin", "act:export_cea2034"), ("a_wav", "act:export_wav"),
                                                         ("a_sofa", "act:export_sofa"), ("a_clf", "act:export_clf"),
                                                         ("a_import", "act:import"), ("a_drivers", "act:library"),
                                                         ("a_import_mesh", "act:import_mesh"),
                                                         ("a_mesh", "act:preview_mesh"), ("a_sweep", "sweep:param"), ("a_tol", "act:tolerance"),
                                                         ("a_ls", "act:large_signal"),
                                                         ("a_port", "act:port_probe"), ("a_point", "act:point_probe"))
                     if hasattr(self, n)):
            a.setToolTip(tooltip_for(k, a.text()))
            for w in a.associatedObjects():
                if isinstance(w, QWidget):
                    tag(w, k)
        tag(self.mode_btns["design"], "act:design")
        tag(self.mode_btns["simulate"], "act:simulate")
        tag(self.mode_btns["analysis"], "act:analysis")
        self.new_document(example=False)

    # ------------------------------------------------------------------ layout helpers
    def _dock(self, title, widget, area):
        d = QDockWidget(title, self)
        d.setObjectName(title.replace(" ", "_"))
        d.setWidget(widget)
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(area, d)
        return d

    def _act(self, text, slot, shortcut=None, ic=None, checkable=False, tip=None):
        a = QAction(text, self)
        if ic:
            a.setIcon(icon(ic, "#e6e6e9"))  # toolbar is always the black brand bar
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.setCheckable(checkable)
        if tip:
            a.setToolTip(tip); a.setStatusTip(tip)
        a.triggered.connect(slot)
        return a

    def _build_actions(self):
        A = self._act
        self.a_new = A("&New project", lambda: self.new_document(), "Ctrl+N", "new")
        self.a_example = A("Example projects…", self.examples_gallery, None, "box",
                           tip="Ready-to-explore designs with results and 3D models")
        self.a_wizard = A("New design &wizard…", self.design_wizard, None, "wizard",
                          tip="New design, step by step")
        self.a_open = A("&Open…", self.open_dialog, "Ctrl+O", "open")
        self.a_save = A("&Save", self.save, "Ctrl+S", "save")
        self.a_save_as = A("Save &as…", self.save_as, "Ctrl+Shift+S")
        self.a_quit = A("E&xit", self.close, "Ctrl+Q")
        self.a_run = A("Run simulation", self.run_simulation, None, "run", tip="Run the simulation")
        self.a_cancel = A("Cancel", self.cancel_simulation, None, "stop", tip="Stop")
        self.a_cancel.setEnabled(False)
        self.a_iso = A("Isometric", lambda: self.viewport.view_iso(), None, "iso", tip="Isometric view")
        self.a_front = A("Front", lambda: self.viewport.view_front(), None, "front", tip="Front view")
        self.a_top = A("Top", lambda: self.viewport.view_top(), None, "top", tip="Top view")
        self.a_side = A("Side", lambda: self.viewport.view_side(), None, "side", tip="Side view")
        self.a_fit = A("Fit to window", lambda: self.viewport.fit(), None, "fit", tip="Fit to window")
        self.a_xray = A("X-ray", lambda on: self.viewport.set_xray(on, self.doc), None, "xray", checkable=True,
                        tip="See-through enclosure")
        self.a_clip = A("Section", lambda on: self.viewport.set_clip(on, self.doc), None, "clip", checkable=True,
                        tip="Cut-away view")
        self.a_reset_layout = A("Reset window layout", self._reset_layout)
        self.a_about = A(f"About {PRODUCT}", self._about)
        self.a_guide = A("Quick start guide", self._guide)
        self.a_help = A("Help Center…", lambda: self.help_center("guide:start"))
        self.a_theory = A("Theory of operation", lambda: self.help_center("guide:theory"))
        self.a_fem = A("How the FEM simulation works", lambda: self.help_center("guide:fem"))
        self.a_glossary = A("Glossary of terms", lambda: self.help_center("guide:glossary"))
        self.a_xo_help = A("How crossovers work", lambda: self.help_center("guide:crossover"))
        self.a_graphs_help = A("How to read the graphs", lambda: self.help_center("guide:reading"))
        self.a_tour = A("Welcome tour", lambda: self.show_tour(force=True))
        self.a_plans = A("Export &build plans (PDF)…", self.export_plans, None,
                         tip="Dimensioned drawings and a cut list for building the box")
        self.a_report = A("Export design &report (PDF)…", self.export_report, None,
                          tip="PDF report of the selected run")
        self.a_vcad = A("Driver responses for &VituixCAD…", self.export_vituixcad,
                        tip="Polar FRD + ZMA files per driver")
        self.a_spin = A("CTA-2034-A &spinorama (CSV)…", self.export_cea2034, tip="Spinorama curves as CSV")
        self.a_wav = A("Impulse responses (&WAV)…", self.export_wav, tip="Impulse responses as float WAV")
        self.a_sofa = A("Directivity as &SOFA (AES69)…", lambda: self.export_directivity("sofa"),
                        tip="Complex directivity for room-acoustics tools")
        self.a_clf = A("&CLF balloon (text)…", lambda: self.export_directivity("clf"),
                       tip="5° balloon in 1/3 octaves, CLF2 text")
        self.a_import = A("&Import enclosure (STEP / IGES / STL)…", self.import_cad, None, "import",
                          tip="Import a STEP, IGES or STL enclosure")
        self.a_import_mesh = A("Import volume &mesh (gmsh / VTK / NASTRAN / UNV)…", self.import_mesh,
                               tip="Tetrahedral air mesh from another mesher")
        self.a_add_driver = A("Add driver", self.add_driver, None, "driver",
                              tip="Add a driver")
        self.a_undo = A("&Undo", self.undo, "Ctrl+Z")
        self.a_redo = A("&Redo", self.redo, "Ctrl+Y")
        self.a_axis_pick = A("Set on-axis from a panel", lambda: self._start_pick("axis"))
        self.a_axis_drv = A("Set on-axis from a driver…", self.axis_from_driver)
        self.a_port = A("Mark a port opening", lambda: self._start_pick("port"))
        self.a_point = A("Add interior probe", lambda: self._start_pick("point"))
        self.a_mesh = A("Preview mesh", self.preview_mesh)
        self.a_sweep = A("Parameter sweep…", self.parameter_sweep)
        self.a_tol = A("Driver &tolerance study…", self.tolerance_study,
                       tip="How sample-to-sample driver spread moves the results")
        self.a_ls = A("&Large-signal behavior…", self.large_signal,
                      tip="Distortion, compression and heating at high level")
        self.a_drivers = A("Driver &library…", self.driver_library, None, "driver",
                           tip="Driver library")

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        for a in (self.a_wizard, self.a_new, self.a_example, self.a_open, self.a_import, self.a_import_mesh):
            m.addAction(a)
        self.m_recent = m.addMenu("Open &recent")
        self._refresh_recent()
        m.addSeparator()
        m.addActions([self.a_save, self.a_save_as])
        m.addSeparator()
        m.addAction(self.a_report)
        m.addAction(self.a_plans)
        mx = m.addMenu("Export for other &tools")
        mx.addActions([self.a_vcad, self.a_spin, self.a_wav, self.a_sofa, self.a_clf])
        m.addSeparator()
        m.addAction(self.a_quit)
        m = mb.addMenu("&Edit")
        m.addActions([self.a_undo, self.a_redo])
        m.addSeparator()
        self.a_prefs = self._act("Settings…", self.preferences, "Ctrl+,")
        self.a_prefs.setMenuRole(QAction.PreferencesRole)   # macOS: SimCaste ▸ Settings…
        m.addAction(self.a_prefs)
        m = mb.addMenu("&Design")
        self.a_edit_design = self._act("&Edit design (wizard)…", lambda: self.edit_design("tune"))
        m.addAction(self.a_edit_design)
        m.addSeparator()
        m.addActions([self.a_add_driver, self.a_axis_drv, self.a_axis_pick, self.a_port, self.a_point])
        m.addSeparator()
        m.addAction(self.a_mesh)
        m = mb.addMenu("&Drivers")
        m.addAction(self.a_add_driver)
        m.addAction(self.a_drivers)
        self.a_xopage = self._act("Crossover designer", lambda: self.set_mode("crossover"))
        m.addSeparator()
        m.addAction(self.a_xopage)
        m = mb.addMenu("&Simulation")
        self.a_simpage = self._act("Simulation settings && progress", lambda: self.set_mode("simulate"))
        m.addAction(self.a_simpage)
        m.addSeparator()
        m.addActions([self.a_run, self.a_cancel])
        m.addAction(self.a_sweep)
        m = mb.addMenu("&Analysis")
        self.a_anpage = self._act("Analysis (graphs && runs)", lambda: self.set_mode("analysis"))
        m.addAction(self.a_anpage)
        m.addSeparator()
        m.addAction(self.a_tol)
        m.addAction(self.a_ls)
        m = mb.addMenu("&View")
        m.addActions([self.a_iso, self.a_front, self.a_top, self.a_side, self.a_fit])
        m.addSeparator()
        m.addActions([self.a_xray, self.a_clip])
        m.addSeparator()
        for d in (self.d_tree, self.d_setup, self.d_insp, self.d_log):
            m.addAction(d.toggleViewAction())
        m.addAction(self.a_reset_layout)
        m = mb.addMenu("&Help")
        m.addAction(self.a_help)
        m.addSeparator()
        m.addActions([self.a_guide, self.a_graphs_help, self.a_theory, self.a_fem, self.a_xo_help, self.a_glossary])
        m.addSeparator()
        m.addAction(self.a_tour)
        m.addAction(self.a_about)

    def preferences(self):
        from .panels.preferences import PreferencesDialog
        dlg = PreferencesDialog(self, self.doc.project if getattr(self, "doc", None) else None)
        if not dlg.exec():
            return
        if dlg.units_changed:
            self._set_units(self.settings.value("units", "in"))
        if dlg.applied_to_project:
            self._sim_settings_changed("sweep")
            self.simulate.refresh()

    def _build_toolbar(self):
        tb = self.addToolBar("Main")
        tb.setObjectName("BrandBar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonIconOnly)
        # brand lockup: SS monogram + "SUBCASTE SOUND / SimCaste"
        logo = QLabel()
        pm = QPixmap(brand_path("monogram.png")).scaledToHeight(80, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(2.0)
        logo.setPixmap(pm)
        logo.setContentsMargins(0, 0, 8, 0)
        logo.setToolTip(f"{PRODUCT} by {COMPANY}")
        tb.addWidget(logo)
        lock = QLabel(f'<div style="line-height:105%"><span style="color:{theme.BRAND_RED};font-size:7pt;'
                      f'font-weight:600;letter-spacing:2px">{COMPANY.upper()}</span><br>'
                      f'<span style="font-family:{theme.SERIF};font-size:14pt;color:#ffffff">{PRODUCT}</span></div>')
        lock.setTextFormat(Qt.RichText)
        lock.setContentsMargins(0, 0, 16, 0)
        tb.addWidget(lock)
        tb.addSeparator()
        tb.addActions([self.a_wizard, self.a_new, self.a_open, self.a_save])
        # the 3D view tools (standard views, see-through, cut, add driver) live in the View / Design menus and on
        # their keys (0 1 3 7, F, X, C): they only matter in the Design view, so they don't take toolbar space
        spacer = QWidget(); spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        # Design | Simulation | Analysis workspaces (segmented)
        self.mode_btns = {}
        for key, txt in (("design", "Design"), ("simulate", "Simulation"), ("analysis", "Analysis")):
            b = QToolButton(); b.setText(txt); b.setCheckable(True); b.setObjectName("segment")
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k, keep=True))
            tb.addWidget(b)
            self.mode_btns[key] = b
        gap = QWidget(); gap.setFixedWidth(18); tb.addWidget(gap)
        self.eli5_btn = QToolButton(); self.eli5_btn.setText("Explain")
        self.eli5_btn.setToolTip("Explain the selected thing in plain words (F1)")
        tb.addWidget(self.eli5_btn)

    def _build_statusbar(self):
        sb = self.statusBar()
        self.sb_info = QLabel(""); sb.addWidget(self.sb_info, 1)
        # units are a preference now: Settings ▸ General

    # ------------------------------------------------------------------ settings
    def _restore_window(self):
        g = self.settings.value("geometry")
        if isinstance(g, QByteArray):
            self.restoreGeometry(g)
            theme.keep_on_screen(self)  # saved on a bigger monitor / other scaling: bring it back
        s = self.settings.value("windowState")
        if isinstance(s, QByteArray):
            self.restoreState(s, LAYOUT_VERSION)

    def _reset_layout(self):
        self.restoreState(self._default_state)

    def _set_units(self, u):
        """Show lengths in `u` (Settings ▸ General). Display only: the project's geometry is stored in meters."""
        if self.doc and self.doc.project.units != u:
            self.doc.project.units = u
            self._refresh_all()
            cur = self.tree.currentItem()
            self._on_tree_select(*(cur.data(0, Qt.UserRole) if cur else (None, None)))   # rebuild Properties

    # ------------------------------------------------------------------ documents
    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        r = QMessageBox.question(self, "Unsaved changes", "Save changes to the current project first?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def _set_document(self, doc, dirty=False):
        if self.doc is not None and self.doc is not doc:
            self.doc.close()
        self.doc = doc
        self.dirty = dirty
        doc.project.units = self.settings.value("units", "in")   # the user's units (Settings), whatever it was saved in
        self._refresh_all(reset_camera=True)
        self._reset_history()
        from speakersim.project import preflight
        (self.d_setup if preflight.blocking(preflight.checks(doc.project)) or not doc.project.runs
         else self.d_tree).raise_()
        self._update_title()

    def new_document(self, example=False):
        if not self._confirm_discard():
            return
        p = example_ported_sub() if example else Project(units=self.settings.value("units", "in"))
        if not example:
            from .panels.preferences import fem_fmax_default
            p.sweep.fem_fmax = fem_fmax_default()
        if example:
            p.units = self.settings.value("units", "in")
        self._set_document(ProjectDocument(p), dirty=example)
        log.info("new project%s", " from the ported-subwoofer example" if example else "")

    def examples_gallery(self):
        if not self._confirm_discard():
            return
        from .panels.examples_gallery import ExamplesGallery, example_path
        dlg = ExamplesGallery(self)
        if dlg.exec() and dlg.chosen:
            try:
                doc = ProjectDocument.open(example_path(dlg.chosen))
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(self, "Could not open example", str(e))
                return
            doc.path = None  # never overwrite the shipped example: Save asks for a location
            self._set_document(doc)
            self.analysis.set_document(doc)
            self.set_mode("analysis" if doc.project.runs else "design")
            self.log_panel.append("INFO", f"opened example '{doc.project.name}'")

    def design_wizard(self):
        if not self._confirm_discard():
            return
        from .wizard.design_wizard import DesignWizard
        dlg = DesignWizard(units=self.settings.value("units", "in"), parent=self)
        if dlg.exec() and dlg.project is not None:
            self._set_document(ProjectDocument(dlg.project), dirty=True)
            log.info("created '%s' with the design wizard", dlg.project.name)
        elif getattr(dlg, "wants_import", False):
            self.import_cad(fresh=True)

    # ------------------------------------------------------------------ design editing
    def _inspector_changed(self, kind):
        self._record_undo()
        self._mark_dirty()
        self.setup.refresh(self.doc, self.runner.running)
        cur = self.tree.currentItem().data(0, Qt.UserRole) if self.tree.currentItem() else None
        if kind in ("driver", "sweep"):
            self.viewport.show_document(self.doc)
        if kind == "driver":  # e.g. a radiator's add-on mass: applied at evaluation, so the results follow it
            self._xo_stale = True
        elif kind == "probe":
            self.viewport.refresh_probes(self.doc, self.viewport.selected_probe)
        self.tree.blockSignals(True)
        self.tree.populate(self.doc)
        if cur:
            self.tree.select(*cur)
        self.tree.blockSignals(False)
        p = self.doc.project
        self.a_run.setEnabled(bool(p.drivers) and not self.runner.running)

    def _delete_driver(self, inst_id):
        self.doc.project.drivers = [d for d in self.doc.project.drivers if d.id != inst_id]
        self._changed("driver removed")
        self.tree.select("drivers")

    # ------------------------------------------------------------------ picking (drivers, axis, probes)
    PICK_HINTS = {
        "driver": "Click the panel where the driver mounts. Clicking inside an existing cut-out centers it there.",
        "move_driver": "Click the panel for the driver. Clicking inside an existing cut-out centers it there.",
        "axis": "Click a panel: on-axis becomes perpendicular to it, starting at the click point.",
        "port": "Click the port or line mouth: a marker drops there (centered if the opening is recognized).",
        "point": "Click an inside wall: the probe goes 5 cm into the air from there.",
        "line": "Trace the line: click inside walls from the closed end towards the mouth (each point goes "
                "to the middle of the channel). Enter or 'Finish line' ends it.",
    }

    def _start_pick(self, mode, payload=None):
        self.set_mode("design")
        if mode == "line":
            if getattr(self, "_pick", None) and self._pick[0] == "line":  # second press = finish
                self._finish_line()
                return
            self._line_pts = []
            if not self.a_clip.isChecked():  # cut the box open: inside walls must be clickable
                self.a_clip.trigger()
        self._pick = (mode, payload)
        if not self.viewport.start_pick():
            self._pick = None
            QMessageBox.information(self, "Nothing to pick", "Create or import an enclosure first.")
            return
        hint = self.PICK_HINTS[mode]
        self.log_panel.set_progress(None, hint + "  (Esc cancels)")
        self.statusBar().showMessage(hint, 10000)

    def add_driver(self):
        p = self.doc.project if self.doc else None
        if p is not None and p.enclosure.kind in ("stl", "step", "iges") and self.viewport.surface is not None:
            self._edit_imported("driver")          # the wizard's driver step: library, roles, devices, placement
            return
        from PySide6.QtWidgets import QInputDialog
        from speakersim.drivers import DriverLibrary
        recs = DriverLibrary().records()
        names = [f"{r.get('manufacturer', '')} {r.get('model', '')}".strip()
                 + ("  (placeholder)" if r.get("generic") else "") for r in recs]
        last = self.settings.value("lastDriver", "")
        start = next((i for i, r in enumerate(recs) if r["id"] == last), 0)
        name, ok = QInputDialog.getItem(self, "Add driver", "Driver model:", names, start, False)
        if ok:
            did = recs[names.index(name)]["id"]
            self.settings.setValue("lastDriver", did)
            self._start_pick("driver", did)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and getattr(self, "_pick", None) and self._pick[0] == "line":
            self._finish_line()
            return
        if e.key() == Qt.Key_Escape and getattr(self, "_pick", None):
            self._cancel_pick()
            return
        super().keyPressEvent(e)

    def _cancel_pick(self):
        self.viewport.stop_pick()
        if self._pick and self._pick[0] == "line":
            self._line_pts = []
            self.viewport.show_temp_path([])
            self.setup.set_line_state(None)
        self._pick = None
        self.log_panel.set_progress(None, "Picking canceled")

    def _finish_line(self):
        pts = list(getattr(self, "_line_pts", []))
        self.viewport.stop_pick()
        self._pick = None
        self._line_pts = []
        self.viewport.show_temp_path([])
        self.setup.set_line_state(None)
        if len(pts) < 2:
            self.log_panel.set_progress(None, "A line needs at least two points: nothing added")
            return
        p = self.doc.project
        P = np.asarray(pts, float)
        length = float(np.sum(np.linalg.norm(np.diff(P, axis=0), axis=1)))
        k = sum(1 for x in p.sweep.probes if x.get("kind") == "line") + 1
        p.sweep.probes.append({"name": f"Line {k}", "kind": "line", "role": "line",
                               "path": [[float(v) for v in q] for q in pts], "n": int(np.clip(length / 0.01, 40, 400))})
        self._changed(f"line probe added ({len(pts)} points, {length * 100:.0f} cm)")
        self.tree.select("probes")

    def _face_picked(self, fid, pos, normal):
        pick = getattr(self, "_pick", None)
        if not pick:
            return
        mode, payload = pick
        if mode == "line":  # stays armed: every click adds a point until Finish / Enter
            self._line_pts.append(self.viewport.channel_middle(pos, normal).tolist())
            self.viewport.show_temp_path(self._line_pts)
            self.setup.set_line_state(len(self._line_pts))
            self.viewport.start_pick()
            self.log_panel.set_progress(None, f"{len(self._line_pts)} point(s). Keep clicking along the line; "
                                              "Enter or 'Finish line' ends it, Esc cancels")
            return
        self._pick = None
        from speakersim.geometry.tessellate import nearest_opening
        from speakersim.project import DriverInstance
        p = self.doc.project
        pos, normal = np.asarray(pos, float), np.asarray(normal, float)
        wall = p.enclosure.params.get("wall", 0.019) if p.enclosure.kind == "wizard" else 0.019
        if mode == "driver":
            op = nearest_opening(self.viewport.surface, pos) if self.viewport.surface is not None else None
            snapped = op is not None
            c = op["center"] if snapped else pos
            n = op["normal"] if snapped else normal
            center = (c - n * wall / 2).tolist()
            labels = {d.label for d in p.drivers}
            label = _new_driver_label(payload, labels)
            inst = DriverInstance(label=label, driver_id=payload, center=center, axis=[float(x) for x in n],
                                  cut_hole=not snapped and p.enclosure.kind != "stl")
            p.drivers.append(inst)
            self._changed(f"mounted {label}" + (f" centered on an existing cut-out (Ø {2 * op['radius'] * 1000:.0f} mm)"
                                                if snapped else ""))
            self.tree.select("driver", inst.id)
        elif mode == "move_driver":
            self._move_driver_to(payload, pos, normal)
        elif mode == "axis":
            ref, fwd = self._outside_axis(pos, normal)
            p.sweep.ref = ref.tolist()
            p.sweep.forward = fwd.tolist()
            p.sweep.up = [0.0, 1.0, 0.0] if abs(fwd[1]) < 0.9 else [0.0, 0.0, 1.0]
            self._changed("listening axis set perpendicular to the picked panel")
            self.tree.select("axis")
        elif mode == "port":
            op = nearest_opening(self.viewport.surface, pos) if self.viewport.surface is not None else None
            k = sum(1 for x in p.sweep.probes if x.get("role") == "port") + 1
            if op is not None:
                r = op["radius"]
                n = op["normal"]  # outward from the panel
                # measure inside the duct (plane flow), ~1 equivalent radius in from the mouth
                center = (op["center"] - n * max(r, wall * 1.5)).tolist()
                rec = {"name": f"Port {k}", "kind": "disc", "role": "port", "center": center,
                       "normal": [float(x) for x in n], "radius": float(r * 0.95 if op["circular"] else r * 0.8),
                       "area_eff": float(op["area"])}
                msg = f"port probe added (opening ≈ {op['area'] * 1e4:.0f} cm²)"
            else:
                # no opening recognised (imported models): drop the disc where the user clicked, 1 cm into the air,
                # facing out of the clicked face; it is then moved / turned / sized in Properties
                r = 0.025
                rec = {"name": f"Port {k}", "kind": "disc", "role": "port",
                       "center": (pos + normal * 0.01).tolist(), "normal": [float(x) for x in normal],
                       "radius": r, "area_eff": float(np.pi * r * r)}
                msg = "port marker dropped where you clicked: move, turn and size it in Properties"
            p.sweep.probes.append(rec)
            self._changed(msg)
            self.tree.select("probe", len(p.sweep.probes) - 1)
        elif mode == "point":
            k = sum(1 for x in p.sweep.probes if x.get("kind") == "point") + 1
            center = (pos - normal * 0.05).tolist()  # 5 cm into the air (normal points out of the solid)
            p.sweep.probes.append({"name": f"Interior {k}", "kind": "point", "role": "box", "center": center})
            self._changed("interior probe added: move it with X / Y / Z in Properties")
            self.tree.select("probe", len(p.sweep.probes) - 1)

    def _outside_axis(self, pos, normal):
        """(start point, direction) for a listening axis picked on a panel: always on the OUTSIDE of the enclosure,
        pointing straight out of the panel. A click on an inner wall (X-ray, section, through an opening) or a
        triangle facing the wrong way still gives the outside panel on that side."""
        surf = self.viewport.surface
        if surf is None or not len(surf.points):
            return pos, normal / (np.linalg.norm(normal) + 1e-30)
        lo, hi = surf.points.min(axis=0), surf.points.max(axis=0)
        mid = 0.5 * (lo + hi)
        n = normal / (np.linalg.norm(normal) + 1e-30)
        a = int(np.argmax(np.abs(n)))
        if abs(n[a]) > 0.9:   # a front/back/top/bottom/side panel: exactly perpendicular, on the outer surface
            side = 1.0 if pos[a] >= mid[a] else -1.0
            fwd = np.zeros(3); fwd[a] = side
            ref = np.array(pos, float)
            ref[a] = hi[a] if side > 0 else lo[a]
            return ref, fwd
        # an angled panel (imported CAD): keep its angle, but make it point outward
        if np.dot(n, pos - mid) < 0:
            n = -n
        return np.array(pos, float), n

    def axis_from_driver(self):
        from PySide6.QtWidgets import QInputDialog
        p = self.doc.project
        if not p.drivers:
            QMessageBox.information(self, "No drivers", "Place a driver first.")
            return
        names = [d.label for d in p.drivers]
        name, ok = QInputDialog.getItem(self, "Listening axis", "On-axis follows the axis of:", names, 0, False)
        if not ok:
            return
        d = p.drivers[names.index(name)]
        ax = np.asarray(d.axis, float)
        p.sweep.ref = (np.asarray(d.center) + ax * d.thickness / 2).tolist()
        p.sweep.forward = ax.tolist()
        p.sweep.up = [0.0, 1.0, 0.0] if abs(ax[1]) < 0.9 else [0.0, 0.0, 1.0]
        self._changed(f"listening axis follows {d.label}")
        self.tree.select("axis")

    def import_cad(self, fresh=False):
        """fresh: start a new project from the model (New design ▸ Import my own model)."""
        start = self.settings.value("lastDir", str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Import enclosure", start, "CAD (*.step *.stp *.iges *.igs *.stl)")
        if path:
            self._import_path(path, fresh=fresh is True)

    def _import_path(self, path, reopen=False, fresh=False):
        from .panels.import_dialog import ImportDialog
        dlg = ImportDialog(path, self)
        if reopen:
            enc = self.doc.project.enclosure
            dlg.units.setCurrentText(enc.units)
            dlg.rotations = [list(r) for r in enc.rotations]
            dlg._draw(); dlg._show_size()
        if not dlg.exec():
            return
        spec = dlg.result_spec()
        from speakersim.project import EnclosureSpec
        if not reopen:
            if fresh or self.doc is None or self._is_empty():
                self._set_document(ProjectDocument(Project(name=Path(path).stem,
                                                           units=self.settings.value("units", "in"))))
            p = self.doc.project
            if p.drivers and QMessageBox.question(self, "Replace enclosure",
                                                  "Remove the drivers placed on the previous enclosure?") \
                    == QMessageBox.Yes:
                p.drivers = []
            asset = self.doc.add_asset(path)
            self.settings.setValue("lastDir", str(Path(path).parent))
        else:
            p = self.doc.project
            asset = p.enclosure.asset
        p.enclosure = EnclosureSpec(kind=spec["kind"], asset=asset, units=spec["units"],
                                    voxel_pitch=spec["voxel_pitch"], max_wall_thickness=spec["max_wall_thickness"],
                                    rotations=spec["rotations"])
        if not reopen:
            p.sweep.ref = p.sweep.forward = p.sweep.up = None
            p.sweep.probes = []
        self._changed(f"enclosure {asset}: units {spec['units']}, orientation {spec['rotations'] or 'as exported'}",
                      reset_camera=True)
        self.set_mode("design")
        self.d_setup.raise_()
        if not reopen and not p.drivers and self.viewport.surface is not None:
            # a fresh model: straight on to its drivers, in the same wizard as a designed box
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.edit_design("driver"))

    def import_mesh(self):
        """File ▸ Import volume mesh: a tetrahedral air mesh from another mesher, its groups mapped to roles."""
        start = self.settings.value("lastDir", str(Path.home()))
        from speakersim.geometry import mesh_import as mi
        path, _ = QFileDialog.getOpenFileName(self, "Import volume mesh", start, mi.FILTER)
        if not path:
            return
        from .panels.mesh_import_dialog import MeshImportDialog
        try:
            dlg = MeshImportDialog(path, self.inspector._lib, self)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Import volume mesh", str(e))
            return
        if not dlg.exec():
            return
        roles, driver_of, porous = dlg.mapping()
        if self.doc is None or self._is_empty():
            self._set_document(ProjectDocument(Project(name=Path(path).stem,
                                                       units=self.settings.value("units", "in"))))
        try:
            warn = mi.setup_project(self.doc, path, dlg.units.currentText(), roles, driver_of,
                                    lib=self.inspector._lib, porous_of=porous)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Import volume mesh", str(e))
            return
        self.settings.setValue("lastDir", str(Path(path).parent))
        p = self.doc.project
        p.sweep.ref = p.sweep.forward = p.sweep.up = None
        for w in warn:
            self.log_panel.append("WARN", w)
        self._changed(f"enclosure: imported mesh {p.enclosure.asset}", reset_camera=True)
        self.set_mode("design")

    def reorient(self):
        enc = self.doc.project.enclosure
        if enc.kind in ("step", "stl"):
            self._import_path(str(self.doc.asset_path(enc.asset)), reopen=True)

    # ------------------------------------------------------------------ setup actions
    def _setup_action(self, key):
        acts = {"repair": lambda: (self.set_mode("design"), self.tree.select("enclosure")), "orient": self.reorient, "wizard": self.design_wizard, "import": self.import_cad,
                "add_driver": self.add_driver, "library": self.driver_library,
                "axis_driver": self.axis_from_driver, "axis_pick": lambda: self._start_pick("axis"),
                "axis_edit": lambda: self.tree.select("axis"),
                "port_probe": lambda: self._start_pick("port"), "point_probe": lambda: self._start_pick("point"),
                "line_probe": lambda: self._start_pick("line"),
                "param_sweep": self.parameter_sweep,
                "edit_sweep": lambda: self.set_mode("simulate"), "edit_mesh": lambda: self.set_mode("simulate"),
                "preview_mesh": self.preview_mesh, "run": lambda: self.set_mode("simulate"),
                "simulate": lambda: self.set_mode("simulate"), "crossover": lambda: self.set_mode("crossover"),
                "edit_box": lambda: self.edit_design("tune"), "edit_driver": lambda: self.edit_design("driver")}
        if key.startswith("seat_driver:"):
            self._seat_driver(key.split(":", 1)[1])
            return
        if key.startswith("seat_behind:"):
            self._seat_behind(key.split(":", 1)[1])
            return
        if key.startswith("place_driver:"):
            _k, did, how = key.split(":")
            if not self.a_clip.isChecked() and how == "behind":
                self.a_clip.trigger()          # the back of an inside panel is only reachable with the box cut open
            self._start_pick("move_driver", (did, how))
            return
        if key == "fit_drivers":
            self._check_fit()
            return
        fn = acts.get(key)
        if fn:
            fn()

    def _sync_view_actions(self):
        for a, on in ((self.a_xray, self.viewport.xray), (self.a_clip, self.viewport.clip)):
            a.blockSignals(True); a.setChecked(on); a.blockSignals(False)

    def _move_driver_to(self, payload, pos, normal):
        """Put an existing driver on a clicked panel: square to it, either seated in it (firing out) or behind it
        (firing through it). Clicking inside an existing cut-out centers it there."""
        from speakersim.geometry.placement import mount_on_surface
        from speakersim.geometry.tessellate import nearest_opening
        from speakersim.project.pipeline import stl_plug_thickness
        did, how = payload
        d = next((x for x in self.doc.project.drivers if x.id == did), None)
        surf = self.viewport.surface
        if d is None or surf is None:
            return
        op = nearest_opening(surf, pos) if how == "front" else None    # behind: slots are not cut-outs to centre on
        if op is not None:
            pos, normal = np.asarray(op["center"], float), np.asarray(op["normal"], float)
        stl = self.doc.project.enclosure.kind == "stl"
        if stl:
            d.mount = "behind" if how == "behind" else "wall"
        # behind a panel (STL): the driver's front face (centre + thickness / 2) goes on the clicked surface
        t = stl_plug_thickness(self.doc, d) if stl and how != "behind" else float(d.thickness)
        c, a = mount_on_surface(pos, normal, how, t, surf.points, surf.tris)
        d.center, d.axis = [float(x) for x in c], [float(x) for x in a]
        self._changed(f"{d.label} placed {'behind the panel, firing through it' if how == 'behind' else 'in the panel'}")
        self.tree.select("driver", d.id)
        self.inspector.show_item(self.doc, "driver", d.id)     # the Mounted choice may have changed

    def _check_fit(self):
        """Report how each driver sits in an imported STL model (seconds, no meshing)."""
        from PySide6.QtGui import QGuiApplication
        from speakersim.project.pipeline import driver_fit
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            rows = driver_fit(self.doc)
        except Exception as e:  # noqa: BLE001
            rows = None
            err = str(e)
        finally:
            QGuiApplication.restoreOverrideCursor()
        if rows is None:
            QMessageBox.warning(self, "Driver fit", f"The fit could not be checked:\n\n{err}")
            return
        if not rows:
            QMessageBox.information(self, "Driver fit", "Nothing to check (this check is for imported STL models).")
            return
        bad = [r for r in rows if not r[1]]
        text = "\n".join(f"{'✗' if not ok else '✓'}  {label}: {msg}" for label, ok, msg in rows)
        note = ("\n\nAir gaps are cut automatically when the mesh is built, so the whole cone always moves air "
                "(like the space between a real cone and the panel it is mounted on).")
        head = "Fix the drivers marked ✗ before simulating.\n\n" if bad else "All drivers fit.\n\n"
        (QMessageBox.warning if bad else QMessageBox.information)(self, "Driver fit", head + text + note)

    def _seat_driver(self, did):
        """Slide a driver along its axis so the cone plane sits in the middle of the nearest wall."""
        from speakersim.geometry.placement import seat_on_wall
        from speakersim.geometry.tessellate import tessellate_occ, tessellate_trimesh
        from speakersim.project.pipeline import enclosure_geometry
        d = next((x for x in self.doc.project.drivers if x.id == did), None)
        if d is None:
            return
        try:
            kind, geo = enclosure_geometry(self.doc, None, cut_holes=False)
            surf = tessellate_occ(geo) if kind == "occ" else tessellate_trimesh(geo) if kind == "stl" else None
        except Exception as e:  # noqa: BLE001
            log.error("seat driver: %s", e)
            surf = None
        c = seat_on_wall(surf.points, surf.tris, d.center, d.axis) if surf is not None else None
        if c is None:
            self.statusBar().showMessage(f"{d.label}: no wall found along its axis; turn it to face a wall first",
                                         6000)
            return
        d.center = [float(x) for x in c]
        self.inspector.refresh_driver_position(d)
        self._inspector_changed("driver")
        self.statusBar().showMessage(f"{d.label} seated in the wall", 4000)

    def _seat_behind(self, did):
        """Slide a behind-the-panel driver along its axis until its front face touches the back of the panel."""
        from PySide6.QtGui import QGuiApplication
        from speakersim.project.pipeline import seat_behind_panel
        d = next((x for x in self.doc.project.drivers if x.id == did), None)
        if d is None:
            return
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            c = seat_behind_panel(self.doc, d)
        except Exception as e:  # noqa: BLE001
            log.error("seat behind panel: %s", e)
            c = None
        finally:
            QGuiApplication.restoreOverrideCursor()
        if c is None:
            self.statusBar().showMessage(f"{d.label}: no panel found in front of it (within 6 cm); point it at the "
                                         "panel it fires through, or use Flip direction", 8000)
            return
        d.center = [float(x) for x in c]
        self.inspector.refresh_driver_position(d)
        self._inspector_changed("driver")
        self.statusBar().showMessage(f"{d.label} seated against the back of the panel", 4000)

    def _damping_changed(self, d):
        from speakersim.materials import damping
        self.doc.project.sweep.damping = d
        self._changed(f"box damping: {damping.full_summary(self.doc.project)}")

    def _role_changed(self, role, band):
        from speakersim.project import role as R
        p = self.doc.project
        if role == p.role and list(band) == list(p.band):
            return
        p.role, p.band = role, list(band)
        self.simulate.set_document(self.doc)        # the suggested frequency range follows the role
        self._changed(f"speaker role: {R.describe(p, self.inspector._lib)}")

    def _placement_changed(self, pl):
        self.doc.project.sweep.placement = pl
        names = {"free": "free space", "floor": "on the floor", "floor_back": "floor + back wall", "corner": "corner"}
        self._changed(f"placement: {names.get(pl.get('preset'), pl.get('preset'))}")

    def preview_mesh(self):
        from PySide6.QtCore import QThread, Signal as _Sig
        from speakersim.project.pipeline import build_mesh, resolve_drivers

        doc = self.doc

        class _W(QThread):
            done = _Sig(object, str)

            def run(self_):
                try:
                    pl, _ = resolve_drivers(doc.project)
                    m = build_mesh(doc, pl)
                    self_.done.emit(m, "")
                except Exception as e:  # noqa: BLE001
                    self_.done.emit(None, str(e))

        self.log_panel.set_progress(0.0, "building mesh preview…")
        self._mesh_worker = _W(self)
        self._mesh_worker.done.connect(self._mesh_ready)
        self._mesh_worker.start()

    def _mesh_ready(self, mesh, err):
        self.log_panel.set_progress(None, "")
        if mesh is None:
            self.log_panel.append("ERROR", f"mesh preview failed: {err}")
            QMessageBox.warning(self, "Mesh preview failed", err)
            return
        e = np.sort(np.vstack([mesh.tets[:, [0, 1]], mesh.tets[:, [0, 2]], mesh.tets[:, [0, 3]],
                               mesh.tets[:, [1, 2]], mesh.tets[:, [1, 3]], mesh.tets[:, [2, 3]]]), axis=1)
        n_edges = len(np.unique(e, axis=0))
        dofs = len(mesh.points) + n_edges  # P2: vertices + edge midpoints
        nf = int(np.ceil(np.log2(self.doc.project.sweep.f_max / self.doc.project.sweep.f_min)
                         * self.doc.project.sweep.points_per_octave)) + 1
        est = (dofs / 12131) ** 1.6 * 17.0 * nf / 53  # scaled from the validated example
        self.viewport.show_mesh(mesh)
        msg = (f"Mesh preview: {len(mesh.points):,} nodes · {len(mesh.tets):,} tetrahedra · ≈{dofs:,} unknowns · "
               f"estimated solve ≈ {max(est, 5):.0f} s for {nf} frequencies")
        self.log_panel.append("OK", msg)
        self.log_panel.set_progress(None, msg)

    # ------------------------------------------------------------------ change tracking + undo
    def _changed(self, message="", reset_camera=False):
        """A committed design edit: refresh views, record undo, mark dirty."""
        self._record_undo()
        self._mark_dirty()
        cur = self.tree.currentItem().data(0, Qt.UserRole) if self.tree.currentItem() else None
        self._refresh_all(reset_camera=reset_camera)
        if cur:
            self.tree.select(*cur)
        if message:
            self.log_panel.append("INFO", message)

    def _state(self):
        d = self.doc.project.to_dict()
        d.pop("runs", None)
        return d

    def _reset_history(self):
        self._history = [self._state()] if self.doc else []
        self._hist_i = len(self._history) - 1
        self._update_undo_actions()

    def _record_undo(self, coalesce_ms=700):
        import time
        st = self._state()
        if not hasattr(self, "_history"):
            self._reset_history()
        if self._history and st == self._history[self._hist_i]:
            return
        now = time.time()
        self._history = self._history[:self._hist_i + 1]
        if getattr(self, "_last_rec", 0) and now - self._last_rec < coalesce_ms / 1000 and len(self._history) > 1:
            self._history[-1] = st  # coalesce rapid spin-box edits into one step
        else:
            self._history.append(st)
        self._history = self._history[-100:]
        self._hist_i = len(self._history) - 1
        self._last_rec = now
        self._update_undo_actions()

    def _restore(self, i):
        st = dict(self._history[i])
        runs = self.doc.project.runs
        self.doc.project = Project.from_dict({**st, "runs": []})
        self.doc.project.runs = runs
        self._hist_i = i
        self._last_rec = 0
        self._mark_dirty()
        self._refresh_all()
        self._update_undo_actions()

    def undo(self):
        if getattr(self, "_hist_i", 0) > 0:
            self._restore(self._hist_i - 1)
            self.log_panel.append("INFO", "undo")

    def redo(self):
        if hasattr(self, "_history") and self._hist_i < len(self._history) - 1:
            self._restore(self._hist_i + 1)
            self.log_panel.append("INFO", "redo")

    def _update_undo_actions(self):
        if hasattr(self, "a_undo"):
            self.a_undo.setEnabled(getattr(self, "_hist_i", 0) > 0)
            self.a_redo.setEnabled(hasattr(self, "_history") and self._hist_i < len(self._history) - 1)

    # ------------------------------------------------------------------ runs
    def _run_action(self, action, run_id):
        from PySide6.QtWidgets import QInputDialog
        p = self.doc.project
        rec = next((r for r in p.runs if r.id == run_id), None)
        if rec is None:
            return
        if action == "rename":
            name, ok = QInputDialog.getText(self, "Rename run", "Name:", text=rec.name)
            if ok and name.strip():
                rec.name = name.strip()
                self._mark_dirty()
                self._refresh_all()
        elif action == "delete":
            if QMessageBox.question(self, "Delete run", f"Delete '{rec.name}' and its results?") == QMessageBox.Yes:
                self.doc.delete_run(run_id)
                self._mark_dirty()
                self._refresh_all()
        elif action == "analyse":
            self.analysis.set_document(self.doc, run_id)
            self.set_mode("analysis")
        elif action == "compare":
            self.analysis.set_document(self.doc, run_id)
            self.analysis.compare_all(run_id)
            self.set_mode("analysis")

    def driver_library(self):
        from .panels.driver_library import DriverLibraryDialog
        DriverLibraryDialog(self).exec()
        if self.doc is not None:
            self.inspector._lib = type(self.inspector._lib)()  # reload user drivers
            self._refresh_all()

    def open_dialog(self):
        if not self._confirm_discard():
            return
        start = self.settings.value("lastDir", str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Open project", start, "SimCaste project (*.ssim)")
        if path:
            self.open_path(path, confirm=False)

    def open_path(self, path, confirm=True):
        if confirm and not self._confirm_discard():
            return
        try:
            doc = ProjectDocument.open(path)
        except Exception as e:
            QMessageBox.critical(self, "Could not open project", f"{path}\n\n{e}")
            return
        if _is_example(path):
            doc.path = None     # a shipped example is never overwritten: Save asks for a new location
        else:
            self.settings.setValue("lastDir", str(Path(path).parent))
            self._add_recent(path)
        self._set_document(doc)
        log.info("opened %s", path)

    def save(self) -> bool:
        if self.doc.path is None or _is_example(self.doc.path):
            return self.save_as()
        try:
            self.doc.save()
        except Exception as e:
            QMessageBox.critical(self, "Could not save", str(e))
            return False
        self.dirty = False
        self._add_recent(str(self.doc.path))
        self._update_title()
        log.info("saved %s", self.doc.path)
        return True

    def save_as(self) -> bool:
        folder = Path(self.settings.value("lastDir", str(Path.home())))
        if _is_example(folder / "x.ssim"):
            folder = Path.home()
        here = self.doc.path if self.doc.path and not _is_example(self.doc.path) else None
        start = str(here or folder / f"{safe_filename(self.doc.project.name)}.ssim")
        while True:
            path, _ = QFileDialog.getSaveFileName(self, "Save project", start, "SimCaste project (*.ssim)")
            if not path:
                return False
            if not _is_example(path):
                break
            QMessageBox.information(self, "Choose another folder", "The example projects that come with SimCaste "
                                    "can't be overwritten. Save your copy somewhere else, e.g. in Documents.")
            start = str(Path.home() / Path(path).name)
        # a name that came from the old file (or was the suggested file name) follows the new file name, so a copy
        # saved as "My sub.ssim" isn't still called "Ported example" in the tree, the title and the report
        old = Path(self.doc.path).stem if self.doc.path else None
        nm = self.doc.project.name or ""
        new = Path(path).stem
        renamed = bool(new and new != old and new != safe_filename(nm)      # kept the suggestion: keep the name
                       and (old is None or _is_example(self.doc.path)
                            or safe_filename(nm) == old))
        if renamed:
            self.doc.project.name = new
        self.doc.path = Path(path)
        self.settings.setValue("lastDir", str(Path(path).parent))
        ok = self.save()
        if ok and renamed:
            self.tree.populate(self.doc)
        return ok

    def _add_recent(self, path):
        rec = [p for p in (self.settings.value("recent", []) or []) if p != path]
        rec.insert(0, path)
        self.settings.setValue("recent", rec[:MAX_RECENT])
        self._refresh_recent()

    def _refresh_recent(self):
        self.m_recent.clear()
        rec = [p for p in (self.settings.value("recent", []) or []) if Path(p).exists()]
        for p in rec:
            self.m_recent.addAction(Path(p).name, lambda p=p: self.open_path(p)).setToolTip(p)
        self.m_recent.setEnabled(bool(rec))
        if hasattr(self, "welcome"):
            self.welcome.set_recent(rec)

    def _mark_dirty(self):
        self.dirty = True
        self._update_title()

    def _update_title(self):
        name = self.doc.path.name if self.doc and self.doc.path else (self.doc.project.name if self.doc else "")
        self.setWindowTitle(f"{name}{' •' if self.dirty else ''} — {PRODUCT} · {COMPANY}")

    def _is_empty(self) -> bool:
        p = self.doc.project
        return not p.drivers and not p.enclosure.params and not p.enclosure.asset and not p.runs

    def _refresh_all(self, reset_camera=False):
        empty = self._is_empty()
        self.tree.populate(self.doc)
        self.viewport.show_document(self.doc, reset_camera=reset_camera)
        self.viewport.field.set_document(self.doc)
        self.analysis.set_document(self.doc)
        self.simulate.set_document(self.doc)
        self.crossover.set_document(self.doc)
        keep = self.mode if self.mode in ("simulate", "analysis") else "design"
        self.set_mode("welcome" if empty else keep, keep=True)
        p = self.doc.project
        self.sb_info.setText(f"{plural(len(p.drivers), 'driver')} · {plural(len(p.runs), 'stored run')}")
        self.a_run.setEnabled(bool(p.drivers) and not self.runner.running)
        self.log_panel.set_progress(None, "Ready" if p.drivers else "")
        self.setup.refresh(self.doc, self.runner.running)
        if self.tree.currentItem() is None:
            self.tree.select("enclosure")

    def _is_wizard_design(self):
        p = self.doc.project if self.doc else None
        return bool(p and p.enclosure.kind == "wizard" and p.enclosure.params)

    def _needs_setup(self):
        """The Setup checklist is for designs you set up by hand (imported CAD: mount drivers, set the axis, mark
        ports). A wizard design is complete, so it isn't shown there."""
        p = self.doc.project if self.doc else None
        if p is None:
            return False
        return p.enclosure.kind in ("step", "stl") or not p.drivers or not self._is_wizard_design()

    def _tree_double_clicked(self, item, _col=0):
        data = item.data(0, Qt.UserRole) if item is not None else None
        if not data or not self._is_wizard_design():
            return
        if data[0] == "enclosure":
            self.edit_design("tune")
        elif data[0] in ("drivers", "driver"):
            self.edit_design("driver")

    def edit_design(self, start="tune"):
        """Reopen the design wizard on the open design (same pages as when it was made; box type fixed) and apply
        the result: drivers and box settings change, the filters/crossover, simulation settings and runs stay."""
        p = self.doc.project if self.doc else None
        if p is not None and p.enclosure.kind in ("stl", "step", "iges") and self.viewport.surface is not None:
            self._edit_imported(start)
            return
        if not self._is_wizard_design():
            QMessageBox.information(self, "Edit design", "Edit design works on wizard designs and imported models. "
                                    "For an imported volume mesh, change drivers in the Properties panel.")
            return
        from .wizard.design_wizard import DesignWizard
        dlg = DesignWizard(units=p.units, parent=self, edit=p, start=start)
        if not dlg.exec() or not dlg.edit_result:
            return
        from speakersim.drivers import DriverLibrary
        from speakersim.project.design_edit import apply_wizard_edit
        notes = apply_wizard_edit(p, dlg.edit_result, DriverLibrary())   # drivers matched by role; crossover kept
        self._changed("design updated with the wizard" + (f" ({', '.join(notes)})" if notes else ""),
                      reset_camera=True)

    def _edit_imported(self, start="driver"):
        """The design wizard on an imported model: its drivers, their placement on the model, the crossover."""
        p = self.doc.project
        from .wizard.imported_wizard import ImportedDesignWizard, apply_imported_edit
        dlg = ImportedDesignWizard(p, self.viewport.surface, units=p.units, parent=self, start=start)
        if not dlg.exec() or not dlg.edit_result:
            return
        from speakersim.drivers import DriverLibrary
        notes = apply_imported_edit(p, dlg.edit_result, DriverLibrary())
        self._changed("drivers placed with the wizard" + (f" ({', '.join(notes)})" if notes else ""))

    def _build_areas(self):
        """The Design area (3D model | crossover editor), the Simulation page and the Analysis workspace."""
        from PySide6.QtWidgets import QStackedWidget
        self.design_area = QStackedWidget()
        self.design_area.addWidget(self.viewport)
        self.design_area.addWidget(self.crossover)
        self.stack.addWidget(self.design_area)
        self.stack.addWidget(self.simulate)
        self.stack.addWidget(self.analysis)

    def set_mode(self, mode, keep=False):
        """Workspaces: welcome | design | simulate | analysis. 'crossover' = Design showing the crossover editor.
        keep=True (the workspace buttons) returns Design to the view you were last on; 'results' is an old name
        for 'analysis' (shortcuts and help links)."""
        dview = None
        if mode == "crossover":
            mode, dview = "design", "crossover"
        elif mode == "design" and not keep:
            dview = "3d"
        if mode == "results":
            mode = "analysis"
        has_runs = bool(self.doc and self.doc.project.runs)
        if mode == "analysis" and not has_runs:
            mode = "simulate"
        if mode in ("simulate", "design") and self._is_empty() and (mode == "simulate" or dview == "crossover"):
            mode = "welcome"
        if dview:
            self.design_view = dview
        if mode == "analysis" and self._xo_stale:  # crossover edited: re-evaluate
            self._xo_stale = False
            self.analysis.drive.set_document(self.doc)
            self.analysis.session.invalidate()
        if mode != "welcome":
            self.mode = mode
        w = {"welcome": self._welcome_page, "design": self.design_area, "simulate": self.simulate,
             "analysis": self.analysis}[mode]
        self.stack.setCurrentWidget(w)
        xo_view = self.design_view == "crossover"
        self.design_area.setCurrentWidget(self.crossover if xo_view else self.viewport)
        n_runs = len(self.doc.project.runs) if self.doc else 0
        self.mode_btns["analysis"].setText("Analysis")
        self.mode_btns["analysis"].setToolTip(f"Graphs of the {plural(n_runs, 'stored run')}" if has_runs
                                              else "Run a simulation first")
        self.mode_btns["analysis"].setToolTip("" if has_runs else "Run a simulation first: its results open here")
        for d in (self.d_tree, self.d_insp):
            d.setVisible(mode == "design")
        self.d_setup.setVisible(mode == "design" and self._needs_setup())
        if hasattr(self, "insp_stack"):
            want = self.xo_controls if xo_view else self.inspector
            if self.insp_stack.currentWidget() is not want:
                self.insp_stack.setCurrentWidget(want)
                if xo_view:   # the filter inspector wants a little more room than the other pages
                    self.resizeDocks([self.d_insp], [max(self.d_insp.width(), 380)], Qt.Horizontal)
        if mode != "design" or xo_view:
            self.d_log.hide()
        if hasattr(self, "b_edit_design"):
            self.b_edit_design.setVisible(self._is_wizard_design())
        for k, b in self.mode_btns.items():
            b.setChecked(k == mode)
            b.setEnabled(mode != "welcome" and (k != "analysis" or has_runs))
        if hasattr(self, "a_anpage"):
            self.a_anpage.setEnabled(has_runs)
        if mode == "simulate":
            self.simulate.set_document(self.doc)
        for a in (self.a_iso, self.a_front, self.a_top, self.a_side, self.a_fit, self.a_xray, self.a_clip,
                  self.a_add_driver):
            a.setEnabled(mode == "design" and not xo_view)
        self.viewport.placement_bar.setVisible(mode == "design" and not xo_view and self.doc is not None)
        if mode == "design" and self.doc is not None:   # keep the tree's selection in step with the view
            cur = self.tree.currentItem().data(0, Qt.UserRole) if self.tree.currentItem() else None
            want_xo = xo_view
            if want_xo and (not cur or cur[0] != "crossover"):
                self.tree.blockSignals(True); self.tree.select("crossover"); self.tree.blockSignals(False)
                try:
                    self.inspector.show_item(self.doc, "crossover", None)
                except Exception:  # noqa: BLE001
                    pass
            elif not want_xo and cur and cur[0] == "crossover":
                self.tree.blockSignals(True); self.tree.select("enclosure"); self.tree.blockSignals(False)
                try:
                    self.inspector.show_item(self.doc, "enclosure", None)
                except Exception:  # noqa: BLE001
                    pass

    def _crossover_changed(self):
        """The crossover was edited in the crossover editor: undoable, and the Analysis results follow it."""
        self._record_undo()
        self._mark_dirty()
        self._xo_stale = True
        self.viewport.field.invalidate_drive()
        if self.doc is not None:
            self.tree.refresh_crossover(self.doc)

    def _sim_settings_changed(self, kind):
        """A setting edited on the Simulation page: undoable and saved like any other change."""
        self._record_undo()
        self._mark_dirty()
        self.setup.refresh(self.doc, self.runner.running)

    def _on_tree_select(self, kind, key):
        if self.doc is None:
            return
        try:
            self.inspector.show_item(self.doc, kind, key)
        except Exception as e:
            log.error("inspector: %s", e)
        if kind == "run":
            self.analysis.set_document(self.doc, key)
        sel = key if kind == "probe" else None
        if sel != self.viewport.selected_probe:
            self.viewport.refresh_probes(self.doc, sel)
        if kind == "crossover":
            if not (self.mode == "design" and self.design_view == "crossover"):
                self.set_mode("crossover")
        elif self.mode == "design" and self.design_view == "crossover":
            self.set_mode("design")      # any other item: back to the 3D model

    # ------------------------------------------------------------------ simulation
    def run_simulation(self):
        if self.runner.running:
            return
        p = self.doc.project
        from speakersim.project import preflight
        items = preflight.checks(p)
        if preflight.blocking(items):
            QMessageBox.warning(self, "Not ready to simulate",
                                "Fix these first:\n\n" + "\n".join(f"• {m}" for l, m, _ in items if l == "error"))
            self.set_mode("design")
            self.d_setup.raise_()
            return
        from speakersim.project.pipeline import fem_top
        p.mesh.f_max = fem_top(p)
        self.set_mode("simulate")
        self.simulate._update_ready()
        if getattr(self.simulate, "_blocked", False):   # e.g. too big for this computer's memory: the page says why
            return
        if not self._confirm_long(getattr(self.simulate, "_est_total", None)):
            return
        self.a_run.setEnabled(False); self.a_cancel.setEnabled(True)
        self.log_panel.append("INFO", f"starting simulation of '{p.name}'")
        from .panels.preferences import solver_choice
        solver = solver_choice()
        self.simulate.run_started("Starting the simulation…")
        self.simulate.console_line("INFO", f"starting '{p.name}' ({'NVIDIA GPU' if solver == 'gpu' else 'CPU'} solver)")
        self.runner.start(self.doc, solver=solver, after_share=getattr(self.simulate, "_est_after", None))

    def _confirm_long(self, seconds, runs=1) -> bool:
        """Ask before starting a job expected to take more than 15 minutes (estimate.LONG_RUN_S)."""
        from speakersim.project import estimate as est
        if not seconds or seconds * runs <= est.LONG_RUN_S:
            return True
        total = est.fmt_duration(seconds * runs)
        what = f"These {runs} simulations are" if runs > 1 else "This simulation is"
        cut = float(getattr(self.doc.project.sweep, "fem_fmax", 0) or 0)
        now = f"{fmt_hz(cut)}" if cut else "everything"
        tips = [f"lower the <b>3D FEM limit</b> (now {now}). The time grows roughly with its cube: halving it makes "
                "the run about 8 times faster",
                "choose a coarser <b>3D FEM mesh</b>", "use fewer <b>points per octave</b>", "choose a faster <b>Solver</b>"]
        if runs > 1:
            tips.append("sweep fewer values")
        box = QMessageBox(QMessageBox.Warning, "Long simulation",
                          f"<b>{what} expected to take about {total}.</b><br><br>To make it faster, on the Simulate "
                          "page:<ul>" + "".join(f"<li>{t}</li>" for t in tips) + "</ul>"
                          "You can keep using SimCaste while it runs, and cancel it at any time.", parent=self)
        run = box.addButton("Run anyway", QMessageBox.AcceptRole)
        cancel = box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is run

    def parameter_sweep(self):
        if self.runner.running:
            return
        p = self.doc.project
        from speakersim.project import preflight
        if preflight.blocking(preflight.checks(p)):
            QMessageBox.warning(self, "Not ready to simulate", "Fix the setup checklist first.")
            return
        from .panels.sweep_dialog import SweepDialog
        last = p.runs[-1].timings.get("wall_s") if p.runs else None
        dlg = SweepDialog(p, last, self)
        if not dlg.exec():
            return
        path, label, vals, names = dlg.selection()
        self.set_mode("simulate")
        if not self._confirm_long(getattr(self.simulate, "_est_total", None) or last, runs=len(vals)):
            return
        self.a_run.setEnabled(False); self.a_cancel.setEnabled(True)
        from .panels.preferences import solver_choice
        solver = solver_choice()
        self.simulate.run_started(f"Starting a sweep of {len(vals)} runs…")
        self.simulate.console_line("INFO", f"parameter sweep: {label}, {len(vals)} runs "
                                           f"({'NVIDIA GPU' if solver == 'gpu' else 'CPU'} solver)")
        self.log_panel.append("INFO", f"parameter sweep: {label}, {len(vals)} runs")
        self.runner.start_sweep(self.doc, path, vals, names, solver=solver)

    def _on_sweep_finished(self, recs):
        self.a_run.setEnabled(True); self.a_cancel.setEnabled(False)
        if recs:
            self.simulate.run_finished(recs[-1])
        else:
            self.simulate.run_failed("The sweep produced no runs")
        self._mark_dirty()
        self.tree.populate(self.doc)
        if not recs:
            self.log_panel.set_progress(None, "the sweep produced no runs")
            return
        self.log_panel.set_progress(None, f"sweep finished · {len(recs)} runs")
        self.viewport.field.set_document(self.doc, recs[0].id)
        self.analysis.set_document(self.doc, recs[0].id)
        self.analysis.session.set_overlays([r.id for r in recs[1:]])
        try:
            self.analysis.set_document(self.doc, recs[0].id)
        except Exception:  # noqa: BLE001
            pass
        self.set_mode("analysis")

    def cancel_simulation(self):
        self.runner.cancel()

    def _on_progress(self, frac, msg):
        self.log_panel.set_progress(frac, msg)
        self.simulate.progress(frac, msg)

    def _on_run_finished(self, rec):
        self.a_run.setEnabled(True); self.a_cancel.setEnabled(False)
        from .simulate_page import learn_speed
        learn_speed(rec.timings)
        self.simulate.run_finished(rec)
        self.log_panel.set_progress(None, f"{rec.name} finished · {rec.timings.get('wall_s', 0):.0f} s · "
                                          f"{rec.timings.get('ndofs', 0):,} unknowns")
        self.log_panel.append("OK", f"{rec.name} finished")
        self._mark_dirty()
        self.tree.populate(self.doc)
        p = self.doc.project
        self.sb_info.setText(f"{plural(len(p.drivers), 'driver')} · {plural(len(p.runs), 'stored run')}")
        self.tree.select("run", rec.id)
        self.analysis.set_document(self.doc, rec.id)
        self.viewport.field.set_document(self.doc, rec.id)
        self.set_mode("analysis")

    def _on_run_failed(self, msg, tb):
        self.a_run.setEnabled(True); self.a_cancel.setEnabled(False)
        from .jobs import CANCELED
        level = "INFO" if msg == CANCELED and not tb else "ERROR"     # the user stopped it: not an error
        self.simulate.run_failed(msg, level)
        self.log_panel.set_progress(None, msg)
        self.log_panel.append(level, msg)
        if tb:
            log.debug(tb)
            QMessageBox.warning(self, "Simulation failed", msg)

    # ------------------------------------------------------------------ misc
    def help_center(self, key="guide:start"):
        """The Help Center: every help page, the theory guides and the glossary, in one window."""
        from .helpcenter import HelpCenter
        HelpCenter.open(self, key)

    def show_tour(self, force=False):
        """The welcome tour: at start-up unless 'Don't show this again' was ticked; always from Help."""
        from .tour import WelcomeTour, should_show
        if not force and not should_show(self.settings):
            return
        tour = WelcomeTour(self.settings, self)
        tour.wizardRequested.connect(self.design_wizard)
        tour.examplesRequested.connect(self.examples_gallery)
        tour.exec()

    def _guide(self):
        self.help_center("guide:quickstart")

    def export_report(self):
        p = self.doc.project if self.doc else None
        if not p or not p.runs:
            QMessageBox.information(self, "No results", "Run a simulation first.")
            return
        run_id = self.analysis.session.primary or p.runs[-1].id
        start = str(Path(self.settings.value("lastDir", str(Path.home()))) / f"{safe_filename(p.name)} report.pdf")
        path, _ = QFileDialog.getSaveFileName(self, "Export design report", start, "PDF (*.pdf)")
        if not path:
            return
        from speakersim.post.report import write_report
        self.log_panel.set_progress(0.5, "writing report…")
        try:
            write_report(self.doc, run_id, path, self.analysis.session.opts)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Report failed", str(e))
            return
        finally:
            self.log_panel.set_progress(None, "")
        self.log_panel.append("OK", f"report written to {path}")
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _export_run(self):
        """(project, run id) for the exports, or None (with a message) when there is nothing to export."""
        p = self.doc.project if self.doc else None
        if not p or not p.runs:
            QMessageBox.information(self, "No results", "Run a simulation first.")
            return None
        return p, (self.analysis.session.primary or p.runs[-1].id)

    def _export_done(self, what, path):
        self.log_panel.append("OK", f"{what} written to {path}")
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def tolerance_study(self):
        """Analysis ▸ Driver tolerance study on the shown run (post/tolerance.py; no new solve)."""
        got = self._export_run()
        if not got:
            return
        _p, rid = got
        from .analysis.tolerance_dialog import ToleranceDialog
        ToleranceDialog(self.doc, rid, self.inspector._lib, self).exec()

    def large_signal(self, kind=None):
        """Analysis ▸ Large-signal behavior on the shown run (post/large_signal.py; no new solve)."""
        got = self._export_run()
        if not got:
            return
        _p, rid = got
        from .analysis.large_signal_dialog import LargeSignalDialog
        dlg = LargeSignalDialog(self.doc, rid, self.inspector._lib, self)
        if kind:
            i = dlg.kind.findData(kind)
            if i >= 0:
                dlg.kind.setCurrentIndex(i)
        dlg.exec()

    def export_vituixcad(self):
        """Polar FRD sets and ZMA per driver (each driver alone, 2.83 V, 1 m) for VituixCAD, with a README."""
        got = self._export_run()
        if not got:
            return
        p, rid = got
        from PySide6.QtWidgets import QInputDialog
        step, ok = QInputDialog.getItem(self, "VituixCAD export", "Angle step", ["10 degrees", "5 degrees"], 0, False)
        if not ok:
            return
        base = QFileDialog.getExistingDirectory(self, "Folder for the VituixCAD files",
                                                str(self.settings.value("lastDir", str(Path.home()))))
        if not base:
            return
        out = Path(base) / f"{p.name} VituixCAD"
        from speakersim.post.exchange import write_vituixcad
        self.log_panel.set_progress(0.5, "writing VituixCAD files…")
        try:
            files = write_vituixcad(self.doc, rid, out, None, step=float(step.split()[0]))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "VituixCAD export failed", str(e))
            return
        finally:
            self.log_panel.set_progress(None, "")
        self._export_done(f"{len(files)} VituixCAD files", out)

    def export_cea2034(self):
        """The CTA-2034-A curves of the shown run (current drive and crossover) as CSV."""
        got = self._export_run()
        if not got:
            return
        p, rid = got
        from speakersim.post.exchange import cea2034_check, write_cea2034_csv
        from speakersim.project.pipeline import evaluate_run
        res = evaluate_run(self.doc, rid)
        why = cea2034_check(res)
        if why:
            QMessageBox.information(self, "CTA-2034-A export", why)
            return
        start = str(Path(self.settings.value("lastDir", str(Path.home()))) / f"{safe_filename(p.name)} CTA-2034-A.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Export CTA-2034-A curves", start, "CSV (*.csv)")
        if not path:
            return
        write_cea2034_csv(res, path)
        self._export_done("CTA-2034-A curves", path)

    def export_wav(self):
        """Impulse responses (on axis, 30 and 60 degrees each way) as 32-bit float WAV files."""
        got = self._export_run()
        if not got:
            return
        p, rid = got
        from PySide6.QtWidgets import QInputDialog
        opts = ["48 kHz, flight time removed", "96 kHz, flight time removed", "48 kHz, flight time kept",
                "96 kHz, flight time kept"]
        pick, ok = QInputDialog.getItem(self, "Impulse responses", "Format", opts, 0, False)
        if not ok:
            return
        base = QFileDialog.getExistingDirectory(self, "Folder for the WAV files",
                                                str(self.settings.value("lastDir", str(Path.home()))))
        if not base:
            return
        from speakersim.post.exchange import write_wav_impulses
        from speakersim.project.pipeline import evaluate_run
        out = Path(base) / f"{p.name} impulses"
        res = evaluate_run(self.doc, rid)
        fs = 96000 if pick.startswith("96") else 48000
        files = write_wav_impulses(res, out, fs=fs, remove_delay="removed" in pick, angles=(0, 30, -30, 60, -60),
                                   planes=("hor", "ver"))
        self._export_done(f"{len(files) - 1} impulse responses", out)

    def export_directivity(self, kind: str):
        """SOFA (AES69) or CLF2 text directivity of the shown run, after a check of what the run holds."""
        got = self._export_run()
        if not got:
            return
        _p, rid = got
        from .analysis.directivity_export import DirectivityExportDialog
        dlg = DirectivityExportDialog(self.doc, rid, kind, self.inspector._lib, self,
                                      start_dir=str(self.settings.value("lastDir", str(Path.home()))))
        if dlg.exec() and dlg.path:
            self._export_done("SOFA directivity" if kind == "sofa" else "CLF balloon", dlg.path)

    def export_plans(self):
        """Build plans: dimensioned assembled + exploded drawings and one drawing per panel, as a PDF."""
        if not self.doc:
            return
        from speakersim.post.plans import plans_available, write_plans
        ok, why = plans_available(self.doc)
        if not ok:
            QMessageBox.information(self, "Build plans", why)
            return
        p = self.doc.project
        start = str(Path(self.settings.value("lastDir", str(Path.home()))) / f"{safe_filename(p.name)} build plans.pdf")
        path, _ = QFileDialog.getSaveFileName(self, "Export build plans", start, "PDF (*.pdf)")
        if not path:
            return
        self.log_panel.set_progress(0.5, "drawing the build plans…")
        try:
            write_plans(self.doc, path, units=self.doc.project.units)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Build plans failed", str(e))
            return
        finally:
            self.log_panel.set_progress(None, "")
        self.log_panel.append("OK", f"build plans written to {path}")
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _about(self):
        AboutDialog(self).exec()

    def closeEvent(self, e):
        if self.runner.running:
            if QMessageBox.question(self, "Simulation running", "A simulation is running. Stop it and quit?") \
                    != QMessageBox.Yes:
                e.ignore(); return
            self.runner.cancel()
        if not self._confirm_discard():
            e.ignore(); return
        self.settings.setValue("geometry", self.saveGeometry())
        if self.doc is not None and self.mode == "design" and not self._is_empty():  # only persist the design layout
            self.settings.setValue("windowState", self.saveState(LAYOUT_VERSION))
        if self.doc:
            self.doc.close()
        self.viewport.close()
        super().closeEvent(e)
