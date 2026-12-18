"""Levels: quick what-if changes to how the speaker is driven, re-evaluated instantly (no FEM solve).

Analysis only changes the drive: each driver on or off, amplifier voltage, level, delay and polarity (per crossover
channel when the crossover is on). Filters, crossover channels and wiring are part of the design and are edited in
Design ▸ Filters & crossover; here they are shown read-only."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (QDoubleSpinBox, QFormLayout, QFrame, QLabel, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)
from ..units import fmt_hz

_SHORT = {"bw": "BW", "lr": "LR"}


def _spin(lo, hi, val, suffix, dec=2, step=0.5):
    s = QDoubleSpinBox()
    s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setValue(val); s.setSuffix(suffix)
    s.setKeyboardTracking(False)
    s.setMinimumWidth(44); s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return s


def filter_text(hp, lp, dsp=None) -> str:
    """'LR4 high-pass 30 Hz · BW2 low-pass 80 Hz · High shelf 250 Hz, -7.0 dB, Q 0.50' or 'no filters'. dsp: the
    channel's DSP blocks (EQ, shelves...), listed after its crossover filters."""
    from speakersim.crossover.dsp import describe
    out = []
    for spec, name in ((hp, "high-pass"), (lp, "low-pass")):
        if spec:
            out.append(f"{_SHORT.get(spec[0], spec[0])}{int(spec[1])} {name} {fmt_hz(float(spec[2]))}")
    out += [describe(b) for b in dsp or [] if b.get("on", True)]
    return " · ".join(out) or "no filters"


def _dim(text):
    lab = QLabel(text); lab.setObjectName("dim"); lab.setWordWrap(True)
    lab.setMinimumWidth(40); lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # wrap, never widen
    return lab


def _check(text):
    from ..wrapcheck import WrapCheckBox
    return WrapCheckBox(text)


class _DriverDrive(QFrame):
    """One driver: on/off always; voltage, level, delay and polarity when no crossover channel drives it."""
    changed = Signal()

    def __init__(self, inst, channel=None, passive=False):
        super().__init__()
        self.inst = inst
        d = inst.drive
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 8)
        v.addWidget(QLabel(f"<b>{inst.label}</b>"))
        self.enabled = self.volt = self.gain = self.delay = self.pol = None
        if passive:     # no coil, no amplifier: voltage, level, delay and polarity would do nothing
            v.addWidget(_dim("Passive radiator: moved by the air in the box, not by an amplifier. It follows the "
                             "drivers' settings."))
            return
        form = QFormLayout()
        form.setHorizontalSpacing(10)
        self.enabled = _check("Plays (switch off to hear the others alone)"); self.enabled.setChecked(d.enabled)
        form.addRow(self.enabled)
        if channel is None:
            self.volt = _spin(0.01, 400, d.voltage, " V rms", 2, 0.5)
            self.gain = _spin(-60, 30, d.gain_db, " dB", 1, 0.5)
            self.delay = _spin(0, 100, d.delay_s * 1e3, " ms", 3, 0.1)
            self.pol = _check("Invert polarity"); self.pol.setChecked(d.polarity < 0)
            form.addRow("Voltage", self.volt)
            form.addRow("Level", self.gain)
            form.addRow("Delay", self.delay)
            form.addRow(self.pol)
            if d.hp or d.lp:     # set in an older version, where filters were edited here
                form.addRow("Filters", _dim(filter_text(d.hp, d.lp) + " (from an older version of the project)"))
        else:
            form.addRow(_dim(f"Driven by the {channel} channel."))
        v.addLayout(form)
        from ..explain import tag
        tag(self.enabled, "drive:enabled")
        self.enabled.toggled.connect(self._emit)
        for w, k in ((self.volt, "drive:voltage"), (self.gain, "drive:gain"), (self.delay, "drive:delay")):
            if w is not None:
                tag(w, k); w.valueChanged.connect(self._emit)
        if self.pol is not None:
            tag(self.pol, "drive:polarity"); self.pol.toggled.connect(self._emit)

    def _emit(self, *_):
        d = self.inst.drive
        d.enabled = self.enabled.isChecked()
        if self.volt is not None:
            d.voltage = self.volt.value()
            d.gain_db = self.gain.value()
            d.delay_s = self.delay.value() / 1e3
            d.polarity = -1 if self.pol.isChecked() else 1
        self.changed.emit()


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
    lo = [i.id for i in project.drivers if i.id not in tw and kind(i) != "passive"]   # radiators: no amplifier
    chans = [{"name": "Low", "drivers": lo, "wiring": "parallel", "hp": None, "lp": ["lr", 4, 2500.0] if tw else None,
              "gain_db": 0.0, "delay_s": 0.0, "polarity": 1}]
    if tw:
        chans.append({"name": "High", "drivers": tw, "wiring": "parallel", "hp": ["lr", 4, 2500.0], "lp": None,
                      "gain_db": 0.0, "delay_s": 0.0, "polarity": 1})
    return {"enabled": True, "voltage": 2.83, "channels": chans}


