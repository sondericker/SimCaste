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

from . import __version__, theme
from .brand_ui import AboutDialog, WelcomePage
from .theme import COMPANY, PRODUCT, brand_path
from .jobs import JobRunner
from .panels.inspector import Inspector
from .panels.log_panel import LogPanel
from .panels.project_tree import ProjectTree
from .analysis.workspace import AnalysisWorkspace
from .theme.icons import icon
from .viewport import Viewport

log = logging.getLogger("speakersim.app")
MAX_RECENT = 8


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings(COMPANY, PRODUCT)
        self.doc: ProjectDocument | None = None
        self.dirty = False
        self.runner = JobRunner(self)
        self.runner.progress.connect(self._on_progress)
        self.runner.log.connect(lambda lvl, m: self.log_panel.append(lvl, m))
        self.runner.finished.connect(self._on_run_finished)
        self.runner.failed.connect(self._on_run_failed)

        self.setWindowTitle(f"{PRODUCT} — {COMPANY}")
        self.resize(1500, 920)
        self.setDockNestingEnabled(True)
        self.setCorner(Qt.BottomLeftCorner, Qt.LeftDockWidgetArea)
        self.setCorner(Qt.BottomRightCorner, Qt.RightDockWidgetArea)

        self.viewport = Viewport(self)
        self.welcome = WelcomePage()
        self.welcome.exampleRequested.connect(lambda: self.new_document(example=True))
        self.welcome.wizardRequested.connect(self.design_wizard)
        self.welcome.openRequested.connect(self.open_dialog)
        self.welcome.recentRequested.connect(self.open_path)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self.viewport)
        self.analysis = AnalysisWorkspace()
        self.analysis.driveChanged.connect(self._mark_dirty)
        self.stack.addWidget(self.analysis)
        self.setCentralWidget(self.stack)
        self.mode = "design"
        self.tree = ProjectTree()
        self.tree.selected.connect(self._on_tree_select)
        self.inspector = Inspector()
        self.inspector.changed.connect(self._inspector_changed)
        self.inspector.deleteDriver.connect(self._delete_driver)
        self.viewport.facePicked.connect(self._face_picked)
        self.log_panel = LogPanel()
        self.d_tree = self._dock("Project", self.tree, Qt.LeftDockWidgetArea)
        self.d_insp = self._dock("Properties", self.inspector, Qt.RightDockWidgetArea)
        self.d_log = self._dock("Log", self.log_panel, Qt.BottomDockWidgetArea)
        self.resizeDocks([self.d_tree, self.d_insp], [270, 320], Qt.Horizontal)
        self.resizeDocks([self.d_log], [190], Qt.Vertical)
        self._default_state = self.saveState()

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()
        self._restore_window()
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
        self.a_example = A("New from example: ported subwoofer", lambda: self.new_document(example=True), ic="box")
        self.a_wizard = A("New design &wizard…", self.design_wizard, "Ctrl+Shift+N", "wizard",
                          tip="Step-by-step: choose a box type and driver, tune it with live predictions")
        self.a_open = A("&Open…", self.open_dialog, "Ctrl+O", "open")
        self.a_save = A("&Save", self.save, "Ctrl+S", "save")
        self.a_save_as = A("Save &as…", self.save_as, "Ctrl+Shift+S")
        self.a_quit = A("E&xit", self.close, "Ctrl+Q")
        self.a_run = A("Run simulation", self.run_simulation, "F5", "run", tip="Mesh and solve the current design (F5)")
        self.a_cancel = A("Cancel", self.cancel_simulation, "Shift+F5", "stop", tip="Stop the running simulation")
        self.a_cancel.setEnabled(False)
        self.a_iso = A("Isometric", lambda: self.viewport.view_iso(), "0", "iso", tip="Isometric view")
        self.a_front = A("Front", lambda: self.viewport.view_front(), "1", "front", tip="Front view")
        self.a_top = A("Top", lambda: self.viewport.view_top(), "7", "top", tip="Top view")
        self.a_side = A("Side", lambda: self.viewport.view_side(), "3", "side", tip="Side view")
        self.a_fit = A("Fit to window", lambda: self.viewport.fit(), "F", "fit", tip="Fit to window")
        self.a_xray = A("X-ray", lambda on: self.viewport.set_xray(on, self.doc), "X", "xray", checkable=True,
                        tip="See-through enclosure (shows internal panels, lines and drivers)")
        self.a_clip = A("Section", lambda on: self.viewport.set_clip(on, self.doc), "C", "clip", checkable=True,
                        tip="Cut the enclosure in half to see inside")
        self.a_reset_layout = A("Reset window layout", self._reset_layout)
        self.a_dark = A("Dark theme", lambda: self._set_theme("dark"), checkable=True)
        self.a_light = A("Light theme", lambda: self._set_theme("light"), checkable=True)
        self.a_about = A(f"About {PRODUCT}", self._about)
        self.a_import = A("&Import enclosure (STEP / STL)…", self.import_cad, "Ctrl+I", "import",
                          tip="Use your own CAD model of the enclosure")
        self.a_add_driver = A("Add driver", self.add_driver, "D", "driver",
                              tip="Add a driver, then click the panel in the 3D view where it mounts")
        self.a_drivers = A("Driver &library…", self.driver_library, "Ctrl+L", "driver",
                           tip="Browse, add and edit drivers (Thiele-Small parameters)")

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        for a in (self.a_wizard, self.a_new, self.a_example, self.a_open, self.a_import):
            m.addAction(a)
        self.m_recent = m.addMenu("Open &recent")
        self._refresh_recent()
        m.addSeparator()
        m.addActions([self.a_save, self.a_save_as])
        m.addSeparator()
        m.addAction(self.a_quit)
        m = mb.addMenu("&Drivers")
        m.addAction(self.a_add_driver)
        m.addAction(self.a_drivers)
        m = mb.addMenu("&Simulation")
        m.addActions([self.a_run, self.a_cancel])
        m = mb.addMenu("&View")
        m.addActions([self.a_iso, self.a_front, self.a_top, self.a_side, self.a_fit])
        m.addSeparator()
        m.addActions([self.a_xray, self.a_clip])
        m.addSeparator()
        for d in (self.d_tree, self.d_insp, self.d_log):
            m.addAction(d.toggleViewAction())
        m.addAction(self.a_reset_layout)
        m.addSeparator()
        m.addActions([self.a_dark, self.a_light])
        m = mb.addMenu("&Help")
        m.addAction(self.a_about)

    def _build_toolbar(self):
        tb = self.addToolBar("Main")
        tb.setObjectName("BrandBar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonIconOnly)
        # brand lockup: SS monogram + "SUBCASTE SOUND / SpeakerSim"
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
        tb.addSeparator()
        tb.addActions([self.a_iso, self.a_front, self.a_top, self.a_side, self.a_fit])
        tb.addSeparator()
        tb.addActions([self.a_xray, self.a_clip])
        tb.addSeparator()
        tb.addAction(self.a_add_driver)
        spacer = QWidget(); spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        # Design | Analysis mode switch (segmented)
        self.mode_btns = {}
        for key, txt in (("design", "Design"), ("analysis", "Analysis")):
            b = QToolButton(); b.setText(txt); b.setCheckable(True); b.setObjectName("segment")
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k))
            tb.addWidget(b)
            self.mode_btns[key] = b
        gap = QWidget(); gap.setFixedWidth(18); tb.addWidget(gap)
        run_btn = QToolButton(); run_btn.setDefaultAction(self.a_run); run_btn.setObjectName("primary")
        run_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.a_run.setIcon(icon("run", theme.current().accent_text))
        tb.addWidget(run_btn)
        tb.addAction(self.a_cancel)

    def _build_statusbar(self):
        sb = self.statusBar()
        self.sb_info = QLabel(""); sb.addWidget(self.sb_info, 1)
        lab = QLabel("Units"); lab.setObjectName("dim")
        self.units_combo = QComboBox(); self.units_combo.addItems(["in", "mm", "cm"])
        self.units_combo.currentTextChanged.connect(self._set_units)
        sb.addPermanentWidget(lab); sb.addPermanentWidget(self.units_combo)

    # ------------------------------------------------------------------ settings
    def _restore_window(self):
        g = self.settings.value("geometry")
        if isinstance(g, QByteArray):
            self.restoreGeometry(g)
        s = self.settings.value("windowState")
        if isinstance(s, QByteArray):
            self.restoreState(s)
        th = self.settings.value("theme", "dark")
        self.a_dark.setChecked(th == "dark"); self.a_light.setChecked(th == "light")

    def _reset_layout(self):
        self.restoreState(self._default_state)

    def _set_theme(self, name):
        from PySide6.QtWidgets import QApplication
        theme.apply(QApplication.instance(), name)
        self.settings.setValue("theme", name)
        self.a_dark.setChecked(name == "dark"); self.a_light.setChecked(name == "light")
        self.viewport.apply_theme()
        self._refresh_all(reset_camera=False)

    def _set_units(self, u):
        if self.doc and self.doc.project.units != u:
            self.doc.project.units = u
            self.settings.setValue("units", u)
            self._mark_dirty()
            self._on_tree_select(*(self.tree.currentItem().data(0, Qt.UserRole) if self.tree.currentItem() else (None, None)))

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
        self.units_combo.blockSignals(True)
        self.units_combo.setCurrentText(doc.project.units)
        self.units_combo.blockSignals(False)
        self._refresh_all(reset_camera=True)
        self._update_title()

    def new_document(self, example=False):
        if not self._confirm_discard():
            return
        p = example_ported_sub() if example else Project(units=self.settings.value("units", "in"))
        if example:
            p.units = self.settings.value("units", "in")
        self._set_document(ProjectDocument(p), dirty=example)
        log.info("new project%s", " from the ported-subwoofer example" if example else "")

    def design_wizard(self):
        if not self._confirm_discard():
            return
        from .wizard.design_wizard import DesignWizard
        dlg = DesignWizard(units=self.settings.value("units", "in"), parent=self)
        if dlg.exec() and dlg.project is not None:
            self._set_document(ProjectDocument(dlg.project), dirty=True)
            log.info("created '%s' with the design wizard", dlg.project.name)
            if dlg.run_now:
                QTimer.singleShot(300, self.run_simulation)

    # ------------------------------------------------------------------ design editing
    def _inspector_changed(self, kind):
        self._mark_dirty()
        cur = self.tree.currentItem().data(0, Qt.UserRole) if self.tree.currentItem() else None
        if kind == "driver":
            self.viewport.show_document(self.doc)
        self.tree.blockSignals(True)
        self.tree.populate(self.doc)
        if cur:
            self.tree.select(*cur)
        self.tree.blockSignals(False)
        p = self.doc.project
        self.a_run.setEnabled(bool(p.drivers) and not self.runner.running)

    def _delete_driver(self, inst_id):
        self.doc.project.drivers = [d for d in self.doc.project.drivers if d.id != inst_id]
        self._mark_dirty()
        self._refresh_all()
        self.tree.select("drivers")

    def add_driver(self):
        from PySide6.QtWidgets import QInputDialog
        from speakersim.drivers import DriverLibrary
        recs = DriverLibrary().records()
        names = [f"{r.get('manufacturer', '')} {r.get('model', '')}".strip()
                 + ("  (placeholder)" if r.get("generic") else "") for r in recs]
        name, ok = QInputDialog.getItem(self, "Add driver", "Driver model:", names, 0, False)
        if not ok:
            return
        self._pending_driver = recs[names.index(name)]["id"]
        self.set_mode("design")
        if not self.viewport.start_pick():
            self._pending_driver = None
            QMessageBox.information(self, "Add driver", "Create or import an enclosure first.")
            return
        self.log_panel.set_progress(None, "Click the panel in the 3D view where the driver mounts (Esc cancels)")
        self.statusBar().showMessage("Click a panel face to mount the driver", 8000)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and getattr(self, "_pending_driver", None):
            self.viewport.stop_pick()
            self._pending_driver = None
            self.log_panel.set_progress(None, "Driver placement cancelled")
            return
        super().keyPressEvent(e)

    def _face_picked(self, fid, pos, normal):
        did = getattr(self, "_pending_driver", None)
        if not did:
            return
        from speakersim.project import DriverInstance
        p = self.doc.project
        wall = p.enclosure.params.get("wall", 0.019) if p.enclosure.kind == "wizard" else 0.019
        center = (np.asarray(pos) - np.asarray(normal) * wall / 2).tolist()
        labels = {d.label for d in p.drivers}
        label = next(f"Driver {k}" for k in range(1, 200) if f"Driver {k}" not in labels)
        inst = DriverInstance(label=label, driver_id=did, center=center, axis=[float(x) for x in normal],
                              cut_hole=p.enclosure.kind != "stl")
        p.drivers.append(inst)
        self._pending_driver = None
        self._mark_dirty()
        self._refresh_all()
        self.tree.select("driver", inst.id)
        self.log_panel.append("INFO", f"mounted {label} ({did}) on face {fid}")

    def import_cad(self):
        start = self.settings.value("lastDir", str(Path.home()))
        path, _ = QFileDialog.getOpenFileName(self, "Import enclosure", start, "CAD (*.step *.stp *.stl)")
        if not path:
            return
        from .panels.import_dialog import ImportDialog
        dlg = ImportDialog(path, self)
        if not dlg.exec():
            return
        spec = dlg.result_spec()
        if self.doc is None or self._is_empty():
            self._set_document(ProjectDocument(Project(name=Path(path).stem,
                                                       units=self.settings.value("units", "in"))))
        p = self.doc.project
        if p.drivers and QMessageBox.question(self, "Replace enclosure",
                                              "Remove the drivers placed on the previous enclosure?") == QMessageBox.Yes:
            p.drivers = []
        from speakersim.project import EnclosureSpec
        asset = self.doc.add_asset(path)
        p.enclosure = EnclosureSpec(kind=spec["kind"], asset=asset, units=spec["units"],
                                    voxel_pitch=spec["voxel_pitch"], max_wall_thickness=spec["max_wall_thickness"])
        for d in p.drivers:
            d.cut_hole = spec["kind"] == "step"
        self.settings.setValue("lastDir", str(Path(path).parent))
        self._mark_dirty()
        self._refresh_all(reset_camera=True)
        self.set_mode("design")
        self.log_panel.append("INFO", f"imported {asset} ({spec['units']}); add drivers with Drivers ▸ Add driver")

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
        path, _ = QFileDialog.getOpenFileName(self, "Open project", start, "SpeakerSim project (*.ssim)")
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
        self.settings.setValue("lastDir", str(Path(path).parent))
        self._add_recent(path)
        self._set_document(doc)
        log.info("opened %s", path)

    def save(self) -> bool:
        if self.doc.path is None:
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
        start = str(self.doc.path or Path(self.settings.value("lastDir", str(Path.home()))) / f"{self.doc.project.name}.ssim")
        path, _ = QFileDialog.getSaveFileName(self, "Save project", start, "SpeakerSim project (*.ssim)")
        if not path:
            return False
        self.doc.path = Path(path)
        self.settings.setValue("lastDir", str(Path(path).parent))
        return self.save()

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
        self.analysis.set_document(self.doc)
        self.set_mode("welcome" if empty else ("analysis" if self.mode == "analysis" and self.doc.project.runs
                                               else "design"))
        p = self.doc.project
        self.sb_info.setText(f"{len(p.drivers)} driver(s) · {len(p.runs)} run(s)")
        self.a_run.setEnabled(bool(p.drivers) and not self.runner.running)
        self.log_panel.set_progress(None, "Ready" if p.drivers else "")
        if self.tree.currentItem() is None:
            self.tree.select("enclosure")

    def set_mode(self, mode):
        """welcome | design | analysis"""
        if mode == "analysis" and not (self.doc and self.doc.project.runs):
            mode = "design" if not self._is_empty() else "welcome"
        if mode != "welcome":
            self.mode = mode
        w = {"welcome": self.welcome, "design": self.viewport, "analysis": self.analysis}[mode]
        self.stack.setCurrentWidget(w)
        self.d_tree.setVisible(mode == "design")
        self.d_insp.setVisible(mode == "design")
        self.d_log.setVisible(mode == "design")
        for k, b in self.mode_btns.items():
            b.setChecked(k == mode)
            b.setEnabled(mode != "welcome" and (k != "analysis" or bool(self.doc and self.doc.project.runs)))
        for a in (self.a_iso, self.a_front, self.a_top, self.a_side, self.a_fit, self.a_xray, self.a_clip,
                  self.a_add_driver):
            a.setEnabled(mode == "design")

    def _on_tree_select(self, kind, key):
        if self.doc is None:
            return
        try:
            self.inspector.show_item(self.doc, kind, key)
        except Exception as e:
            log.error("inspector: %s", e)
        if kind == "run":
            self.analysis.set_document(self.doc, key)

    # ------------------------------------------------------------------ simulation
    def run_simulation(self):
        if self.runner.running:
            return
        p = self.doc.project
        if not p.drivers:
            QMessageBox.information(self, "Nothing to simulate", "Add an enclosure and at least one driver first.")
            return
        self.a_run.setEnabled(False); self.a_cancel.setEnabled(True)
        self.d_log.raise_()
        self.log_panel.append("INFO", f"starting simulation of '{p.name}'")
        self.runner.start(self.doc)

    def cancel_simulation(self):
        self.runner.cancel()

    def _on_progress(self, frac, msg):
        self.log_panel.set_progress(frac, msg)

    def _on_run_finished(self, rec):
        self.a_run.setEnabled(True); self.a_cancel.setEnabled(False)
        self.log_panel.set_progress(None, f"{rec.name} finished · {rec.timings.get('wall_s', 0):.0f} s · "
                                          f"{rec.timings.get('ndofs', 0):,} unknowns")
        self.log_panel.append("OK", f"{rec.name} finished")
        self._mark_dirty()
        self.tree.populate(self.doc)
        p = self.doc.project
        self.sb_info.setText(f"{len(p.drivers)} driver(s) · {len(p.runs)} run(s)")
        self.tree.select("run", rec.id)
        self.analysis.set_document(self.doc, rec.id)
        self.set_mode("analysis")

    def _on_run_failed(self, msg, tb):
        self.a_run.setEnabled(True); self.a_cancel.setEnabled(False)
        self.log_panel.set_progress(None, msg)
        self.log_panel.append("ERROR", msg)
        if tb:
            log.debug(tb)
            QMessageBox.warning(self, "Simulation failed", msg)

    # ------------------------------------------------------------------ misc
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
            self.settings.setValue("windowState", self.saveState())
        if self.doc:
            self.doc.close()
        self.viewport.close()
        super().closeEvent(e)
