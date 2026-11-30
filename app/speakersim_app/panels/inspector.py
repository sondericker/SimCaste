"""Properties inspector: shows and EDITS the selected project item.

Editable: drivers (label, model, position, orientation, mounting hole, delete),
mesh (quality preset, max frequency, resolution) and sweep (range, density,
sphere points, 3D snapshot frequencies). Enclosure and runs are read-only.
Emits `changed(kind)` after every committed edit.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from speakersim.drivers import DriverLibrary

from .. import theme
from ..units import LENGTH, fmt_len, fmt_vec, fmt_vol

AXES = {"+Z (front)": (0, 0, 1), "−Z (back)": (0, 0, -1), "+X (right side)": (1, 0, 0), "−X (left side)": (-1, 0, 0),
        "+Y (top)": (0, 1, 0), "−Y (bottom)": (0, -1, 0)}
QUALITY = {"Quick preview": 4.0, "Standard": 5.0, "Fine": 6.0, "Very fine": 8.0}


class Inspector(QScrollArea):
    changed = Signal(str)
    deleteDriver = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self._lib = DriverLibrary()
        self.doc = None
        self.show_empty()

    # ------------------------------------------------------------------ helpers
    def _page(self, title, subtitle=None):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        h = QLabel(title); h.setObjectName("h2"); h.setWordWrap(True); lay.addWidget(h)
        if subtitle:
            s = QLabel(subtitle); s.setObjectName("dim"); s.setWordWrap(True); lay.addWidget(s)
        form = QFormLayout(); form.setLabelAlignment(Qt.AlignLeft); form.setHorizontalSpacing(14)
        lay.addLayout(form)
        self.setWidget(w)
        return lay, form

    def _ro(self, form, k, v):
        lab = QLabel(k); lab.setObjectName("dim")
        val = QLabel(str(v)); val.setTextInteractionFlags(Qt.TextSelectableByMouse); val.setWordWrap(True)
        form.addRow(lab, val)

    def _len_spin(self, v_m, lo=-10.0, hi=10.0):
        u = self.doc.project.units
        s, lab, dec = LENGTH[u]
        sp = QDoubleSpinBox(); sp.setRange(lo / s, hi / s); sp.setDecimals(dec + 1); sp.setSuffix(f" {lab}")
        sp.setSingleStep(0.25 if u == "in" else 5 if u == "mm" else 0.5); sp.setValue(v_m / s)
        sp.setKeyboardTracking(False)
        return sp, s

    def show_empty(self):
        lay, _ = self._page("Nothing selected", "Select an item in the project tree.")
        lay.addStretch(1)

    # ------------------------------------------------------------------ dispatch
    def show_item(self, doc, kind, key):
        self.doc = doc
        p = doc.project
        u = p.units
        if kind == "enclosure":
            self._enclosure(p, u)
        elif kind == "driver":
            self._driver(p.driver(key))
        elif kind == "drivers":
            lay, form = self._page("Drivers", "Use Design ▸ Add driver (or the toolbar) and click a panel in the 3D view "
                                              "to mount a driver.")
            for d in p.drivers:
                self._ro(form, d.label, d.driver_id)
            lay.addStretch(1)
        elif kind == "mesh":
            self._mesh(p)
        elif kind == "sweep":
            self._sweep(p)
        elif kind == "run":
            r = next(x for x in p.runs if x.id == key)
            ms, tm = r.mesh_summary, r.timings
            lay, form = self._page(r.name, "Stored results. Open the Analysis workspace to explore them.")
            self._ro(form, "Created", r.created.replace("T", " "))
            self._ro(form, "Unknowns (DOFs)", f"{tm.get('ndofs', 0):,}")
            self._ro(form, "Mesh", f"{ms.get('nodes', 0):,} nodes · {ms.get('tets', 0):,} tets")
            self._ro(form, "Solve time", f"{tm.get('wall_s', 0):.0f} s on {tm.get('workers', '?')} threads")
            lay.addStretch(1)
        else:
            self.show_empty()

    # ------------------------------------------------------------------ enclosure
    def _enclosure(self, p, u):
        enc = p.enclosure
        if enc.kind == "wizard" and enc.params:
            from speakersim.geometry.wizard import TYPES, describe, frame
            pr = enc.params
            info = describe(pr)
            lay, form = self._page("Enclosure", TYPES.get(pr["type"], pr["type"]) + " · created with the wizard")
            self._ro(form, "Inside W × H × D", " × ".join(fmt_len(x, u) for x in pr["inner"]))
            self._ro(form, "Outside", " × ".join(fmt_len(x, u) for x in frame(pr)["outer"]))
            self._ro(form, "Wall", fmt_len(pr.get("wall"), u))
            self._ro(form, "Net volume", fmt_vol(info["net_volume"], u))
            if "port_length" in info:
                self._ro(form, "Port length", fmt_len(info["port_length"], u))
                self._ro(form, "Tuning (fb)", f"{info['fb']:.1f} Hz")
            if "line_length" in info:
                self._ro(form, "Line length", fmt_len(info["line_length"], u))
                self._ro(form, "Quarter-wave", f"{info['f_quarter']:.0f} Hz")
            lay.addStretch(1)
        elif enc.kind in ("step", "stl"):
            lay, form = self._page("Enclosure", f"Imported {enc.kind.upper()} model")
            self._ro(form, "File", enc.asset)
            self._ro(form, "CAD units", enc.units)
            if enc.kind == "stl":
                self._ro(form, "Repair resolution", fmt_len(enc.voxel_pitch or 0.004, "mm"))
            lay.addStretch(1)
        else:
            lay, form = self._page("Enclosure", "No enclosure yet. Use File ▸ New design wizard or File ▸ Import.")
            lay.addStretch(1)

    # ------------------------------------------------------------------ driver
    def _driver(self, d):
        t = theme.current()
        lay, form = self._page(d.label, "Edit and press Enter; the 3D view updates immediately.")
        name = QLineEdit(d.label)
        name.editingFinished.connect(lambda: self._set_driver(d, label=name.text().strip() or d.label))
        form.addRow("Label", name)
        model = QComboBox()
        for rec in self._lib.records():
            model.addItem(f"{rec.get('manufacturer', '')} {rec.get('model', '')}".strip(), rec["id"])
        i = model.findData(d.driver_id)
        model.setCurrentIndex(max(i, 0))
        model.currentIndexChanged.connect(lambda: self._set_driver(d, driver_id=model.currentData()))
        form.addRow("Model", model)
        for k, axis_name in enumerate("XYZ"):
            sp, s = self._len_spin(d.center[k])
            sp.valueChanged.connect(lambda v, k=k, s=s: self._set_center(d, k, v * s))
            form.addRow(f"Position {axis_name}", sp)
        ax = QComboBox()
        ax.addItems(list(AXES))
        cur = next((n for n, v in AXES.items() if np.allclose(v, d.axis, atol=1e-6)), None)
        if cur is None:
            ax.addItem("Custom (from face pick)")
            ax.setCurrentIndex(ax.count() - 1)
        else:
            ax.setCurrentText(cur)
        ax.currentTextChanged.connect(lambda n: n in AXES and self._set_driver(d, axis=list(map(float, AXES[n]))))
        form.addRow("Fires toward", ax)
        hole = QCheckBox("Cut a mounting hole through the panel")
        hole.setChecked(d.cut_hole)
        hole.toggled.connect(lambda v: self._set_driver(d, cut_hole=v))
        form.addRow(hole)
        try:
            drv = self._lib.get(d.driver_id)
            self._ro(form, "Fs · Qts · Vas", f"{drv.Fs:.1f} Hz · {drv.Qts:.3f} · {drv.Vas * 1e3:.1f} L")
            self._ro(form, "Sd · Xmax", f"{drv.Sd * 1e4:.0f} cm² · {fmt_len(drv.Xmax, 'mm') if drv.Xmax else '—'}")
            if drv.generic:
                n = QLabel("Placeholder driver data (not a real product)."); n.setStyleSheet(f"color:{t.warn}")
                n.setWordWrap(True); lay.addWidget(n)
        except KeyError:
            n = QLabel(f"'{d.driver_id}' is not in the library."); n.setStyleSheet(f"color:{t.error}")
            lay.addWidget(n)
        lay.addSpacing(10)
        delete = QPushButton("Remove this driver")
        delete.clicked.connect(lambda: self.deleteDriver.emit(d.id))
        lay.addWidget(delete)
        lay.addStretch(1)

    def _set_center(self, d, k, v):
        c = list(d.center)
        c[k] = float(v)
        d.center = c
        self.changed.emit("driver")

    def _set_driver(self, d, **kw):
        for k, v in kw.items():
            setattr(d, k, v)
        self.changed.emit("driver")

    # ------------------------------------------------------------------ mesh
    def _mesh(self, p):
        m = p.mesh
        lay, form = self._page("Mesh", "Finer meshes are more accurate at high frequencies but take longer.")
        q = QComboBox(); q.addItems(list(QUALITY))
        cur = min(QUALITY, key=lambda k: abs(QUALITY[k] - m.elements_per_wavelength))
        q.setCurrentText(cur)
        q.currentTextChanged.connect(lambda n: self._set(m, "mesh", elements_per_wavelength=QUALITY[n]))
        form.addRow("Quality", q)
        fm = QDoubleSpinBox(); fm.setRange(20, 20000); fm.setDecimals(0); fm.setSuffix(" Hz"); fm.setValue(m.f_max)
        fm.setKeyboardTracking(False)
        fm.valueChanged.connect(lambda v: self._set(m, "mesh", f_max=float(v)))
        form.addRow("Resolve up to", fm)
        self._ro(form, "Max element size", fmt_len(m.h_max, p.units))
        # rough size estimate: P2 tets in a sphere of radius R ~ box + 0.3 m
        try:
            from speakersim.geometry.wizard import frame
            ext = max(frame(p.enclosure.params)["outer"]) if p.enclosure.params else 0.6
        except Exception:
            ext = 0.6
        R = ext * 0.87 + 0.3
        n_tet = 6 * (4 / 3 * np.pi * R ** 3) / (m.h_max ** 3) * 2.5
        dofs = n_tet * 1.6
        self._ro(form, "Estimated size", f"~{dofs / 1000:.0f}k unknowns · roughly {max(1, dofs / 12000 * 1.2):.0f}× the "
                                         "example's solve time")
        lay.addStretch(1)

    # ------------------------------------------------------------------ sweep
    def _sweep(self, p):
        s = p.sweep
        lay, form = self._page("Sweep", "Frequencies to simulate and what to record.")
        lo = QDoubleSpinBox(); lo.setRange(1, 20000); lo.setDecimals(1); lo.setSuffix(" Hz"); lo.setValue(s.f_min)
        hi = QDoubleSpinBox(); hi.setRange(2, 20000); hi.setDecimals(0); hi.setSuffix(" Hz"); hi.setValue(s.f_max)
        for w in (lo, hi):
            w.setKeyboardTracking(False)
        lo.valueChanged.connect(lambda v: self._set(s, "sweep", f_min=float(v)))
        hi.valueChanged.connect(lambda v: self._set(s, "sweep", f_max=float(v)))
        form.addRow("From", lo)
        form.addRow("To", hi)
        ppo = QSpinBox(); ppo.setRange(2, 96); ppo.setValue(s.points_per_octave); ppo.setSuffix(" per octave")
        ppo.valueChanged.connect(lambda v: self._set(s, "sweep", points_per_octave=int(v)))
        form.addRow("Density", ppo)
        n = int(np.ceil(np.log2(s.f_max / s.f_min) * s.points_per_octave)) + 1
        self._ro(form, "Frequencies", f"{n}")
        sph = QSpinBox(); sph.setRange(0, 2000); sph.setSingleStep(64); sph.setValue(s.sphere_points)
        sph.setToolTip("Far-field points on a full sphere: sound power, directivity index and the 3D balloon. 0 = off.")
        sph.valueChanged.connect(lambda v: self._set(s, "sweep", sphere_points=int(v)))
        form.addRow("Sphere points", sph)
        snaps = QLineEdit(", ".join(f"{f:g}" for f in s.snap_freqs))
        snaps.setPlaceholderText("automatic (8 across the range)")
        snaps.setToolTip("Frequencies (Hz, comma separated) for the 3D pressure-field view")

        def set_snaps():
            try:
                vals = [float(x) for x in snaps.text().replace(";", ",").split(",") if x.strip()]
            except ValueError:
                return
            self._set(s, "sweep", snap_freqs=vals)
        snaps.editingFinished.connect(set_snaps)
        form.addRow("3D field at", snaps)
        if p.mesh.f_max < s.f_max:
            w = QLabel(f"The mesh only resolves up to {p.mesh.f_max:.0f} Hz; raise it in Mesh settings.")
            w.setStyleSheet(f"color:{theme.current().warn}"); w.setWordWrap(True)
            lay.addWidget(w)
        lay.addStretch(1)

    def _set(self, obj, kind, **kw):
        for k, v in kw.items():
            setattr(obj, k, v)
        self.changed.emit(kind)
