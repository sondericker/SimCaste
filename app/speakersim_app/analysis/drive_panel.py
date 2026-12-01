"""Drive & crossover controls. Edits update the project's crossover (channels of drivers with a shared filter and
wiring) or the per-driver DriveSpec and re-evaluate instantly (no FEM solve)."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QVBoxLayout, QWidget)

FILTERS = [("None", None), ("Butterworth 1st", ("bw", 1)), ("Butterworth 2nd", ("bw", 2)),
           ("Butterworth 3rd", ("bw", 3)), ("Butterworth 4th", ("bw", 4)), ("Linkwitz-Riley 2nd", ("lr", 2)),
           ("Linkwitz-Riley 4th", ("lr", 4)), ("Linkwitz-Riley 8th", ("lr", 8))]


def _spin(lo, hi, val, suffix, dec=2, step=0.5):
    s = QDoubleSpinBox()
    s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setValue(val); s.setSuffix(suffix)
    s.setKeyboardTracking(False)
    return s


class _DriverDrive(QFrame):
    changed = Signal()

    def __init__(self, inst):
        super().__init__()
        self.inst = inst
        d = inst.drive
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 8)
        title = QLabel(f"<b>{inst.label}</b>")
        v.addWidget(title)
        form = QFormLayout()
        form.setHorizontalSpacing(10)
        self.enabled = QCheckBox("Enabled"); self.enabled.setChecked(d.enabled)
        self.volt = _spin(0.01, 400, d.voltage, " V rms", 2, 0.5)
        self.gain = _spin(-60, 30, d.gain_db, " dB", 1, 0.5)
        self.pol = QCheckBox("Invert polarity"); self.pol.setChecked(d.polarity < 0)
        self.delay = _spin(0, 100, d.delay_s * 1e3, " ms", 3, 0.1)
        form.addRow(self.enabled)
        form.addRow("Voltage", self.volt)
        form.addRow("Gain", self.gain)
        form.addRow("Delay", self.delay)
        form.addRow(self.pol)
        self.hp_type, self.hp_f = self._filter_row(form, "High-pass", d.hp, 30.0)
        self.lp_type, self.lp_f = self._filter_row(form, "Low-pass", d.lp, 80.0)
        v.addLayout(form)
        for w in (self.volt, self.gain, self.delay, self.hp_f, self.lp_f):
            w.valueChanged.connect(self._emit)
        from PySide6.QtWidgets import QSizePolicy
        for w in (self.volt, self.gain, self.delay, self.hp_type, self.hp_f, self.lp_type, self.lp_f):
            w.setMinimumWidth(44); w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        from ..explain import tag
        for w, k in ((self.enabled, "drive:enabled"), (self.volt, "drive:voltage"), (self.gain, "drive:gain"), (self.delay, "drive:delay"),
                     (self.pol, "drive:polarity"), (self.hp_type, "drive:hp"), (self.hp_f, "drive:hp"),
                     (self.lp_type, "drive:lp"), (self.lp_f, "drive:lp")):
            tag(w, k)
        for w in (self.enabled, self.pol):
            w.toggled.connect(self._emit)
        for w in (self.hp_type, self.lp_type):
            w.currentIndexChanged.connect(self._emit)

    def _filter_row(self, form, label, spec, default_f):
        row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0)
        combo = QComboBox()
        for txt, val in FILTERS:
            combo.addItem(txt, val)
        f = _spin(1, 40000, spec[2] if spec else default_f, " Hz", 0, 1)
        if spec:
            for i, (_, val) in enumerate(FILTERS):
                if val and val[0] == spec[0] and val[1] == spec[1]:
                    combo.setCurrentIndex(i)
        h.addWidget(combo, 1); h.addWidget(f)
        form.addRow(label, row)
        return combo, f

    def _emit(self, *_):
        d = self.inst.drive
        d.enabled = self.enabled.isChecked()
        d.voltage = self.volt.value()
        d.gain_db = self.gain.value()
        d.delay_s = self.delay.value() / 1e3
        d.polarity = -1 if self.pol.isChecked() else 1
        hp, lp = self.hp_type.currentData(), self.lp_type.currentData()
        d.hp = [hp[0], hp[1], self.hp_f.value()] if hp else None
        d.lp = [lp[0], lp[1], self.lp_f.value()] if lp else None
        self.changed.emit()


WIRINGS = [("Parallel", "parallel"), ("Series", "series"), ("Series-parallel (2 strings)", "series_parallel")]
MAX_CHANNELS = 2


def default_crossover(project, lib=None):
    """Low channel = woofers, High channel = tweeters (or a single channel with everything)."""
    from speakersim.drivers import DriverLibrary
    lib = lib or DriverLibrary()

    def kind(i):
        try:
            return lib.get(i.driver_id).kind
        except Exception:
            return "woofer"
    tw = [i.id for i in project.drivers if kind(i) in ("tweeter", "compression")]
    lo = [i.id for i in project.drivers if i.id not in tw]
    chans = [{"name": "Low", "drivers": lo, "wiring": "parallel", "hp": None, "lp": ["lr", 4, 2500.0] if tw else None,
              "gain_db": 0.0, "delay_s": 0.0, "polarity": 1}]
    if tw:
        chans.append({"name": "High", "drivers": tw, "wiring": "parallel", "hp": ["lr", 4, 2500.0], "lp": None,
                      "gain_db": 0.0, "delay_s": 0.0, "polarity": 1})
    return {"enabled": True, "voltage": 2.83, "channels": chans}


class _Channel(QFrame):
    """One crossover channel: which drivers, how they are wired, filters, level, delay, polarity."""
    changed = Signal()
    membership = Signal(int, str, bool)    # channel index, driver id, on

    def __init__(self, idx, ch, drivers, owner_of):
        super().__init__()
        self.idx, self.ch = idx, ch
        v = QVBoxLayout(self); v.setContentsMargins(0, 4, 0, 8)
        v.addWidget(QLabel(f"<b>{ch.get('name', f'Channel {idx + 1}')}</b> channel"))
        form = QFormLayout(); form.setHorizontalSpacing(10)
        box = QWidget(); bl = QVBoxLayout(box); bl.setContentsMargins(0, 0, 0, 0); bl.setSpacing(2)
        self.members = {}
        for inst in drivers:
            cb = QCheckBox(inst.label)
            cb.setChecked(inst.id in ch.get("drivers", []))
            other = owner_of.get(inst.id)
            if other is not None and other != idx:
                cb.setToolTip("Ticking it moves it from the other channel")
            cb.toggled.connect(lambda on, i=inst.id: self.membership.emit(self.idx, i, on))
            bl.addWidget(cb); self.members[inst.id] = cb
        form.addRow("Drivers", box)
        self.wiring = QComboBox()
        for t, k in WIRINGS:
            self.wiring.addItem(t, k)
        self.wiring.setCurrentIndex({"series": 1, "series_parallel": 2}.get(ch.get("wiring"), 0))
        form.addRow("Wiring", self.wiring)
        self.gain = _spin(-60, 30, ch.get("gain_db", 0.0), " dB", 1, 0.5)
        self.delay = _spin(0, 100, ch.get("delay_s", 0.0) * 1e3, " ms", 3, 0.01)
        self.pol = QCheckBox("Invert polarity"); self.pol.setChecked(ch.get("polarity", 1) < 0)
        form.addRow("Level", self.gain)
        form.addRow("Delay", self.delay)
        form.addRow(self.pol)
        self.hp_type, self.hp_f = _DriverDrive._filter_row(self, form, "High-pass", ch.get("hp"), 2500.0)
        self.lp_type, self.lp_f = _DriverDrive._filter_row(self, form, "Low-pass", ch.get("lp"), 2500.0)
        v.addLayout(form)
        for w in (self.gain, self.delay, self.hp_f, self.lp_f):
            w.valueChanged.connect(self._emit)
        for w in (self.wiring, self.hp_type, self.lp_type):
            w.currentIndexChanged.connect(self._emit)
        self.pol.toggled.connect(self._emit)
        from ..explain import tag
        for w, k in ((box, "xo:drivers"), (self.wiring, "xo:wiring"), (self.gain, "drive:gain"),
                     (self.delay, "drive:delay"), (self.pol, "drive:polarity"), (self.hp_type, "drive:hp"),
                     (self.hp_f, "drive:hp"), (self.lp_type, "drive:lp"), (self.lp_f, "drive:lp")):
            tag(w, k)

    def _emit(self, *_):
        ch = self.ch
        ch["wiring"] = self.wiring.currentData()
        ch["gain_db"] = self.gain.value()
        ch["delay_s"] = self.delay.value() / 1e3
        ch["polarity"] = -1 if self.pol.isChecked() else 1
        hp, lp = self.hp_type.currentData(), self.lp_type.currentData()
        ch["hp"] = [hp[0], hp[1], self.hp_f.value()] if hp else None
        ch["lp"] = [lp[0], lp[1], self.lp_f.value()] if lp else None
        self.changed.emit()


class CrossoverBox(QFrame):
    """Crossover on/off, amplifier voltage and up to two channels."""
    changed = Signal()
    rebuild = Signal()

    def __init__(self, project):
        super().__init__()
        self.project = project
        xo = project.crossover or {}
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 8)
        from ..wrapcheck import WrapCheckBox
        self.on = WrapCheckBox("Use a crossover (channels of drivers)")
        self.on.setChecked(bool(xo.get("enabled") and xo.get("channels")))
        v.addWidget(self.on)
        from ..explain import tag
        tag(self.on, "xo:crossover"); tag(self, "xo:crossover")
        self.on.toggled.connect(self._toggle)
        if not self.on.isChecked():
            return
        form = QFormLayout(); form.setHorizontalSpacing(10)
        self.volt = _spin(0.01, 400, float(xo.get("voltage", 2.83)), " V rms", 2, 0.5)
        self.volt.valueChanged.connect(self._volt)
        tag(self.volt, "drive:voltage")
        form.addRow("Amplifier", self.volt)
        v.addLayout(form)
        owner = {}
        for c, ch in enumerate(xo["channels"]):
            for did in ch.get("drivers", []):
                owner[did] = c
        for c, ch in enumerate(xo["channels"][:MAX_CHANNELS]):
            w = _Channel(c, ch, project.drivers, owner)
            if xo.get("type") == "passive":    # a passive network: its parts live in the crossover editor
                for x in (w.gain, w.hp_type, w.hp_f, w.lp_type, w.lp_f):
                    x.setEnabled(False)
                n = len([q for q in ch.get("network") or [] if q.get("on", True)])
                note = QLabel(f"Passive network ({n} part{'s' if n != 1 else ''}): edit it in the crossover editor.")
                note.setObjectName("dim"); note.setWordWrap(True)
                w.layout().addWidget(note)
            w.changed.connect(self.changed)
            w.membership.connect(self._member)
            v.addWidget(w)
        row = QHBoxLayout()
        from PySide6.QtWidgets import QPushButton
        if len(xo["channels"]) < MAX_CHANNELS:
            add = QPushButton("Add channel"); add.setAutoDefault(False); add.clicked.connect(self._add)
            row.addWidget(add)
        elif len(xo["channels"]) > 1:
            rm = QPushButton("Remove last channel"); rm.setAutoDefault(False); rm.clicked.connect(self._remove)
            row.addWidget(rm)
        row.addStretch(1)
        v.addLayout(row)
        lab = QLabel("Drivers in a channel share its filters, level and delay. Drivers in no channel use their own "
                     "settings below.")
        lab.setObjectName("dim"); lab.setWordWrap(True)
        v.addWidget(lab)

    def _toggle(self, on):
        p = self.project
        if on and not (p.crossover or {}).get("channels"):
            p.crossover = default_crossover(p)
        p.crossover = {**(p.crossover or {}), "enabled": bool(on)}
        self.changed.emit(); self.rebuild.emit()

    def _volt(self, v):
        self.project.crossover["voltage"] = float(v)
        self.changed.emit()

    def _member(self, c, did, on):
        chans = self.project.crossover["channels"]
        for k, ch in enumerate(chans):
            ids = ch.setdefault("drivers", [])
            if k == c and on and did not in ids:
                ids.append(did)
            elif (k != c and on) or (k == c and not on):
                if did in ids:
                    ids.remove(did)
        self.changed.emit(); self.rebuild.emit()

    def _add(self):
        chans = self.project.crossover["channels"]
        chans.append({"name": "High" if chans and chans[0].get("name") == "Low" else f"Channel {len(chans) + 1}",
                      "drivers": [], "wiring": "parallel", "hp": ["lr", 4, 2500.0], "lp": None, "gain_db": 0.0,
                      "delay_s": 0.0, "polarity": 1})
        self.changed.emit(); self.rebuild.emit()

    def _remove(self):
        self.project.crossover["channels"].pop()
        self.changed.emit(); self.rebuild.emit()


class DrivePanel(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)  # debounce spin-box edits
        self._timer.timeout.connect(self.changed)

    def set_document(self, doc):
        while self.v.count():
            w = self.v.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._doc = doc
        p = doc.project
        if p.drivers:
            xb = CrossoverBox(p)
            xb.changed.connect(self._timer.start)
            xb.rebuild.connect(lambda: QTimer.singleShot(0, lambda: self.set_document(self._doc)))
            self.v.addWidget(xb)
        xo = p.crossover or {}
        in_ch = {did: ch.get("name", "") for ch in xo.get("channels", []) for did in ch.get("drivers", [])} \
            if xo.get("enabled") else {}
        for inst in doc.project.drivers:
            w = _DriverDrive(inst)
            if inst.id in in_ch:   # the channel drives it: only its own on/off switch still applies
                for c in (w.volt, w.gain, w.delay, w.pol, w.hp_type, w.hp_f, w.lp_type, w.lp_f):
                    c.setEnabled(False)
                w.setToolTip(f"Driven by the {in_ch[inst.id]} channel")
            w.changed.connect(self._timer.start)
            self.v.addWidget(w)
        if not doc.project.drivers:
            lab = QLabel("No drivers in this project."); lab.setObjectName("dim")
            self.v.addWidget(lab)
