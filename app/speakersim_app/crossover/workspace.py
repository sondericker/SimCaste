"""Crossover workspace: design the crossover between the drivers and see the whole speaker's response through it.

Templates give a starting point (active DSP filters or passive networks synthesized for the drivers' impedance).
Every value can then be adjusted: filter types and frequencies, levels, delay and polarity, or each part of a passive
network. The graphs update instantly, from the instant box model or from a finished 3D simulation.

Edits go to project.crossover, the same crossover Analysis and the 3D field use.
"""
from __future__ import annotations

import json

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QMenu, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

from speakersim.crossover import design as xd, network as xn, system as xs

from .. import theme
from ..analysis import plotkit as pk
from ..units import fmt_hz

FILTERS = [("None", None)] + [(name, list(k)) for k, name in xd.FILTER_NAMES.items()]
CUSTOM_NOTE = ("The filters the design uses now, as set for each channel below. Pick a template to replace them "
               "with a standard alignment.")
NONE_NOTE = 'No crossover: every driver plays the full range, straight from the amplifier. Choose this to compare against, or for a single full-range driver. Your channels are kept, so you can pick a template again at any time.'
CH_COLORS = (4, 5, 6, 7, 3)    # theme series indices for the channels (0 = brand pink is the whole speaker)
ADDABLE = ["series_L", "series_C", "series_R", "shunt_C", "shunt_L", "shunt_R", "lpad", "zobel", "bsc", "notch"]


def _label(text, name=None):
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(True)
    return lab


def _spin(lo, hi, val, suffix, dec=2, step=0.1, width=96):
    if suffix == " Hz":             # frequencies: the app's one format ('2.1 kHz'), 1/12-octave steps
        from ..freqspin import FreqSpin
        s = FreqSpin(lo, hi, val); s.setMinimumWidth(width)
        s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        return s
    s = QDoubleSpinBox()
    s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setSuffix(suffix)
    s.setValue(val); s.setKeyboardTracking(False); s.setMinimumWidth(width)
    s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return s


def _tag(w, key):
    from ..explain import tag
    tag(w, key)


