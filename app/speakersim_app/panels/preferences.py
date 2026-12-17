"""Settings dialog (app menu ▸ Settings… on macOS, Edit ▸ Settings… elsewhere)."""
from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
                               QVBoxLayout)

from .. import theme
from ..theme import COMPANY, PRODUCT

DEFAULT_FEM_FMAX = 250.0
UNITS = [("in", "Inches (in)"), ("mm", "Millimeters (mm)"), ("cm", "Centimeters (cm)")]
SMOOTHING = [("Off", 0.0), ("1/48 octave", 1 / 48), ("1/24 octave", 1 / 24), ("1/12 octave", 1 / 12),
             ("1/6 octave", 1 / 6), ("1/3 octave", 1 / 3), ("1/2 octave", 0.5), ("1 octave", 1.0)]
DRIVE_LEVELS = [(2.83, "2.83 V (1 W into 8 Ω)"), (2.0, "2.00 V (1 W into 4 Ω)"), (1.0, "1.00 V")]


def fem_fmax_auto() -> bool:
    """Settings > Simulation: pick the cut-over from the box type (default on)."""
    s = QSettings(COMPANY, PRODUCT)
    if not s.value("sim/fem_fmax_v2"):
        # the default moved from 1000 Hz to automatic / 250 Hz (2026-12-02); Settings used to store the old default
        # on every OK, so start everyone once from the new one
        s.setValue("sim/fem_fmax", DEFAULT_FEM_FMAX)
        s.setValue("sim/fem_fmax_v2", True)
    v = s.value("sim/fem_fmax_auto", True)
    return v is True or str(v).lower() in ("true", "1", "yes")


def fem_fmax_default(project=None) -> float:
    """The cut-over a design starts with (Hz; 0 = 3D FEM solver over the whole range): automatic from the box type
    (speakersim.project.estimate.auto_fem_fmax) unless the user fixed a value in Settings."""
    if fem_fmax_auto():
        from speakersim.project.estimate import auto_fem_fmax
        return auto_fem_fmax(project)
    s = QSettings(COMPANY, PRODUCT)
    try:
        return float(s.value("sim/fem_fmax", DEFAULT_FEM_FMAX))
    except (TypeError, ValueError):
        return DEFAULT_FEM_FMAX


def units_preference() -> str:
    u = QSettings(COMPANY, PRODUCT).value("units", "in")
    return u if u in dict(UNITS) else "in"


def default_smoothing_oct() -> float:
    """Graph smoothing the Analysis view starts with (fraction of an octave, 0 = off)."""
    try:
        v = float(QSettings(COMPANY, PRODUCT).value("analysis/smoothing_oct", 1 / 12))
    except (TypeError, ValueError):
        v = 1 / 12
    return min((x for _t, x in SMOOTHING), key=lambda x: abs(x - v))


def default_drive_voltage() -> float:
    """Drive level (V rms) for new designs: 2.83 V is the industry reference (1 W into 8 Ω)."""
    try:
        v = float(QSettings(COMPANY, PRODUCT).value("design/drive_voltage", 2.83))
    except (TypeError, ValueError):
        v = 2.83
    return v if v > 0 else 2.83


def gpu_preference() -> bool:
    """The user's GPU switch (default on: used whenever the GPU libraries and a card are present)."""
    v = QSettings(COMPANY, PRODUCT).value("sim/gpu", True)
    return v is True or str(v).lower() in ("true", "1", "yes")


def solver_choice() -> str:
    """'gpu' when the user allows it AND the GPU libraries work on this computer, else 'cpu'."""
    if not gpu_preference():
        return "cpu"
    try:
        from speakersim.fem import gpu
        return "gpu" if gpu.status()["available"] else "cpu"
    except Exception:  # noqa: BLE001
        return "cpu"


