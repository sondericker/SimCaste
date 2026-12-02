"""Settings dialog (app menu ▸ Settings… on macOS, Edit ▸ Settings… elsewhere)."""
from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
                               QVBoxLayout)

from .. import theme
from ..theme import COMPANY, PRODUCT

DEFAULT_FEM_FMAX = 1000.0


def fem_fmax_default() -> float:
    """The cut-over new projects start with (Hz; 0 = 3D solver over the whole range)."""
    try:
        return float(QSettings(COMPANY, PRODUCT).value("sim/fem_fmax", DEFAULT_FEM_FMAX))
    except (TypeError, ValueError):
        return DEFAULT_FEM_FMAX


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


class PreferencesDialog(QDialog):
    def __init__(self, parent=None, project=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setProperty("eli5", "sweep:fem_fmax")
        self.project = project
        self.applied_to_project = False
        self.setMinimumWidth(620)
        outer = QVBoxLayout(self)
        from PySide6.QtWidgets import QTabWidget, QWidget
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)
        gen = QWidget(); gv = QVBoxLayout(gen)
        from ..explain import eli5_flash_enabled
        self.flash_cb = QCheckBox("Flash the ELI5 button when something you pick can be explained")
        self.flash_cb.setChecked(eli5_flash_enabled())
        gv.addWidget(self.flash_cb)
        fnote = QLabel("Off: the button still lights up quietly, it just doesn't blink. (It only ever blinks during "
                       "the first minute after SimCaste starts.)")
        fnote.setWordWrap(True); fnote.setStyleSheet(f"color:{theme.current().text_dim}")
        gv.addWidget(fnote)
        gv.addStretch(1)
        sim = QWidget(); v = QVBoxLayout(sim)
        self.tabs.addTab(sim, "Simulation")
        self.tabs.addTab(gen, "General")
        from ..measure.audio_settings import AudioSettings
        self.audio = AudioSettings()
        self.tabs.addTab(self.audio, "Audio interface")
        form = QFormLayout()
        self.cut = QDoubleSpinBox(); self.cut.setRange(0, 20000); self.cut.setDecimals(0); self.cut.setSingleStep(250)
        self.cut.setSuffix(" Hz"); self.cut.setSpecialValueText("everything (slow)")
        self.cut.setValue(fem_fmax_default())
        self.cut.setToolTip("Above this the fast analytic model takes over")
        form.addRow("3D solver up to", self.cut)
        v.addLayout(form)
        note = QLabel(
            "SimCaste is a hybrid solver. Below this frequency the full 3D (FEM) simulation is used: it captures "
            "the box, port, line and room exactly. Above it, a fast analytic model takes over (each driver as a "
            "piston on its baffle, with edge diffraction). The two are blended smoothly across the cut-over.\n\n"
            "Raise it, or set it to 0 for “everything”, to run the 3D solver higher. It is more accurate "
            "but the run time and memory grow roughly with the frequency cubed: a 20 kHz 3D run can take hours.")
        note.setWordWrap(True); note.setStyleSheet(f"color:{theme.current().text_dim}")
        v.addWidget(note)
        # ---- NVIDIA GPU (optional installer component)
        from speakersim.fem import gpu
        st = gpu.status()
        v.addSpacing(10)
        gh = QLabel("<b>Graphics card (GPU)</b>"); v.addWidget(gh)
        self.gpu_cb = QCheckBox("Use the NVIDIA GPU for the 3D solver")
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

    def _ok(self):
        val = float(self.cut.value())
        QSettings(COMPANY, PRODUCT).setValue("sim/fem_fmax", val)
        QSettings(COMPANY, PRODUCT).setValue("ui/eli5_flash", self.flash_cb.isChecked())
        if self.gpu_cb.isEnabled():
            QSettings(COMPANY, PRODUCT).setValue("sim/gpu", self.gpu_cb.isChecked())
        self.audio.save()
        if self.project is not None and self.apply_cur.isChecked():
            self.project.sweep.fem_fmax = val
            self.applied_to_project = True
        self.accept()