class _Channel(QFrame):
    """One crossover channel: level (active crossovers), delay and polarity; its drivers and filters read-only."""
    changed = Signal()

    def __init__(self, ch, drivers, passive):
        super().__init__()
        self.ch = ch
        v = QVBoxLayout(self); v.setContentsMargins(0, 4, 0, 8)
        v.addWidget(QLabel(f"<b>{ch.get('name', 'Channel')}</b> channel"))
        form = QFormLayout(); form.setHorizontalSpacing(10)
        names = [i.label for i in drivers if i.id in ch.get("drivers", [])]
        form.addRow("Drivers", _dim(", ".join(names) or "none"))
        if passive:
            n = len([q for q in ch.get("network") or [] if q.get("on", True)])
            form.addRow("Filters", _dim(f"passive network, {n} part{'s' if n != 1 else ''}"))
        else:
            form.addRow("Filters", _dim(filter_text(ch.get("hp"), ch.get("lp"), ch.get("dsp"))))
        self.gain = None
        if not passive:     # a passive network sets its own level (L-pad)
            self.gain = _spin(-60, 30, ch.get("gain_db", 0.0), " dB", 1, 0.5)
            form.addRow("Level", self.gain)
            self.gain.valueChanged.connect(self._emit)
        self.delay = _spin(0, 100, ch.get("delay_s", 0.0) * 1e3, " ms", 3, 0.01)
        self.pol = _check("Invert polarity"); self.pol.setChecked(ch.get("polarity", 1) < 0)
        form.addRow("Delay", self.delay)
        form.addRow(self.pol)
        v.addLayout(form)
        self.delay.valueChanged.connect(self._emit)
        self.pol.toggled.connect(self._emit)
        from ..explain import tag
        for w, k in ((self.gain, "drive:gain"), (self.delay, "drive:delay"), (self.pol, "drive:polarity")):
            if w is not None:
                tag(w, k)

    def _emit(self, *_):
        if self.gain is not None:
            self.ch["gain_db"] = self.gain.value()
        self.ch["delay_s"] = self.delay.value() / 1e3
        self.ch["polarity"] = -1 if self.pol.isChecked() else 1
        self.changed.emit()


class DrivePanel(QWidget):
    changed = Signal()
    editCrossover = Signal()      # "Edit filters & crossover in Design"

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
        if not p.drivers:
            self.v.addWidget(_dim("No drivers in this project."))
            return
        xo = p.crossover or {}
        on = bool(xo.get("enabled") and xo.get("channels"))
        self.v.addWidget(_dim("Try levels, delay, polarity and switching drivers off: every graph updates at once, "
                              "and the changes are saved with the project. Filters and the crossover are part of "
                              "the design."))
        b = QPushButton("Edit in Design ▸"); b.setAutoDefault(False)
        b.setToolTip("Edit filters, channels and wiring in the crossover editor")
        b.clicked.connect(self.editCrossover)
        from ..explain import tag
        tag(b, "xo:crossover")
        self.v.addWidget(b)
        in_ch = {}
        if on:
            box = QWidget(); form = QFormLayout(box); form.setContentsMargins(0, 8, 0, 0); form.setHorizontalSpacing(10)
            kind = "passive" if xo.get("type") == "passive" else "active"
            form.addRow("Crossover", _dim(f"{kind}, {len(xo['channels'])} channel{'s' if len(xo['channels']) != 1 else ''}"))
            volt = _spin(0.01, 400, float(xo.get("voltage", 2.83)), " V rms", 2, 0.5)
            volt.valueChanged.connect(lambda val: (xo.__setitem__("voltage", float(val)), self._timer.start()))
            tag(volt, "drive:voltage")
            form.addRow("Drive level", volt)
            self.v.addWidget(box)
            for ch in xo["channels"]:
                w = _Channel(ch, p.drivers, xo.get("type") == "passive")
                w.changed.connect(self._timer.start)
                self.v.addWidget(w)
                for did in ch.get("drivers", []):
                    in_ch[did] = ch.get("name", "")
        from speakersim.drivers import DriverLibrary
        lib = DriverLibrary()

        def is_passive(inst):
            try:
                return lib.get(inst.driver_id).kind == "passive"
            except Exception:  # noqa: BLE001 - a driver missing from the library keeps its controls
                return False
        for inst in p.drivers:
            w = _DriverDrive(inst, in_ch.get(inst.id), passive=is_passive(inst))
            w.changed.connect(self._timer.start)
            self.v.addWidget(w)
