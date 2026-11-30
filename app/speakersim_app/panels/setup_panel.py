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
        top.addWidget(self.badge); top.addWidget(t, 1)
        v.addLayout(top)
        self.body = QLabel(""); self.body.setWordWrap(True); self.body.setTextFormat(Qt.RichText)
        self.body.setObjectName("dim")
        v.addWidget(self.body)
        self.buttons = QGridLayout(); self.buttons.setSpacing(6)
        v.addLayout(self.buttons)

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
        n = self.buttons.count()
        self.buttons.addWidget(b, n // 2 if row is None else row, n % 2 if col is None else col)
        return b


class SetupPanel(QScrollArea):
    action = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        t = theme.current()
        host = QWidget()
        host.setStyleSheet(f"QFrame#setupcard {{ background: {t.raised}; border: 1px solid {t.border}; "
                           f"border-radius: 8px; }}")
        v = QVBoxLayout(host)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(10)
        A = lambda key: (lambda: self.action.emit(key))  # noqa: E731
        self.c_enc = _Card(1, "Enclosure")
        self.b_orient = self.c_enc.add_button("Units & orientation…", A("orient"))
        self.b_newenc = self.c_enc.add_button("Design wizard…", A("wizard"))
        self.b_import = self.c_enc.add_button("Import CAD…", A("import"))
        self.c_drv = _Card(2, "Drivers")
        self.c_drv.add_button("Add driver", A("add_driver"), tip="Pick a model, then click the panel it mounts on. "
                              "Clicking inside an existing cut-out centres the driver on it.")
        self.c_drv.add_button("Driver library…", A("library"))
        self.c_axis = _Card(3, "Listening axis (on-axis)")
        self.c_axis.add_button("From a driver", A("axis_driver"), tip="On-axis = the chosen driver's axis, "
                               "referenced to its centre")
        self.c_axis.add_button("Pick a panel", A("axis_pick"), tip="On-axis = perpendicular to the clicked panel, "
                               "referenced to the click point")
        self.c_axis.add_button("Edit…", A("axis_edit"))
        self.c_probe = _Card(4, "Ports & probes")
        self.c_probe.add_button("Mark a port opening", A("port_probe"), tip="Click the rim of a port or line mouth: "
                                "SpeakerSim measures air speed and port output inside the duct")
        self.c_probe.add_button("Interior probe", A("point_probe"), tip="Click an inside wall: records the pressure "
                                "5 cm into the air")
        self.c_sim = _Card(5, "Simulation settings")
        self.c_sim.add_button("Frequency range…", A("edit_sweep"))
        self.c_sim.add_button("Mesh quality…", A("edit_mesh"))
        self.c_sim.add_button("Preview mesh", A("preview_mesh"), tip="Build the mesh and show it, with its size")
        self.c_pre = _Card(6, "Preflight")
        self.b_run = self.c_pre.add_button("Run simulation", A("run"), primary=True, row=0, col=0)
        for c in (self.c_enc, self.c_drv, self.c_axis, self.c_probe, self.c_sim, self.c_pre):
            v.addWidget(c)
        v.addStretch(1)
        self.setWidget(host)
        self._lib = DriverLibrary()

    def refresh(self, doc, running=False):
        t = theme.current()
        p = doc.project
        self._lib = DriverLibrary()
        items = preflight.checks(p, self._lib)
        enc = p.enclosure
        has_enc = not (enc.kind == "wizard" and not enc.params)
        imported = enc.kind in ("step", "stl")
        self.b_orient.setVisible(imported)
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
            self.c_drv.set_state("ok", f"{len(p.drivers)} placed: {names}. Select one in the project tree to "
                                       "move or change it.")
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
        txt = f"{n_port} port probe(s), {n_pt} interior probe(s)"
        if auto:
            txt += " (added automatically by the wizard)"
        self.c_probe.set_state(state, txt + ("." if n_port or not imported else
                                             ". Mark each port or line mouth to get air speed and port output."))
        s, m = p.sweep, p.mesh
        self.c_sim.set_state("ok" if m.f_max >= s.f_max * 0.999 else "warn",
                             f"{s.f_min:g}–{s.f_max:g} Hz, {s.points_per_octave}/octave · mesh up to {m.f_max:.0f} Hz")
        sym = {"ok": (t.ok, "✓"), "warn": (t.warn, "!"), "error": (t.error, "✖")}
        issues = [x for x in items if x[0] != "ok"]
        if not issues:
            self.c_pre.set_state("ok", "Everything is ready.")
        else:
            worst = "error" if preflight.blocking(items) else "warn"
            self.c_pre.set_state(worst, "<br>".join(f'<span style="color:{sym[l][0]}">{sym[l][1]}</span> {msg}'
                                                    for l, msg, _ in issues))
        self.b_run.setEnabled(not preflight.blocking(items) and not running)