class AudioPrefs:
    """Settings ▸ Audio: the output the app plays through (the large-signal listening test)."""

    def __init__(self, page):
        from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton
        from PySide6.QtMultimedia import QMediaDevices
        v = QVBoxLayout(page)
        form = QFormLayout()
        self.out = QComboBox()
        self.out.addItem("System default", "")
        for d in QMediaDevices.audioOutputs():
            self.out.addItem(d.description(), bytes(d.id()).decode(errors="ignore"))
        want = QSettings(COMPANY, PRODUCT).value("audio/output", "", str) or ""
        self.out.setCurrentIndex(max(self.out.findData(want), 0))
        self.out.setToolTip("Where SimCaste plays sound")
        row = QHBoxLayout()
        row.addWidget(self.out, 1)
        self.test = QPushButton("Test")
        self.test.setToolTip("A short quiet tone on this output")
        self.test.clicked.connect(self._test)
        row.addWidget(self.test)
        form.addRow("Output", row)
        v.addLayout(form)
        note = QLabel("Used by Listen (large-signal analysis): music played through the simulated speaker, the "
                      "clean version against the distorted ones. Headphones or a good speaker make the "
                      "differences easier to hear. The volume slider in the player starts at 60 %.")
        note.setWordWrap(True); note.setStyleSheet(f"color:{theme.current().text_dim}")
        v.addWidget(note)
        v.addStretch(1)
        self._sink = None

    def _device(self):
        from PySide6.QtMultimedia import QMediaDevices
        want = self.out.currentData() or ""
        for d in QMediaDevices.audioOutputs():
            if want and bytes(d.id()).decode(errors="ignore") == want:
                return d
        return QMediaDevices.defaultAudioOutput()

    def _test(self):
        """Half a second of a quiet 440 Hz tone (faded in and out) on the chosen output."""
        import numpy as np
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink
        fmt = QAudioFormat()
        fmt.setSampleRate(48000); fmt.setChannelCount(1); fmt.setSampleFormat(QAudioFormat.Int16)
        t = np.arange(24000) / 48000.0
        env = np.minimum(1.0, np.minimum(t, 0.5 - t) / 0.05)
        y = (0.2 * 32767 * env * np.sin(2 * np.pi * 440 * t)).astype("<i2")
        self._buf = QBuffer()
        self._buf.setData(QByteArray(y.tobytes()))
        self._buf.open(QIODevice.ReadOnly)
        if self._sink is not None:
            self._sink.stop()
        self._sink = QAudioSink(self._device(), fmt)
        self._sink.start(self._buf)

    def save(self):
        if self._sink is not None:
            self._sink.stop()
        QSettings(COMPANY, PRODUCT).setValue("audio/output", self.out.currentData() or "")


