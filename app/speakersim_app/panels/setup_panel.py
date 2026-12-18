"""Setup checklist: guides any project (imported or wizard-made) to a valid simulation.

Steps: Enclosure → Drivers → Listening axis → Ports & probes → Simulation → Preflight.
Each card shows its status and the actions that complete it; actions are emitted as
ids and handled by the main window (most use picking in the main 3D view).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from speakersim.drivers import DriverLibrary
from speakersim.project import preflight

from .. import theme


class _Card(QFrame):
    def __init__(self, n, title):
        super().__init__()
        self.setObjectName("setupcard")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        top = QHBoxLayout()
        self.badge = QLabel(str(n)); self.badge.setFixedSize(24, 24); self.badge.setAlignment(Qt.AlignCenter)
        t = QLabel(title); f = t.font(); f.setBold(True); f.setPointSizeF(10.5); t.setFont(f)
        self.title = t
        t.setWordWrap(True)  # long titles wrap instead of forcing the dock wider (Windows fonts are wider)
        top.addWidget(self.badge); top.addWidget(t, 1)
        v.addLayout(top)
        self.body = QLabel(""); self.body.setWordWrap(True); self.body.setTextFormat(Qt.RichText)
        self.body.setObjectName("dim")
        v.addWidget(self.body)
        self.buttons = QGridLayout(); self.buttons.setSpacing(6)
        v.addLayout(self.buttons)
        self._btns = []      # (button, full_width) in order; laid out 2 per row when they fit, else 1
        self._cols = 2

    def set_state(self, state, text):
        t = theme.current()
        col = {"ok": t.ok, "warn": t.warn, "error": t.accent, "todo": t.text_dim}[state]
        mark = {"ok": "✓", "warn": "!", "error": "•", "todo": "•"}[state]
        self.badge.setText(mark)
        self.badge.setStyleSheet(f"border-radius: 12px; background: {col}; color: #000; font-weight: 700;")
        self.body.setText(text)

    def add_button(self, text, cb, primary=False, row=None, col=None, tip=""):
        b = QPushButton(text)
        b.setAutoDefault(False)
        if primary:
            b.setObjectName("primary")
        if tip:
            b.setToolTip(tip)
        b.clicked.connect(cb)
        self.add_widget_button(b, full=primary)
        return b

    def add_widget_button(self, b, full=False):
        """Add a ready-made button; the card reflows its buttons to its width (never cut off)."""
        from PySide6.QtWidgets import QSizePolicy
        b.setMinimumWidth(1)   # the card decides the columns from the text widths, so the grid may shrink freely
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._btns.append((b, full))
        self._relayout()

    def _fits_two(self, width):
        m = self.contentsMargins()
        lay = self.layout().contentsMargins()
        avail = width - m.left() - m.right() - lay.left() - lay.right()
        widest = max((b.sizeHint().width() for b, full in self._btns if not full), default=0)
        return 2 * widest + self.buttons.horizontalSpacing() <= avail

    def _relayout(self):
        while self.buttons.count():
            self.buttons.takeAt(0)
        r = c = 0
        for b, full in self._btns:
            if full or self._cols == 1:
                if c:
                    r, c = r + 1, 0
                self.buttons.addWidget(b, r, 0, 1, self._cols)
                r += 1
            else:
                self.buttons.addWidget(b, r, c)
                c += 1
                if c == self._cols:
                    r, c = r + 1, 0

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cols = 2 if self._fits_two(e.size().width()) else 1
        if cols != self._cols:
            self._cols = cols
            self._relayout()


PRESETS = [("free", "Free space", "No boundaries (anechoic, 4π)"),
           ("floor", "On the floor", "Floor reflection (2π)"),
           ("floor_back", "Floor + wall", "Floor and the wall behind (π)"),
           ("corner", "Corner", "Floor + back wall + side wall (π/2)")]


class SetupPanel(QScrollArea):
    action = Signal(str)
    placementChanged = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # cards reflow to the width instead
        t = theme.current()
        host = QWidget()
        host.setStyleSheet(f"QFrame#setupcard {{ background: {t.raised}; border: 1px solid {t.border}; "
                           f"border-radius: 8px; }}")
        v = QVBoxLayout(host)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(10)
        A = lambda key: (lambda: self.action.emit(key))  # noqa: E731
        self.c_enc = _Card(1, "Enclosure")
        self.b_orient = self.c_enc.add_button("Units && orientation…", A("orient"))
        self.b_newenc = self.c_enc.add_button("Design wizard…", A("wizard"))
        self.b_import = self.c_enc.add_button("Import CAD…", A("import"))
        self.c_drv = _Card(2, "Drivers")
        self.b_adddrv = self.c_drv.add_button("Add driver", A("add_driver"), tip="Pick a model, then click a panel")
        self.c_drv.add_button("Driver library…", A("library"))
        self.c_axis = _Card(3, "Listening axis (on-axis)")
        self.c_axis.add_button("From a driver", A("axis_driver"), tip="Use a driver's axis")
        self.c_axis.add_button("Pick a panel", A("axis_pick"), tip="Click a panel to face")
        self.c_axis.add_button("Edit…", A("axis_edit"))
        self.c_probe = _Card(4, "Ports & probes")
        self.c_probe.add_button("Mark a port opening", A("port_probe"), tip="Click a port opening")
        self.c_probe.add_button("Interior probe", A("point_probe"), tip="Click an inside wall")
        self.b_line = self.c_probe.add_button("Trace a line…", A("line_probe"), tip="Pressure along a channel")
        self.c_place = _Card(5, "Placement (room boundaries)")
        from PySide6.QtWidgets import QButtonGroup, QComboBox, QDoubleSpinBox, QFormLayout
        self.place_group = QButtonGroup(self)
        for i, (key, txt, tip) in enumerate(PRESETS):
            b = QPushButton(txt); b.setCheckable(True); b.setAutoDefault(False); b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self._place(preset=k))
            self.place_group.addButton(b)
            self.c_place.add_widget_button(b)
            setattr(self, f"b_place_{key}", b)
        pf = QFormLayout(); pf.setHorizontalSpacing(10)
        self.sp_floor, self.sp_back, self.sp_side = QDoubleSpinBox(), QDoubleSpinBox(), QDoubleSpinBox()
        for sp, key in ((self.sp_floor, "floor"), (self.sp_back, "back"), (self.sp_side, "side")):
            sp.setDecimals(1); sp.setKeyboardTracking(False)
            sp.valueChanged.connect(lambda v, k=key: self._place(**{k: v * self._ls}))
        self.side_dir = QComboBox(); self.side_dir.addItems(["left", "right"])
        self.side_dir.currentTextChanged.connect(lambda t: self._place(side_dir=t))
        self.lab_floor, self.lab_back, self.lab_side = QLabel("Gap to floor"), QLabel("Gap to back wall"), QLabel("Gap to side wall")
        pf.addRow(self.lab_floor, self.sp_floor)
        pf.addRow(self.lab_back, self.sp_back)
        pf.addRow(self.lab_side, self.sp_side)
        pf.addRow(QLabel("Side wall on the"), self.side_dir)
        self.c_place.layout().addLayout(pf)
        self.c_pre = _Card(6, "Ready to simulate?")
        # the next step follows the workspaces: Design -> Crossover -> Simulate (set per design in refresh())
        self._next_keys = ["simulate", "crossover"]
        self.b_run = self.c_pre.add_button("Next: Simulation ▸", lambda: self.action.emit(self._next_keys[0]),
                                           primary=True)
        self.b_alt = self.c_pre.add_button("Crossover ▸", lambda: self.action.emit(self._next_keys[1]))
        from ..explain import tag
        for c, k in ((self.c_enc, "setup:enclosure"), (self.c_drv, "setup:drivers"), (self.c_axis, "setup:axis"),
                     (self.c_probe, "setup:probes"), (self.c_place, "setup:placement"),
                     (self.c_pre, "setup:preflight")):
            tag(c, k)
        for key, *_ in PRESETS:
            tag(getattr(self, f"b_place_{key}"), f"place:{key}")
        # every button gets a topic, so its tooltip says something useful and F1 explains it
        for lay, keys in ((self.c_enc.buttons, None), (self.c_drv.buttons, ["act:add_driver", "act:library"]),
                          (self.c_axis.buttons, ["setup:axis", "setup:axis", "setup:axis"]),
                          (self.c_probe.buttons, ["act:port_probe", "act:point_probe", "act:line_probe"]),
                          (self.c_pre.buttons, ["act:simulate", "act:crossover"])):
            if keys is None:
                continue
            for i, k in enumerate(keys):
                it = lay.itemAt(i)
                if it is not None and it.widget() is not None:
                    tag(it.widget(), k)
        for b, k in ((self.b_orient, "act:orient"), (self.b_newenc, "act:wizard"), (self.b_import, "act:import")):
            tag(b, k)
        for c in (self.c_enc, self.c_drv, self.c_axis, self.c_probe, self.c_place, self.c_pre):
            v.addWidget(c)
        v.addStretch(1)
        self.setWidget(host)
        self._lib = DriverLibrary()

    def set_line_state(self, n):
        """n points traced so far (None = not tracing): the button becomes 'Finish line'."""
        if n is None:
            self.b_line.setText("Trace a line…"); self.b_line.setObjectName("")
        else:
            self.b_line.setText(f"Finish line ({n} point{'s' if n != 1 else ''})"); self.b_line.setObjectName("primary")
        self.b_line.style().unpolish(self.b_line); self.b_line.style().polish(self.b_line)

    def _place(self, **kw):
        if getattr(self, "_loading", False) or getattr(self, "_doc", None) is None:
            return
        pl = dict(self._doc.project.sweep.placement or {})
        pl.update(kw)
        self.placementChanged.emit(pl)

    def _refresh_placement(self, p):
        from ..units import LENGTH
        self._loading = True
        s, lab, dec = LENGTH[p.units]
        self._ls = s
        pl = p.sweep.placement or {"preset": "free"}
        preset = pl.get("preset", "free")
        for key, *_ in PRESETS:
            getattr(self, f"b_place_{key}").setChecked(key == preset)
        need = {"free": (), "floor": ("floor",), "floor_back": ("floor", "back"),
                "corner": ("floor", "back", "side")}[preset]
        for key, sp, labw in (("floor", self.sp_floor, self.lab_floor), ("back", self.sp_back, self.lab_back),
                              ("side", self.sp_side, self.lab_side)):
            sp.setSuffix(f" {lab}"); sp.setRange(0, 3.0 / s); sp.setSingleStep(1 if lab == "in" else 10 if lab == "mm" else 1)
            sp.setValue(pl.get(key, 0.0) / s)
            sp.setVisible(key in need); labw.setVisible(key in need)
        self.side_dir.setCurrentText(pl.get("side_dir", "left"))
        self.side_dir.setVisible("side" in need)
        self.side_dir.parentWidget()
        txt = {k: d for k, _, d in PRESETS}[preset]
        self.c_place.set_state("ok", txt + ". Boundaries are rigid mirrors in the far field (image method); "
                                     "they apply to the next simulation run.")
        self._loading = False

    def refresh(self, doc, running=False):
        t = theme.current()
        self._doc = doc
        p = doc.project
        self._refresh_placement(p)
        self._lib = DriverLibrary()
        items = preflight.checks(p, self._lib)
        enc = p.enclosure
        has_enc = not (enc.kind == "wizard" and not enc.params)
        imported = enc.kind in ("step", "stl", "iges")
        self.b_orient.setVisible(imported)
        # imported models: drivers go on with the design wizard (its Drivers, Placement and Review steps)
        self.b_adddrv.setText("Drivers && placement…" if imported else "Add driver")
        self.b_adddrv.setToolTip("Design wizard: drivers on your model" if imported else "Pick a model, then click a panel")
        self.b_newenc.setVisible(not has_enc)
        self.b_import.setVisible(not has_enc)
        if imported:
            rot = ", ".join(f"{d:+d}° {a.upper()}" for a, d in enc.rotations) or "as exported"
            self.c_enc.set_state("ok", f"{enc.asset} · units {enc.units} · orientation {rot}")
        elif has_enc:
            self.c_enc.set_state("ok", "Created with the design wizard.")
        else:
            self.c_enc.set_state("error", "Start with the design wizard or import a CAD model.")
        if p.drivers:
            names = ", ".join(f"{d.label}" for d in p.drivers)
            self.c_drv.set_state("ok", f"{len(p.drivers)} placed: {names}. "
                                 + ("Drivers & placement opens the design wizard to change them."
                                    if imported else "Select one in the project tree to move or change it."))
        elif imported:
            self.c_drv.set_state("error", "Drivers & placement opens the design wizard: pick drivers, put them on "
                                          "your model's openings or panels, set the crossover.")
        else:
            self.c_drv.set_state("error" if has_enc else "todo", "Click a panel in the 3D view to mount each driver.")
        ref, fwd, up, src = preflight.listening_axis(p)
        if fwd is None:
            self.c_axis.set_state("todo", "Not defined. It follows the first driver once one is placed.")
        else:
            self.c_axis.set_state("ok", f"{src.capitalize()} · direction ({fwd[0]:+.2f}, {fwd[1]:+.2f}, {fwd[2]:+.2f}). "
                                        "Shown as the pink arrow. Polar and spinorama data are referenced to it.")
        probes = list(p.sweep.probes)
        auto = []
        if enc.kind == "wizard" and enc.params:
            from speakersim.geometry import wizard
            auto = wizard.default_probes(enc.params)
        n_port = sum(1 for x in probes + auto if x.get("role") == "port")
        n_pt = sum(1 for x in probes + auto if x.get("kind") == "point")
        state = "ok" if (n_port or not imported) else "warn"
        from ..units import plural
        txt = f"{plural(n_port, 'port probe')}, {plural(n_pt, 'interior probe')}"
        if auto:
            txt += " (added automatically by the wizard)"
        self.c_probe.set_state(state, txt + ("." if n_port or not imported else
                                             ". Mark each port or line mouth to get air speed and port output."))
        sym = {"ok": (t.ok, "✓"), "warn": (t.warn, "!"), "error": (t.error, "✖")}
        issues = [x for x in items if x[0] != "ok"]
        multi = len(p.drivers) > 1 or bool((p.crossover or {}).get("enabled"))
        xo_set = bool((p.crossover or {}).get("enabled") and (p.crossover or {}).get("channels"))
        if multi:
            self.c_pre.title.setText("Next: the crossover")
            self._next_keys = ["crossover", "simulate"]
            self.b_run.setText("Next: Crossover ▸")
            self.b_alt.setText("Skip to Simulate")
        else:
            self.c_pre.title.setText("Ready to simulate?")
            self._next_keys = ["simulate", "crossover"]
            self.b_run.setText("Next: Simulation ▸")
            self.b_alt.setText("Crossover ▸")
        if not issues:
            if multi:
                self.c_pre.set_state("ok", "The design is ready. Next, share the frequencies between the drivers on the "
                                           "crossover editor" + (" (a starting crossover is already set)" if xo_set else "")
                                     + ", then run the simulation on the Simulation page.")
            else:
                self.c_pre.set_state("ok", "The design is ready. Set the frequencies and run it on the Simulation page. "
                                           "A single driver needs no crossover; add a low-pass or high-pass filter on "
                                           "the crossover editor if you like.")
        else:
            worst = "error" if preflight.blocking(items) else "warn"
            self.c_pre.set_state(worst, "<br>".join(f'<span style="color:{sym[l][0]}">{sym[l][1]}</span> {msg}'
                                                    for l, msg, _ in issues))
        self.b_run.setEnabled(not preflight.blocking(items))
        self.b_alt.setEnabled(not preflight.blocking(items))