# ====================================================================== one channel
class ChannelEditor(QFrame):
    edited = Signal()          # values changed: recompute
    structure = Signal()       # parts added / removed: rebuild the editor

    def __init__(self, xo, ch, labels, ctx, parent=None):
        super().__init__(parent)
        self.setObjectName("xocard")
        self.xo, self.ch, self.ctx = xo, ch, ctx
        passive = xs.is_passive(xo)
        v = QVBoxLayout(self); v.setContentsMargins(16, 12, 16, 14); v.setSpacing(8)
        role = {"low": "low-pass way", "high": "high-pass way"}.get(ch.get("role"), "channel")
        v.addWidget(_label(f"<b>{ch['name']}</b>", "h2"))
        v.addWidget(_label(f"{', '.join(labels) or 'no drivers'} · {role} · "
                           f"{ctx.get('R', 8):.1f} Ω nominal", "dim"))
        f = QFormLayout(); f.setHorizontalSpacing(12); f.setVerticalSpacing(6)
        if not passive:
            self.hp = self._filter_row(f, "High-pass", ch.get("hp"))
            self.lp = self._filter_row(f, "Low-pass", ch.get("lp"))
            self.gain = _spin(-40, 20, float(ch.get("gain_db", 0.0)), " dB", 1, 0.5)
            self.gain.valueChanged.connect(self._emit)
            f.addRow("Level", self.gain)
            _tag(self.gain, "drive:gain")
        self.delay = _spin(0, 20, float(ch.get("delay_s", 0.0)) * 1e3, " ms", 3, 0.01)
        self.pol = QCheckBox("Invert polarity (swap + and −)")
        self.pol.setChecked(int(ch.get("polarity", 1)) < 0)
        self.delay.valueChanged.connect(self._emit); self.pol.toggled.connect(self._emit)
        f.addRow("Delay", self.delay)
        f.addRow("", self.pol)
        _tag(self.delay, "drive:delay"); _tag(self.pol, "drive:polarity")
        v.addLayout(f)
        if not passive:     # DSP blocks (EQ, shelves, Linkwitz transform, all-passes, FIR) and the biquad export
            from .dsp_ui import DspSection
            self.dsp = DspSection(ch, self)
            self.dsp.edited.connect(self.edited)
            self.dsp.structure.connect(self.structure)
            v.addWidget(self.dsp)
        if passive:
            v.addWidget(_label("Network, from the amplifier (top) to the driver (bottom):", "dim"))
            self.rows = QVBoxLayout(); self.rows.setSpacing(6)
            for i, p in enumerate(ch.get("network") or []):
                self.rows.addWidget(self._part_row(i, p))
            if not ch.get("network"):
                self.rows.addWidget(_label("No parts: the driver is wired straight to the amplifier.", "dim"))
            v.addLayout(self.rows)
            add = QToolButton(); add.setText("Add part ▾"); add.setPopupMode(QToolButton.InstantPopup)
            m = QMenu(add)
            for t in ADDABLE:
                m.addAction(xn.PARTS[t][0], lambda t=t: self._add(t))
            add.setMenu(m)
            _tag(add, "xo:parts")
            v.addWidget(add, 0, Qt.AlignLeft)
        _tag(self, "xo:channel")

    # ---------------------------------------------------------------- active filters
    def _filter_row(self, form, label, spec):
        row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
        combo = QComboBox()
        combo.setToolTip(xd.FILTER_TIP)
        for txt, val in FILTERS:
            combo.addItem(txt, val)
        if spec:
            for i, (_, val) in enumerate(FILTERS):
                if val and val[0] == spec[0] and int(val[1]) == int(spec[1]):
                    combo.setCurrentIndex(i)
        default = self.ctx.get("hp_fc" if label == "High-pass" else "lp_fc", self.ctx.get("fc", 2500.0))
        fc = _spin(10, 30000, float(spec[2]) if spec else float(default), " Hz", 0, 10, 90)
        # long filter names must not push the Hz box out of a narrow inspector
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(8)
        combo.setToolTip("Filter type: steeper slope = faster fade-out")
        fc.setEnabled(bool(spec))
        combo.currentIndexChanged.connect(lambda *_: (fc.setEnabled(combo.currentData() is not None), self._emit()))
        fc.valueChanged.connect(self._emit)
        h.addWidget(combo, 1); h.addWidget(fc)
        form.addRow(label, row)
        _tag(combo, "drive:hp" if label.startswith("High") else "drive:lp")
        return combo, fc

    # ---------------------------------------------------------------- passive parts
    def _part_row(self, i, p):
        t = p["type"]
        name, _, vals = xn.PARTS[t]
        box = QFrame(); box.setObjectName("xopart")
        g = QGridLayout(box); g.setContentsMargins(10, 6, 6, 6); g.setHorizontalSpacing(8); g.setVerticalSpacing(4)
        on = QCheckBox(f"{i + 1}. {name}"); on.setChecked(p.get("on", True))
        on.setToolTip("Untick to bypass this part")
        on.toggled.connect(lambda v, p=p: (p.__setitem__("on", bool(v)), self.edited.emit()))
        g.addWidget(on, 0, 0, 1, 3)
        rm = QToolButton(); rm.setText("✕"); rm.setToolTip("Remove this part")
        rm.clicked.connect(lambda _=False, i=i: self._remove(i))
        up = QToolButton(); up.setText("▲"); up.setToolTip("Move towards the amplifier")
        up.setEnabled(i > 0)
        up.clicked.connect(lambda _=False, i=i: self._move(i, -1))
        g.addWidget(up, 0, 3); g.addWidget(rm, 0, 4)
        r, col = 1, 0
        if t == "lpad":
            att = _spin(0, 30, float(p.get("atten_db", self._pad_db(p))), " dB", 1, 0.5, 80)
            info = _label(self._pad_text(p), "dim")

            def pad(v, p=p, info=info):
                q = xd.lpad_for(v, self.ctx.get("R", 8.0))
                p.update(Rs=q["Rs"], Rp=q["Rp"], atten_db=float(v))
                info.setText(self._pad_text(p))
                self.edited.emit()
            att.valueChanged.connect(pad)
            g.addWidget(QLabel("Cut"), 1, 0); g.addWidget(att, 1, 1); g.addWidget(info, 1, 2, 1, 3)
            _tag(att, "xo:lpad")
            return box
        for key, (lab, unit, k) in vals.items():
            hi = {"mH": 200.0, "µF": 3000.0, "Ω": 1e6}[unit]
            dec = {"mH": 3, "µF": 2, "Ω": 2}[unit]
            step = {"mH": 0.05, "µF": 0.5, "Ω": 0.1}[unit]
            s = _spin(0.0, hi, float(p.get(key, 0.0)) * k, f" {unit}", dec, step, 80)
            s.valueChanged.connect(lambda v, p=p, key=key, k=k: (p.__setitem__(key, float(v) / k), self.edited.emit()))
            g.addWidget(QLabel(lab), r, col * 2); g.addWidget(s, r, col * 2 + 1)
            col += 1
            if col == 2:
                r, col = r + 1, 0
        _tag(box, "xo:parts")
        return box

    @staticmethod
    def _pad_db(p):
        Rs, Rp = float(p.get("Rs", 0.0)), float(p.get("Rp", 1e6))
        R = 8.0
        load = Rp * R / (Rp + R)
        return float(-20 * np.log10(load / (Rs + load)))

    @staticmethod
    def _pad_text(p):
        Rs, Rp = float(p.get("Rs", 0.0)), float(p.get("Rp", 1e6))
        if Rs <= 0.001:
            return "no attenuation"
        return f"series {Rs:.2f} Ω · parallel {Rp:.2f} Ω"

    def _add(self, t):
        part = xd.new_part(t, self.ctx.get("driver"), self.ctx.get("R", 8.0), self.ctx.get("fc", 2500.0),
                           self.ctx.get("baffle_w", 0.25))
        if t == "lpad":
            part["atten_db"] = 3.0
        net = self.ch.setdefault("network", [])
        if t in ("zobel", "notch", "lpad"):      # these belong next to the driver
            net.append(part)
        elif t == "bsc":
            net.insert(0, part)
        else:
            k = len(net)
            while k > 0 and net[k - 1]["type"] in ("zobel", "notch", "lpad"):
                k -= 1
            net.insert(k, part)
        self.structure.emit()

    def _remove(self, i):
        self.ch["network"].pop(i)
        self.structure.emit()

    def _move(self, i, d):
        net = self.ch["network"]
        j = i + d
        if 0 <= j < len(net):
            net[i], net[j] = net[j], net[i]
            self.structure.emit()

    def _emit(self, *_):
        ch = self.ch
        ch["delay_s"] = self.delay.value() / 1e3
        ch["polarity"] = -1 if self.pol.isChecked() else 1
        if not xs.is_passive(self.xo):
            for key, (combo, fc) in (("hp", self.hp), ("lp", self.lp)):
                val = combo.currentData()
                ch[key] = [val[0], int(val[1]), float(fc.value())] if val else None
            ch["gain_db"] = self.gain.value()
        self.edited.emit()