class PreferencesDialog(QDialog):
    def __init__(self, parent=None, project=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setProperty("eli5", "sweep:fem_fmax")
        self.project = project
        self.applied_to_project = False
        self.setMinimumWidth(620)
        outer = QVBoxLayout(self)
        from PySide6.QtWidgets import QComboBox, QTabWidget, QWidget
        self.units_changed = False
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)
        gen = QWidget(); gv = QVBoxLayout(gen)
        uf = QFormLayout()
        self.units = QComboBox()
        for k, txt in UNITS:
            self.units.addItem(txt, k)
        self.units.setCurrentIndex(max(self.units.findData(units_preference()), 0))
        self.units.setToolTip("Units for every length SimCaste shows")
        uf.addRow("Length units", self.units)
        from ..units import TEMP_UNITS, temp_unit
        self.temp = QComboBox()
        for k, txt in TEMP_UNITS.items():
            self.temp.addItem(txt, k)
        self.temp.setCurrentIndex(max(self.temp.findData(temp_unit()), 0))
        self.temp.setToolTip("Voice-coil temperatures in °C (rises in K) or °F")
        uf.addRow("Temperature", self.temp)
        gv.addLayout(uf)
        unote = QLabel("Box sizes, port lengths, driver positions and distances are shown in these units everywhere. "
                       "Box volumes follow: cubic feet (ft³) with inches, liters with metric units. Driver data "
                       "stays as datasheets print it (Vas in liters, Sd in cm², Xmax in mm). Results never change: "
                       "the simulation always works in SI units.")
        unote.setWordWrap(True); unote.setStyleSheet(f"color:{theme.current().text_dim}")
        gv.addWidget(unote)
        gv.addSpacing(10)
        dh = QLabel("<b>Defaults</b>"); gv.addWidget(dh)
        df = QFormLayout()
        self.smooth = QComboBox()
        for txt, x in SMOOTHING:
            self.smooth.addItem(txt, x)
        self.smooth.setCurrentIndex(max(self.smooth.findData(default_smoothing_oct()), 0))
        self.smooth.setToolTip("Smoothing the Analysis graphs start with")
        df.addRow("Graph smoothing", self.smooth)
        self.drive = QComboBox()
        for v_, txt in DRIVE_LEVELS:
            self.drive.addItem(txt, v_)
        dv = default_drive_voltage()
        self.drive.setCurrentIndex(min(range(len(DRIVE_LEVELS)), key=lambda i: abs(DRIVE_LEVELS[i][0] - dv)))
        self.drive.setToolTip("Amplifier voltage for new designs")
        df.addRow("Drive level", self.drive)
        gv.addLayout(df)
        dnote = QLabel("Sensitivity and SPL graphs are quoted at this voltage, 1 m from the speaker in free field "
                       "(the industry reference is 2.83 V, which is 1 W into 8 Ω). Projects keep their own level; "
                       "this sets the one new designs start with.")
        dnote.setWordWrap(True); dnote.setStyleSheet(f"color:{theme.current().text_dim}")
        gv.addWidget(dnote)
        gv.addSpacing(10)
        from ..explain import eli5_flash_enabled
        self.flash_cb = QCheckBox("Flash the Explain button when something you pick can be explained")
        self.flash_cb.setChecked(eli5_flash_enabled())
        gv.addWidget(self.flash_cb)
        fnote = QLabel("Off: the button still lights up quietly, it just doesn't blink. (It only ever blinks during "
                       "the first minute after SimCaste starts.)")
        fnote.setWordWrap(True); fnote.setStyleSheet(f"color:{theme.current().text_dim}")
        gv.addWidget(fnote)
        gv.addStretch(1)
        sim = QWidget(); v = QVBoxLayout(sim)
        self.tabs.addTab(gen, "General")
        self.tabs.addTab(sim, "Simulation")
        aud = QWidget()
        self.audio = AudioPrefs(aud)
        self.tabs.addTab(aud, "Audio")
        form = QFormLayout()
        self.auto_cut = QCheckBox("Choose automatically from the box type (recommended)")
        self.auto_cut.setChecked(fem_fmax_auto())
        self.auto_cut.setToolTip("Sealed/ported 250 Hz, bandpass 400 Hz, lines 500 Hz")
        form.addRow(self.auto_cut)
        self.cut = QDoubleSpinBox(); self.cut.setRange(0, 20000); self.cut.setDecimals(0); self.cut.setSingleStep(250)
        self.cut.setSuffix(" Hz"); self.cut.setSpecialValueText("everything (slow)")
        s0 = QSettings(COMPANY, PRODUCT)
        fem_fmax_auto()
        self.cut.setValue(float(s0.value("sim/fem_fmax", DEFAULT_FEM_FMAX)))
        self.cut.setEnabled(not self.auto_cut.isChecked())
        self.auto_cut.toggled.connect(lambda on: self.cut.setEnabled(not on))
        self.cut.setToolTip("3D FEM below this, the chosen solver above")
        form.addRow("3D FEM limit", self.cut)
        v.addLayout(form)
        anote = QLabel("Automatic: sealed and ported boxes 250 Hz (nearly everything they do is below it); "
                       "bandpass 400 Hz; transmission lines and para-flex 500 Hz (their line resonances sit in the "
                       "low midrange). Untick to use one fixed value for every design.")
        anote.setWordWrap(True); anote.setStyleSheet(f"color:{theme.current().text_dim}")
        v.addWidget(anote)
        v.addSpacing(6)
        note = QLabel(
            "SimCaste is a hybrid solver. Below the 3D FEM limit the full 3D FEM simulation is used: it captures "
            "the box, port, line and room exactly. Above it, the Solver chosen on the Simulation page takes over "
            "(baffled piston, 1D box & line model, BEM radiation or the transient solver), blended smoothly."
            "\n\n"
            "Raise it to run the 3D FEM solver higher (or choose the All 3D FEM solver for 3D everywhere). It is more "
            "accurate but the run time and memory grow roughly with the frequency cubed: a 20 kHz 3D run can take "
            "hours.")
        note.setWordWrap(True); note.setStyleSheet(f"color:{theme.current().text_dim}")
        v.addWidget(note)
        # ---- NVIDIA GPU (optional installer component)
        from speakersim.fem import gpu
        st = gpu.status()
        v.addSpacing(10)
        gh = QLabel("<b>Graphics card (GPU)</b>"); v.addWidget(gh)
        self.gpu_cb = QCheckBox("Use the NVIDIA GPU for the 3D FEM solver")
        self.gpu_cb.setChecked(gpu_preference())
        self.gpu_cb.setEnabled(st["available"])
        v.addWidget(self.gpu_cb)
        if st["available"]:
            gtxt = (f"Detected: {st['device']} ({st['memory_gb']:.0f} GB). The heavy step of every frequency group "
                    "(the sparse factorisation) runs on the card, typically 5-100x faster, with the same accuracy. "
                    "If the card runs out of memory, the run finishes on the CPU automatically.")
        else:
            gtxt = (f"Not available: {st['reason'] or 'no NVIDIA GPU found'}. With an NVIDIA graphics card, run the "
                    "SimCaste installer again and keep 'NVIDIA GPU acceleration' ticked, then restart SimCaste.")
        gnote = QLabel(gtxt); gnote.setWordWrap(True); gnote.setStyleSheet(f"color:{theme.current().text_dim}")
        v.addWidget(gnote)
        self.apply_cur = QCheckBox("Also apply to the open project")
        self.apply_cur.setVisible(project is not None)
        self.apply_cur.setChecked(project is not None)
        v.addWidget(self.apply_cur)
        v.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        outer.addWidget(bb)
        from ..explain import tag
        tag(self.cut, "sweep:fem_fmax")
        tag(self.gpu_cb, "sim:gpu")
        tag(self.units, "view:units")
        tag(self.temp, "view:units")
        tag(self.smooth, "view:smoothing")
        tag(self.drive, "drive:voltage")

    def _ok(self):
        QSettings(COMPANY, PRODUCT).setValue("sim/fem_fmax_auto", self.auto_cut.isChecked())
        QSettings(COMPANY, PRODUCT).setValue("sim/fem_fmax", float(self.cut.value()))
        QSettings(COMPANY, PRODUCT).setValue("sim/fem_fmax_v2", True)
        val = fem_fmax_default(self.project)
        QSettings(COMPANY, PRODUCT).setValue("ui/eli5_flash", self.flash_cb.isChecked())
        u = self.units.currentData()
        self.units_changed = u != units_preference()
        QSettings(COMPANY, PRODUCT).setValue("units", u)
        QSettings(COMPANY, PRODUCT).setValue("units/temperature", self.temp.currentData())
        QSettings(COMPANY, PRODUCT).setValue("analysis/smoothing_oct", float(self.smooth.currentData()))
        QSettings(COMPANY, PRODUCT).setValue("design/drive_voltage", float(self.drive.currentData()))
        if self.gpu_cb.isEnabled():
            QSettings(COMPANY, PRODUCT).setValue("sim/gpu", self.gpu_cb.isChecked())
        self.audio.save()
        if self.project is not None and self.apply_cur.isChecked():
            self.project.sweep.fem_fmax = val
            self.applied_to_project = True
        self.accept()
