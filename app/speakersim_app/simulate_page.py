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
from .units import fmt_hz


def _label(text, name=None, wrap=True):
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def _hz(lo, hi, dec=0, step=None):
    from .freqspin import FreqSpin
    s = FreqSpin(lo, hi, lo)
    s.setMinimumWidth(130)
    return s


def _speed_key(backend: str) -> str:
    # v3: the sweep changed (2026-12-17: reduced-order groups and mirror symmetry), so speeds learned under the old
    # model are not reused
    return "sim/speed3_gpu" if backend == "gpu" else "sim/speed3"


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
        sizes = timings.get("symmetry") or None
        pred = est.fem_seconds(nd, nf, groups=(int(timings.get("factorisations") or 0) // len(sizes or [1])) or None,
                               sizes=sizes,
                               lowrank=121 if timings.get("exterior") == "dtn" else 0)
        ratio = min(max(fem_wall / max(pred, 0.5), 0.02), 10.0)
        backend = timings.get("backend", "cpu")
        key = _speed_key(backend)
        s = QSettings(COMPANY, PRODUCT)
        old = machine_speed(backend)
        s.setValue(key, 0.5 * old + 0.5 * ratio if s.contains(key) else ratio)
    except Exception:  # noqa: BLE001
        pass


# The six solver configurations, slowest (most complete) to fastest: (name, speed, solvers used, what it does)
SOLVER_ORDER = ("all3d", "fdtd", "detail", "lines", "fast", "instant")
SOLVERS = {
    "all3d": ("All 3D FEM", "slowest · most exact", "3D FEM",
              "The full 3D FEM simulation over the whole range. Exact, but very slow and memory-hungry at high "
              "frequencies; best for subwoofers and short ranges."),
    "fdtd": ("Transient (FDTD)", "slow · full cabinet up to Stop", "3D FEM + transient solver (FDTD)",
             "3D FEM in the bass, then the transient solver (3D too) for the whole cabinet up to Stop: box resonances, ports, "
             "slots, diffraction and damping, plus 3D pictures and the Sound in motion animation. Minutes on an NVIDIA "
             "GPU or an Apple Silicon Mac's GPU, much longer on a CPU alone."),
    "detail": ("Full detail", "medium speed", "3D FEM + 1D network + BEM + piston",
               "3D FEM below the 3D FEM limit; above it the box and lines as a 1D network, sound radiated from the real "
               "cabinet shape (BEM), then each cone as a piston."),
    "lines": ("Ports & lines", "fast", "3D FEM + 1D network + piston",
              "3D FEM below the 3D FEM limit; above it the box, ports and lines as a 1D network (their pipe resonances "
              "included) and each cone as a piston on its baffle."),
    "fast": ("Fast", "faster · recommended", "3D FEM + piston",
             "3D FEM below the 3D FEM limit; above it each cone as a piston on its baffle. The everyday choice."),
    "instant": ("Instant", "fastest · seconds", "1D network + piston",
                "No 3D at all: the box, ports and lines as a 1D network and each cone as a piston on its baffle, "
                "like a classic box calculator but with standing waves. For quick ideas."),
}

_ENG_SHORT = {"fem": "3D FEM", "fdtd": "transient", "line+piston": "1D network + piston", "line+bem": "1D + BEM",
              "piston": "piston", "bem": "BEM", "line": "1D network"}


def _fhz(f):
    from .units import fmt_hz
    return fmt_hz(f)


class _MeshSizer(QThread):
    """Builds the mesh in the background (1-3 s) to count the unknowns exactly."""
    done = Signal(object, object, str)   # key, ndofs or None, error

    def __init__(self, doc, key, parent=None):
        super().__init__(parent)
        self.doc, self.key = doc, key

    def run(self):
        try:
            # built in a worker process: netgen holds the GIL while meshing, which would freeze the window
            from speakersim.project.jobs import measure_mesh
            # air volume: for extrapolating later; sizes: the mirror-symmetry parts the solver will solve
            nd, self.air_volume, self.extent, self.sizes, self.outside = measure_mesh(self.doc)
            self.done.emit(self.key, nd, "")
        except Exception as e:  # noqa: BLE001
            self.done.emit(self.key, None, str(e))


class SimulatePage(QScrollArea):
    runRequested = Signal()
    cancelRequested = Signal()
    sweepRequested = Signal()
    designRequested = Signal()
    changed = Signal(str)          # project setting edited ("sweep" / "mesh")
    analyzeRequested = Signal(str)  # run id: open it in Results

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.doc = None
        self._lib = None
        self._loading = False
        self._running = False
        self._ndofs = {}            # mesh key -> unknowns
        self._parts = {}            # mesh key -> unknowns of each mirror-symmetry part
        self._outside = {}          # geometry key -> an imported cabinet's outside for the BEM (engines.outside)
        self._sizer = None
        self._pending_key = None
        self._t0 = None
        self._t_solve0 = None
        self._est_total = None
        self._est_after = None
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

        # ---- the simulation setup: frequencies, mesh and one of six solver configurations
        from speakersim.project.engines import PRESETS
        c1 = self._card("Simulation setup")
        self.f_min = _hz(1, 20000, 1)
        self.cut = _hz(1, 20000, 0, 50)
        self.cut.setToolTip("3D FEM below this, a faster solver above")
        self.f_max = _hz(20, 40000, 0, 1000)
        self.f_max.setToolTip("End of the sweep")
        self.ppo = QSpinBox(); self.ppo.setRange(2, 96); self.ppo.setMinimumWidth(90)
        self.quality = QComboBox(); self.quality.addItems(list(est.QUALITY))
        self.cut_label = _label("3D FEM limit", "dim", False)
        fg = QGridLayout(); fg.setHorizontalSpacing(14); fg.setVerticalSpacing(4)
        for i, (lab, w) in enumerate(((_label("Start", "dim", False), self.f_min), (self.cut_label, self.cut),
                                      (_label("Stop", "dim", False), self.f_max))):
            fg.addWidget(lab, 0, i); fg.addWidget(w, 1, i)
        for i, (lab, w) in enumerate((("Points per octave", self.ppo), ("3D FEM mesh", self.quality))):
            fg.addWidget(_label(lab, "dim", False), 2, i); fg.addWidget(w, 3, i)
        fg.setRowMinimumHeight(2, 26)
        self.b_reset = QPushButton("Suggested"); self.b_reset.setAutoDefault(False)
        self.b_reset.setToolTip("The suggested range and mesh for this design")
        self.b_reset.clicked.connect(self._reset)
        self.b_full = QPushButton("20 Hz – 20 kHz"); self.b_full.setAutoDefault(False)
        self.b_full.setToolTip("Simulate the whole audio band")
        self.b_full.clicked.connect(lambda: self._apply({"f_min": 20.0, "f_max": 20000.0}))
        bb = QHBoxLayout(); bb.setSpacing(8); bb.addWidget(self.b_full); bb.addWidget(self.b_reset)
        fg.addLayout(bb, 3, 2)
        for i in range(3):
            fg.setColumnStretch(i, 1)
        c1.layout().addLayout(fg)
        c1.layout().addSpacing(6)
        c1.layout().addWidget(_label("Solver", "dim", False))
        self.solver = QComboBox()          # slowest (most complete) to fastest
        for k in SOLVER_ORDER:
            name, speed, _uses, _desc = SOLVERS[k]
            self.solver.addItem(f"{name}   ·   {speed}", k)
        self.solver.setMinimumHeight(34)
        c1.layout().addWidget(self.solver)
        self.plan_note = _label("", None)
        self.plan_note.setTextFormat(Qt.RichText)
        c1.layout().addWidget(self.plan_note)
        self.cut_note = _label("", "dim")
        self.cut_note.setVisible(False)
        # more options (3D details most people never touch)
        self.adv_toggle = QPushButton("More options ▸"); self.adv_toggle.setObjectName("link")
        self.adv_toggle.setFlat(True); self.adv_toggle.setAutoDefault(False)
        self.adv_toggle.clicked.connect(self._toggle_adv)
        c1.layout().addWidget(self.adv_toggle, 0, Qt.AlignLeft)
        self.adv = QWidget(); af = QFormLayout(self.adv); af.setContentsMargins(0, 0, 0, 0); af.setHorizontalSpacing(14)
        self.sphere = QSpinBox(); self.sphere.setRange(0, 2000); self.sphere.setSingleStep(64)
        self.sphere.setSpecialValueText("off"); self.sphere.setToolTip("For sound power, DI and the balloon")
        self.losses = QCheckBox("Air friction and heat loss at the walls")
        self.real_cones = QComboBox()
        for text, key in (("Automatic", "auto"), ("Real shape (cap, cone, surround)", "real"),
                          ("Flat disc", "flat")):
            self.real_cones.addItem(text, key)
        self.real_cones.setToolTip("Automatic: real shape where it changes the answer")
        self.snaps = QLineEdit(); self.snaps.setPlaceholderText("automatic (8 across the 3D FEM range)")
        self.snaps.setToolTip("Hz, comma separated")
        from speakersim.fem.exterior import EXTERIORS
        self.ext = QComboBox()
        self.ext.addItem("Automatic (exact boundary)", "auto")
        for k in ("dtn", "sphere", "pml"):
            self.ext.addItem(EXTERIORS[k], k)
        self.ext.setToolTip("How the 3D model handles sound leaving it")
        self.modes_cb = QCheckBox("Find the box's resonances")
        self.modes_cb.setToolTip("Eigenmodes from the 3D model, shown in Analysis")
        self.air = QDoubleSpinBox(); self.air.setKeyboardTracking(False)
        self.air.setSpecialValueText("Automatic")
        self.air.setToolTip("Air between the cabinet and the edge of the 3D model")
        self.air_note = _label("", "dim")
        af.addRow("Outside air", self.ext)
        af.addRow("Air around the cabinet", self.air)
        af.addRow("", self.air_note)
        af.addRow("Full-sphere points", self.sphere)
        af.addRow("3D field at", self.snaps)
        af.addRow("", self.losses)
        af.addRow("Cone drivers", self.real_cones)
        af.addRow("", self.modes_cb)
        self.adv.setVisible(False)
        c1.layout().addWidget(self.adv)
        c1.layout().addStretch(1)
        grid.addWidget(c1, 0, 0)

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
        grid.setColumnStretch(0, 1); grid.setColumnStretch(1, 1)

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
        # ---- results: finished runs live in the Analysis workspace (show, compare, rename, delete)
        self.c_runs = self._card("Results")
        self.runs_note = _label("No runs yet: press Run simulation above.", "dim")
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
        for w in (self.f_min, self.cut, self.f_max):
            w.valueChanged.connect(self._edited)
        self._extent = {}
        _apply_learned_rates()
        self.solver.currentIndexChanged.connect(self._edited)
        self.modes_cb.toggled.connect(self._edited)
        self.ext.currentIndexChanged.connect(self._edited)
        self.air.valueChanged.connect(self._edited)
        self.ppo.valueChanged.connect(self._edited)
        self.quality.currentIndexChanged.connect(self._edited)
        self.sphere.valueChanged.connect(self._edited)
        self.losses.toggled.connect(self._edited)
        self.real_cones.currentIndexChanged.connect(self._edited)
        self.snaps.editingFinished.connect(self._edited)
        self._set_running(False)
        from .explain import tag
        self.setProperty("eli5", "panel:simulate")
        for w, k in ((self.f_min, "sweep:range"), (self.f_max, "sweep:range"), (self.cut, "sweep:fem_fmax"),
                     (self.ppo, "sweep:density"), (self.quality, "mesh:quality"), (self.b_reset, "sim:reset"),
                     (self.b_full, "sim:reset"), (self.sphere, "sweep:sphere"), (self.losses, "sweep:losses"),
                     (self.real_cones, "mesh:real_cones"),
                     (self.snaps, "sim:snaps"), (c2, "sim:estimate"), (self.b_run, "act:run"),
                     (self.b_cancel, "act:cancel"), (self.b_sweep, "sweep:param"), (self.bar, "sim:progress"),
                     (self.p_stage, "sim:progress"), (self.p_time, "sim:progress"), (self.b_design, "setup:preflight"),
                     (self.ready, "setup:preflight"), (self.solver, "panel:solvers"),
                     (self.plan_note, "panel:solvers"), (self.cut_label, "sweep:fem_fmax"),
                     (self.modes_cb, "eng:modes"), (self.ext, "eng:exterior"), (self.air, "eng:exterior"),
                     (self.air_note, "eng:exterior")):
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
        if doc is not self.doc and not self._running:
            # another project: the last run's status line and solver messages belonged to the old one
            self.console.clear()
            self.p_stage.setText("")
            self.p_time.setText("")
            self.bar.setValue(0)
            self.bar.setVisible(False)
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
        self._limit_solvers(_eng.has_device(p))
        self.solver.setCurrentIndex(max(self.solver.findData(preset), 0))
        self.f_min.setValue(s.f_min)
        self.f_max.setValue(s.f_max)
        self._last_fmin = float(s.f_min)
        self._last_cut = cut or getattr(self, "_last_cut", 0.0) or _eng.plan(p)["fem"]["top"] or 250.0
        self.cut.setValue(self._last_cut)
        self.ext.setCurrentIndex(max(self.ext.findData(getattr(s, "exterior", "auto") or "auto"), 0))
        from .units import LENGTH, to_display
        u = p.units if p.units in LENGTH else "mm"
        self.air.setDecimals(1 if u == "in" else 0 if u == "mm" else 2)
        self.air.setSingleStep(0.5 if u == "in" else 10 if u == "mm" else 1 if u == "cm" else 0.01)
        self.air.setRange(0.0, to_display(1.5, u))
        self.air.setSuffix(" " + LENGTH[u][1])
        self.air.setValue(to_display(float(getattr(s, "air_clearance", 0.0) or 0.0), u))
        self.modes_cb.setChecked(bool(st["modes"]["on"]))
        self._sync_solver_ui()
        self.ppo.setValue(int(s.points_per_octave))
        q = min(est.QUALITY, key=lambda k: abs(est.QUALITY[k] - m.elements_per_wavelength))
        self.quality.setCurrentText(q)
        self.sphere.setValue(int(s.sphere_points))
        self.losses.setChecked(bool(s.boundary_losses))
        self.real_cones.setCurrentIndex(max(0, self.real_cones.findData(getattr(m, "cone_model", "auto"))))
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
        from speakersim.project.engines import has_device
        if has_device(p) and preset not in ("fdtd", "all3d"):   # (greyed out; e.g. a waveguide added later)
            preset = "fdtd"
            self.solver.blockSignals(True)
            self.solver.setCurrentIndex(max(self.solver.findData(preset), 0))
            self.solver.blockSignals(False)
        # the fast solver must start above the start (at or above the stop, everything simply runs in 3D). The
        # transient solver may also take the whole sweep: a 3D FEM limit at Start means no 3D FEM band at all
        lo = s.f_min * 1.25
        v = self.cut.value()
        at_start = self._last_cut <= getattr(self, "_last_fmin", s.f_min) * (1 + 1e-6)   # was transient only
        new = None
        if preset == "fdtd" and at_start and self.sender() is not self.cut:
            new = s.f_min                       # Start moved (or the solver changed): stay transient only
        elif preset not in ("all3d", "instant") and v < lo:
            # transient: stepping or typing down below Start + 25 % goes to Start (no 3D FEM); up from Start, to it
            new = s.f_min if preset == "fdtd" and (v <= s.f_min or v < self._last_cut) else lo
        if new is not None and abs(new - v) > 1e-9:
            self.cut.blockSignals(True)
            self.cut.setValue(new)
            self.cut.blockSignals(False)
        self._last_fmin = s.f_min
        self._last_cut = float(self.cut.value())
        s.fem_fmax = 0.0 if preset == "all3d" else self._last_cut
        s.exterior = self.ext.currentData() or "auto"
        from .units import LENGTH, from_display
        u = p.units if p.units in LENGTH else "mm"
        s.air_clearance = float(from_display(self.air.value(), u)) if self.air.value() > 0 else 0.0
        eng = dict(getattr(s, "engines", None) or {})
        eng["preset"] = preset
        eng.pop("line", None); eng.pop("bem", None)
        md = dict(eng.get("modes") or {})
        md.update(on=bool(self.modes_cb.isChecked()))
        md.setdefault("count", 12)
        eng["modes"] = md
        s.engines = eng
        self._sync_solver_ui()
        s.points_per_octave = int(self.ppo.value())
        m.elements_per_wavelength = est.QUALITY[self.quality.currentText()]
        s.sphere_points = int(self.sphere.value())
        s.boundary_losses = bool(self.losses.isChecked())
        m.cone_model = self.real_cones.currentData() or "auto"
        try:
            s.snap_freqs = [float(x) for x in self.snaps.text().replace(";", ",").split(",") if x.strip()]
        except ValueError:
            pass
        self._sync_mesh()
        self.changed.emit("sweep")
        self._update_estimate()
        self._debounce.start()

    def _limit_solvers(self, device: bool):
        """A waveguide, horn, phase plug or slotted cover is only seen by the 3D and transient solvers: the faster
        choices are greyed out (with the reason) instead of silently running the transient solver."""
        from PySide6.QtGui import QStandardItemModel
        m = self.solver.model()
        if not isinstance(m, QStandardItemModel):
            return
        for i in range(self.solver.count()):
            it = m.item(i)
            ok = not device or self.solver.itemData(i) in ("fdtd", "all3d")
            it.setEnabled(ok)
            it.setToolTip("" if ok else "Not with a waveguide, horn or phase plug fitted: this solver can't see it")

    def _sync_solver_ui(self):
        pre = self.solver.currentData()
        no_cut = pre in ("all3d", "instant")
        self.cut.setEnabled(not no_cut and not self._running)
        self.cut_label.setEnabled(not no_cut)

    def _air_text(self):
        """What the air-ball setting means here: the automatic clearance and the resulting ball size."""
        from speakersim.fem.exterior import margins
        from speakersim.project.engines import exterior
        from speakersim.project.pipeline import fem_top
        from .units import fmt_len
        p = self.doc.project
        ext = exterior(p)
        auto = margins(ext, est.cell_size(fem_top(p), p.mesh.elements_per_wavelength))[0]
        own = float(getattr(p.sweep, "air_clearance", 0.0) or 0.0)
        txt = f"Automatic here: {fmt_len(auto, p.units)}"
        size = self._extent.get(self._geo_key())
        if size is None and p.enclosure.kind == "wizard" and p.enclosure.params:
            try:
                from speakersim.geometry import wizard as _wz
                size = _wz.frame(p.enclosure.params)["outer"]
            except Exception:  # noqa: BLE001
                size = None
        if size is not None:
            R = 0.5 * float(np.linalg.norm(size)) + (own or auto)
            from .units import LENGTH
            sc, lab, _d = LENGTH.get(p.units, LENGTH["mm"])
            d = 2 * R / sc
            across = {"m": f"{d:.2f} m", "mm": f"{d / 10:.0f} cm"}.get(lab, f"{d:.0f} {lab}")
            txt += f" · air ball about {across} across"
        if ext == "dtn":
            txt += ". With the exact boundary a bigger ball only adds time; the result stays the same."
        elif ext == "sphere":
            txt += ". With the absorbing sphere a bigger ball is more accurate (and slower)."
        else:
            txt += ". The PML layer is added outside it."
        return txt

    def _solver_text(self, eng):
        """The chosen configuration: speed, what it does, and which solver covers which frequencies here."""
        t = theme.current()
        k = self.solver.currentData() or "fast"
        if eng.get("device_forced"):              # a phase plug: the transient solver has to see it
            k = "fdtd"
        name, speed, uses, desc = SOLVERS[k]
        level = SOLVER_ORDER.index(k) + 1                 # 1 = slowest ... 6 = fastest
        dots = (f"<span style='color:{theme.BRAND_RED}'>{'●' * level}</span>"
                f"<span style='color:{t.border}'>{'●' * (len(SOLVER_ORDER) - level)}</span>")
        head = (f"<span style='font-family:{theme.SERIF}; font-size:14pt'>{name}</span> &nbsp; "
                f"<span style='font-size:11pt'>{dots}</span> &nbsp; <span style='color:{t.text_dim}'>"
                f"{'slower' if level < 4 else 'faster'} · {uses}</span>")
        lines = self._plan_text(eng).replace("<br>", "<br>• ")
        if eng.get("device_forced"):
            from speakersim.project.engines import device_names
            lines += (f"<br>• {device_names(self.doc.project) or 'a loading device'} fitted, so the transient "
                      "solver runs above the 3D FEM range (the other solvers would not see it)")
        note = (eng.get("fdtd") or {}).get("gap_note")
        if note:
            lines += f"<br>• {note}"
        return (f"{head}<br><span style='color:{t.text}'>{desc}</span><br>"
                f"<span style='color:{t.text_dim}'>• {lines}</span>")

    def _plan_text(self, eng):
        """One plain line per frequency band: which solver covers it."""
        from .units import fmt_hz as hz
        p = self.doc.project
        s = p.sweep
        if eng.get("transient_only"):
            fd = eng.get("fdtd") or {}
            from .units import fmt_len
            where = "on the GPU" if fd.get("gpu") else "on the CPU (no usable GPU: much slower)"
            rows = [f"{hz(s.f_min)} – {hz(s.f_max)}: the transient solver {where}, the whole cabinet on "
                    f"{fmt_len(fd.get('h', 0.0), p.units)} cubes; no 3D FEM band (the 3D FEM limit is at Start)"]
            win = float(fd.get("window") or 0.015)
            if s.f_min < 1.0 / win:
                rows.append(f"Below about {hz(1.0 / win)} the transient solver smooths the bass; raise the 3D FEM "
                            "limit to solve it exactly.")
            return "<br>".join(rows)
        if eng.get("no_fem"):
            return (f"{hz(s.f_min)} – {hz(s.f_max)}: the 1D box & line model inside the box (ports, lines, standing "
                    f"waves) and each cone as a piston on its baffle")
        if not eng["hybrid"]:
            extra = (" (the 3D FEM limit is above Stop, so the faster solver is not needed)"
                     if self.solver.currentData() != "all3d" and eng["cut"] > 0 else "")
            return f"{hz(s.f_min)} – {hz(s.f_max)}: the full 3D FEM simulation{extra}."
        cut = eng["cut"]
        rows = [f"{hz(s.f_min)} – {hz(cut)}: the full 3D FEM simulation"]
        fd = eng.get("fdtd") or {}
        if fd.get("on"):
            from .units import fmt_len
            where = "on the GPU" if fd.get("gpu") else "on the CPU (no usable GPU: much slower)"
            rows.append(f"{hz(cut)} – {hz(s.f_max)}: the transient solver {where}, the whole cabinet on "
                        f"{fmt_len(fd['h'], p.units)} cubes (box resonances, ports and diffraction included)")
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
            out.append("The 1D box model always runs above the 3D FEM range for this design (the driver is inside "
                       "the box).")
        if not bm["available"] and self.solver.currentData() == "detail":
            out.append(f"No BEM radiation: {bm['reason']}.")
        if self.modes_cb.isChecked():
            out.append(f"Box resonances up to {hz(eng['modes']['fmax'])}.")
        return "<br>".join(rows + out)

    def _plan(self):
        from speakersim.drivers import DriverLibrary
        from speakersim.project import engines
        self._lib = self._lib or DriverLibrary()
        engines.set_outside(self.doc.project, self._outside.get(self._geo_key()))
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
        return json.dumps([geo, round(fem_top(p), 1), p.mesh.elements_per_wavelength, p.sweep.order, exterior(p),
                           round(float(getattr(p.sweep, "air_clearance", 0.0) or 0.0), 4)],
                          sort_keys=True, default=str)

    def _measure(self):
        if self.doc is None or self._running or not self.isVisible():
            return
        key = self._mesh_key()
        if key in self._ndofs:
            self._update_estimate()
            return
        # a huge 3D FEM range: don't build millions of cells just to count them; extrapolate from the last measured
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
        self._parts[key] = getattr(self.sender(), "sizes", None)
        out = getattr(self.sender(), "outside", None)
        if out is not None:
            self._outside[repr(json.loads(key)[0])] = out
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
        self.plan_note.setText(self._solver_text(eng))
        self.air_note.setText(self._air_text())
        fd = eng.get("fdtd") or {}
        lim = float(getattr(s, "fem_fmax", 0) or 0)
        # the 3D run goes a little past the 3D FEM limit, so the two methods overlap there and are blended
        blend = (", past the 3D FEM limit so the methods overlap and blend"
                 if pl["hybrid"] and lim and pl["fem_top"] > 1.01 * lim else "")
        if eng.get("transient_only"):
            self.e_freqs.setText(f"<b>{pl['n']}</b>, all from the transient solver (3D, the whole cabinet)"
                                 + (f"; the piston above {fd['top'] / 1000:.3g} kHz" if fd.get("piston_above") else ""))
        elif eng.get("no_fem"):
            self.e_freqs.setText(f"<b>{pl['n']}</b>, all from the 1D network and the baffled piston (no 3D)")
        elif pl["hybrid"] and fd.get("on"):
            self.e_freqs.setText(f"<b>{pl['n']}</b> in total: <b>{pl['n_fem']}</b> in 3D (up to "
                                 f"{fmt_hz(pl['fem_top'])}{blend}), {pl['n_analytic']} from the transient solver"
                                 + (f" and the piston above {fd['top'] / 1000:.3g} kHz" if fd.get("piston_above") else ""))
        elif pl["hybrid"]:
            above = []
            if eng["line"]["available"] and eng["line"]["on"]:
                above.append("1D box model")
            if eng["bem"]["available"] and eng["bem"]["on"]:
                above.append(f"BEM to {fmt_hz(eng['bem']['fmax'])}")
            above.append("baffled piston")
            self.e_freqs.setText(f"<b>{pl['n']}</b> in total: <b>{pl['n_fem']}</b> in 3D (up to "
                                 f"{fmt_hz(pl['fem_top'])}{blend}), {pl['n_analytic']} above it ({', '.join(above)})")
        else:
            self.e_freqs.setText(f"<b>{pl['n']}</b>, all in 3D (up to {fmt_hz(pl['fem_top'])})")
        if eng.get("transient_only"):    # no FEM mesh: the transient solver's cubes and its own estimate
            from .units import fmt_len
            fe = fd.get("estimate") or {}
            self._mem_need = None
            self.e_mesh.setText(f"no FEM mesh · <b>{fe.get('cells', 0) / 1e6:.3g} million</b> cubes of "
                                f"{fmt_len(fd.get('h', 0.0), p.units)}" if fe else "no FEM mesh · transient cubes")
            if fe:
                e = float(fe["seconds"])
                self._est_total, self._est_after = e, 1.0
                where = "" if fd.get("gpu") else " <span style='color:%s'>(on the CPU)</span>" % t.warn
                self.e_time.setText(f"<b>about {est.fmt_duration(e)}</b>{where}")
                mem = float(fe.get("memory_gb") or 0.0)
                self.e_mem.setText(f"about {mem:.1f} GB" + (" on the GPU" if fd.get("gpu") else "")
                                   if mem >= 1 else "under 1 GB")
                lab, lvl = est.complexity(e)
                self.e_cplx.setText(f'<span style="color:{ {"ok": t.ok, "warn": t.warn, "error": t.error}[lvl]}">●'
                                    f'</span> {lab}')
            else:
                self._est_total = self._est_after = None
                for w in (self.e_time, self.e_mem, self.e_cplx):
                    w.setText("—")
            self.e_note.setText("Transient only: no 3D FEM band. The estimate is for this computer's transient "
                                "solver speed.")
            self._update_ready()
            return
        if eng.get("no_fem"):            # nothing to mesh or wait for
            self._est_total, self._mem_need, self._est_after = 5.0, None, None
            self.e_mesh.setText("none (no 3D)")
            self.e_time.setText("<b>a few seconds</b>")
            self.e_mem.setText("under 1 GB")
            self.e_cplx.setText(f'<span style="color:{t.ok}">●</span> {est.complexity(5.0)[0]}')
            self.e_note.setText("")
            self._update_ready()
            return
        h = est.cell_size(pl["fem_top"], p.mesh.elements_per_wavelength)
        # solver resolution in mm whatever the display units (as the transient solver's cubes), with the number that
        # says whether it is fine enough: elements per wavelength at the 3D FEM's top frequency
        cells = (f"elements up to {h * 1000:.0f} mm ({p.mesh.elements_per_wavelength:g} per wavelength at "
                 f"{fmt_hz(pl['fem_top'])})")
        got = self._ndofs.get(self._mesh_key()) if self.doc else None
        if isinstance(got, int):
            nd = got
            sizes = self._parts.get(self._mesh_key())
            sym = ""
            if sizes and max(sizes) < 0.9 * nd:
                sym = (" · symmetric, so the solver needs only " + {2: "two sets of ", 4: "four sets of "}.get(len(sizes), "")
                       + f"{round(max(sizes), -2):,.0f}")
            self.e_mesh.setText(f"<b>{nd:,}</b> unknowns{sym} · {cells}")
        elif isinstance(got, tuple) and got[0] == "approx":
            nd = got[1]
            self.e_mesh.setText(f"about <b>{nd:,}</b> unknowns (estimated: too big to mesh just to count) · "
                                f"{cells}")
        elif isinstance(got, tuple):
            nd = None
            self.e_mesh.setText(f'<span style="color:{t.warn}">Can\'t build the mesh yet: {got[1]}</span>')
        else:
            nd = None
            self.e_mesh.setText(f"measuring… · {cells}")
        sizes = self._parts.get(self._mesh_key()) if isinstance(got, int) else None
        if nd:
            from .panels.preferences import solver_choice
            backend = solver_choice()
            speed = machine_speed(backend)
            extra = 0.0
            if pl["hybrid"] and eng["bem"]["available"] and eng["bem"]["on"]:
                fb = [f for f in pl["freqs"] if pl["fem_top"] / 1.12 <= f <= eng["bem"]["fmax"] * 1.12]
                extra += est.bem_seconds(fb, eng["bem"]["area"], box=eng["bem"]["box"])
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
                                    lowrank=121 if eng["fem"]["exterior"] == "dtn" else 0, extra=extra, sizes=sizes)
            self._est_total = e
            self._est_after = extra / max(e, 1e-6) if pl["hybrid"] else 0.0    # share of the run above the 3D FEM range
            d = est.fmt_duration(e)
            if d[0].isdigit():
                self.e_time.setText(f"<b>about {d}</b> <span style='color:{t.text_dim}'>"
                                    f"(likely {est.fmt_range(lo, hi)})</span>")
            else:                           # far too big: no false precision
                self.e_time.setText(f'<b style="color:{t.error}">{d}</b> <span style="color:{t.text_dim}">'
                                    "(lower the 3D FEM limit or choose a faster solver)</span>")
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
            self._est_total = self._est_after = None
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
            host = need   # RAM the solver needs: the CPU solver holds the factorisation in RAM
            if solver_choice() == "gpu":
                from speakersim.fem import gpu
                card = float(gpu.status().get("memory_gb") or 0.0)
                if card:   # the GPU solver keeps a copy in RAM too, and about twice the factor when it overflows the card
                    fac = 0.5 * need   # its ordering fills in less than SuperLU's (529k unknowns: 10 GB vs ~25 GB)
                    host = gpu.host_need_normal(fac) if fac <= 0.85 * card else gpu.host_need_hybrid(fac, 0.4 * fac)
            if ram_total and host > 1.6 * ram_total:
                errors.append(f"Too big for this computer: this simulation needs roughly {host:.0f} GB of RAM and "
                              f"this PC has {ram_total:.0f} GB" + (f" (plus {card:.0f} GB on the graphics card, which "
                                                                   "doesn't replace RAM)" if card else "")
                              + ". Lower the 3D FEM limit (the chosen solver covers the higher frequencies) "
                                "or choose a coarser 3D FEM mesh.")
            elif ram_free and host > ram_free:
                need = host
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
        for w in (self.f_min, self.ppo, self.quality, self.b_reset, self.b_full, self.sphere, self.losses, self.snaps,
                  self.air, self.real_cones):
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
        """The latest run and a way into Analysis, where every run is shown, compared, renamed and deleted."""
        while self.runs_box.count():
            it = self.runs_box.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide(); w.deleteLater()   # may be the button being clicked: delete after its event
            elif it.layout() is not None:
                lay = it.layout()
                while lay.count():
                    sub = lay.takeAt(0).widget()
                    if sub is not None:
                        sub.hide(); sub.deleteLater()
        runs = list(self.doc.project.runs) if self.doc else []
        n = len(runs)
        self.runs_note.setText(
            (f"{n} finished run{'s' if n != 1 else ''}. Open them in the Analysis tab to see the graphs, compare "
             "runs, rename or delete them.") if runs else "No runs yet: press Run simulation above.")
        if not runs:
            return
        t = theme.current()
        r = runs[-1]
        tm = r.timings or {}
        row = QHBoxLayout(); row.setSpacing(8)
        info = _label(f"<b>Latest: {r.name}</b><br><span style='color:{t.text_dim}'>{r.created[:16].replace('T', ' ')}"
                      f" · {tm.get('ndofs', 0):,} unknowns · {est.fmt_duration(tm.get('wall_s', 0) or 0)}"
                      f" · {str(tm.get('backend', 'cpu')).upper()}</span>")
        info.setTextFormat(Qt.RichText)
        row.addWidget(info, 1)
        b = QPushButton("Open in Analysis ▸"); b.setAutoDefault(False); b.setObjectName("primary")
        b.clicked.connect(lambda _=False, rid=r.id: self.analyzeRequested.emit(rid))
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

    def run_failed(self, msg, level="ERROR"):
        self.console_line(level, msg)
        self._clock.stop()
        self.p_stage.setText(msg)
        self.p_time.setText("")
        self.bar.setValue(0)
        self._set_running(False)