# ====================================================================== workspace
class CrossoverWorkspace(QWidget):
    changed = Signal()          # project.crossover edited
    navigate = Signal(str)      # "design" / "simulate": the step buttons in the header

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self._lib = None
        self._src_cache = {}
        self._loading = False
        t = theme.current()
        self.setStyleSheet(f"QFrame#xocard {{ background: {t.raised}; border: 1px solid {t.border}; "
                           f"border-radius: 10px; }}"
                           f"QFrame#xopart {{ background: {t.panel}; border: 1px solid {t.border}; "
                           f"border-radius: 6px; }}")
        root = QHBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        # ---- left: controls
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame)
        sc.setFixedWidth(430)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        host = QWidget(); self.col = QVBoxLayout(host); self.col.setContentsMargins(18, 16, 14, 16)
        self.col.setSpacing(12)
        sc.setWidget(host)
        root.addWidget(sc)
        self._root, self.controls = root, sc
        self._title = _label("Filters & crossover", "h1")
        self.col.addWidget(self._title)
        head = QHBoxLayout()
        self.b_back = QPushButton("◂ Design"); self.b_back.setAutoDefault(False)
        self.b_back.clicked.connect(lambda: self.navigate.emit("design"))
        self.b_next = QPushButton("Next: Simulation ▸"); self.b_next.setObjectName("primary")
        self.b_next.setAutoDefault(False)
        self.b_next.clicked.connect(lambda: self.navigate.emit("simulate"))
        head.addWidget(self.b_back); head.addWidget(self.b_next); head.addStretch(1)
        self._intro = _label("Filters shape what each driver plays: a crossover shares the range between "
                             "drivers, and even a single driver can have a high-pass (protection below the "
                             "box tuning) or a low-pass (a subwoofer). Start from a template or set the "
                             "filters per channel below.", "dim")
        self.col.addWidget(self._intro)
        self.col.addLayout(head)   # step buttons on their own row: the left column is narrow
        # source
        c = self._card("Response from")
        self.source = QComboBox()
        self.source.currentIndexChanged.connect(self._source_changed)
        c.layout().addWidget(self.source)
        self.source_note = _label("", "dim")
        c.layout().addWidget(self.source_note)
        _tag(self.source, "xo:source")
        self.col.addWidget(c)
        # template
        c = self._card("Template")
        self.tpl = QComboBox()
        self.tpl.addItem("Current filters (as set below)", "custom")
        self.tpl.addItem("None: no filters (every driver plays the full range)", "none")
        for tp in xd.XO_TEMPLATES:
            self.tpl.addItem(tp.title, tp.id)
        self.tpl.currentIndexChanged.connect(self._tpl_preview)
        self.tpl_note = _label("", "dim")
        f = QFormLayout(); f.setHorizontalSpacing(12)
        self.fc = _spin(40, 20000, 2500, " Hz", 0, 50, 110)
        self.fc_lo = _spin(20, 10000, 400, " Hz", 0, 10, 110)     # a 3-way's woofer-to-mid crossover
        self.fc_hint = _label("", "dim")
        self.fc_lo_lab = QLabel("Woofer to mid at")
        self.fc_lab = QLabel("Crossover at")
        f.addRow(self.fc_lo_lab, self.fc_lo)
        f.addRow(self.fc_lab, self.fc)
        c.layout().addWidget(self.tpl)
        c.layout().addWidget(self.tpl_note)
        c.layout().addLayout(f)
        c.layout().addWidget(self.fc_hint)
        row = QHBoxLayout()
        self.b_apply = QPushButton("Apply template"); self.b_apply.setObjectName("primary")
        self.b_apply.clicked.connect(self._apply_template)
        row.addWidget(self.b_apply); row.addStretch(1)
        c.layout().addLayout(row)
        _tag(self.tpl, "xo:template"); _tag(self.fc, "xo:fc"); _tag(self.b_apply, "xo:template")
        self.col.addWidget(c)
        # amplifier / tools
        c = self._card("Amplifier and tools")
        f = QFormLayout(); f.setHorizontalSpacing(12)
        self.mode_lab = _label("", "dim")
        self.volt = _spin(0.1, 200, 2.83, " V rms", 2, 0.5, 110)
        self.volt.valueChanged.connect(self._volt_changed)
        f.addRow("Drive level", self.volt)
        c.layout().addLayout(f)
        c.layout().addWidget(self.mode_lab)
        row = QHBoxLayout()
        self.b_match = QPushButton("Match levels"); self.b_match.clicked.connect(self._match_levels)
        self.b_std = QPushButton("Standard part values"); self.b_std.clicked.connect(self._standard_values)
        row.addWidget(self.b_match); row.addWidget(self.b_std); row.addStretch(1)
        c.layout().addLayout(row)
        self.on = QCheckBox("Use these filters in Results and the 3D field")
        self.on.toggled.connect(self._enabled_changed)
        c.layout().addWidget(self.on)
        _tag(self.volt, "drive:voltage"); _tag(self.b_match, "xo:match"); _tag(self.b_std, "xo:standard")
        _tag(self.on, "xo:crossover")
        self.col.addWidget(c)
        # channels
        self.ch_host = QVBoxLayout(); self.ch_host.setSpacing(12)
        self.col.addLayout(self.ch_host)
        # parts list
        self.parts_card = self._card("Parts list")
        self.parts = _label("", None)
        self.parts.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.parts_card.layout().addWidget(self.parts)
        cp = QPushButton("Copy parts list"); cp.clicked.connect(self._copy_parts)
        self.parts_card.layout().addWidget(cp, 0, Qt.AlignLeft)
        _tag(self.parts_card, "xo:partslist")
        self.col.addWidget(self.parts_card)
        self.col.addStretch(1)
        # ---- right: summary + graphs
        right = QVBoxLayout(); right.setContentsMargins(12, 14, 16, 12); right.setSpacing(8)
        self.summary = _label("", None)
        self.summary.setTextFormat(Qt.RichText)
        right.addWidget(self.summary)
        g = QGridLayout(); g.setSpacing(10)
        self.p_spl = pk.freq_plot("Speaker response (SPL at 1 m)", "SPL", "dB")
        self.p_phase = pk.freq_plot("Phase", "Phase", "°")
        self.p_z = pk.freq_plot("Impedance the amplifier sees", "|Z|", "Ω")
        self.p_h = pk.freq_plot("Filter (voltage at each driver)", "Gain", "dB")
        for i, (w, key) in enumerate(((self.p_spl, "xo:g_spl"), (self.p_phase, "xo:g_phase"), (self.p_z, "xo:g_z"),
                                      (self.p_h, "xo:g_filter"))):
            g.addWidget(w, i // 2, i % 2)
            _tag(w, key)
        g.setRowStretch(0, 3); g.setRowStretch(1, 2)
        right.addLayout(g, 1)
        root.addLayout(right, 1)
        self._timer = QTimer(self); self._timer.setSingleShot(True); self._timer.setInterval(40)
        self._timer.timeout.connect(self._recompute)
        self.setProperty("eli5", "panel:crossover")

    def _card(self, title):
        c = QFrame(); c.setObjectName("xocard")
        v = QVBoxLayout(c); v.setContentsMargins(16, 12, 16, 14); v.setSpacing(8)
        v.addWidget(_label(title, "h2"))
        return c

    def _mirror_notes(self):
        for lab, ctl in ((self.source_note, self.source), (self.tpl_note, self.tpl), (self.mode_lab, self.volt)):
            txt = lab.text()
            if txt:
                ctl.setToolTip(txt.replace("<br>", " ") + "  ·  F1 for the full story")

    def embed_controls(self):
        """Hand the settable controls to the Design workspace's Properties panel (a compact inspector on the right);
        this widget then shows only the graphs. Explanations move to tooltips and F1 (ELI5)."""
        self._root.removeWidget(self.controls)
        sc = self.controls
        sc.setMinimumWidth(0); sc.setMaximumWidth(16777215)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)   # passive part rows can be wide
        self.col.setContentsMargins(10, 8, 10, 10)
        self.col.setSpacing(8)
        self._title.setText("Filters & crossover")
        self._title.setObjectName("h2")
        self._title.setToolTip(self._intro.text())
        for w in (self._intro, self.source_note, self.tpl_note, self.mode_lab, self.b_back, self.b_next):
            w.setVisible(False)
        self._embedded = True
        for card in sc.findChildren(QFrame, "xocard"):
            card.layout().setContentsMargins(10, 8, 10, 10)
            card.layout().setSpacing(6)
        return sc

    # ------------------------------------------------------------------ document
    @property
    def lib(self):
        if self._lib is None:
            from speakersim.drivers import DriverLibrary
            self._lib = DriverLibrary()
        return self._lib

    def set_document(self, doc):
        self.doc = doc
        self._src_cache = {}
        self.refresh()

    def refresh(self):
        if self.doc is None:
            return
        self._loading = True
        p = self.doc.project
        self._ensure_channels()
        xo = p.crossover
        keep = self.source.currentData()
        self.source.blockSignals(True)
        self.source.clear()
        self.source.addItem("Box model (instant)", None)
        for r in reversed(p.runs):
            self.source.addItem(f"3D run: {r.name}", r.id)
        i = self.source.findData(keep)
        self.source.setCurrentIndex(i if i >= 0 else (1 if p.runs else 0))
        self.source.blockSignals(False)
        self._source_note()
        self.tpl.blockSignals(True); self.tpl.setCurrentIndex(max(self.tpl.findData(self._tpl_in_use()), 0))
        self.tpl.blockSignals(False)
        mid = self._mid()
        if mid:     # 3-way: the mid way's own filters tell the two points when no template set them
            mch = next(c for c in xo.get("channels", []) if c["name"] == mid)
            self.fc.setValue(float(xo.get("fc") or (mch.get("lp") or [0, 0, 0])[2] or self._suggested_fc()))
            self.fc_lo.setValue(float(xo.get("fc_lo") or (mch.get("hp") or [0, 0, 0])[2] or self._suggested_fc_lo()))
        else:
            self.fc.setValue(float(xo.get("fc") or self._xo_fc() or self._suggested_fc(lone=True)))
        for w in (self.fc_lo, self.fc_lo_lab):
            w.setVisible(bool(mid))
        self.fc_lab.setText("Mid to tweeter at" if mid else "Crossover at")
        self.volt.setValue(float(xo.get("voltage", 2.83)))
        self.on.setChecked(bool(xo.get("enabled", True)))
        self._tpl_preview()
        self._loading = False
        self._rebuild_channels()

    def _ensure_channels(self):
        """Give the project a crossover with Low / High channels when it has none (or label the roles)."""
        p = self.doc.project
        xo = p.crossover or {}
        if not xo.get("channels"):
            from ..analysis.drive_panel import default_crossover
            xo = default_crossover(p, self.lib)
            xo["enabled"] = len(xo["channels"]) > 1
        else:
            self._sync_channel_drivers(xo)
        for ch in xo["channels"]:
            if "role" not in ch:
                ch["role"] = "high" if self._is_high(ch) else "low"
        xo.setdefault("type", "active")
        p.crossover = xo

    def _sync_channel_drivers(self, xo):
        """Keep the channels in step with the project's drivers: drop removed drivers, and put drivers added after
        the crossover was made into a channel (tweeters into 'High', created when needed; others into the low
        channel). Otherwise a driver added later would be silently left out of the speaker."""
        p = self.doc.project
        ids = [d.id for d in p.drivers]
        for ch in xo["channels"]:
            ch["drivers"] = [i for i in ch.get("drivers", []) if i in ids]
        assigned = {i for ch in xo["channels"] for i in ch.get("drivers", [])}
        new = [d for d in p.drivers if d.id not in assigned]
        if not new:
            return

        def kind(inst):
            try:
                return self.lib.get(inst.driver_id).kind
            except Exception:  # noqa: BLE001
                return "woofer"
        for d in new:
            if kind(d) == "passive":    # passive radiators are driven by the box air, not by an amplifier
                continue
            high = kind(d) in ("tweeter", "compression")
            role = "high" if high else "low"
            ch = next((c for c in xo["channels"] if c.get("role") == role), None)
            if ch is None and not high:
                ch = next((c for c in xo["channels"] if c.get("role") != "high"), None) or xo["channels"][0]
            if ch is None:   # first tweeter added to a woofer-only crossover: a new High channel
                try:
                    fc = float(xo.get("fc") or self._suggested_fc() or 2500.0)
                except Exception:  # noqa: BLE001 - roles not complete yet
                    fc = float(xo.get("fc") or 2500.0)
                ch = {"name": "High", "role": "high", "drivers": [], "wiring": "parallel", "hp": ["lr", 4, fc],
                      "lp": None, "gain_db": 0.0, "delay_s": 0.0, "polarity": 1}
                xo["channels"].append(ch)
                for lo in xo["channels"]:
                    if lo is not ch and lo.get("role", "low") == "low" and not lo.get("lp"):
                        lo["lp"] = ["lr", 4, fc]
            ch.setdefault("drivers", []).append(d.id)

    def _is_high(self, ch):
        for did in ch.get("drivers", []):
            inst = next((i for i in self.doc.project.drivers if i.id == did), None)
            try:
                if inst and self.lib.get(inst.driver_id).kind in ("tweeter", "compression"):
                    return True
            except Exception:   # noqa: BLE001
                pass
        return False

    def _channel_models(self):
        """{name: (Driver of the first member, nominal ohms of the channel, member labels)}."""
        out = {}
        insts = {i.id: i for i in self.doc.project.drivers}
        for ch in self.doc.project.crossover.get("channels", []):
            mem = [insts[d] for d in ch.get("drivers", []) if d in insts]
            drv = None
            zs = []
            for m in mem:
                try:
                    d = self.lib.get(m.driver_id)
                except Exception:   # noqa: BLE001
                    continue
                if d.kind == "passive":     # a radiator has no voice coil: not part of the electrical load
                    continue
                drv = drv or d
                zs.append(d.nominal_impedance or d.Re * 1.25)
            if not zs:
                R = 8.0
            elif ch.get("wiring") == "series":
                R = float(sum(zs))
            elif ch.get("wiring") == "series_parallel" and len(zs) > 3:
                h = len(zs) // 2
                a, b = sum(zs[:h]), sum(zs[h:])
                R = float(a * b / (a + b))
            else:
                R = float(1.0 / sum(1.0 / z for z in zs))
            out[ch["name"]] = (drv, R, [m.label for m in mem])
        return out

    def _roles(self):
        chans = self.doc.project.crossover.get("channels", [])
        low = next((c["name"] for c in chans if c.get("role") == "low"), None)
        high = next((c["name"] for c in chans if c.get("role") == "high"), None)
        return low, high

    def _mid(self):
        """The mid way's channel name (a 3-way), or None."""
        chans = self.doc.project.crossover.get("channels", []) if self.doc else []
        return next((c["name"] for c in chans if c.get("role") == "mid"), None)

    def _suggested_fc_lo(self):
        """A 3-way's woofer-to-mid crossover for these drivers (as the wizard picks it)."""
        from speakersim.geometry import wizard_design as wd
        low, _high = self._roles()
        mid = self._mid()
        m = self._channel_models()
        if low and mid and m.get(low, (None,))[0] and m.get(mid, (None,))[0]:
            return wd.recommended_xo_low(m[low][0], m[mid][0])
        return 400.0

    def _suggested_fc(self, lone: bool = False):
        """The crossover frequency to offer (a 3-way: the mid-to-tweeter one). lone: the crossover has one channel
        (a woofer group alone), so a template only adds its low-pass: about 100 Hz for a subwoofer."""
        from speakersim.geometry import wizard_design as wd
        low, high = self._roles()
        m = self._channel_models()
        mid = self._mid()
        if mid and high and m.get(mid, (None,))[0] and m.get(high, (None,))[0]:
            return wd.recommended_xo(m[mid][0], m[high][0])
        if low and high and m.get(low, (None,))[0] and m.get(high, (None,))[0]:
            return wd.recommended_xo(m[low][0], m[high][0])
        if lone and self._lone():
            from speakersim.project import role as rl
            if rl.effective_role(self.doc.project) == "sub":
                return 100.0
        return 2500.0

    def _lone(self) -> bool:
        """One channel and no tweeter: a template adds a low-pass, not a crossover between drivers."""
        return len(self.doc.project.crossover.get("channels", [])) == 1 and not self._roles()[1]

    def _xo_fc(self):
        for ch in self.doc.project.crossover.get("channels", []):
            for k in ("lp", "hp"):
                if ch.get(k):
                    return float(ch[k][2])
        return None

    # ------------------------------------------------------------------ channels UI
    def _rebuild_channels(self):
        while self.ch_host.count():
            w = self.ch_host.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        xo = self.doc.project.crossover
        models = self._channel_models()
        bw = xs.baffle_width(self.doc.project)
        n_ch = len(xo.get("channels", []))
        fb = None
        try:
            enc = self.doc.project.enclosure
            if enc.kind == "wizard" and enc.params:
                from speakersim.geometry import wizard
                fb = wizard.describe(enc.params).get("fb")
        except Exception:  # noqa: BLE001
            fb = None
        for ch in xo.get("channels", []):
            drv, R, labels = models.get(ch["name"], (None, 8.0, []))
            ctx = {"driver": drv, "R": R, "fc": self.fc.value(), "baffle_w": bw}
            if ch.get("role", "low") != "high":
                # a low channel's high-pass protects the driver just below the box tuning; a lone (sub)woofer's
                # low-pass starts at a typical subwoofer crossover
                ctx["hp_fc"] = round(0.75 * fb) if fb else (round(0.8 * drv.Fs) if drv is not None else 25.0)
                if n_ch < 2:
                    ctx["lp_fc"] = 120.0 if (drv is None or drv.Fs < 50) else self.fc.value()
            ed = ChannelEditor(xo, ch, labels, ctx)
            ed.edited.connect(self._edited)
            ed.structure.connect(self._structure)
            self.ch_host.addWidget(ed)
        if len(xo.get("channels", [])) < 2:
            self.ch_host.addWidget(_label("This project has one group of drivers. Add a tweeter (or another "
                                          "driver) on the Design page to split the range between them; a single "
                                          "channel can still be high- or low-passed here.", "dim"))
        passive = xs.is_passive(xo)
        self.mode_lab.setText("Passive: one amplifier channel drives the whole speaker; the networks split the "
                              "signal." if passive else
                              "Active: one amplifier channel per way, with the filters in a DSP or active "
                              "crossover before the amplifiers.")
        self.b_std.setEnabled(passive)
        self.parts_card.setVisible(passive)
        self._update_parts()
        self._schedule()

    def _structure(self):
        self.changed.emit()
        QTimer.singleShot(0, self._rebuild_channels)

    def _tpl_in_use(self) -> str:
        """What the Template box shows for the project's crossover: 'none', a template that is still as applied, or
        'custom' (made elsewhere, e.g. by the wizard, or edited after the template)."""
        xo = self.doc.project.crossover if self.doc else {}
        if not xo.get("enabled", True) and xo.get("template") in (None, "none"):
            return "none"
        return xo.get("template") if xo.get("template") in xd.XO_BY_ID else "custom"

    def _edited(self):
        xo = self.doc.project.crossover if self.doc else None
        if xo is not None and not xo.get("enabled"):   # setting a filter means you want filters: switch them on
            xo["enabled"] = True
            if xo.get("template") == "none":
                xo.pop("template", None)
            self.on.blockSignals(True); self.on.setChecked(True); self.on.blockSignals(False)
        if xo is not None and xo.get("template") in xd.XO_BY_ID:   # edited by hand: no longer the template as such
            xo["template"] = "custom"
        if xo is not None:
            self.tpl.blockSignals(True); self.tpl.setCurrentIndex(max(self.tpl.findData(self._tpl_in_use()), 0))
            self.tpl.blockSignals(False)
            self._tpl_preview()
        self._update_parts()
        self.changed.emit()
        self._schedule()

    def _update_parts(self):
        xo = self.doc.project.crossover if self.doc else {}
        if not xs.is_passive(xo):
            self.parts.setText("")
            return
        lines = []
        for ch in xo.get("channels", []):
            lines.append(f"<b>{ch['name']}</b>")
            for i, p in enumerate(ch.get("network") or []):
                if p.get("on", True):
                    lines.append(f"&nbsp;&nbsp;{i + 1}. {xn.describe(p)}")
            if int(ch.get("polarity", 1)) < 0:
                lines.append("&nbsp;&nbsp;driver wired with inverted polarity")
        self.parts.setText("<br>".join(lines))

    def _copy_parts(self):
        import re
        txt = re.sub(r"<[^>]+>", "", self.parts.text().replace("<br>", "\n")).replace("&nbsp;", " ")
        QGuiApplication.clipboard().setText(txt)

    # ------------------------------------------------------------------ actions
    def _tpl_preview(self, *_):
        QTimer.singleShot(0, self._mirror_notes)
        sel = self.tpl.currentData()
        none = sel == "none"
        self.fc.setEnabled(sel not in ("none", "custom"))
        self.fc_lo.setEnabled(sel not in ("none", "custom"))
        self.b_apply.setText("Remove the crossover" if none else "Apply template")
        # the button only when the choice would change something
        self.b_apply.setVisible(bool(self.doc) and sel != "custom" and sel != self._tpl_in_use())
        if none:
            self.tpl_note.setText(NONE_NOTE)
        elif sel == "custom":
            self.tpl_note.setText(CUSTOM_NOTE)
        tp = xd.XO_BY_ID.get(self.tpl.currentData())
        if tp:
            self.tpl_note.setText(tp.summary)
        if not self.doc:
            self.fc_hint.setText("")
        elif self._lone():
            self.fc_hint.setText(f"One driver group: a template adds a low-pass here (suggested "
                                 f"{fmt_hz(self._suggested_fc(lone=True))})")
        elif self._mid():
            self.fc_hint.setText(f"Suggested for these drivers: {fmt_hz(self._suggested_fc_lo())} and "
                                 f"{fmt_hz(self._suggested_fc())}")
        else:
            self.fc_hint.setText(f"Suggested for these drivers: {fmt_hz(self._suggested_fc())}")

    def _apply_template(self):
        p = self.doc.project
        if self.tpl.currentData() == "custom":
            return
        if self.tpl.currentData() == "none":   # changed our mind: no crossover, keep the channels for later
            p.crossover["enabled"] = False
            p.crossover["template"] = "none"
            self.on.blockSignals(True); self.on.setChecked(False); self.on.blockSignals(False)
            self.changed.emit()
            self._rebuild_channels()
            self._tpl_preview()
            return
        tp = xd.XO_BY_ID[self.tpl.currentData()]
        models = self._channel_models()
        chans = [{"name": c["name"], "drivers": c.get("drivers", []), "wiring": c.get("wiring", "parallel"),
                  "role": c.get("role", "low")} for c in p.crossover.get("channels", [])]
        xo = xd.apply_template(tp, self.fc.value(), chans, {k: v[0] for k, v in models.items()},
                               {k: v[1] for k, v in models.items()}, xs.baffle_width(p), self.volt.value(),
                               fc_lo=self.fc_lo.value() if self._mid() else None)
        xo["enabled"] = True
        if xo.get("type") != "passive":       # a template sets the filters; keep each way's own DSP blocks (EQ...)
            old = {c["name"]: c.get("dsp") for c in p.crossover.get("channels", []) if c.get("dsp")}
            for c in xo.get("channels", []):
                if old.get(c["name"]):
                    c["dsp"] = old[c["name"]]
        p.crossover = xo
        self.on.blockSignals(True); self.on.setChecked(True); self.on.blockSignals(False)
        self._match_levels(rebuild=False)
        self.changed.emit()
        self._rebuild_channels()
        self._tpl_preview()

    def _match_levels(self, *_, rebuild=True):
        low, high = self._roles()
        if not (low and high):
            return
        xo = self.doc.project.crossover
        mid = self._mid()
        # each way up to the one below it, bottom first (a 3-way: the mid to the woofer, then the tweeter to the mid)
        f_lo, f_hi = float(xo.get("fc_lo") or self.fc_lo.value()), float(xo.get("fc") or self.fc.value())
        mb = xs.mid_band(f_lo, f_hi) if mid else None     # the mid is judged where it plays, not past its low-pass
        pairs = ([(low, mid, f_lo, None, mb), (mid, high, f_hi, mb, None)] if mid else
                 [(low, high, f_hi, None, None)])
        for a, b, f0, lb, hb in pairs:
            for _ in range(4):      # an L-pad change also shifts the network's response: converge in a few passes
                if not self._match_once(xo, a, b, f0, lb, hb):
                    break
        if rebuild:
            self.changed.emit()
            self._rebuild_channels()

    def _match_once(self, xo, low, high, fc, low_band=None, high_band=None) -> bool:
        res = self._evaluate()
        if res is None:
            return False
        d = xs.match_level(res, low, high, fc, low_band, high_band)       # dB to add to the high way
        if abs(d) < 0.25:
            return False
        ch = next(c for c in xo["channels"] if c["name"] == high)
        if xs.is_passive(xo):
            net = ch.setdefault("network", [])
            pad = next((q for q in net if q["type"] == "lpad"), None)
            cur = float(pad.get("atten_db", 0.0)) if pad else 0.0
            new = float(np.clip(round((cur - d) * 2) / 2, 0.0, 30.0))
            R = self._channel_models().get(high, (None, 8.0))[1]
            q = xd.lpad_for(new, R)
            q["atten_db"] = new
            if pad:
                pad.update(q)
            elif new > 0:
                net.append(q)
            return new > 0 or d < 0
        ch["gain_db"] = float(np.clip(round((float(ch.get("gain_db", 0.0)) + d) * 2) / 2, -40, 20))
        return True

    def _standard_values(self):
        xo = self.doc.project.crossover
        for ch in xo.get("channels", []):
            if ch.get("network"):
                ch["network"] = xn.round_to_standard(ch["network"])
        if xo.get("template") in xd.XO_BY_ID:      # rounded: no longer the template's values (Apply brings them back)
            xo["template"] = "custom"
            self.tpl.blockSignals(True); self.tpl.setCurrentIndex(max(self.tpl.findData("custom"), 0))
            self.tpl.blockSignals(False)
            self._tpl_preview()
        self.changed.emit()
        self._rebuild_channels()

    def _volt_changed(self, v):
        if self._loading or self.doc is None:
            return
        self.doc.project.crossover["voltage"] = float(v)
        self.changed.emit()
        self._schedule()

    def _enabled_changed(self, on):
        if self._loading or self.doc is None:
            return
        xo = self.doc.project.crossover
        xo["enabled"] = bool(on)
        if on and xo.get("template") == "none":   # switched back on after choosing None: forget that choice
            xo.pop("template", None)
        self.tpl.blockSignals(True); self.tpl.setCurrentIndex(max(self.tpl.findData(self._tpl_in_use()), 0))
        self.tpl.blockSignals(False)
        self._tpl_preview()
        self.changed.emit()

    def _source_changed(self, *_):
        self._source_note()
        self._schedule()

    def _source_note(self):
        rid = self.source.currentData()
        if rid is None:
            self.source_note.setText("Each driver in its enclosure (lumped model) on a baffle of this width. "
                                     "Instant, but it does not know the drivers' positions, cone break-up or "
                                     "diffraction. Run a 3D simulation for the real thing.")
        else:
            self.source_note.setText("The 3D simulation of this design: each way's real on-axis response and "
                                     "impedance, including baffle diffraction and the drivers' positions. The "
                                     "dashed curve is the sum 30° off axis.")

    # ------------------------------------------------------------------ evaluation
    def _schedule(self):
        self._timer.start()

    def _sources(self):
        p = self.doc.project
        rid = self.source.currentData()
        sig = json.dumps([[c["name"], c.get("drivers"), c.get("wiring")] for c in p.crossover.get("channels", [])]
                         + [rid, json.dumps(p.enclosure.params, sort_keys=True, default=str) if rid is None else ""],
                         default=str)
        if sig in self._src_cache:
            return self._src_cache[sig]
        try:
            if rid is None:
                f = xs.F_DEFAULT
                src = xs.sources_box_model(p, self.lib, f)
            else:
                f, src = xs.sources_from_run(self.doc, rid, self.lib)
        except Exception as e:   # noqa: BLE001
            self.summary.setText(f"<span style='color:{theme.current().error}'>Could not compute the response: "
                                 f"{e}</span>")
            return None
        self._src_cache = {sig: (f, src)}
        return f, src

    def _evaluate(self):
        s = self._sources()
        if s is None:
            return None
        f, src = s
        xo = self.doc.project.crossover
        if xo.get("template") == "none" and not xo.get("enabled", True):
            # "None: no crossover" chosen: show the speaker as it is, every driver full range
            import copy
            xo = copy.deepcopy(xo)
            xo["type"] = "active"
            for ch in xo.get("channels", []):
                ch.update(hp=None, lp=None, gain_db=0.0, delay_s=0.0, polarity=1, dsp=None)
                ch.pop("network", None)
        return xs.evaluate(xo, src, f)

    def _recompute(self):
        if self.doc is None or not self.isVisible():
            return
        res = self._evaluate()
        if res is None:
            return
        self._plot(res)

    def showEvent(self, e):
        super().showEvent(e)
        self._schedule()

    def _plot(self, res):
        t = theme.current()
        f = res["f"]
        xo = self.doc.project.crossover
        for pw in (self.p_spl, self.p_phase, self.p_z, self.p_h):
            pw.getPlotItem().clear()
            leg = pw.getPlotItem().legend
            if leg is not None:
                leg.clear()
        lf = f                       # the plots are in log-x mode: pass Hz
        spl = self.p_spl.getPlotItem()
        names = list(res["channels"])
        for i, n in enumerate(names):
            c = res["channels"][n]
            spl.plot(lf, xs.spl(c["p_raw"]), pen=pk.pen(CH_COLORS[i % 5], 1.0, "dot", alpha=150), name=f"{n}, no filter")
            spl.plot(lf, c["spl"], pen=pk.pen(CH_COLORS[i % 5], 1.8), name=n)
        for deg, po in sorted(res["off"].items())[:1]:
            spl.plot(lf, xs.spl(po), pen=pk.pen(0, 1.4, "dash", color=t.text_dim), name=f"Sum {deg}° off axis")
        spl.plot(lf, res["spl"], pen=pk.pen(0, 2.6, color=theme.BRAND_RED), name="Whole speaker")
        top = float(np.nanmax(res["spl"][(f > 100) & (f < 15000)])) if np.any((f > 100) & (f < 15000)) else 100
        spl.setYRange(top - 45, top + 6, padding=0)
        ph = self.p_phase.getPlotItem()
        for i, n in enumerate(names):
            ph.plot(lf, np.degrees(np.angle(res["channels"][n]["p"])), pen=pk.pen(CH_COLORS[i % 5], 1.5), name=n)
        ph.plot(lf, np.degrees(np.angle(res["total"])), pen=pk.pen(0, 2.2, color=theme.BRAND_RED),
                name="Whole speaker")
        ph.setYRange(-185, 185, padding=0)
        zp = self.p_z.getPlotItem()
        zmax = 4.0
        scale = []          # the curves the range is fitted to
        total = res.get("Zamp")
        for i, n in enumerate(names):
            c = res["channels"][n]
            za = np.abs(c["Zamp"])
            zp.plot(lf, za, pen=pk.pen(CH_COLORS[i % 5], 1.6), name=n + (" (with network)" if xs.is_passive(xo) else ""))
            if xs.is_passive(xo):
                zl = np.abs(c["Zload"])
                zp.plot(lf, zl, pen=pk.pen(CH_COLORS[i % 5], 1.0, "dot", alpha=150), name=f"{n} drivers alone")
                scale.append(zl)
            if total is None or not xs.is_passive(xo):
                scale.append(za)
                zmax = max(zmax, float(np.nanpercentile(za, 95)))
        if total is not None:
            za = np.abs(total)
            zp.plot(lf, za, pen=pk.pen(0, 2.4, color=theme.BRAND_RED), name="Amplifier load")
            scale.append(za)
        rnom = max([v[1] for v in self._channel_models().values()] or [8.0])
        # every peak the amplifier (or a bare driver) shows; a passive channel's own impedance climbs to kilohms
        # where its network blocks it (a tweeter's series capacitor in the bass), which the parallel ways hide
        # from the amplifier: that curve may run off the top rather than flatten everything else
        peaks = [float(np.nanmax(z)) for z in scale if len(z) and np.isfinite(z).any()]
        zp.setYRange(0, max(peaks + [zmax, 2 * rnom, 16]) * 1.08, padding=0)
        hp = self.p_h.getPlotItem()
        for i, n in enumerate(names):
            hp.plot(lf, 20 * np.log10(np.abs(res["channels"][n]["H"]) + 1e-12), pen=pk.pen(CH_COLORS[i % 5], 1.8), name=n)
        hp.setYRange(-48, 8, padding=0)
        for pw in (self.p_spl, self.p_phase, self.p_z, self.p_h):
            pw.getPlotItem().setXRange(np.log10(max(f[0], 20)), np.log10(min(f[-1], 20000)), padding=0)
        self._summary(res)

    def _run_name(self) -> str:
        rid = self.source.currentData()
        return next((r.name for r in self.doc.project.runs if r.id == rid), "") if self.doc else ""

    def _summary(self, res):
        t = theme.current()
        sm = xs.summary(res)
        xo = self.doc.project.crossover
        bits = []
        lone_ch = len(xo.get("channels", [])) == 1
        if "dev_db" in sm and not lone_ch:          # a flatness figure only means something for a full-range speaker
            lo, hi = sm["dev_db"]
            src = "Box model" if self.source.currentData() is None else f"3D run '{self._run_name()}'"
            bits.append(f"{src}: whole speaker within <b>{lo:+.1f} / {hi:+.1f} dB</b> from 200 Hz to 15 kHz "
                        f"(about {sm['ref_db']:.0f} dB SPL at {xo.get('voltage', 2.83):g} V / 1 m)")
        warn = []
        if sm.get("zmin"):
            z, fz = sm["zmin"]
            col = t.error if z < 3.2 else t.text
            bits.append(f"amplifier load minimum <b style='color:{col}'>{z:.1f} Ω</b> at {pk.fmt_hz(fz)}")
            if z < 3.2:
                warn.append("the load dips below 3.2 Ω, too low for many amplifiers")
        low, high = self._roles()
        m = self._channel_models()
        if high and m.get(high, (None,))[0] is not None:
            tw = m[high][0]
            fh = self._high_pass_fc(high)
            if fh and tw.Fs and fh < 1.8 * tw.Fs:
                warn.append(f"the tweeter is crossed at {fmt_hz(fh)}, close to its resonance ({fmt_hz(tw.Fs)})")
        if xo.get("template") == "none" and not xo.get("enabled", True):
            warn.append("no crossover: every driver plays the full range (pick a template to add one)")
        elif not xo.get("enabled", True) and any(c.get("hp") or c.get("lp") or c.get("network") or c.get("dsp")
                                                  for c in xo.get("channels", [])):
            warn.append("this crossover is switched off for Results")
        txt = " · ".join(bits)
        chans = xo.get("channels", [])
        lone = len(chans) == 1 and not high
        enc = self.doc.project.enclosure
        inside = enc.kind == "wizard" and (enc.params or {}).get("type") in ("bandpass4", "paraflex")
        from speakersim.crossover.dsp import edges
        lp_set = chans and (chans[0].get("lp") or edges(chans[0].get("dsp"))[1])
        if lone and not inside and not (xo.get("enabled", True) and lp_set):
            txt += (f"<br><span style='color:{t.text_dim}'>No low-pass: the woofer plays up to its natural roll-off. "
                    "The broad hump around 300-600 Hz is real (the baffle step lifts the upper range by up to 6 dB, "
                    "then the voice-coil inductance rolls it off). For a subwoofer, add a low-pass around "
                    "80-120 Hz.</span>")
        if warn:
            txt += f"<br><span style='color:{t.warn if hasattr(t, 'warn') else t.error}'>Check: " + "; ".join(warn) \
                + ".</span>"
        self.summary.setText(txt)

    def _high_pass_fc(self, name):
        xo = self.doc.project.crossover
        if not xs.is_passive(xo):
            ch = next((c for c in xo["channels"] if c["name"] == name), {})
            if ch.get("hp"):
                return float(ch["hp"][2])
            from speakersim.crossover.dsp import edges
            return edges(ch.get("dsp"))[0]
        return float(xo.get("fc")) if xo.get("fc") else None
