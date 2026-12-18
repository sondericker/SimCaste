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
from ..units import fmt_hz

AXES = {"+Z (front)": (0, 0, 1), "−Z (back)": (0, 0, -1), "+X (right side)": (1, 0, 0), "−X (left side)": (-1, 0, 0),
        "+Y (top)": (0, 1, 0), "−Y (bottom)": (0, -1, 0)}
QUALITY = {"Quick preview": 4.0, "Standard": 5.0, "Fine": 6.0, "Very fine": 8.0}


class Inspector(QScrollArea):
    changed = Signal(str)
    deleteDriver = Signal(str)
    requestAction = Signal(str)  # setup-panel action ids (axis_pick, axis_driver, port_probe, ...)
    placementChanged = Signal(dict)  # room placement edited on its page
    dampingChanged = Signal(dict)    # box damping (lining / fill) edited on its page
    roleChanged = Signal(str, list)  # speaker role ("auto" or a role) and band [low Hz | None, high Hz | None]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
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
        # never delete the old page immediately: its own control may be the one whose click caused this rebuild
        # (e.g. picking from a drop-down's popup). setWidget() would delete it on the spot -> access violation.
        old = self.takeWidget()
        if old is not None:
            old.hide()
            old.deleteLater()
        self.setWidget(w)
        from PySide6.QtCore import QTimer
        from ..explain import tag_form
        QTimer.singleShot(0, lambda f=form: tag_form(f))  # after the page has been filled in
        QTimer.singleShot(0, lambda w=w: self._fit_width(w))
        return lay, form

    def _fit_width(self, w):
        """Let the page shrink to the panel's width: long drop-down entries (driver models) are elided instead of
        widening the page past the panel (which hid the right-hand column)."""
        from PySide6.QtWidgets import QComboBox as _QCB
        try:
            for cb in w.findChildren(_QCB):
                cb.setSizeAdjustPolicy(_QCB.AdjustToMinimumContentsLengthWithIcon)
                cb.setMinimumContentsLength(8)
        except RuntimeError:          # the page was replaced in the meantime
            pass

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
        elif kind == "axis":
            self._axis(p)
        elif kind == "probes":
            self._probes(p)
        elif kind == "probe":
            self._probe(p, key)
        elif kind == "mesh":
            self._mesh(p)
        elif kind == "sweep":
            self._sweep(p)
        elif kind == "placement":
            self._placement(p, u)
        elif kind == "damping":
            self._damping(p)
        elif kind == "role":
            self._role(p)
        elif kind == "notes":
            self._notes(p)
        elif kind == "crossover":
            xo = p.crossover or {}
            lay, form = self._page("Crossover", "The crossover editor is open in the main area: pick a template "
                                                "(or None), then adjust filters, levels, delay and polarity.")
            state = ("not set up yet" if not xo.get("channels") else
                     ("none (every driver full range)" if xo.get("template") == "none" else "switched off")
                     if not xo.get("enabled") else ("passive" if xo.get("type") == "passive" else "active"))
            self._ro(form, "State", state)
            for ch in xo.get("channels", []):
                filt = []
                for side in ("hp", "lp"):
                    f = ch.get(side)
                    if f:
                        filt.append(f"{'high-pass' if side == 'hp' else 'low-pass'} {fmt_hz(f[2])}")
                names = [d.label for d in p.drivers if d.id in ch.get("drivers", [])]
                self._ro(form, ch.get("name", "Channel"), (", ".join(names) or "no drivers")
                         + (" · " + ", ".join(filt) if filt and xo.get("enabled") else ""))
            lay.addStretch(1)
        elif kind == "run":
            r = next(x for x in p.runs if x.id == key)
            ms, tm = r.mesh_summary, r.timings
            lay, form = self._page(r.name, "Stored results. Analysis explores them.")
            self._ro(form, "Created", r.created.replace("T", " "))
            self._ro(form, "Unknowns (DOFs)", f"{tm.get('ndofs', 0):,}")
            self._ro(form, "Mesh", f"{ms.get('nodes', 0):,} nodes · {ms.get('tets', 0):,} tets")
            self._ro(form, "Solve time", f"{tm.get('wall_s', 0):.0f} s on {tm.get('workers', '?')} threads")
            lay.addStretch(1)
        else:
            self.show_empty()

    # ------------------------------------------------------------------ design notes
    def _notes(self, p):
        """Free text about the design (goals, room, budget, build notes); saved with the project and printed in
        the PDF report. Empty projects show an 'Add design notes' button first."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QPlainTextEdit
        lay, _ = self._page("Design notes", "What this speaker is for: goals, room, budget, build notes. Saved "
                                            "with the project and printed in the PDF report.")
        box = QPlainTextEdit(); box.setObjectName("designNotes")
        box.setPlaceholderText("e.g. Bookshelf 2-way for a small office. Goal: flat to 60 Hz, "
                               "under 30 lb, birch ply.")
        box.setPlainText(p.notes or "")
        box.setMinimumHeight(220)
        lay.addWidget(box, 1)
        timer = QTimer(box); timer.setSingleShot(True); timer.setInterval(600)

        def commit():
            txt = box.toPlainText().rstrip()
            if txt != (p.notes or "").rstrip():
                self._set(p, "notes", notes=txt)
        timer.timeout.connect(commit)
        box.textChanged.connect(timer.start)
        box.focusOutEvent = lambda e, f=box.focusOutEvent: (timer.stop(), commit(), f(e))
        if not (p.notes or "").strip():
            box.hide()
            btn = QPushButton("Add design notes"); btn.setObjectName("primary")
            btn.setToolTip("Write what this speaker is for")

            def open_box():
                btn.hide(); box.show(); box.setFocus()
            btn.clicked.connect(open_box)
            lay.addWidget(btn)
            lay.addStretch(1)

    # ------------------------------------------------------------------ enclosure
    def _enclosure(self, p, u):
        enc = p.enclosure
        if enc.kind == "wizard" and enc.params:
            from speakersim.geometry.wizard import TYPES, describe, frame
            pr = enc.params
            info = describe(pr)
            wk = (getattr(enc, "wizard_choice", None) or {}).get("kind") or pr["type"]   # what was chosen
            name = {"passive": "Passive radiator"}.get(wk, TYPES.get(wk, wk))
            lay, form = self._page("Enclosure", name + " · the type is fixed for this "
                                                "design; sizes, port and tuning can be changed")
            from PySide6.QtWidgets import QPushButton as _QPB
            eb = _QPB("Edit box…"); eb.setObjectName("primary")
            eb.clicked.connect(lambda: self.requestAction.emit("edit_box"))
            lay.addWidget(eb, 0, Qt.AlignLeft)
            self._ro(form, "Inside W × H × D", " × ".join(fmt_len(x, u) for x in pr["inner"]))
            self._ro(form, "Outside", " × ".join(fmt_len(x, u) for x in frame(pr)["outer"]))
            self._ro(form, "Wall", fmt_len(pr.get("wall"), u))
            self._ro(form, "Net volume", fmt_vol(info["net_volume"], u))
            if "port_length" in info:
                self._ro(form, "Port length", fmt_len(info["port_length"], u))
                self._ro(form, "Tuning (fb)", f"{info['fb']:.1f} Hz")
            if "ltr_length" in info:  # para-flex: two lines
                self._ro(form, "Long line (LTR)", f"{fmt_len(info['ltr_length'], u)} · {info['fb']:.0f} Hz")
                self._ro(form, "Short line (HTR)", f"{fmt_len(info['htr_length'], u)} · {info['f_quarter']:.0f} Hz")
                self._ro(form, "Layout", f"{info['fold']} folds ×{info['folds']}, fires {info['orientation']}")
            elif "line_length" in info:
                self._ro(form, "Line length", fmt_len(info["line_length"], u))
                self._ro(form, "Quarter-wave", f"{info['f_quarter']:.0f} Hz")
            for cv in info.get("cavities") or []:
                self._ro(form, cv["label"], f"{cv['f']:.0f} Hz · {fmt_vol(cv['volume'], u)}")
            lay.addStretch(1)
        elif enc.kind == "mesh":
            lay, form = self._page("Enclosure", "Imported volume mesh")
            self._ro(form, "File", enc.asset)
            self._ro(form, "Units", enc.units)
            prm = enc.params or {}
            self._ro(form, "Format", str(prm.get("format", "")))
            roles = prm.get("roles", {})
            from speakersim.geometry.mesh_import import ROLES
            for g, r in roles.items():
                self._ro(form, g, ROLES.get(r, (0, r))[1])
            note = QLabel("The mesh is solved as it is, in 3D over the whole sweep. To change the mapping, import "
                          "the file again (File ▸ Import volume mesh).")
            note.setObjectName("dim"); note.setWordWrap(True)
            form.addRow(note)
            lay.addStretch(1)
        elif enc.kind in ("step", "stl"):
            lay, form = self._page("Enclosure", f"Imported {enc.kind.upper()} model")
            self._ro(form, "File", enc.asset)
            self._ro(form, "CAD units", enc.units)
            if enc.kind == "stl":
                res = QComboBox()
                res.addItem("automatic (6 mm)", None)
                for mm in (3, 4, 5, 6, 8, 10):
                    res.addItem(f"{mm} mm", mm / 1000)
                cur = enc.voxel_pitch
                res.setCurrentIndex(0 if not cur else
                                    1 + int(np.argmin([abs(cur - mm / 1000) for mm in (3, 4, 5, 6, 8, 10)])))
                res.setToolTip("Size of the cubes the STL is rebuilt from")
                res.currentIndexChanged.connect(lambda *_: self._set_repair(enc, res.currentData()))
                form.addRow("Repair resolution", res)
                note = QLabel("Finer follows slanted walls more closely but makes the mesh much bigger: 3 mm "
                              "can take many minutes to mesh, 6 mm about a minute.")
                note.setObjectName("dim"); note.setWordWrap(True)
                form.addRow(note)
            lay.addStretch(1)
        else:
            lay, form = self._page("Enclosure", "No enclosure yet. Use File ▸ New design wizard or File ▸ Import.")
            lay.addStretch(1)

    def _set_repair(self, enc, pitch):
        enc.voxel_pitch = pitch
        self.changed.emit("enclosure")

    # ------------------------------------------------------------------ box damping
    def _role(self, p):
        from PySide6.QtWidgets import QDoubleSpinBox
        from speakersim.project import role as R
        lay, form = self._page("Speaker role", "What this speaker is for. It decides which key metrics and graphs "
                                               "Analysis shows and the frequency range a new simulation covers. "
                                               "It describes the band the speaker plays, not how it is built: a "
                                               "horn-loaded woofer is a sub or a mid-bass, not a top.")
        auto_role, why = R.infer_role(p, self._lib)
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(14)
        combo.addItem(f"Automatic: {R.LABEL[auto_role]}", "auto")
        combo.setItemData(0, f"Worked out from the design: {why}", Qt.ToolTipRole)
        for k in R.ROLES:
            combo.addItem(R.LABEL[k], k)
            combo.setItemData(combo.count() - 1, R.EXAMPLES[k], Qt.ToolTipRole)
        combo.setCurrentIndex(max(combo.findData(p.role if p.role in R.ROLES else "auto"), 0))
        form.addRow("Role", combo)
        eff = p.role if p.role in R.ROLES else auto_role
        if p.role not in R.ROLES:
            w = QLabel(f"Suggested because of: {why}."); w.setObjectName("dim"); w.setWordWrap(True)
            form.addRow(w)
        ex = QLabel(R.EXAMPLES[eff]); ex.setWordWrap(True)
        form.addRow(ex)

        lo_f, hi_f = R.filter_edges(p)
        band = list(p.band or [None, None]) + [None, None]

        def edge_box(val, from_filters, what):
            b = QDoubleSpinBox()
            b.setRange(0, 40000); b.setDecimals(0); b.setSuffix(" Hz"); b.setSingleStep(10)
            b.setSpecialValueText(f"From the filters ({fmt_hz(from_filters)})" if from_filters else "Open (no filter)")
            b.setValue(val or 0)
            b.setToolTip(f"The {what} edge of the band the speaker is meant to cover. Leave it at the lowest value "
                         "to use the crossover / filters. Sensitivity, ripple and coverage are measured inside it.")
            return b
        lo_b = edge_box(band[0], lo_f, "lower")
        hi_b = edge_box(band[1], hi_f, "upper")
        form.addRow("Band from", lo_b)
        form.addRow("Band to", hi_b)
        changes = {
            "sub": "Key metrics: F3, F6 and F10 (how deep it goes), max SPL in the band, group delay at F3, port "
                   "air speed. Graphs for full-range speakers (spinorama, early reflections, beamwidth, energy-time) "
                   "are hidden; polar plots stay for cardioid and end-fire arrays.",
            "full": "Key metrics: both −3 dB band edges, ripple, coverage angle H/V, directivity index, max SPL in "
                    "the band. All graphs, including the CTA-2034 spinorama.",
            "bassmid": "Key metrics: both −3 dB band edges, ripple, coverage near the top of the band (beaming), "
                       "max SPL in the band. The spinorama is hidden (it is meant for the whole speaker).",
            "mid": "Key metrics: both −3 dB band edges, coverage angle H/V, directivity index, max SPL in the band "
                   "and at its low edge. The spinorama is hidden.",
            "top": "Key metrics: both −3 dB band edges, coverage angle H/V, directivity index, max SPL at the "
                   "low edge (where excursion or power runs out first). The spinorama is hidden.",
        }
        ch = QLabel("<b>In Analysis</b><br>" + changes[eff]); ch.setTextFormat(Qt.RichText); ch.setWordWrap(True)
        ch.setObjectName("dim")
        lay.addSpacing(8); lay.addWidget(ch)
        lay.addStretch(1)

        def emit():
            lo, hi = lo_b.value() or None, hi_b.value() or None
            if lo and hi and hi <= lo * 1.05:
                hi_b.setStyleSheet(f"color: {theme.current().error};")
                hi_b.setToolTip("The upper edge must be above the lower edge")
                return
            self.roleChanged.emit(combo.currentData(), [lo, hi])
        combo.currentIndexChanged.connect(lambda *_: emit())
        lo_b.editingFinished.connect(lambda: emit() if (lo_b.value() or None) != band[0] else None)
        hi_b.editingFinished.connect(lambda: emit() if (hi_b.value() or None) != band[1] else None)

    def _damping(self, p):
        from speakersim.materials import damping as D
        lay, form = self._page("Box damping", "How lossy the cabinet walls are, plus lining and fiber fill, the way "
                                              "real cabinets are damped. They calm the box's internal resonances "
                                              "(the sharp peaks and notches). Run again to see a change.")
        s = D.settings(p)
        kind = p.enclosure.params.get("type") if p.enclosure.kind == "wizard" and p.enclosure.params else None

        def emit(**kw):
            s.update(kw)
            self.dampingChanged.emit(dict(s))

        def narrow(c):   # long item names must not widen the Properties panel
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(10)
            return c

        walls = narrow(QComboBox())
        for k, (txt, _b) in D.WALLS.items():
            walls.addItem(txt, k)
        walls.setCurrentIndex(max(walls.findData(s["walls"]), 0))
        walls.setToolTip("How much the panels damp the box resonances")
        form.addRow("Cabinet walls", walls)
        walls.currentIndexChanged.connect(lambda *_: emit(walls=walls.currentData()))

        lining = narrow(QComboBox())
        for k, (txt, _m, _d) in D.LININGS.items():
            lining.addItem(txt, k)
        lining.setCurrentIndex(max(lining.findData(s["lining"]), 0))
        lining.setToolTip("Material glued to the inside walls (ports are left bare)")
        form.addRow("Lining", lining)
        if s["lining"] != "none":
            _l, mid, d = D.LININGS[s["lining"]]
            a = D.absorption(D._material(mid), d, [100.0, 300.0, 1000.0])
            ab = QLabel(f"This lining soaks up about {a[0]:.0%} of the sound hitting it at 100 Hz, {a[1]:.0%} at "
                        f"300 Hz and {a[2]:.0%} at 1 kHz.")
            ab.setObjectName("dim"); ab.setWordWrap(True)
            form.addRow(ab)
        lining.currentIndexChanged.connect(lambda *_: emit(lining=lining.currentData()))

        if D.can_fill(p):
            fill = narrow(QComboBox())
            for k, (txt, _rho) in D.FILLS.items():
                fill.addItem(txt, k)
            fill.setCurrentIndex(max(fill.findData(s["fill"]), 0))
            fill.setToolTip("Poly-fill packing: 0.5 / 1 / 1.5 lb per cubic foot")
            form.addRow("Fill", fill)
            fill.currentIndexChanged.connect(lambda *_: emit(fill=fill.currentData()))
            if kind in ("tl", "paraflex") and s["fill"] != "none":
                ext = narrow(QComboBox())
                for v, txt in D.EXTENTS.items():
                    ext.addItem(txt, v)
                ext.setCurrentIndex(min(range(ext.count()), key=lambda i: abs(ext.itemData(i) - s["fill_extent"])))
                ext.setToolTip("Stuffed from the closed end toward the mouth")
                form.addRow("How much", ext)
                ext.currentIndexChanged.connect(lambda *_: emit(fill_extent=float(ext.currentData())))
            where = {"sealed": "The fill goes in the whole box.",
                     "ported": "The fill goes in the box; the port is kept clear. Ported boxes are usually only "
                               "lined, or filled loosely: fill also quietens the port.",
                     "bandpass4": "The fill goes in the sealed rear chamber; the ported front chamber stays open.",
                     "tl": "The fill starts at the closed end of the line, behind the driver.",
                     "paraflex": "The fill starts at the closed end of the long line (LTR), behind the driver; "
                                 "the short line in front of the cone stays open."}.get(kind, "")
            if where:
                n = QLabel(where); n.setObjectName("dim"); n.setWordWrap(True); lay.addWidget(n)
        else:
            n = QLabel("Fill is available for wizard designs, where SimCaste knows where the chambers are. "
                       "Lining works for imported CAD too.")
            n.setObjectName("dim"); n.setWordWrap(True); lay.addWidget(n)
        n = QLabel("The instant previews (wizard and crossover box model) don't include damping; the 3D simulation "
                   "does. Run once without and once with damping and compare the runs to hear the difference.")
        n.setObjectName("dim"); n.setWordWrap(True); lay.addWidget(n)
        lay.addStretch(1)

    # ------------------------------------------------------------------ room placement
    def _placement(self, p, u):
        from PySide6.QtWidgets import QDoubleSpinBox
        from ..units import LENGTH
        lay, form = self._page("Room placement", "Walls and floor near the speaker. They are rigid mirrors in the "
                                                 "far field and add bass (up to +6 dB per surface).")
        pl = dict(p.sweep.placement or {"preset": "free"})
        presets = [("free", "Free space (no walls)"), ("floor", "On the floor"), ("floor_back", "Floor + back wall"),
                   ("corner", "Corner (floor + back + side wall)")]
        box = QComboBox()
        for k, txt in presets:
            box.addItem(txt, k)
        box.setCurrentIndex(max(box.findData(pl.get("preset", "free")), 0))
        form.addRow("Placement", box)
        s, lab, dec = LENGTH[u]
        need = {"free": (), "floor": ("floor",), "floor_back": ("floor", "back"), "corner": ("floor", "back", "side")}

        def emit(**kw):
            pl.update(kw)
            self.placementChanged.emit(dict(pl))
        for key, txt in (("floor", "Gap to floor"), ("back", "Gap to back wall"), ("side", "Gap to side wall")):
            if key in need.get(pl.get("preset", "free"), ()):
                sp = QDoubleSpinBox(); sp.setDecimals(1); sp.setRange(0, 3.0 / s); sp.setSuffix(f" {lab}")
                sp.setKeyboardTracking(False); sp.setValue(pl.get(key, 0.0) / s)
                sp.valueChanged.connect(lambda v, k=key: emit(**{k: v * s}))
                form.addRow(txt, sp)
        box.currentIndexChanged.connect(lambda *_: emit(preset=box.currentData()))
        lay.addStretch(1)

    # ------------------------------------------------------------------ driver
    def _driver(self, d):
        t = theme.current()
        lay, form = self._page(d.label, "Edit and press Enter; the 3D view updates immediately.")
        name = QLineEdit(d.label)
        name.editingFinished.connect(lambda: self._set_driver(d, label=name.text().strip() or d.label))
        form.addRow("Label", name)
        enc = self.doc.project.enclosure
        if enc.kind == "wizard" and enc.params:
            # a wizard design: drivers change on the wizard's driver page (the same place they were chosen)
            from PySide6.QtWidgets import QPushButton as _QPB
            try:
                rec = self._lib.get(d.driver_id)
                cur = f"{rec.manufacturer} {rec.model}"
            except Exception:  # noqa: BLE001
                cur = d.driver_id
            self._ro(form, "Model", cur)
            cb = _QPB("Change driver…"); cb.setObjectName("primary")
            cb.clicked.connect(lambda: self.requestAction.emit("edit_driver"))
            form.addRow("", cb)
        else:
            model = QComboBox()
            for rec in self._lib.records():
                model.addItem(f"{rec.get('manufacturer', '')} {rec.get('model', '')}".strip(), rec["id"])
            i = model.findData(d.driver_id)
            model.setCurrentIndex(max(i, 0))
            model.currentIndexChanged.connect(lambda: self._set_driver(d, driver_id=model.currentData()))
            form.addRow("Model", model)
        try:
            radiator = self._lib.get(d.driver_id).is_passive
        except KeyError:
            radiator = False
        if radiator:   # its tuning first: the one setting a radiator has
            self._passive_rows(d, self._lib.get(d.driver_id), form)
        self._placement_block(d, lay, form)
        hole = QCheckBox("Cut a mounting hole through the panel")
        hole.setChecked(d.cut_hole)
        hole.toggled.connect(lambda v: self._set_driver(d, cut_hole=v))
        form.addRow(hole)
        if not radiator:   # horns, plugs and covers belong on driven cones
            self._device_rows(d, form)
        try:
            drv = self._lib.get(d.driver_id)
            if not drv.is_passive and drv.Fs and drv.Qts and drv.Vas:
                self._ro(form, "Fs · Qts · Vas", f"{drv.Fs:.1f} Hz · {drv.Qts:.3f} · {drv.Vas * 1e3:.1f} L")
            if drv.Sd:
                self._ro(form, "Sd · Xmax", f"{drv.Sd * 1e4:.0f} cm² · {fmt_len(drv.Xmax, 'mm') if drv.Xmax else '—'}")
            elif getattr(drv, "throat_diameter", None):   # compression driver: the throat is what matters
                self._ro(form, "Throat", fmt_len(drv.throat_diameter, "mm"))
            if drv.generic:
                n = QLabel("Placeholder driver data (not a real product)."); n.setStyleSheet(f"color:{t.warn}")
                n.setWordWrap(True); lay.addWidget(n)
            if not drv.is_passive:
                self._breakup_rows(d, drv, form)
        except KeyError:
            n = QLabel(f"'{d.driver_id}' is not in the library."); n.setStyleSheet(f"color:{t.error}")
            lay.addWidget(n)
        lay.addSpacing(10)
        delete = QPushButton("Remove this driver")
        delete.clicked.connect(lambda: self.deleteDriver.emit(d.id))
        lay.addWidget(delete)
        lay.addStretch(1)

    def _passive_rows(self, d, drv, form):
        """A passive radiator: its add-on mass (applied when the results are evaluated, so tuning needs no re-run)
        and the resulting free-air resonance and box tuning (Small's model, net volume of a wizard box)."""
        from PySide6.QtWidgets import QDoubleSpinBox
        from ..explain import tag
        mass = QDoubleSpinBox()
        mass.setRange(0.0, 5000.0)
        mass.setDecimals(1)
        mass.setSuffix(" g")
        mass.setValue(float(getattr(d, "added_mass", 0.0)) * 1e3)
        mass.setToolTip("Mass glued to the radiator; lowers its tuning")
        mass.editingFinished.connect(lambda: self._set_added_mass(d, mass.value() * 1e-3))
        form.addRow("Add-on mass", mass)
        tag(mass, "param:max_added_mass_g")
        tuned = drv.with_added_mass(float(getattr(d, "added_mass", 0.0)))
        self._ro(form, "Fs · Mms · Qms", f"{tuned.Fs:.1f} Hz · {tuned.Mms * 1e3:.0f} g · {tuned.Qms:.1f}")
        if drv.max_added_mass:
            self._ro(form, "Max add-on mass", f"{drv.max_added_mass * 1e3:.0f} g")
        enc = self.doc.project.enclosure
        if enc.kind == "wizard" and enc.params:
            try:
                from speakersim.geometry import wizard
                from speakersim.lumped.reference import passive_radiator_box
                import numpy as _np
                vb = wizard.describe(enc.params).get("net_volume")
                n = sum(1 for o in self.doc.project.drivers if o.driver_id == d.driver_id)
                woofer = next((self._lib.get(o.driver_id) for o in self.doc.project.drivers
                               if self._lib.get(o.driver_id).kind not in ("passive", "tweeter")), None)
                if vb and woofer is not None:
                    fb = passive_radiator_box(woofer, tuned, vb, _np.array([30.0]), n_pr=max(1, n))["fb"]
                    self._ro(form, "Box tuning", f"{fb:.1f} Hz  ({fmt_vol(vb, self.doc.project.units)} net, {n} radiator"
                                             f"{'s' * (n > 1)})")
            except Exception:  # noqa: BLE001  (a read-out only)
                pass

    def _set_added_mass(self, d, kg):
        """The same add-on mass on every radiator of this model (they are tuned as a set)."""
        if abs(kg - float(getattr(d, "added_mass", 0.0))) < 1e-9:
            return
        for o in self.doc.project.drivers:
            if o.driver_id == d.driver_id:
                o.added_mass = kg
        self.changed.emit("driver")
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: self.show_item(self.doc, "driver", d.id))

    def _breakup_rows(self, d, drv, form):
        """Cone break-up: physics only or calibrated to a curve, and the calibration dialog."""
        if drv.kind == "compression" or drv.cone_shape() is None:
            return
        from ..devices.breakup_dialog import describe
        from ..devices.plug_dialog import driver_cone
        try:
            geom = driver_cone(drv, d)
        except ValueError:
            return
        self._ro(form, "Cone break-up", describe(geom.shape, geom))
        b = QPushButton("Calibrate to a curve…")
        b.setToolTip("Fit the cone's flex to the bare driver's SPL curve")
        b.clicked.connect(lambda: self._calibrate_breakup(d, drv, geom))
        form.addRow("", b)
        from ..explain import tag
        tag(b, "param:cone_breakup")

    def _calibrate_breakup(self, d, drv, geom):
        from ..devices.breakup_dialog import BreakupDialog
        from speakersim.post import breakup_fit as bf
        dlg = BreakupDialog(drv, geom, self.doc.project.references, self.doc.project.measurement, self)
        if not dlg.exec():
            return
        rec = next((dict(r) for r in self._lib.records() if r["id"] == drv.id), None)
        if rec is None:
            return
        rec.pop("builtin", None)
        shape = drv.cone_shape()
        if dlg.reset:
            rec["cone"] = bf.physics_only(shape).to_record()
        elif dlg.result is not None:
            rec = bf.calibrated_record(rec, shape, dlg.result, dlg.source.currentData(),
                                       dlg.curve_name())
        else:
            return
        self._lib.add(rec)
        self.changed.emit("driver")
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: self.show_item(self.doc, "driver", d.id))

    def _device_rows(self, d, form):
        """What is in front of the driver (horn, waveguide, slotted horn or slotted cover, and a
        phase plug): one summary per part
        and one designer that only offers the combinations that can be built."""
        try:
            drv = self._lib.get(d.driver_id)
        except KeyError:
            return
        if getattr(d, "mount", "wall") == "behind":
            return
        eb = QLabel("LOADING DEVICE"); eb.setObjectName("eyebrow"); form.addRow(eb)
        from speakersim.geometry import horn as hornmod, cover as covmod, device as devmod
        from .plug_text import describe, describe_cover, describe_horn
        from ..devices.loading_dialog import horn_family

        def txt(rec, mod, fn, what):
            if not rec:
                return "None"
            try:
                return fn(mod.from_record(rec), self.doc.project.units)
            except ValueError:
                return f"{what} (unreadable: open the designer)"
        fam = horn_family(getattr(d, "horn", None))
        self._ro(form, {"slotted": "Slotted horn"}.get(fam, fam.capitalize() if fam else "Horn / waveguide"),
                 txt(getattr(d, "horn", None), hornmod, describe_horn, "Horn"))
        self._ro(form, "Slotted cover", txt(getattr(d, "cover", None), covmod, describe_cover, "Slotted cover"))
        if drv.kind in ("woofer", "tweeter"):
            self._ro(form, "Phase plug", txt(getattr(d, "device", None), devmod, describe, "Phase plug"))
        b = QPushButton("Horn, waveguide, slots, phase plug…")
        b.setToolTip("Choose and design what sits in front of the driver")
        b.clicked.connect(lambda: self._design_loading(d, drv))
        form.addRow("", b)
        from ..explain import tag
        tag(eb, "device:horn"); tag(b, "device:horn")

    def _design_loading(self, d, drv):
        from ..devices.loading_dialog import LoadingDialog
        from speakersim.project.role import driver_highpass
        dlg = LoadingDialog(drv, d, self.doc.project.units, self, f_low=driver_highpass(self.doc.project, d),
                            references=self.doc.project.references, measurement=self.doc.project.measurement,
                            need_front=drv.kind == "compression")
        if self._run_device_dialog(dlg):
            self._set_driver(d, **dlg.records())
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.show_item(self.doc, "driver", d.id))

    def _horn_rows(self, d, drv, form):
        hr = getattr(d, "horn", None)
        if hr:
            from speakersim.geometry import horn as hornmod
            try:
                h = hornmod.from_record(hr)
                from .plug_text import describe_horn
                txt = describe_horn(h, self.doc.project.units)
            except ValueError:
                txt = "Horn (unreadable: open the designer)"
        else:
            txt = "None"
        self._ro(form, "Horn", txt)
        b = QPushButton("Design a horn…" if not hr else "Edit the horn…")
        b.setToolTip("Add, shape and preview a horn on the baffle")
        b.clicked.connect(lambda: self._design_horn(d, drv))
        if getattr(d, "cover", None) and not hr:
            b.setEnabled(False)
            b.setToolTip("Remove the slotted cover first: one or the other")
        form.addRow("", b)
        from ..explain import tag
        tag(b, "device:horn")

    def _cover_rows(self, d, drv, form):
        cr = getattr(d, "cover", None)
        if cr:
            from speakersim.geometry import cover as covmod
            try:
                from .plug_text import describe_cover
                txt = describe_cover(covmod.from_record(cr), self.doc.project.units)
            except ValueError:
                txt = "Slotted cover (unreadable: open the designer)"
        else:
            txt = "None"
        self._ro(form, "Slotted cover", txt)
        b = QPushButton("Design a slotted cover…" if not cr else "Edit the slotted cover…")
        b.setToolTip("Add a plate with slots in front of the driver")
        b.clicked.connect(lambda: self._design_cover(d, drv))
        if getattr(d, "horn", None) and not cr:
            b.setEnabled(False)
            b.setToolTip("Remove the horn first: one or the other")
        form.addRow("", b)
        from ..explain import tag
        tag(b, "device:cover")

    def _run_device_dialog(self, dlg) -> bool:
        """Run a device designer; a measurement setup chosen in its preview is kept in the project either way."""
        before = dict(self.doc.project.measurement)
        ok = bool(dlg.exec())
        if not ok and self.doc.project.measurement != before:
            self.changed.emit("measurement")
        return ok

    def _design_cover(self, d, drv):
        from ..devices.cover_dialog import CoverDialog
        dlg = CoverDialog(drv, d, self.doc.project.units, self, references=self.doc.project.references,
                          measurement=self.doc.project.measurement)
        if self._run_device_dialog(dlg):
            self._set_driver(d, cover=dlg.result_record())
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.show_item(self.doc, "driver", d.id))

    def _design_horn(self, d, drv):
        from ..devices.horn_dialog import HornDialog
        from speakersim.project.role import driver_highpass
        dlg = HornDialog(drv, d, self.doc.project.units, self, f_low=driver_highpass(self.doc.project, d),
                         references=self.doc.project.references, measurement=self.doc.project.measurement)
        if self._run_device_dialog(dlg):
            self._set_driver(d, horn=dlg.result_record())
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.show_item(self.doc, "driver", d.id))

    def _design_plug(self, d, drv):
        from ..devices.plug_dialog import PlugDialog
        dlg = PlugDialog(drv, d, self.doc.project.units, self, references=self.doc.project.references,
                         measurement=self.doc.project.measurement)
        if self._run_device_dialog(dlg):
            self._set_driver(d, device=dlg.result_record())
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.show_item(self.doc, "driver", d.id))

    # ------------------------------------------------------------------ driver placement: move + rotate
    NUDGE = {"in": [("1/16 in", 0.0015875), ("1/8 in", 0.003175), ("1/4 in", 0.00635), ("1 in", 0.0254)],
             "mm": [("1 mm", 0.001), ("5 mm", 0.005), ("10 mm", 0.01), ("25 mm", 0.025)]}
    TURN = [("1°", 1.0), ("5°", 5.0), ("15°", 15.0), ("45°", 45.0), ("90°", 90.0)]

    def _placement_block(self, d, lay, form):
        """Position X/Y/Z with nudge buttons, and the firing direction with presets and rotation about X/Y/Z:
        orient the driver first, then move it into place."""
        eb = QLabel("POSITION"); eb.setObjectName("eyebrow"); form.addRow(eb)
        nudge = self._nudge_combo(form)
        spins = self._xyz_rows(form, nudge, d.center, lambda k, v: self._set_center(d, k, v))
        self._driver_spins = (d.id, spins)
        eb = QLabel("ORIENTATION"); eb.setObjectName("eyebrow"); form.addRow(eb)
        self._direction_rows(form, lambda: d.axis, lambda a: self._set_driver(d, axis=a))
        self._surface_rows(d, form)

    def _xyz_rows(self, form, nudge, center, set_k):
        """X / Y / Z fields with − / + buttons that move by the chosen step. set_k(axis index, meters)."""
        spins = []
        for k, axis_name in enumerate("XYZ"):
            sp, sc = self._len_spin(center[k])
            sp.valueChanged.connect(lambda v, k=k, sc=sc: set_k(k, v * sc))
            row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(4)
            h.addWidget(sp, 1)
            for sign, txt in ((-1, "−"), (1, "+")):
                b = QPushButton(txt); b.setFixedWidth(38); b.setAutoDefault(False)
                b.setStyleSheet("padding: 2px 0px; font-size: 15px;")
                b.setToolTip(f"Move along {axis_name} by one step")
                b.clicked.connect(lambda _=False, k=k, sign=sign, sp=sp, sc=sc:
                                  sp.setValue(sp.value() + sign * nudge.currentData() / sc))
                h.addWidget(b)
            form.addRow(f"{axis_name}  ({'right' if k == 0 else 'up' if k == 1 else 'front'} +)", row)
            spins.append(sp)
        return spins

    def _nudge_combo(self, form):
        u = self.doc.project.units
        nudge = QComboBox()
        for txt, val in self.NUDGE["in" if u in ("in", "ft") else "mm"]:
            nudge.addItem(txt, val)
        nudge.setCurrentIndex(2)
        nudge.setToolTip("How far one − / + click moves it")
        form.addRow("Move step", nudge)
        return nudge

    def _direction_rows(self, form, get, put, label="Fires toward"):
        """Direction presets, a plain-words readout, rotate about X / Y / Z by a step, and Flip."""
        from speakersim.geometry.orient import direction_text, rotate_about
        ax = QComboBox()
        ax.addItems(list(AXES))
        ax.addItem("Custom angle")
        form.addRow(label, ax)
        readout = QLabel(""); readout.setObjectName("dim"); readout.setWordWrap(True)
        form.addRow("", readout)

        def show_dir():
            cur = next((n for n, v in AXES.items() if np.allclose(v, get(), atol=1e-6)), "Custom angle")
            ax.blockSignals(True); ax.setCurrentText(cur); ax.blockSignals(False)
            readout.setText(direction_text(get()).capitalize())
        show_dir()

        def preset(n):
            if n in AXES:
                put(list(map(float, AXES[n])))
                show_dir()
        ax.currentTextChanged.connect(preset)
        turn = QComboBox()
        for txt, val in self.TURN:
            turn.addItem(txt, val)
        turn.setCurrentIndex(2)
        turn.setToolTip("How far one rotate click turns it")
        form.addRow("Turn step", turn)

        def rotate(axis, sign):
            put([float(x) for x in rotate_about(get(), axis, sign * turn.currentData())])
            show_dir()
        for axis in "XYZ":
            row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(4)
            for sign, txt in ((-1, "↺  −"), (1, "↻  +")):
                b = QPushButton(txt); b.setAutoDefault(False)
                b.setToolTip(f"Turn about the {axis} axis by one step")
                b.clicked.connect(lambda _=False, a=axis, sg=sign: rotate(a.lower(), sg))
                h.addWidget(b, 1)
            form.addRow(f"Rotate around {axis}", row)
        flip = QPushButton("Flip direction")
        flip.clicked.connect(lambda: (put([-float(x) for x in get()]), show_dir()))
        form.addRow(flip)

    MOUNTS = [("wall", "In the wall",
               "The driver sits in the panel like a normal baffle mount: it replaces the panel material around it"),
              ("behind", "Behind a panel (slots)",
               "The frame sits against the back of a panel and the cone fires through the panel's slots or holes; "
               "the panel stays exactly as modeled")]

    def _surface_rows(self, d, form):
        stl = self.doc.project.enclosure.kind == "stl"
        if stl:
            eb = QLabel("MOUNTING"); eb.setObjectName("eyebrow"); form.addRow(eb)
            mount = QComboBox()
            for key, txt, tip in self.MOUNTS:
                mount.addItem(txt, key)
                mount.setItemData(mount.count() - 1, tip, Qt.ToolTipRole)
            mount.setCurrentIndex(max(0, mount.findData(getattr(d, "mount", "wall"))))
            mount.currentIndexChanged.connect(lambda *_: self._set_mount(d, mount.currentData()))
            form.addRow("Mounted", mount)
            if getattr(d, "mount", "wall") == "behind":
                note = QLabel("The cone sits just behind the panel and the panel's slots stay as modeled. The "
                              "driver's front face must touch the back of the panel: use 'Seat against the panel'.")
                note.setObjectName("dim"); note.setWordWrap(True)
                form.addRow(note)
        eb = QLabel("PUT IT ON A SURFACE"); eb.setObjectName("eyebrow"); form.addRow(eb)
        hint = QLabel("Click a panel in the 3D view (use Cut to reach inside walls). The driver lines up "
                      "square to it.")
        hint.setObjectName("dim"); hint.setWordWrap(True)
        form.addRow(hint)
        for how, txt, tip in (("front", "Click a panel: fires out of it", "Mounted in that panel, firing out of it"),
                              ("behind", "Click a panel: fires through it",
                               "Behind that panel, firing through its slots")):
            b = QPushButton(txt); b.setAutoDefault(False); b.setToolTip(tip)
            b.clicked.connect(lambda _=False, how=how: self.requestAction.emit(f"place_driver:{d.id}:{how}"))
            form.addRow(b)
        if stl and getattr(d, "mount", "wall") == "behind":
            seat = QPushButton("Seat against the panel")
            seat.setToolTip("Slide it until its front face touches the panel")
            seat.clicked.connect(lambda: self.requestAction.emit(f"seat_behind:{d.id}"))
        else:
            seat = QPushButton("Seat on the nearest wall")
            seat.setToolTip("Slide along its axis until the cone sits in a wall")
            seat.clicked.connect(lambda: self.requestAction.emit(f"seat_driver:{d.id}"))
        form.addRow(seat)
        if stl:
            fit = QPushButton("Check the fit")
            fit.setToolTip("Check that both sides of the cone face air")
            fit.clicked.connect(lambda: self.requestAction.emit("fit_drivers"))
            form.addRow(fit)

    def refresh_driver_position(self, d):
        """The driver moved from outside (seat on wall): update the position fields without rebuilding."""
        ds = getattr(self, "_driver_spins", None)
        if not ds or ds[0] != d.id:
            return
        s = LENGTH[self.doc.project.units][0]
        for k, sp in enumerate(ds[1]):
            sp.blockSignals(True); sp.setValue(d.center[k] / s); sp.blockSignals(False)

    def _set_center(self, d, k, v):
        c = list(d.center)
        c[k] = float(v)
        d.center = c
        self.changed.emit("driver")

    def _set_driver(self, d, **kw):
        for k, v in kw.items():
            setattr(d, k, v)
        self.changed.emit("driver")

    def _set_mount(self, d, mount):
        """Change how the driver is mounted, and show the matching seat button (the page is rebuilt after the
        current event, not during it)."""
        if mount == getattr(d, "mount", "wall"):
            return
        self._set_driver(d, mount=mount)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: self.show_item(self.doc, "driver", d.id))

    # ------------------------------------------------------------------ listening axis
    def _axis(self, p):
        from speakersim.project import preflight
        s = p.sweep
        ref, fwd, up, src = preflight.listening_axis(p)
        lay, form = self._page("Listening axis", "On-axis direction and reference point for SPL, polars, spinorama "
                                                 "and directivity. Shown as the pink arrow in the 3D view.")
        self._ro(form, "Source", src.capitalize())
        row = QHBoxLayout()
        for txt, act in (("From a driver…", "axis_driver"), ("Pick a panel", "axis_pick")):
            b = QPushButton(txt); b.clicked.connect(lambda _=False, a=act: self.requestAction.emit(a)); row.addWidget(b)
        lay.addLayout(row)
        if s.forward:
            f2 = QFormLayout(); lay.addLayout(f2)
            for k, nm in enumerate("XYZ"):
                sp, sc = self._len_spin((s.ref or [0, 0, 0])[k])
                sp.valueChanged.connect(lambda v, k=k, sc=sc: self._set_vec(s, "ref", k, v * sc))
                f2.addRow(f"Reference {nm}", sp)
            d = QComboBox(); d.addItems(list(AXES))
            cur = next((n for n, v in AXES.items() if np.allclose(v, s.forward, atol=1e-3)), None)
            if cur is None:
                d.addItem("Custom"); d.setCurrentIndex(d.count() - 1)
            else:
                d.setCurrentText(cur)
            d.currentTextChanged.connect(lambda n: n in AXES and self._set(s, "sweep", forward=list(map(float, AXES[n]))))
            f2.addRow("Direction", d)
            u = QComboBox(); u.addItems(["+Y (top)", "+Z (front)", "+X (right side)"])
            u.setCurrentIndex({(0, 1, 0): 0, (0, 0, 1): 1, (1, 0, 0): 2}.get(tuple(int(round(x)) for x in (s.up or [0, 1, 0])), 0))
            u.currentIndexChanged.connect(lambda i: self._set(s, "sweep", up=[[0., 1., 0.], [0., 0., 1.], [1., 0., 0.]][i]))
            f2.addRow("Vertical plane up", u)
            reset = QPushButton("Follow the first driver instead")
            reset.clicked.connect(lambda: self._set(s, "sweep", ref=None, forward=None, up=None))
            lay.addWidget(reset)
        lay.addStretch(1)

    def _set_vec(self, obj, name, k, v):
        vec = list(getattr(obj, name) or [0.0, 0.0, 0.0])
        vec[k] = float(v)
        setattr(obj, name, vec)
        self.changed.emit("sweep")

    # ------------------------------------------------------------------ probes
    def _probes(self, p):
        lay, form = self._page("Probes", "Field probes are recorded at every frequency: port air speed and port output "
                                         "(disc probes), interior pressure (point probes) and line patterns.")
        row = QHBoxLayout()
        for txt, act in (("Mark a port opening", "port_probe"), ("Interior probe", "point_probe")):
            b = QPushButton(txt); b.clicked.connect(lambda _=False, a=act: self.requestAction.emit(a)); row.addWidget(b)
        lay.addLayout(row)
        for x in p.sweep.probes:
            self._ro(form, x.get("name", "Probe"), x.get("kind"))
        if p.enclosure.kind == "wizard" and p.enclosure.params:
            from speakersim.geometry import wizard
            for x in wizard.default_probes(p.enclosure.params):
                self._ro(form, x["name"], f"{x['kind']} (automatic)")
        lay.addStretch(1)

    def _probe(self, p, k):
        x = p.sweep.probes[k]
        u = p.units
        lay, form = self._page(x.get("name", "Probe"), {"disc": "Measures volume velocity (air speed) through a disc.",
                                                        "point": "Records the pressure at a point.",
                                                        "line": "Records pressure and velocity along a path."}
                               .get(x.get("kind"), ""))
        name = QLineEdit(x.get("name", ""))
        name.editingFinished.connect(lambda: self._set_probe(p, k, name=name.text().strip() or x.get("name")))
        form.addRow("Name", name)
        if x.get("kind") in ("disc", "point") and "center" in x:
            eb = QLabel("POSITION"); eb.setObjectName("eyebrow"); form.addRow(eb)
            nudge = self._nudge_combo(form)
            self._xyz_rows(form, nudge, x["center"], lambda i, v: self._set_probe_xyz(p, k, i, v))
        else:
            self._ro(form, "Position", fmt_vec(x.get("center", [0, 0, 0]), u))
        if x.get("kind") == "disc":
            eb = QLabel("DISC"); eb.setObjectName("eyebrow"); form.addRow(eb)
            dia, sc = self._len_spin(2 * float(x.get("radius", 0.025)), lo=0.005, hi=2.0)
            area = QLabel(""); area.setObjectName("dim")

            def show_area():
                a = float(x.get("area_eff") or np.pi * x.get("radius", 0) ** 2)
                area.setText(f"{a * 1e4:.1f} cm² opening")
            show_area()

            def set_dia(v):
                r = v * sc / 2
                self._set_probe(p, k, radius=float(r), area_eff=float(np.pi * r * r))
                show_area()
            dia.valueChanged.connect(set_dia)
            dia.setToolTip("Size of the port opening the disc measures")
            form.addRow("Diameter", dia)
            form.addRow("", area)
            self._direction_rows(form, lambda: x.get("normal", [0.0, 0.0, 1.0]),
                                 lambda n: self._set_probe(p, k, normal=n), label="Faces")
            tip = QLabel("Put the disc across the port, a little inside the mouth, facing the way the air leaves.")
            tip.setObjectName("dim"); tip.setWordWrap(True)
            form.addRow(tip)
        delete = QPushButton("Remove this probe")
        delete.clicked.connect(lambda: self._del_probe(p, k))
        lay.addSpacing(8); lay.addWidget(delete)
        lay.addStretch(1)

    def _set_probe_xyz(self, p, k, i, v):
        c = list(p.sweep.probes[k]["center"])
        c[i] = float(v)
        self._set_probe(p, k, center=c)

    def _set_probe(self, p, k, **kw):
        p.sweep.probes[k].update(kw)
        self.changed.emit("probe")

    def _del_probe(self, p, k):
        del p.sweep.probes[k]
        self.changed.emit("probe")
        self.show_item(self.doc, "probes", None)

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
        cut = QDoubleSpinBox(); cut.setRange(0, 20000); cut.setDecimals(0); cut.setSingleStep(250)
        cut.setSuffix(" Hz"); cut.setSpecialValueText("everything (slow)"); cut.setValue(s.fem_fmax or 0)
        cut.setKeyboardTracking(False)
        cut.setToolTip("3D FEM below this, the chosen solver above")
        cut.valueChanged.connect(lambda v: self._set(s, "sweep", fem_fmax=float(v)))
        from ..explain import tag as _tg
        _tg(cut, "sweep:fem_fmax")
        form.addRow("3D FEM limit", cut)
        n = int(np.ceil(np.log2(s.f_max / s.f_min) * s.points_per_octave)) + 1
        self._ro(form, "Frequencies", f"{n}")
        sph = QSpinBox(); sph.setRange(0, 2000); sph.setSingleStep(64); sph.setValue(s.sphere_points)
        sph.setToolTip("For sound power and the balloon (0 = off)")
        sph.valueChanged.connect(lambda v: self._set(s, "sweep", sphere_points=int(v)))
        form.addRow("Sphere points", sph)
        bl = QCheckBox("Air viscosity & heat-conduction losses at walls")
        bl.setToolTip("Air friction at walls (leave on)")
        bl.setChecked(s.boundary_losses)
        bl.toggled.connect(lambda v: self._set(s, "sweep", boundary_losses=bool(v)))
        form.addRow(bl)
        snaps = QLineEdit(", ".join(f"{f:g}" for f in s.snap_freqs))
        snaps.setPlaceholderText("automatic (8 across the range)")
        snaps.setToolTip("Hz, comma separated")

        def set_snaps():
            try:
                vals = [float(x) for x in snaps.text().replace(";", ",").split(",") if x.strip()]
            except ValueError:
                return
            self._set(s, "sweep", snap_freqs=vals)
        snaps.editingFinished.connect(set_snaps)
        form.addRow("3D field at", snaps)
        from speakersim.project.pipeline import fem_top
        top = fem_top(p)
        if top < s.f_max:
            w = QLabel(f"Hybrid: the 3D FEM solver covers up to {fmt_hz(s.fem_fmax)}; above that the solver chosen on the "
                       "Simulation page takes over.")
            w.setWordWrap(True); w.setStyleSheet(f"color:{theme.current().text_dim}")
            lay.addWidget(w)
        if p.mesh.f_max < top:
            w = QLabel(f"The mesh only resolves up to {fmt_hz(p.mesh.f_max)}; raise it in Mesh settings.")
            w.setStyleSheet(f"color:{theme.current().warn}"); w.setWordWrap(True)
            lay.addWidget(w)
        lay.addStretch(1)

    def _set(self, obj, kind, **kw):
        for k, v in kw.items():
            setattr(obj, k, v)
        self.changed.emit(kind)
