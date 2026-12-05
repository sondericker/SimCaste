"""Simulate workspace: the simulation's settings, its size and estimated time, and Run / Cancel with live progress.

Design builds the speaker, Simulate runs the physics, Analyze explores the results. Nothing here changes the
geometry; edits go to project.sweep / project.mesh and are undoable like any other change.
"""
from __future__ import annotations

import json

import numpy as np
import time

from PySide6.QtCore import QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox,
                               QVBoxLayout, QWidget)

from speakersim.project import estimate as est

from . import theme
from .theme import COMPANY, PRODUCT


def _label(text, name=None, wrap=True):
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def _hz(lo, hi, dec=0, step=None):
    s = QDoubleSpinBox()
    s.setRange(lo, hi); s.setDecimals(dec); s.setSuffix(" Hz"); s.setKeyboardTracking(False)
    s.setMinimumWidth(130)
    if step:
        s.setSingleStep(step)
    return s


def _speed_key(backend: str) -> str:
    # v2: the sweep strategy changed (2026-12-02: few factorisations + preconditioned solves), so speeds learned
    # under the old model are not reused
    return "sim/speed2_gpu" if backend == "gpu" else "sim/speed2"


def machine_speed(backend: str = "cpu") -> float:
    """measured / predicted run time on this computer (learned from finished runs; 1 = the calibration machine).
    Learned separately for CPU and GPU runs (the GPU is many times faster)."""
    try:
        default = 1.0 if backend == "cpu" else 0.3
        return float(QSettings(COMPANY, PRODUCT).value(_speed_key(backend), default))
    except (TypeError, ValueError):
        return 1.0


def _apply_learned_rates() -> None:
    """Use the transient solver speeds measured on this computer (cell updates / s) in its estimates."""
    from speakersim.fdtd import plan as FP
    s = QSettings(COMPANY, PRODUCT)
    for kind in ("gpu", "cpu"):
        try:
            v = float(s.value(f"sim/fdtd_rate_{kind}", 0) or 0)
        except (TypeError, ValueError):
            v = 0.0
        if v > 0:
            FP.learn_rate(kind, v)


def learn_speed(timings: dict) -> None:
    """Update the machine speed factor from a finished run's timings."""
    try:
        if timings.get("fdtd_rate"):
            kind = "gpu" if timings.get("fdtd_gpu") else "cpu"
            s = QSettings(COMPANY, PRODUCT)
            key = f"sim/fdtd_rate_{kind}"
            old = float(s.value(key, 0) or 0)
            new = float(timings["fdtd_rate"]) * 0.9        # whole run vs stepping: grid, far field, transfers
            s.setValue(key, 0.5 * old + 0.5 * new if old > 0 else new)
            _apply_learned_rates()
    except Exception:  # noqa: BLE001
        pass
    try:
        nd, nf = float(timings.get("ndofs") or 0), float(timings.get("fem_freqs") or 0)
        wall = float(timings.get("wall_s") or timings.get("total_s") or 0)
        if nd <= 0 or nf <= 0 or wall <= 0:
            return
        fem_wall = float(timings.get("total_s") or 0)        # the 3D sweep itself (engines and modes excluded)
        if fem_wall <= 0:
            return
        pred = est.fem_seconds(nd, nf, groups=int(timings.get("factorisations") or 0) or None,
                               iters=int(timings.get("gmres_iterations") or 0) or None,
                               lowrank=121 if timings.get("exterior") == "dtn" else 0)
        ratio = min(max(fem_wall / max(pred, 0.5), 0.02), 10.0)
        backend = timings.get("backend", "cpu")
        key = _speed_key(backend)
        s = QSettings(COMPANY, PRODUCT)
        old = machine_speed(backend)
        s.setValue(key, 0.5 * old + 0.5 * ratio if s.contains(key) else ratio)
    except Exception:  # noqa: BLE001
        pass


_ENG_SHORT = {"fem": "3D FEM", "fdtd": "transient", "line+piston": "1D network + piston", "line+bem": "1D + BEM",
              "piston": "piston", "bem": "BEM", "line": "1D network"}


def _fhz(f):
    return f"{f / 1000:.3g} kHz" if f >= 1000 else f"{f:.0f} Hz"


class _MeshSizer(QThread):
    """Builds the mesh in the background (1-3 s) to count the unknowns exactly."""
    done = Signal(object, object, str)   # key, ndofs or None, error

    def __init__(self, doc, key, parent=None):
        super().__init__(parent)
        self.doc, self.key = doc, key

    def run(self):
        try:
            from speakersim.project.pipeline import build_mesh, resolve_drivers
            pl, _ = resolve_drivers(self.doc.project)
            mesh = build_mesh(self.doc, pl)
            # the air volume, for extrapolating to other frequencies (estimate.extrapolate_ndofs)
            wall = mesh.walls()
            P = mesh.points[np.unique(wall)] if len(wall) else mesh.points
            self.air_volume = max(4.19 * mesh.domain_radius ** 3 - float(np.prod(P.max(0) - P.min(0))), 1e-3)
            self.extent = [float(x) for x in (P.max(0) - P.min(0))]
            self.done.emit(self.key, est.mesh_ndofs(mesh, self.doc.project.sweep.order), "")
        except Exception as e:  # noqa: BLE001
            self.done.emit(self.key, None, str(e))


