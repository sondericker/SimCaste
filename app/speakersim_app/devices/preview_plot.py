"""The A/B preview graph shared by the plug, horn and cover designers: the curves as the level the driver makes at
2.83 V and 1 m on a flat baffle (pressure per unit cone acceleration from the 2D solver x the driver's acceleration
from its T/S data), or as the change from the bare driver; with one of the project's measured SPL curves over the
level view, and the measurement setup the curve was taken under (post/measurement.py: test box, mic distance, gate,
smoothing) applied to the level view so the two compare like for like."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QSpinBox)

from speakersim.post import measurement as ms

from .. import theme
from ..analysis import plotkit
from ..units import LENGTH

VOLTS = 2.83
VIEWS = {"spl": f"Level at {VOLTS} V, 1 m", "delta": "Change from the bare driver"}


def ticker(sweeps, progress):
    """A tick(f) for axisym.sweep that reports the done share of all the sweeps' work (sweeps: the frequency lists
    of the sweeps about to run) to progress(fraction); None when there is nothing to report to."""
    if progress is None:
        return None
    from speakersim.fem.axisym import work
    total = float(sum(work(F).sum() for F in sweeps)) or 1.0
    done = [0.0]

    def tick(f):
        done[0] += float(work([f])[0])
        progress(min(done[0] / total, 1.0))
    return tick


class PreviewProgress:
    """For the device designers: the preview button doubles as Stop while a preview runs, and the status line shows
    how far it is, how long it has taken and about how long is left. The dialog has run_btn, status, _job (the
    future), _run_preview() and _check() (polled)."""

    RUN_TEXT = "Preview the response"

    def _preview_clicked(self):
        if getattr(self, "_job", None) is not None:
            self._cancel.set()
            self.run_btn.setEnabled(False)
            self.run_btn.setText("Stopping…")
            return
        self._run_preview()

    def _start_progress(self):
        import threading
        import time
        self._cancel = threading.Event()
        self._frac = 0.0
        self._t0 = time.monotonic()
        self.run_btn.setMinimumWidth(max(self.run_btn.minimumWidth(), self.run_btn.sizeHint().width()))
        self.run_btn.setText("Stop")
        self.run_btn.setToolTip("Stop this preview")
        self.run_btn.setEnabled(True)

    def _on_progress(self, frac):
        self._frac = float(frac)

    def _progress_kw(self):
        return {"progress": self._on_progress, "cancel": self._cancel.is_set}

    def _show_progress(self):
        import time
        if self._cancel.is_set():
            self.status.setText("Stopping after the frequency being solved…")
            return
        el = time.monotonic() - self._t0
        txt = f"{self._solving_text} {100 * self._frac:.0f} % · {el:.0f} s so far"
        if self._frac >= 0.04:
            left = el * (1 - self._frac) / self._frac
            txt += f", about {left:.0f} s left" if left >= 1 else ", almost done"
        self.status.setText(txt)

    def _stop_preview(self):
        """Closing the dialog: a running preview stops after its current frequency (instead of solving on
        in the background for a dialog that is gone)."""
        ev = getattr(self, "_cancel", None)
        if ev is not None:
            ev.set()

    def _end_progress(self):
        self.run_btn.setText(self.RUN_TEXT)
        self.run_btn.setToolTip(getattr(self, "_run_tip", ""))
        self.run_btn.setEnabled(True)


def drive_acceleration(drv, f):
    """The cone's acceleration (m/s^2, complex) at VOLTS on a flat baffle, or None when the driver's data can't give
    it (a missing T/S value)."""
    try:
        from speakersim.lumped.reference import infinite_baffle
        a = infinite_baffle(drv, np.asarray(f, float), VOLTS)["a"]
    except Exception:  # noqa: BLE001 - incomplete T/S data: the graph falls back to relative levels
        return None
    return a if np.all(np.isfinite(a)) and np.all(np.abs(a) > 0) else None


class SetupDialog(QDialog):
    """Edit a measurement setup: the baffle (endless or a test box), where the driver sits on it, the microphone,
    the gate, smoothing, voltage and temperature."""

    def __init__(self, setup: "ms.Setup", units: str = "in", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Measurement setup")
        self.units = units
        sc, lab, dec = LENGTH[units]
        form = QFormLayout(self)
        self.setProperty("eli5", "param:measurement_setup")
        intro = QLabel("The conditions the measured curve was taken under, applied to the preview so the two "
                       "compare like for like. Nothing is measured here.")
        intro.setWordWrap(True)
        form.addRow(intro)
        self.baffle = QComboBox()
        self.baffle.addItem("Endless baffle (2π)", "infinite")
        self.baffle.addItem("Front of a closed test box", "box")
        self.baffle.setCurrentIndex(0 if setup.baffle == "infinite" else 1)
        self.baffle.setToolTip("Where the driver was mounted")
        form.addRow("Baffle", self.baffle)

        def length(v, lo, hi, tip):
            w = QDoubleSpinBox()
            w.setDecimals(dec); w.setRange(lo / sc, hi / sc); w.setSuffix(f" {lab}")
            w.setValue(v / sc); w.setToolTip(tip)
            return w

        def number(v, lo, hi, suffix, decimals, tip):
            w = QDoubleSpinBox()
            w.setDecimals(decimals); w.setRange(lo, hi); w.setSuffix(suffix); w.setValue(v); w.setToolTip(tip)
            return w

        d = ms.Setup()
        self.width = length(setup.width or 0.25, 0.05, 5.0, "Width of the box front")
        self.height = length(setup.height or 0.4, 0.05, 5.0, "Height of the box front")
        self.depth = length(setup.depth or 0.25, 0.02, 5.0, "Depth of the box behind the front")
        self.x = number(100 * setup.x, 1, 99, " %", 0, "Driver center from the left, % of the width")
        self.y = number(100 * setup.y, 1, 99, " %", 0, "Driver center from the bottom, % of the height")
        self.box_rows = [self.width, self.height, self.depth, self.x, self.y]
        form.addRow("Width", self.width)
        form.addRow("Height", self.height)
        form.addRow("Depth", self.depth)
        form.addRow("Driver across", self.x)
        form.addRow("Driver up", self.y)
        self.distance = number(setup.distance, 0.1, 10.0, " m", 2, "Microphone distance from the driver")
        form.addRow("Mic distance", self.distance)
        self.gate = number(setup.gate_ms, 0, 100, " ms", 1, "Time gate; 0 for none")
        form.addRow("Gate", self.gate)
        self.smooth = QComboBox()
        for n, txt in ((0, "None"), (24, "1/24 octave"), (12, "1/12 octave"), (6, "1/6 octave"), (3, "1/3 octave")):
            self.smooth.addItem(txt, n)
        i = self.smooth.findData(int(setup.smoothing))
        self.smooth.setCurrentIndex(max(i, 0))
        self.smooth.setToolTip("Smoothing the curve was published with")
        form.addRow("Smoothing", self.smooth)
        self.splice = number(setup.splice_hz, 0, 2000, " Hz", 0, "Near-field measured below this; 0 for none")
        self.splice.setSpecialValueText("None")
        form.addRow("Near-field below", self.splice)
        self.voltage = number(setup.voltage or d.voltage, 0.1, 100, " V", 2, "Drive voltage")
        form.addRow("Voltage", self.voltage)
        self.temp = number(setup.temperature, -10, 45, " °C", 0, "Air temperature")
        form.addRow("Temperature", self.temp)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.baffle.currentIndexChanged.connect(self._sync)
        self._sync()

    def _sync(self, *_):
        box = self.baffle.currentData() == "box"
        for w in self.box_rows:
            w.setEnabled(box)

    def setup(self) -> "ms.Setup":
        sc = LENGTH[self.units][0]
        box = self.baffle.currentData() == "box"
        s = ms.Setup(name="Custom", baffle="box" if box else "infinite",
                     width=self.width.value() * sc if box else 0.0, height=self.height.value() * sc if box else 0.0,
                     depth=self.depth.value() * sc if box else 0.0, x=self.x.value() / 100, y=self.y.value() / 100,
                     distance=self.distance.value(), gate_ms=self.gate.value(), smoothing=self.smooth.currentData(),
                     splice_hz=self.splice.value(), voltage=self.voltage.value(), temperature=self.temp.value())
        s.check()
        return s


class PreviewView:
    """A row with the view choice (+ the measured curve and its measurement setup) and the drawing of the preview
    curves into a graph. measurement: the project's saved setup record (a dict, updated in place)."""

    def __init__(self, graph, drv, references=None, parent=None, measurement=None, units: str = "in"):
        self.graph, self.drv = graph, drv
        self.parent, self.units = parent, units
        self.record = measurement if measurement is not None else {}
        try:
            self.setup = ms.Setup.from_record(self.record) if self.record else ms.PRESETS["endless"]
            self.setup.check()
        except (TypeError, ValueError):
            self.setup = ms.PRESETS["endless"]
        self.refs = [r for r in (references or []) if r.get("kind") == "spl"]
        self.row = QHBoxLayout()
        self.view = QComboBox(parent)
        for k, txt in VIEWS.items():
            self.view.addItem(txt, k)
        self.view.setToolTip("Absolute level, or the change the device makes")
        self.measured = QComboBox(parent)
        self.measured.addItem("No measured curve", None)
        for k, r in enumerate(self.refs):
            self.measured.addItem(f"Measured: {r['name']}", k)
        self.measured.setToolTip("A measured curve of this project, over the level")
        self.setup_box = QComboBox(parent)
        self.setup_box.setToolTip("Baffle, mic, gate and smoothing of the measurement")
        from ..explain import tag
        tag(self.setup_box, "param:measurement_setup")
        self._fill_setups()
        self.row.addWidget(QLabel("Show"))
        self.row.addWidget(self.view)
        self.row.addWidget(self.measured, 1)
        self.row.addWidget(QLabel("Setup"))
        self.row.addWidget(self.setup_box, 1)
        self.status = QLabel("")
        self.status.setObjectName("dim")
        self.row.addWidget(self.status)
        self.measured.setVisible(bool(self.refs))
        if self.refs:
            self.measured.setCurrentIndex(1)
        self.view.currentIndexChanged.connect(self.draw)
        self.measured.currentIndexChanged.connect(self.draw)
        self.setup_box.activated.connect(self._setup_chosen)
        self._data = None
        self._label = None          # (QLabel, prefix, suffix): the dialog's status line, kept up to date
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job = None            # (key, future) of the baffle factor being computed
        self._factor = {}           # key -> (nf, nang) baffle factor
        self._progress = 0.0
        self._poll = QTimer(parent)
        self._poll.timeout.connect(self._check)
        if drive_acceleration(self.drv, np.array([1000.0])) is None:     # no T/S data: no absolute level
            self.view.setItemText(self.view.findData("spl"), "Relative level (no T/S data)")

    def widgets(self):
        return (self.view, self.measured, self.setup_box)

    # ---------------------------------------------------------------- the setup
    def _fill_setups(self):
        b = self.setup_box
        b.blockSignals(True)
        b.clear()
        current = self.setup.to_record()
        hit = -1
        for k, s in ms.PRESETS.items():
            b.addItem(s.name, k)
            if s.to_record() == current:
                hit = b.count() - 1
        if hit < 0:
            b.addItem(self._describe(self.setup), "custom")
            hit = b.count() - 1
        b.addItem("Edit the setup…", "edit")
        b.setCurrentIndex(hit)
        b.blockSignals(False)

    def _describe(self, s) -> str:
        if s.baffle == "infinite":
            where = "endless baffle"
        else:
            sc, lab, dec = LENGTH[self.units]
            where = f"box {s.width / sc:.{min(dec, 1)}f} × {s.height / sc:.{min(dec, 1)}f} {lab}"
        bits = [f"Custom: {where}", f"{s.distance:g} m"]
        if s.gate_ms:
            bits.append(f"gated {s.gate_ms:g} ms")
        if s.smoothing:
            bits.append(f"1/{s.smoothing} oct")
        if s.splice_hz:
            bits.append(f"near-field < {s.splice_hz:g} Hz")
        return ", ".join(bits)

    def _setup_chosen(self, i):
        key = self.setup_box.itemData(i)
        if key == "edit":
            dlg = SetupDialog(self.setup, self.units, self.parent)
            try:
                ok = dlg.exec()
                new = dlg.setup() if ok else None
            except ValueError:
                new = None
            if new is None:
                self._fill_setups()
                return
            self.set_setup(new)
        elif key in ms.PRESETS:
            self.set_setup(ms.PRESETS[key])

    def set_setup(self, s):
        """Use this setup (and keep it in the project's record)."""
        self.setup = s
        self.record.clear()
        if s.to_record() != ms.PRESETS["endless"].to_record():
            self.record.update(s.to_record())
        self._fill_setups()
        self.draw()

    def _angles(self, curves):
        return tuple(sorted({float(c[7]) if len(c) > 7 else 0.0 for c in curves}))

    def _key(self, f, angles):
        return (tuple(sorted(self.setup.to_record().items())), len(f), float(f[0]), float(f[-1]), angles)

    def _start(self, f, angles):
        key = self._key(f, angles)
        if self._job is not None:
            if self._job[0] == key:
                return
            self._job[1].cancel()
        self._progress = 0.0
        s, a = self.setup, float(self.drv.piston_radius)

        def work():
            return ms.baffle_factor(s, a, f, angles, progress=lambda x: setattr(self, "_progress", x))
        self._job = (key, self._pool.submit(work))
        self._poll.start(200)

    def _check(self):
        if self._job is None:
            self._poll.stop()
            return
        key, fut = self._job
        if not fut.done():
            self.status.setText(f"Setting up the test box… {100 * self._progress:.0f} %")
            return
        self._poll.stop()
        self._job = None
        try:
            self._factor[key] = fut.result()
            self.status.setText("")
        except Exception as e:  # noqa: BLE001 - the preview stays on the endless baffle
            self.status.setText(f"The test box failed: {e}")
            self._factor[key] = None
        self.draw()

    def busy(self) -> bool:
        return self._job is not None

    def shutdown(self):
        self._poll.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _level(self, f, H, a, angle, angles):
        """The level (dB SPL) of a curve under the setup, or None while its box is being computed."""
        s = self.setup
        accel = a * (s.voltage / VOLTS)
        if ms.is_plain(s):
            return 20 * np.log10(np.abs(H * accel) / 2e-5)
        F = None
        if s.baffle == "box":
            key = self._key(f, angles)
            if key not in self._factor:
                self._start(f, angles)
                return None
            F = self._factor[key]
            if F is None:
                F = np.ones((len(f), len(angles)))
            F = F[:, [angles.index(angle)]]
        p = ms.apply(s, f, H, float(self.drv.piston_radius), accel / s.voltage, (angle,), factor=F)
        return 20 * np.log10(np.abs(p[:, 0]) / 2e-5)

    def set_curves(self, f, curves):
        """curves: [(H [n] complex: pressure per unit acceleration at 1 m, H of the bare driver at the same angle,
        name, color, width, style, is_bare[, angle in degrees, 0 when missing])]."""
        self._data = (np.asarray(f, float), curves)
        self.draw()

    def clear(self):
        self._data = None
        self.graph.getPlotItem().clear()

    def draw(self, *_):
        pi = self.graph.getPlotItem()
        pi.clear()
        if self._data is None:
            return
        f, curves = self._data
        delta = self.view.currentData() == "delta"
        self.measured.setEnabled(not delta)
        a = None if delta else drive_acceleration(self.drv, f)
        self.setup_box.setEnabled(not delta and a is not None)
        angles = self._angles(curves)
        if delta:
            unit = "dB re bare"
        elif a is not None:
            unit = "dB SPL"
        else:
            unit = "dB re bare at the bottom"
        pi.setLabel("left", f"Level ({unit})", color=theme.current().text_dim)
        ref0 = None
        waiting = False
        for c in curves:
            H, Hb, name, col, width, style, is_bare = c[:7]
            if delta:
                if is_bare:
                    continue
                y = 20 * np.log10(np.abs(H) / np.abs(Hb))
            elif a is not None:
                y = self._level(f, H, a, float(c[7]) if len(c) > 7 else 0.0, angles)
                if y is None:
                    waiting = True
                    continue
            else:
                ref0 = ref0 if ref0 is not None else np.abs(Hb[0])
                y = 20 * np.log10(np.abs(H) / ref0)
            pi.plot(f, y, pen=plotkit.pen(color=col, width=width, style=style), name=name)
        if waiting:
            self.status.setText("Setting up the test box…")
        if self._label is not None:
            lab, pre, suf = self._label
            lab.setText(pre + self.note() + suf)
        if delta:
            pi.addLine(y=0, pen=plotkit.pen(color=theme.current().text_dim, width=1, style="dot"))
        k = self.measured.currentData()
        if not delta and a is not None and k is not None:
            from speakersim.post import reference
            r = self.refs[k]
            fr, yr = reference.curve(r)
            sel = (fr >= f[0] / 1.05) & (fr <= f[-1] * 1.05)
            if sel.sum() >= 2:
                pi.plot(fr[sel], yr[sel], pen=plotkit.pen(color=theme.current().text, width=1.8, style="dashdot"),
                        name=f"Measured: {r['name']}")

    def describe(self, label, prefix: str = "", suffix: str = ""):
        """Write prefix + note() + suffix to the dialog's status label, now and whenever the view or setup changes."""
        self._label = (label, prefix, suffix)
        label.setText(prefix + self.note() + suffix)

    def note(self) -> str:
        """A line for the dialog's status: what the level view is (empty in the delta view)."""
        if self.view.currentData() == "delta" or self._data is None:
            return ""
        if drive_acceleration(self.drv, self._data[0]) is None:
            return "Levels relative (the driver's T/S data is incomplete). "
        s = self.setup
        if ms.is_plain(s):
            return f"Level from the driver's T/S data at {s.voltage:g} V on an endless flat baffle. "
        where = "an endless baffle" if s.baffle == "infinite" else "the test box (taken as for a flat piston)"
        extra = "".join([f", gated {s.gate_ms:g} ms" if s.gate_ms else "",
                         f", 1/{s.smoothing} oct" if s.smoothing else "",
                         f", near-field below {s.splice_hz:g} Hz" if s.splice_hz else ""])
        return f"Level at {s.voltage:g} V, {s.distance:g} m on {where}{extra}. "