class SimulatePage(QScrollArea):
    runRequested = Signal()
    cancelRequested = Signal()
    sweepRequested = Signal()
    designRequested = Signal()
    changed = Signal(str)          # project setting edited ("sweep" / "mesh")
    analyzeRequested = Signal(str)  # run id: open it in Results
    runAction = Signal(str, str)    # (rename | delete | compare, run id)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.doc = None
        self._lib = None
        self._loading = False
        self._running = False
        self._ndofs = {}            # mesh key -> unknowns
        self._sizer = None
        self._pending_key = None
        self._t0 = None
        self._t_solve0 = None
        self._est_total = None
        t = theme.current()
        host = QWidget()
        host.setStyleSheet(f"QFrame#simcard {{ background: {t.raised}; border: 1px solid {t.border}; "
                           f"border-radius: 10px; }}")
        outer = QHBoxLayout(host); outer.setContentsMargins(24, 18, 24, 18)
        col = QVBoxLayout(); col.setSpacing(14)
        outer.addStretch(1); outer.addLayout(col, 8); outer.addStretch(1)
        col.addWidget(_label("Simulate", "h1"))
        col.addWidget(_label("Choose the frequencies to simulate, check how big the job is, then run it. The design "
                             "itself is set up on the Design page.", "dim"))
        grid = QGridLayout(); grid.setHorizontalSpacing(14); grid.setVerticalSpacing(14)
        col.addLayout(grid)

        # ---- the simulation plan: frequencies, configuration tiles, the engine lanes, coverage
        from speakersim.project.engines import FDTD_CUBES, FDTD_WINDOWS, PRESETS
        from .plan_widgets import AspectBars, PlanBands, PlanExplorer, PlanTile
        c1 = self._card("Simulation plan")
        c1.layout().addWidget(_label("Which solver covers which frequencies. Pick a configuration, drag the "
                                     "hand-overs, or let the explorer below pick the best plan for the time you have.",
                                     "dim"))
        self.solver = QComboBox()          # the configuration (the tiles drive it)
        for k, (name, _d, _l, _b) in PRESETS.items():
            self.solver.addItem(name, k)
        self.solver.setVisible(False)
        self.f_min = _hz(1, 20000, 1)
        self.cut = _hz(20, 20000, 0, 50)
        self.cut.setToolTip("Full 3D below this, the next solver above")
        self.f_max = _hz(20, 40000, 0, 1000)
        self.f_max.setToolTip("End of the sweep")
        self.fd_top = _hz(500, 40000, 0, 500)
        self.fd_top.setToolTip("Transient solver up to here, baffled pistons above")
        self.ppo = QSpinBox(); self.ppo.setRange(2, 96); self.ppo.setSuffix(" per octave"); self.ppo.setMinimumWidth(130)
        self.quality = QComboBox(); self.quality.addItems(list(est.QUALITY))
        top = QHBoxLayout(); top.setSpacing(10)
        for lab, w in (("Start", self.f_min), ("Stop", self.f_max), ("Points", self.ppo), ("3D mesh", self.quality)):
            top.addWidget(_label(lab, "dim", False)); top.addWidget(w)
            top.addSpacing(8)
        top.addStretch(1)
        self.b_reset = QPushButton("Reset to suggested"); self.b_reset.setAutoDefault(False)
        self.b_reset.clicked.connect(self._reset)
        self.b_full = QPushButton("Full range"); self.b_full.setAutoDefault(False)
        self.b_full.setToolTip("20 Hz to 20 kHz")
        self.b_full.clicked.connect(lambda: self._apply({"f_min": 20.0, "f_max": 20000.0}))
        top.addWidget(self.b_full); top.addWidget(self.b_reset)
        c1.layout().addLayout(top)
        tiles = QHBoxLayout(); tiles.setSpacing(10)
        self.tiles = {}
        blurbs = {k: d for k, (_n, d, _l, _b) in PRESETS.items()}
        short = {"instant": "Instant", "fast": "Fast", "lines": "Ports & lines", "detail": "Full detail",
                 "fdtd": "Transient", "all3d": "All 3D"}
        for k in PRESETS:
            tile = PlanTile(k, short.get(k, k), blurbs[k])
            tile.clicked.connect(self._tile_clicked)
            tiles.addWidget(tile, 1)
            self.tiles[k] = tile
        c1.layout().addLayout(tiles)
        self.bands = PlanBands()
        self.bands.handleMoved.connect(self._handle_moved)
        c1.layout().addWidget(self.bands)
        hand = QHBoxLayout(); hand.setSpacing(10)
        self.cut_label = QLabel("3D up to")
        self.fd_label = QLabel("Transient up to")
        for w in (self.cut_label, self.cut, self.fd_label, self.fd_top):
            hand.addWidget(w)
        hand.addStretch(1)
        c1.layout().addLayout(hand)
        self.plan_note = _label("", "dim")
        self.plan_note.setTextFormat(Qt.RichText)
        c1.layout().addWidget(self.plan_note)
        self.aspects = AspectBars()
        c1.layout().addWidget(self.aspects)
        self.cut_note = _label("", "dim")
        self.cut_note.setVisible(False)
        # engine settings
        self.adv_toggle = QPushButton("Engine settings ▸"); self.adv_toggle.setObjectName("link")
        self.adv_toggle.setFlat(True); self.adv_toggle.setAutoDefault(False)
        self.adv_toggle.clicked.connect(self._toggle_adv)
        c1.layout().addWidget(self.adv_toggle, 0, Qt.AlignLeft)
        self.adv = QWidget(); ag = QGridLayout(self.adv); ag.setContentsMargins(0, 0, 0, 0); ag.setHorizontalSpacing(28)
        g1 = QFormLayout(); g1.setHorizontalSpacing(12); g1.setVerticalSpacing(8)
        g2 = QFormLayout(); g2.setHorizontalSpacing(12); g2.setVerticalSpacing(8)
        ag.addWidget(_label("3D FEM", "eyebrow", False), 0, 0); ag.addLayout(g1, 1, 0)
        ag.addWidget(_label("Transient solver", "eyebrow", False), 0, 1); ag.addLayout(g2, 1, 1)
        ag.setColumnStretch(0, 1); ag.setColumnStretch(1, 1)
        self.sphere = QSpinBox(); self.sphere.setRange(0, 2000); self.sphere.setSingleStep(64)
        self.sphere.setSpecialValueText("off"); self.sphere.setToolTip("For sound power, DI and the balloon")
        self.losses = QCheckBox("Air friction and heat loss at the walls")
        self.snaps = QLineEdit(); self.snaps.setPlaceholderText("automatic (8 across the 3D range)")
        self.snaps.setToolTip("Hz, comma separated")
        from speakersim.fem.exterior import EXTERIORS
        self.ext = QComboBox()
        self.ext.addItem("Automatic (exact boundary)", "auto")
        for k in ("dtn", "sphere", "pml"):
            self.ext.addItem(EXTERIORS[k], k)
        self.ext.setToolTip("How the 3D model handles sound leaving it")
        self.modes_cb = QCheckBox("Find the box's resonances")
        self.modes_cb.setToolTip("Eigenmodes from the 3D model, shown in Analyze results")
        g1.addRow("Outside air", self.ext)
        g1.addRow("Full-sphere points", self.sphere)
        g1.addRow("3D field at", self.snaps)
        g1.addRow("", self.losses)
        g1.addRow("", self.modes_cb)
        self.fd_window = QComboBox()
        for k, (_s, lab) in FDTD_WINDOWS.items():
            self.fd_window.addItem(lab, k)
        self.fd_window.setToolTip("How long each pulse is followed")
        self.fd_cube = QComboBox()
        for k, (_m, lab) in FDTD_CUBES.items():
            self.fd_cube.addItem(lab, k)
        self.fd_cont = QCheckBox("Resonance continuation (sharp resonances from a short run)")
        self.fd_warp = QCheckBox("Dispersion correction (keeps high frequencies in place)")
        self.fd_damp = QCheckBox("Include box damping (lining, fill)")
        self.fd_fields = QCheckBox("3D pressure fields (animate in Analyze)")
        self.fd_movie = QCheckBox("Time movie of the pulse (Sound in motion)")
        self.fd_device = _label("", "dim")
        g2.addRow("Window", self.fd_window)
        g2.addRow("Cubes", self.fd_cube)
        for w in (self.fd_cont, self.fd_warp, self.fd_damp, self.fd_fields, self.fd_movie):
            g2.addRow("", w)
        g2.addRow("Runs on", self.fd_device)
        self.adv.setVisible(False)
        c1.layout().addWidget(self.adv)
        col.insertWidget(2, c1)

        # ---- plan explorer
        cx = self._card("Plan explorer")
        cx.layout().addWidget(_label("Every plan that makes sense for this design, by run time and fidelity. The "
                                     "dashed line joins the best plan for each amount of time; the ring is your "
                                     "plan, the star the recommendation. Drag the dotted line to the time you can "
                                     "wait; click any dot to use that plan.", "dim"))
        self.explorer = PlanExplorer()
        self.explorer.planPicked.connect(self._plan_picked)
        self.explorer.budgetChanged.connect(self._budget_changed)
        cx.layout().addWidget(self.explorer)
        self.rec_text = _label("", None)
        self.rec_text.setTextFormat(Qt.RichText)
        cx.layout().addWidget(self.rec_text)
        rr = QHBoxLayout()
        self.b_rec = QPushButton("Use the recommended plan"); self.b_rec.setAutoDefault(False)
        self.b_rec.clicked.connect(self._use_recommended)
        rr.addWidget(self.b_rec); rr.addStretch(1)
        self.machine_note = _label("", "dim")
        cx.layout().addLayout(rr)
        cx.layout().addWidget(self.machine_note)
        grid.addWidget(cx, 0, 0)

        # ---- size / estimate card
        c2 = self._card("This simulation")
        self.est_grid = QFormLayout(); self.est_grid.setHorizontalSpacing(14); self.est_grid.setVerticalSpacing(8)
        self.e_freqs, self.e_mesh, self.e_time, self.e_mem, self.e_cplx = (_label("") for _ in range(5))
        for k, w in (("Frequencies", self.e_freqs), ("Mesh", self.e_mesh), ("Estimated time", self.e_time),
                     ("Memory", self.e_mem), ("Complexity", self.e_cplx)):
            w.setTextFormat(Qt.RichText)
            self.est_grid.addRow(_label(k, "dim", False), w)
        c2.layout().addLayout(self.est_grid)
        self.e_note = _label("", "dim")
        c2.layout().addWidget(self.e_note)
        c2.layout().addStretch(1)
        grid.addWidget(c2, 0, 1)
        grid.setColumnStretch(0, 3); grid.setColumnStretch(1, 2)

        # ---- run card
        c3 = self._card("Run")
        self.ready = _label("")
        self.ready.setTextFormat(Qt.RichText)
        c3.layout().addWidget(self.ready)
        rrow = QHBoxLayout()
        self.b_run = QPushButton("Run simulation"); self.b_run.setObjectName("primary"); self.b_run.setAutoDefault(False)
        self.b_run.setMinimumHeight(38); self.b_run.setMinimumWidth(190)
        self.b_run.clicked.connect(self.runRequested)
        self.b_cancel = QPushButton("Cancel"); self.b_cancel.setAutoDefault(False); self.b_cancel.setMinimumHeight(38)
        self.b_cancel.clicked.connect(self.cancelRequested)
        self.b_sweep = QPushButton("Parameter sweep…"); self.b_sweep.setAutoDefault(False)
        self.b_sweep.setMinimumHeight(38)
        self.b_sweep.clicked.connect(self.sweepRequested)
        self.b_design = QPushButton("Fix in Design"); self.b_design.setAutoDefault(False); self.b_design.setMinimumHeight(38)
        self.b_design.clicked.connect(self.designRequested)
        for b in (self.b_run, self.b_cancel, self.b_sweep, self.b_design):
            rrow.addWidget(b)
        rrow.addSpacing(10)
        from .wrapcheck import WrapCheckBox
        self.gpu_cb = QCheckBox("Use the NVIDIA GPU")
        self.gpu_cb.toggled.connect(self._gpu_toggled)
        rrow.addWidget(self.gpu_cb)
        rrow.addStretch(1)
        c3.layout().addLayout(rrow)
        self.bar = QProgressBar(); self.bar.setRange(0, 1000); self.bar.setTextVisible(False)
        self.bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        c3.layout().addWidget(self.bar)
        prow = QHBoxLayout()
        self.p_stage = _label("", None, True)
        self.p_time = _label("", "dim", False)
        self.p_time.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        prow.addWidget(self.p_stage, 1); prow.addWidget(self.p_time)
        c3.layout().addLayout(prow)
        self.p_last = _label("", "dim")
        c3.layout().addWidget(self.p_last)
        # live console: what the solver is doing right now (meshing, each factorisation, GMRES, far field)
        from PySide6.QtGui import QFont, QFontDatabase
        from PySide6.QtWidgets import QPlainTextEdit
        chead = QHBoxLayout()
        self.c_title = _label("Console", "eyebrow", False)
        self.c_toggle = QPushButton("Hide"); self.c_toggle.setAutoDefault(False); self.c_toggle.setFlat(True)
        self.c_toggle.clicked.connect(self._toggle_console)
        chead.addWidget(self.c_title); chead.addStretch(1); chead.addWidget(self.c_toggle)
        c3.layout().addLayout(chead)
        self.console = QPlainTextEdit(); self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(3000)
        self.console.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont); mono.setPointSizeF(9.0)
        self.console.setFont(mono)
        self.console.setMinimumHeight(180)
        self.console.setPlaceholderText("Messages from the solver appear here while a simulation runs.")
        c3.layout().addWidget(self.console)
        col.addWidget(c3)
        # ---- runs: every finished simulation, analysed right here
        self.c_runs = self._card("Runs")
        self.runs_note = _label("Finished simulations appear here. Analyze opens one in Analyze results; Compare overlays "
                                "it with the others.", "dim")
        self.c_runs.layout().addWidget(self.runs_note)
        self.runs_box = QVBoxLayout(); self.runs_box.setSpacing(6)
        self.c_runs.layout().addLayout(self.runs_box)
        col.addWidget(self.c_runs)
        col.addStretch(1)
        from .explain import tag as _tg
        _tg(self.console, "sim:console"); _tg(self.c_title, "sim:console"); _tg(self.c_runs, "sim:runs")
        _tg(self.gpu_cb, "sim:gpu")
        self.setWidget(host)

        self._clock = QTimer(self); self._clock.setInterval(500); self._clock.timeout.connect(self._tick)
        self._debounce = QTimer(self); self._debounce.setSingleShot(True); self._debounce.setInterval(600)
        self._debounce.timeout.connect(self._measure)
        for w in (self.f_min, self.cut, self.f_max, self.fd_top):
            w.valueChanged.connect(self._edited)
        for w in (self.fd_window, self.fd_cube):
            w.currentIndexChanged.connect(self._edited)
        for w in (self.fd_cont, self.fd_warp, self.fd_damp, self.fd_fields, self.fd_movie):
            w.toggled.connect(self._edited)
        self._explore_timer = QTimer(self); self._explore_timer.setSingleShot(True); self._explore_timer.setInterval(350)
        self._explore_timer.timeout.connect(self._update_explorer)
        self._plans = []
        self._mach = None
        self._extent = {}
        _apply_learned_rates()
        self.solver.currentIndexChanged.connect(self._edited)
        self.modes_cb.toggled.connect(self._edited)
        self.ext.currentIndexChanged.connect(self._edited)
        self.ppo.valueChanged.connect(self._edited)
        self.quality.currentIndexChanged.connect(self._edited)
        self.sphere.valueChanged.connect(self._edited)
        self.losses.toggled.connect(self._edited)
        self.snaps.editingFinished.connect(self._edited)
        self._set_running(False)
        from .explain import tag
        self.setProperty("eli5", "panel:simulate")
        for w, k in ((self.f_min, "sweep:range"), (self.f_max, "sweep:range"), (self.cut, "sweep:fem_fmax"),
                     (self.ppo, "sweep:density"), (self.quality, "mesh:quality"), (self.b_reset, "sim:reset"),
                     (self.b_full, "sim:reset"), (self.sphere, "sweep:sphere"), (self.losses, "sweep:losses"),
                     (self.snaps, "sim:snaps"), (c2, "sim:estimate"), (self.b_run, "act:run"),
                     (self.b_cancel, "act:cancel"), (self.b_sweep, "sweep:param"), (self.bar, "sim:progress"),
                     (self.p_stage, "sim:progress"), (self.p_time, "sim:progress"), (self.b_design, "setup:preflight"),
                     (self.ready, "setup:preflight"), (self.solver, "panel:solvers"),
                     (self.plan_note, "panel:solvers"), (self.cut_label, "sweep:fem_fmax"),
                     (self.modes_cb, "eng:modes"), (self.ext, "eng:exterior"), (self.bands, "panel:solvers"),
                     (self.aspects, "sim:fidelity"), (self.explorer, "sim:explorer"), (self.rec_text, "sim:explorer"),
                     (self.b_rec, "sim:explorer"), (self.fd_top, "eng:fdtd"), (self.fd_label, "eng:fdtd"),
                     (self.fd_window, "eng:fdtd"), (self.fd_cube, "eng:fdtd"), (self.fd_cont, "eng:fdtd"),
                     (self.fd_warp, "eng:fdtd"), (self.fd_damp, "eng:fdtd"), (self.fd_fields, "eng:fdtd"),
                     (self.fd_movie, "graph:movie"), (self.machine_note, "eng:fdtd")):
            tag(w, k)

    # ------------------------------------------------------------------ building blocks
    def _card(self, title):
        c = QFrame(); c.setObjectName("simcard")
        v = QVBoxLayout(c); v.setContentsMargins(18, 14, 18, 16); v.setSpacing(10)
        v.addWidget(_label(title, "h2"))
        return c

    def _toggle_adv(self):
        on = not self.adv.isVisible()
        self.adv.setVisible(on)
        self.adv_toggle.setText("Fewer options ▾" if on else "More options ▸")

    # ------------------------------------------------------------------ document
    def set_document(self, doc):
        self.doc = doc
        self.refresh()

    def refresh(self):
        """Load the project's settings into the fields and update the estimate."""
        if self.doc is None:
            return
        p = self.doc.project
        s, m = p.sweep, p.mesh
        self._loading = True
        from speakersim.project import engines as _eng
        st = _eng.settings(p)
        cut = float(getattr(s, "fem_fmax", 0) or 0)
        preset = st["preset"] if (cut > 0 or st["preset"] == "instant") else "all3d"
        self.solver.setCurrentIndex(max(self.solver.findData(preset), 0))
        self.f_min.setValue(s.f_min)
        self.f_max.setValue(s.f_max)
        self._last_cut = cut or getattr(self, "_last_cut", 0.0) or _eng.plan(p)["fem"]["top"] or 250.0
        self.cut.setValue(self._last_cut)
        self.ext.setCurrentIndex(max(self.ext.findData(getattr(s, "exterior", "auto") or "auto"), 0))
        self.modes_cb.setChecked(bool(st["modes"]["on"]))
        fo = st["fdtd"]
        self.fd_top.setValue(float(fo.get("top") or 0) or float(s.f_max))
        self.fd_window.setCurrentIndex(max(self.fd_window.findData(fo["window"]), 0))
        self.fd_cube.setCurrentIndex(max(self.fd_cube.findData(fo["cube"]), 0))
        for w, k in ((self.fd_cont, "continuation"), (self.fd_warp, "warp"), (self.fd_damp, "damping"),
                     (self.fd_fields, "fields"), (self.fd_movie, "movie")):
            w.setChecked(bool(fo.get(k, True)))
        self._sync_solver_ui()
        self.ppo.setValue(int(s.points_per_octave))
        q = min(est.QUALITY, key=lambda k: abs(est.QUALITY[k] - m.elements_per_wavelength))
        self.quality.setCurrentText(q)
        self.sphere.setValue(int(s.sphere_points))
        self.losses.setChecked(bool(s.boundary_losses))
        self.snaps.setText(", ".join(f"{x:g}" for x in s.snap_freqs))
        self._loading = False
        self._sync_gpu()
        self._fill_runs()
        self._update_estimate()
        self._debounce.start()

    def _edited(self, *_):
        if self._loading or self.doc is None:
            return
        p = self.doc.project
        s, m = p.sweep, p.mesh
        s.f_min = float(self.f_min.value())
        s.f_max = float(self.f_max.value())
        preset = self.solver.currentData() or "fast"
        # the fast solver must start above the start (at or above the stop, everything simply runs in 3D)
        lo = s.f_min * 1.25
        if preset not in ("all3d", "instant") and self.cut.value() < lo:
            self.cut.blockSignals(True)
            self.cut.setValue(lo)
            self.cut.blockSignals(False)
        self._last_cut = float(self.cut.value())
        s.fem_fmax = 0.0 if preset == "all3d" else self._last_cut
        s.exterior = self.ext.currentData() or "auto"
        eng = dict(getattr(s, "engines", None) or {})
        eng["preset"] = preset
        eng.pop("line", None); eng.pop("bem", None)
        md = dict(eng.get("modes") or {})
        md.update(on=bool(self.modes_cb.isChecked()))
        md.setdefault("count", 12)
        eng["modes"] = md
        top = float(self.fd_top.value())
        eng["fdtd"] = {"top": 0.0 if top >= s.f_max / 1.01 else top, "window": self.fd_window.currentData(),
                       "cube": self.fd_cube.currentData(), "continuation": self.fd_cont.isChecked(),
                       "warp": self.fd_warp.isChecked(), "damping": self.fd_damp.isChecked(),
                       "fields": self.fd_fields.isChecked(), "movie": self.fd_movie.isChecked()}
        s.engines = eng
        self._sync_solver_ui()
        s.points_per_octave = int(self.ppo.value())
        m.elements_per_wavelength = est.QUALITY[self.quality.currentText()]
        s.sphere_points = int(self.sphere.value())
        s.boundary_losses = bool(self.losses.isChecked())
        try:
            s.snap_freqs = [float(x) for x in self.snaps.text().replace(";", ",").split(",") if x.strip()]
        except ValueError:
            pass
        self._sync_mesh()
        self.changed.emit("sweep")
        self._update_estimate()
        self._debounce.start()

    def _sync_solver_ui(self):
        pre = self.solver.currentData()
        no_cut = pre in ("all3d", "instant")
        self.cut.setEnabled(not no_cut and not self._running)
        self.cut_label.setEnabled(not no_cut)
        fd = pre == "fdtd"
        for w in (self.fd_top, self.fd_label):
            w.setVisible(fd)
        self.fd_top.setEnabled(fd and not self._running)

    def _plan_text(self, eng):
        """One plain line per frequency band: which solver covers it."""
        def hz(f):
            return f"{f / 1000:.1f} kHz".replace(".0 kHz", " kHz") if f >= 1000 else f"{f:.0f} Hz"
        p = self.doc.project
        s = p.sweep
        if not eng["hybrid"]:
            extra = (" (the fast solver would start above Stop, so it is not needed)"
                     if self.solver.currentData() != "all3d" and eng["cut"] > 0 else "")
            return f"{hz(s.f_min)} – {hz(s.f_max)}: the full 3D simulation{extra}."
        cut = eng["cut"]
        rows = [f"{hz(s.f_min)} – {hz(cut)}: the full 3D simulation"]
        fd = eng.get("fdtd") or {}
        if fd.get("on"):
            from .units import fmt_len
            where = "on the GPU" if fd.get("gpu") else "on the CPU (no usable NVIDIA GPU: much slower)"
            rows.append(f"{hz(cut)} – {hz(s.f_max)}: the transient solver {where}, the whole cabinet on "
                        f"{fmt_len(fd['h'], 'mm')} cubes (box resonances, ports and diffraction included)")
            if fd.get("reason") and not fd.get("gpu"):
                rows.append(fd["reason"].capitalize() + ".")
            if self.modes_cb.isChecked():
                rows.append(f"Box resonances up to {hz(eng['modes']['fmax'])}.")
            return "<br>".join(rows)
        ln, bm = eng["line"], eng["bem"]
        inside = "1D box & line model inside the box" if ln["available"] and ln["on"] else ""
        if bm["available"] and bm["on"] and bm["fmax"] > cut:
            out = [f"{hz(cut)} – {hz(bm['fmax'])}: BEM radiation from the cabinet shape",
                   f"{hz(bm['fmax'])} – {hz(s.f_max)}: baffled piston"]
        else:
            out = [f"{hz(cut)} – {hz(s.f_max)}: baffled piston (each cone on its baffle)"]
        if inside:
            top = s.f_max if ln["forced"] else min(s.f_max, ln["fmax"])
            out.append(f"Inside the box, {hz(cut)} – {hz(top)}: the 1D box & line model (ports, lines, standing waves)")
        if ln["forced"] and not (self.solver.currentData() in ("lines", "detail")):
            out.append("The 1D box model always runs above the 3D range for this design (the driver is inside "
                       "the box).")
        if self.modes_cb.isChecked():
            out.append(f"Box resonances up to {hz(eng['modes']['fmax'])}.")
        return "<br>".join(rows + out)

    # ------------------------------------------------------------------ plan designer
    def _tile_clicked(self, preset):
        if self._running:
            return
        i = self.solver.findData(preset)
        if i >= 0 and i != self.solver.currentIndex():
            self.solver.setCurrentIndex(i)

    def _handle_moved(self, key, f):
        w = {"cut": self.cut, "fdtd_top": self.fd_top}.get(key)
        if w is not None and not self._running:
            w.setValue(f)

    def _update_plan_view(self, eng):
        """The lanes, the tiles' state and the coverage bars for the current settings."""
        from speakersim.project import simplan as SP
        p = self.doc.project
        try:
            d = SP.describe(p, eng)
        except Exception as e:  # noqa: BLE001
            import logging
            logging.getLogger("speakersim.app").warning("plan view: %s", e)
            return
        self.bands.set_plan(p.sweep.f_min, p.sweep.f_max, d["outside"], d["inside"], d["fields"], d["handles"],
                            d["seam"])
        self.aspects.set_values(d["score"], d["aspects"], d["weights"])
        self._cur_score = d["score"]
        self._refresh_tiles()
        self._explore_timer.start()

    def _machine(self):
        if self._mach is None:
            from speakersim.project import simplan as SP
            self._mach = SP.machine()
        return self._mach

    def _budget(self) -> float:
        try:
            return float(QSettings(COMPANY, PRODUCT).value("sim/budget_s", 600.0))
        except (TypeError, ValueError):
            return 600.0

    def _ndofs_ref(self):
        sizes = getattr(self, "_sizes", {}).get(self._geo_key(), [])
        if not sizes:
            return None
        top, epw, n, vol = sizes[-1]
        return (n, top, epw, vol) if vol > 0 else None

    def _update_explorer(self):
        """All candidate plans, their times on this computer and fidelity; the recommendation."""
        if self.doc is None or not self.isVisible():
            return
        from speakersim.project import simplan as SP
        from .panels.preferences import solver_choice
        p = self.doc.project
        try:
            mach = self._machine()
            self._plans = SP.candidates(p, self._lib, ndofs_ref=self._ndofs_ref(),
                                        extent=self._extent.get(self._geo_key()),
                                        speed=machine_speed(solver_choice()), mach=mach)
        except Exception as e:  # noqa: BLE001
            import logging
            logging.getLogger("speakersim.app").warning("plan explorer: %s", e)
            self._plans = []
            return
        self._show_explorer()

    def _current_key(self):
        """The candidate matching the current settings (nearest hand-over), for the ring in the explorer."""
        p = self.doc.project
        s = p.sweep
        pre = self.solver.currentData()
        same = [x for x in self._plans if x.preset == pre]
        if not same:
            return None
        cut = float(s.fem_fmax or 0)
        top = float(self.fd_top.value())
        win = self.fd_window.currentData()

        def dist(x):
            d = abs(np.log((x.cut or 1) / (cut or 1)))
            if pre == "fdtd":
                d += abs(np.log((x.fdtd_top or 1) / (top or 1))) + (0 if x.window == win else 0.3)
            return d
        return min(same, key=dist).key

    def _show_explorer(self):
        from speakersim.project import simplan as SP
        from .plan_widgets import fmt_s
        t = theme.current()
        budget = self._budget()
        rec = SP.recommend(self._plans, budget)
        self._rec = rec
        front = SP.pareto(self._plans)
        self.explorer.set_plans(self._plans, self._current_key(), rec.key if rec else None, budget, front)
        mach = self._machine()
        if rec is not None:
            chain = " → ".join(f"{_ENG_SHORT.get(k, k)} {_fhz(lo)}–{_fhz(hi)}" for k, lo, hi in rec.chain)
            why = SP.reasons(self.doc.project, rec, mach, self._lib)
            self.rec_text.setText(
                f"<span style='font-family:{theme.SERIF}; font-size:13pt'>Recommended for up to {fmt_s(budget)}: "
                f"<b style='color:{theme.BRAND_RED}'>{rec.title}</b></span> &nbsp; ≈ {fmt_s(rec.seconds)} · "
                f"fidelity {rec.score:.0f}<br><span style='color:{t.text_dim}'>{chain}</span>"
                + "".join(f"<br>• {w}" for w in why))
        else:
            self.rec_text.setText("No plan is practical on this computer for this design; try a lower Stop "
                                  "frequency or a smaller 3D range.")
        if mach["gpu"]:
            dev = f"NVIDIA GPU: {mach['gpu_name']} ({mach['gpu_mem_gb']:.0f} GB)"
        else:
            dev = (f"CPU, {mach['cpu_threads']} threads" + ("" if mach["cpu_compiled"] else " (NumPy, slow)")
                   + (" · Macs have no NVIDIA GPU: the transient solver runs on the CPU and is practical up to a few "
                      "kHz; plans that would take too long are faded, and you can still pick them"
                      if mach["mac"] else " · no usable NVIDIA GPU (" + mach["gpu_reason"] + ")"))
        self.machine_note.setText(f"This computer: {dev}. Times are learned from your runs.")
        self.fd_device.setText(dev.split(" · ")[0])
        self._refresh_tiles()

    def _refresh_tiles(self):
        """Each tile shows its best plan within the budget (or its fastest) and whether it is recommended."""
        if self.doc is None:
            return
        s = self.doc.project.sweep
        budget = self._budget()
        rec = getattr(self, "_rec", None)
        eng = None
        for k, tile in self.tiles.items():
            mine = [x for x in self._plans if x.preset == k and x.available]
            best = None
            if mine:
                inb = [x for x in mine if x.practical and x.seconds <= budget]
                best = max(inb, key=lambda x: x.score) if inb else min(mine, key=lambda x: x.seconds)
            if best is None:
                if eng is None:
                    eng = self._plan()
                reason = {"instant": eng.get("instant", {}).get("reason", ""), "lines": eng["line"]["reason"],
                          "detail": eng["bem"]["reason"], "fdtd": eng["fdtd"]["reason"]}.get(k, "")
                tile.set_state([], s.f_min, s.f_max, 0, 0, False, not self._plans, reason or
                               ("calculating…" if not self._plans else "not available for this design"),
                               self.solver.currentData() == k)
                continue
            tile.set_state(best.chain, s.f_min, s.f_max, best.seconds, best.score,
                           rec is not None and rec.preset == k, True,
                           "" if best.practical else f"Not practical here: {best.reason} (you can still choose it)",
                           self.solver.currentData() == k)

    def _plan_picked(self, plan):
        if self._running or self.doc is None:
            return
        from speakersim.project import simplan as SP
        SP.apply(self.doc.project, plan)
        self.changed.emit("sweep")
        self.refresh()

    def _use_recommended(self):
        rec = getattr(self, "_rec", None)
        if rec is not None:
            self._plan_picked(rec)

    def _budget_changed(self, seconds):
        QSettings(COMPANY, PRODUCT).setValue("sim/budget_s", float(np.clip(seconds, 10, 4 * 86400)))
        self._show_explorer()

    def _plan(self):
        from speakersim.drivers import DriverLibrary
        from speakersim.project import engines
        self._lib = self._lib or DriverLibrary()
        return engines.plan(self.doc.project, self._lib, extent=self._extent.get(self._geo_key()))

    def _sync_mesh(self):
        from speakersim.project.pipeline import fem_top
        self.doc.project.mesh.f_max = fem_top(self.doc.project)

    def _apply(self, vals: dict):
        p = self.doc.project
        for k, v in vals.items():
            if k == "elements_per_wavelength":
                p.mesh.elements_per_wavelength = v
            else:
                setattr(p.sweep, k, v)
        self._sync_mesh()
        self.changed.emit("sweep")
        self.refresh()

    def _reset(self):
        from .panels.preferences import fem_fmax_default
        from speakersim.drivers import DriverLibrary
        self._lib = self._lib or DriverLibrary()
        self._apply(est.suggested(self.doc.project, self._lib, fem_fmax_default(self.doc.project)))

    # ------------------------------------------------------------------ estimate
    def _mesh_key(self):
        p = self.doc.project
        from dataclasses import asdict
        geo = {"enc": asdict(p.enclosure),
               "drv": [(d.driver_id, list(d.center), list(d.axis), d.drive.enabled) for d in p.drivers]}
        from speakersim.project.pipeline import fem_top
        from speakersim.project.engines import exterior
        return json.dumps([geo, round(fem_top(p), 1), p.mesh.elements_per_wavelength, p.sweep.order, exterior(p)],
                          sort_keys=True, default=str)

    def _measure(self):
        if self.doc is None or self._running or not self.isVisible():
            return
        key = self._mesh_key()
        if key in self._ndofs:
            self._update_estimate()
            return
        # a huge 3D range: don't build millions of cells just to count them; extrapolate from the last measured
        # mesh (unknowns grow with the cube of the top 3D frequency x the cells per wavelength)
        from speakersim.project.pipeline import fem_top
        p = self.doc.project
        top, epw = fem_top(p), p.mesh.elements_per_wavelength
        sizes = getattr(self, "_sizes", {}).get(self._geo_key(), [])
        approx = None
        if sizes:
            # from the nearest measured mesh of this design: its unknowns plus the extra air cells
            t0, e0, n0, vol = min(sizes, key=lambda z: abs(np.log((top * epw) / (z[0] * z[1]))))
            approx = est.extrapolate_ndofs(n0, vol, est.cell_size(t0, e0), est.cell_size(top, epw))
        elif p.enclosure.kind == "wizard" and p.enclosure.params:
            # nothing measured yet: the air ball around the cabinet over the cell size cubed (calibrated on the
            # examples; it only decides whether to mesh at all)
            from speakersim.geometry import wizard as _wz
            o = np.array(_wz.frame(p.enclosure.params)["outer"])
            R = 0.5 * float(np.linalg.norm(o)) + 0.05
            approx = est.extrapolate_ndofs(0, 4.19 * R ** 3, np.inf, est.cell_size(top, epw))
        if approx:
            if approx > self.MESH_COUNT_MAX:
                self._ndofs[key] = ("approx", int(approx))
                self._update_estimate()
                return
        if self._sizer is not None and self._sizer.isRunning():
            self._pending_key = key
            self._update_estimate()
            return
        self._sizer = _MeshSizer(self.doc, key, self)
        self._sizer.done.connect(self._measured)
        self._sizer.start()
        self._update_estimate()

    MESH_COUNT_MAX = 600_000      # predicted unknowns: above this the estimate is extrapolated, not meshed

    def _geo_key(self):
        import json as _j
        return _j.loads(self._mesh_key())[0].__repr__()

    def _measured(self, key, ndofs, err):
        self._ndofs[key] = ndofs if ndofs else (None, err)
        if ndofs and self.doc is not None:
            try:
                import json as _j
                k = _j.loads(key)
                if not hasattr(self, "_sizes"):
                    self._sizes = {}
                vol = float(getattr(self.sender(), "air_volume", 0.0) or 0.0)
                ext = getattr(self.sender(), "extent", None)
                if ext:
                    self._extent[repr(k[0])] = ext
                self._sizes.setdefault(repr(k[0]), []).append((float(k[1]), float(k[2]), int(ndofs), vol))
            except Exception:  # noqa: BLE001
                pass
        if self._pending_key and self._pending_key != key:
            self._pending_key = None
            QTimer.singleShot(0, self._measure)
        self._update_estimate()

    def showEvent(self, e):
        super().showEvent(e)
        if self.doc is not None:
            self.refresh()

    def _update_estimate(self):
        if self.doc is None:
            return
        t = theme.current()
        p = self.doc.project
        s = p.sweep
        if s.f_min >= s.f_max:
            self.e_freqs.setText(f'<span style="color:{t.error}">The start must be below the end.</span>')
            for w in (self.e_mesh, self.e_time, self.e_mem, self.e_cplx):
                w.setText("—")
            self._update_ready()
            return
        eng = self._plan()
        pl = est.plan(s.f_min, s.f_max, s.points_per_octave,
                      float(s.f_min) if eng.get("no_fem") else float(getattr(s, "fem_fmax", 0) or 0))
        self._update_plan_view(eng)
        from speakersim.project.engines import PRESETS
        self.plan_note.setText(f"<i>{PRESETS[self.solver.currentData() or 'fast'][1]}.</i><br>" + self._plan_text(eng))
        fd = eng.get("fdtd") or {}
        if eng.get("no_fem"):
            self.e_freqs.setText(f"<b>{pl['n']}</b>, all from the 1D network and the baffled piston (no 3D)")
        elif pl["hybrid"] and fd.get("on"):
            self.e_freqs.setText(f"<b>{pl['n']}</b> in total: <b>{pl['n_fem']}</b> in 3D (up to "
                                 f"{pl['fem_top']:.0f} Hz), {pl['n_analytic']} from the transient solver"
                                 + (f" and the piston above {fd['top'] / 1000:.3g} kHz" if fd.get("piston_above") else ""))
        elif pl["hybrid"]:
            above = []
            if eng["line"]["available"] and eng["line"]["on"]:
                above.append("1D box model")
            if eng["bem"]["available"] and eng["bem"]["on"]:
                above.append(f"BEM to {eng['bem']['fmax']:.0f} Hz")
            above.append("baffled piston")
            self.e_freqs.setText(f"<b>{pl['n']}</b> in total: <b>{pl['n_fem']}</b> in 3D (up to "
                                 f"{pl['fem_top']:.0f} Hz), {pl['n_analytic']} above it ({', '.join(above)})")
        else:
            self.e_freqs.setText(f"<b>{pl['n']}</b>, all in 3D (up to {pl['fem_top']:.0f} Hz)")
        h = est.cell_size(pl["fem_top"], p.mesh.elements_per_wavelength)
        from .units import fmt_len
        got = self._ndofs.get(self._mesh_key()) if self.doc else None
        if isinstance(got, int):
            nd = got
            self.e_mesh.setText(f"<b>{nd:,}</b> unknowns · cells up to {fmt_len(h, p.units)}")
        elif isinstance(got, tuple) and got[0] == "approx":
            nd = got[1]
            self.e_mesh.setText(f"about <b>{nd:,}</b> unknowns (estimated: too big to mesh just to count) · cells up "
                                f"to {fmt_len(h, p.units)}")
        elif isinstance(got, tuple):
            nd = None
            self.e_mesh.setText(f'<span style="color:{t.warn}">Can\'t build the mesh yet: {got[1]}</span>')
        else:
            nd = None
            self.e_mesh.setText(f"measuring… · cells up to {fmt_len(h, p.units)}")
        if nd:
            from .panels.preferences import solver_choice
            backend = solver_choice()
            speed = machine_speed(backend)
            extra = 0.0
            if pl["hybrid"] and eng["bem"]["available"] and eng["bem"]["on"]:
                from speakersim.geometry import wizard as _wz
                o = _wz.frame(p.enclosure.params)["outer"]
                area = 2 * (o[0] * o[1] + o[1] * o[2] + o[0] * o[2])
                fb = [f for f in pl["freqs"] if pl["fem_top"] / 1.12 <= f <= eng["bem"]["fmax"] * 1.12]
                extra += est.bem_seconds(fb, area)
            if eng["modes"]["on"]:
                from speakersim.fem.modes import targets as _tg
                nt = len(_tg(max(s.f_min, 10.0), min(eng["modes"]["fmax"], pl["fem_top"])))
                extra += nt * (est.t_factor(nd) + 60 * est.t_solve(nd))
            nsrc = max(1, len(p.drivers))
            # the BEM and the resonance search run on the CPU: their time scales with the CPU speed
            extra *= machine_speed("cpu") / max(speed, 1e-6)
            # the transient solver's estimate is already for this computer (learned cell-update rate)
            if pl["hybrid"] and fd.get("on") and fd.get("estimate"):
                extra += fd["estimate"]["seconds"] / max(speed, 1e-6)
            e, lo, hi = est.seconds(nd, pl["n_fem"], pl["n_analytic"], speed, groups=pl["groups"], nsrc=nsrc,
                                    lowrank=121 if eng["fem"]["exterior"] == "dtn" else 0, extra=extra)
            self._est_total = e
            d = est.fmt_duration(e)
            if d[0].isdigit():
                self.e_time.setText(f"<b>about {d}</b> <span style='color:{t.text_dim}'>"
                                    f"(likely {est.fmt_range(lo, hi)})</span>")
            else:                           # far too big: no false precision
                self.e_time.setText(f'<b style="color:{t.error}">{d}</b> <span style="color:{t.text_dim}">'
                                    "(lower the fast-solver frequency or choose another solver)</span>")
            mem = est.memory_gb(nd) * 1.2
            self._mem_need = mem
            self.e_mem.setText(f"about {mem:.1f} GB" if mem >= 1 else "under 1 GB")
            lab, lvl = est.complexity(e)
            col = {"ok": t.ok, "warn": t.warn, "error": t.error}[lvl]
            self.e_cplx.setText(f'<span style="color:{col}">●</span> {lab}')
            learned = QSettings(COMPANY, PRODUCT).contains(_speed_key(backend))
            on = "the NVIDIA GPU" if backend == "gpu" else "the CPU"
            self.e_note.setText((f"Solving on {on}. " + ("Estimates are tuned to this computer from your earlier runs."
                                                         if learned else
                                                         "Estimates improve after your first run on this computer."))
                                + (" Large: close other apps first." if mem > 6 else ""))
        else:
            self._est_total = None
            self._mem_need = None
            busy = "error" not in self.e_mesh.text().lower() and "can't" not in self.e_mesh.text().lower()
            for w in (self.e_time, self.e_mem, self.e_cplx):
                w.setText(f"<i style='color:{t.text_dim}'>calculating…</i>" if busy else "—")
            self.e_note.setText("Measuring the mesh for this design (a few seconds)…" if busy else "")
        if p.runs:
            r = p.runs[-1]
            tm = r.timings
            self.p_last.setText(f"Last run: {r.name} · {est.fmt_duration(tm.get('wall_s', 0) or 0)} · "
                                f"{tm.get('ndofs', 0):,} unknowns" if tm.get("wall_s") else f"Last run: {r.name}")
        else:
            self.p_last.setText("")
        self._update_ready()

    def _update_ready(self):
        if self.doc is None:
            return
        from speakersim.drivers import DriverLibrary
        from speakersim.project import preflight
        t = theme.current()
        self._lib = self._lib or DriverLibrary()
        items = preflight.checks(self.doc.project, self._lib)
        errors = [m for l, m, _ in items if l == "error"]
        warns = [m for l, m, _ in items if l == "warn"]
        p = self.doc.project
        need = getattr(self, "_mem_need", None)
        if need:
            from speakersim.sysinfo import ram_gb
            from .panels.preferences import solver_choice
            ram_total, ram_free = ram_gb()
            card = 0.0
            if solver_choice() == "gpu":
                from speakersim.fem import gpu
                card = float(gpu.status().get("memory_gb") or 0.0)
            if ram_total and need > 1.6 * (ram_total + card):
                errors.append(f"Too big for this computer: this simulation needs roughly {need:.0f} GB of memory and "
                              f"this PC has {ram_total:.0f} GB of RAM" + (f" plus {card:.0f} GB on the graphics card"
                                                                          if card else "")
                              + ". Lower '3D FEM solver up to' (the fast analytic model covers the higher frequencies) "
                                "or choose a coarser mesh quality.")
            elif ram_free and need > ram_free + card:
                warns.append(f"Large: this simulation may need up to about {need:.0f} GB of memory. SimCaste checks the "
                             "exact amount before solving and stops with a message if it can't fit. Close other apps "
                             "first.")
        if len(p.drivers) > 1 and not (p.crossover or {}).get("enabled") \
                and (p.crossover or {}).get("template") != "none":
            warns.append("No crossover yet: every driver will play the full range in the results. Design it on the "
                         "crossover editor first, or afterwards (the 3D simulation doesn't depend on it, so the graphs "
                         "update instantly when you add one).")
        if self._running:
            pct = int(round(100 * getattr(self, "_frac", 0.0)))
            self.ready.setText(f'<span style="color:{theme.BRAND_RED}">●</span> <b>Running…</b> {pct}% '
                               f'<span style="color:{t.text_dim}">(you can keep working; Cancel stops it)</span>')
        elif errors:
            self.ready.setText(f'<span style="color:{t.error}">✖ Not ready: </span>' + " ".join(errors))
        elif warns:
            self.ready.setText(f'<span style="color:{t.warn}">!</span> ' + " ".join(warns))
        else:
            self.ready.setText(f'<span style="color:{t.ok}">✓</span> Ready to run.')
        self._blocked = bool(errors)
        self.b_design.setVisible(bool(errors) and not self._running)
        self.b_run.setEnabled(not errors and not self._running)

    # ------------------------------------------------------------------ running
    def _set_running(self, on):
        self._running = on
        self.b_run.setVisible(not on)
        self.b_cancel.setVisible(on)
        self.b_sweep.setEnabled(not on)
        if hasattr(self, "gpu_cb"):
            self.gpu_cb.setEnabled(not on and self.gpu_cb.text().find("not available") < 0)
        for w in (self.f_min, self.ppo, self.quality, self.b_reset, self.b_full, self.sphere, self.losses, self.snaps):
            w.setEnabled(not on)
        for w in (self.solver, self.f_max, self.modes_cb, self.ext):
            w.setEnabled(not on)
        self._sync_solver_ui()
        self.bar.setVisible(on or self.bar.value() > 0)
        if self.doc is not None:
            self._update_ready()

    # ------------------------------------------------------------------ GPU switch
    def _sync_gpu(self):
        """The GPU switch mirrors Settings ▸ Simulation; greyed out (with the reason) without a usable GPU."""
        from .panels.preferences import gpu_preference
        try:
            from speakersim.fem import gpu
            st = gpu.status()
        except Exception as e:  # noqa: BLE001
            st = {"available": False, "reason": str(e)}
        self.gpu_cb.blockSignals(True)
        self.gpu_cb.setEnabled(bool(st.get("available")) and not self._running)
        self.gpu_cb.setChecked(bool(st.get("available")) and gpu_preference())
        short = str(st.get("device", "")).replace("NVIDIA ", "").replace("GeForce ", "").strip()
        self.gpu_cb.setText(f"Use the GPU ({short})" if st.get("available") else "Use the GPU (not available)")
        self.gpu_cb.setToolTip(f"{st.get('device')}: solve the heavy step on the graphics card, same results, "
                               "often 5-100x faster" if st.get("available") else
                               f"Not available on this computer: {st.get('reason') or 'no NVIDIA GPU found'}")
        self.gpu_cb.blockSignals(False)

    def _gpu_toggled(self, on):
        QSettings(COMPANY, PRODUCT).setValue("sim/gpu", bool(on))
        self._update_estimate()

    # ------------------------------------------------------------------ runs list
    def _fill_runs(self):
        while self.runs_box.count():
            it = self.runs_box.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide(); w.deleteLater()   # may be the button being clicked: delete after its event
            elif it.layout() is not None:
                lay = it.layout()
                while lay.count():
                    sub = lay.takeAt(0).widget()
                    if sub is not None:   # the run-row buttons: one of them may be the one being clicked
                        sub.hide(); sub.deleteLater()
        runs = list(self.doc.project.runs) if self.doc else []
        self.runs_note.setText("Finished simulations appear here. Analyze opens one in Analyze results; Compare overlays "
                               "it with the others." if runs else "No runs yet: press Run simulation above.")
        t = theme.current()
        for r in reversed(runs):
            tm = r.timings or {}
            row = QHBoxLayout(); row.setSpacing(8)
            info = _label(f"<b>{r.name}</b><br><span style='color:{t.text_dim}'>{r.created[:16].replace('T', ' ')}"
                          f" · {tm.get('ndofs', 0):,} unknowns · {est.fmt_duration(tm.get('wall_s', 0) or 0)}"
                          f" · {str(tm.get('backend', 'cpu')).upper()}</span>")
            info.setTextFormat(Qt.RichText)
            row.addWidget(info, 1)
            for txt, act, primary in (("Analyze ▸", "analyse", True), ("Compare", "compare", False),
                                      ("Rename", "rename", False), ("Delete", "delete", False)):
                b = QPushButton(txt); b.setAutoDefault(False)
                if primary:
                    b.setObjectName("primary")
                if act == "analyse":
                    b.clicked.connect(lambda _=False, rid=r.id: self.analyzeRequested.emit(rid))
                else:
                    b.clicked.connect(lambda _=False, a=act, rid=r.id: self.runAction.emit(a, rid))
                if act == "compare" and len(runs) < 2:
                    b.setEnabled(False)
                row.addWidget(b)
            self.runs_box.addLayout(row)

    def _toggle_console(self):
        vis = not self.console.isVisible()
        self.console.setVisible(vis)
        self.c_toggle.setText("Hide" if vis else "Show")

    QUIET = ("skfem", "matplotlib", "PIL", "numba", "nvmath")

    def _show_console(self):
        """Scroll the page down so the progress bar and console are on screen."""
        sb = self.verticalScrollBar()
        sb.setValue(sb.maximum())
        self._scrolled = True

    def console_line(self, level, msg):
        """Append one solver message (also called for the log stream of the worker process)."""
        if self._running and not getattr(self, "_scrolled", True):
            self._show_console()
        name = msg.split(":", 1)[0]
        if name.startswith(self.QUIET):
            return
        text = msg.split(": ", 1)[1] if msg.startswith("speakersim.") and ": " in msg else msg
        t = theme.current()
        col = {"WARNING": t.warn, "ERROR": t.error, "OK": t.ok}.get(level, t.text)
        stamp = time.strftime("%H:%M:%S")
        el = f"+{time.time() - self._t0:5.1f}s " if getattr(self, "_t0", None) and self._running else ""
        import html as _h
        self.console.appendHtml(f'<span style="color:{t.text_dim}">{stamp} {el}</span>'
                                f'<span style="color:{col}">{_h.escape(text)}</span>')

    def run_started(self, label="Starting…"):
        self._frac = 0.0
        self.console.clear()
        self.console.setVisible(True); self.c_toggle.setText("Hide")
        # bring the progress bar and console into view (they sit below the settings cards)
        self._scrolled = False
        QTimer.singleShot(300, self._show_console)
        self._t0 = time.time()
        self._t_solve0 = None
        self.bar.setValue(0)
        self._set_running(True)
        self.bar.setVisible(True)
        self.p_stage.setText(label)
        self.p_time.setText("")
        self._clock.start()

    def progress(self, frac, msg):
        if not self._running:
            return
        self.bar.setValue(int(max(0.0, min(1.0, frac)) * 1000))
        self.p_stage.setText(msg.split(" · about")[0])
        if frac >= 0.15 and self._t_solve0 is None:
            self._t_solve0 = (time.time(), frac)
        self._frac = frac
        self._tick()
        pct = int(round(100 * max(0.0, min(1.0, frac))))
        t = theme.current()
        self.ready.setText(f'<span style="color:{theme.BRAND_RED}">●</span> <b>Running…</b> {pct}% '
                           f'<span style="color:{t.text_dim}">(you can keep working; Cancel stops it)</span>')

    def _tick(self):
        if not self._running or self._t0 is None:
            return
        el = time.time() - self._t0
        frac = getattr(self, "_frac", 0.0)
        left = None
        if self._t_solve0 is not None and frac > self._t_solve0[1] + 0.03:
            t_s, f_s = self._t_solve0
            rate = (frac - f_s) / max(time.time() - t_s, 1e-3)
            left = (1.0 - frac) / max(rate, 1e-6)
        elif self._est_total:
            left = max(self._est_total - el, 0)
        txt = f"{est.fmt_duration(el)} elapsed"
        if left is not None:
            txt += f" · about {est.fmt_duration(left)} left" if left > 2 else " · finishing"
        self.p_time.setText(txt)

    def run_finished(self, rec):
        QTimer.singleShot(0, self._fill_runs)
        tm = rec.timings or {}
        self.console_line("OK", f"finished '{rec.name}' in {est.fmt_duration(tm.get('wall_s', 0) or 0)} "
                                f"({tm.get('ndofs', 0):,} unknowns, {tm.get('backend', 'cpu').upper()} solver)")
        self._clock.stop()
        self.bar.setValue(1000)
        tm = rec.timings
        self.p_stage.setText(f"Finished: {rec.name}")
        self.p_time.setText(f"{est.fmt_duration(tm.get('wall_s', time.time() - (self._t0 or time.time())))}")
        self._set_running(False)
        self._update_estimate()

    def run_failed(self, msg):
        self.console_line("ERROR", msg)
        self._clock.stop()
        self.p_stage.setText(msg)
        self.p_time.setText("")
        self.bar.setValue(0)
        self._set_running(False)
