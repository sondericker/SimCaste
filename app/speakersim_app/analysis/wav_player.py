"""In-app player for the large-signal auralisation: the stored WAVs (linear, everything nonlinear, each effect on
its own) with one button per version, play / pause / stop, a position slider, volume and the waveform with a
playhead. Switching versions while playing carries on from the same moment, for a fair A/B."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout,
                               QWidget)

from .. import theme
from . import plotkit

VERSION_TEXT = {
    "linear": ("Linear", "the small-signal speaker: no distortion, no compression"),
    "all": ("Everything nonlinear", "as it really plays at this level"),
    "Bl": ("Only Bl(x)", "the motor's force falling off with excursion"),
    "Kms": ("Only Kms(x)", "the suspension stiffening"),
    "Le": ("Only Le(x)", "the inductance changing with excursion"),
    "thermal": ("Only heating", "the coil warming up (power compression)"),
    "port": ("Only port compression", "air in the port getting turbulent"),
}
ORDER = ("linear", "all", "Bl", "Kms", "Le", "thermal", "port")


def output_device():
    """The audio output picked in Settings (the system default when none is picked or it is gone)."""
    from PySide6.QtCore import QSettings
    from PySide6.QtMultimedia import QMediaDevices
    from ..theme import COMPANY, PRODUCT
    want = QSettings(COMPANY, PRODUCT).value("audio/output", "", str) or ""
    for d in QMediaDevices.audioOutputs():
        if want and bytes(d.id()).decode(errors="ignore") == want:
            return d
    return QMediaDevices.defaultAudioOutput()


def _fmt(ms: int) -> str:
    s = max(0, int(ms // 1000))
    return f"{s // 60}:{s % 60:02d}"


class WavPlayer(QWidget):
    def __init__(self, folder, files: dict, parent=None):
        super().__init__(parent)
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        self.folder = Path(folder)
        self.files = {k: self.folder / v for k, v in files.items() if (self.folder / v).is_file()}
        self.files_key = (str(self.folder), tuple(files.values()))
        # one preloaded player per version: switching pauses one and starts the next at the same moment (no reload)
        dev = output_device()
        self.players = {}
        for k, path in self.files.items():
            pl = QMediaPlayer(self)
            out = QAudioOutput(dev, self)
            out.setVolume(0.6)
            pl.setAudioOutput(out)
            pl.setSource(QUrl.fromLocalFile(str(path)))
            self.players[k] = (pl, out)
        self._cur = None
        self._drag = False
        t = theme.current()

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        head = QLabel("Listen to the clip through the model. Every version is at the same gain, so level "
                      "differences are real. Switch versions while it plays: it carries on from the same moment.")
        head.setWordWrap(True)
        v.addWidget(head)

        grid = QGridLayout()
        sel = (f"QPushButton:checked {{ background: {theme.BRAND_DEEP}; border: 1px solid {theme.BRAND_RED}; "
               f"color: white; font-weight: 600; }}")
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        keys = [k for k in ORDER if k in self.files] + [k for k in self.files if k not in ORDER]
        for i, k in enumerate(keys):
            name, why = VERSION_TEXT.get(k, (k, ""))
            b = QPushButton(name)
            b.setCheckable(True)
            b.setStyleSheet(sel)
            b.setToolTip(why[:60])
            b.clicked.connect(lambda _=False, key=k: self._choose(key))
            self.group.addButton(b)
            grid.addWidget(b, i // 3, i % 3)
            b.setProperty("key", k)
        v.addLayout(grid)

        row = QHBoxLayout()
        self.play_btn = QPushButton("▶  Play")
        self.play_btn.setObjectName("primary")
        self.play_btn.clicked.connect(self._toggle)
        self.stop_btn = QPushButton("■  Stop")
        self.stop_btn.clicked.connect(self._stop)
        self.pos = QSlider(Qt.Horizontal)
        self.pos.setRange(0, 0)
        self.pos.sliderPressed.connect(lambda: setattr(self, "_drag", True))
        self.pos.sliderReleased.connect(self._seek_release)
        self.time = QLabel("0:00 / 0:00")
        vol = QLabel("Volume")
        vol.setObjectName("dim")
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(60)
        self.vol.setMaximumWidth(110)
        self.vol.valueChanged.connect(self.set_volume)
        row.addWidget(self.play_btn)
        row.addWidget(self.stop_btn)
        row.addWidget(self.pos, 1)
        row.addWidget(self.time)
        row.addWidget(vol)
        row.addWidget(self.vol)
        v.addLayout(row)

        self.now = QLabel("")
        self.now.setObjectName("dim")
        self.now.setWordWrap(True)
        v.addWidget(self.now)

        self.wave = pg.PlotWidget(background=t.plot_bg)
        pi = self.wave.getPlotItem()
        plotkit.style_plot(pi, "Waveform (on-axis pressure at 1 m, all versions at one gain)", "Time (s)", "Level")
        pi.setMouseEnabled(x=True, y=False)
        self.curve = pg.PlotDataItem(pen=pg.mkPen(theme.BRAND_RED, width=1))
        self.ref = pg.PlotDataItem(pen=pg.mkPen(t.text, width=1, style=Qt.DotLine))
        pi.addItem(self.ref)
        pi.addItem(self.curve)
        self.head = pg.InfiniteLine(angle=90, pen=pg.mkPen(t.text, width=1))
        pi.addItem(self.head)
        self.wave.scene().sigMouseClicked.connect(self._click_wave)
        v.addWidget(self.wave, 1)

        for k, (pl, _o) in self.players.items():
            pl.durationChanged.connect(lambda d, key=k: key == self._cur and self.pos.setRange(0, int(d)))
            pl.mediaStatusChanged.connect(lambda st, key=k: key == self._cur and self._status(st))
            pl.playbackStateChanged.connect(lambda st, key=k: key == self._cur and self._state(st))
            pl.errorOccurred.connect(lambda *_, key=k, p=pl: self.now.setText(f"Can't play {key}: {p.errorString()}"))
        self._tick = QTimer(self)
        self._tick.timeout.connect(lambda: self._position(self.player.position()))
        self._envelopes = {}
        if "linear" in self.files:          # the clean version as a faint reference under the selected one
            x, y = self._envelope("linear")
            self.ref.setData(x, y)
        if keys:
            first = "all" if "all" in self.files else keys[0]
            for b in self.group.buttons():
                b.setChecked(b.property("key") == first)
            self._choose(first)
        else:
            self.now.setText("The WAV files of this result are missing from the run's folder.")
            self.play_btn.setEnabled(False)

    # ------------------------------------------------------------------ waveform
    def _envelope(self, key, n: int = 3000):
        if key not in self._envelopes:
            from scipy.io import wavfile
            fs, p = wavfile.read(self.files[key])
            p = np.asarray(p, float)
            if p.ndim > 1:
                p = p.mean(axis=1)
            m = max(1, len(p) // n)
            q = p[: len(p) // m * m].reshape(-1, m)
            lo, hi = q.min(axis=1), q.max(axis=1)
            t = np.arange(len(lo)) * m / fs
            x = np.repeat(t, 2)
            y = np.column_stack([lo, hi]).ravel()
            self._envelopes[key] = (x, y)
        return self._envelopes[key]

    # ------------------------------------------------------------------ playback
    @property
    def player(self):
        return self.players[self._cur][0]

    @property
    def audio(self):
        return self.players[self._cur][1]

    def set_volume(self, x: int):
        for _p, out in self.players.values():
            out.setVolume(x / 100.0)

    def _choose(self, key):
        from PySide6.QtMultimedia import QMediaPlayer
        if key == self._cur:
            return
        if self._cur is not None:
            old = self.player
            playing = old.playbackState() == QMediaPlayer.PlayingState
            pos = old.position()
            old.pause()
            new = self.players[key][0]
            new.setPosition(pos)
            self._cur = key
            if playing:
                new.play()
            self._state(new.playbackState())
        else:
            self._cur = key
        self.pos.setRange(0, int(max(self.player.duration(), 0)))
        x, y = self._envelope(key)
        self.curve.setData(x, y)
        name, why = VERSION_TEXT.get(key, (key, ""))
        self.now.setText(f"<b>{name}</b>: {why}." if why else name)

    def _status(self, st):
        from PySide6.QtMultimedia import QMediaPlayer
        if st == QMediaPlayer.EndOfMedia:
            self.player.setPosition(0)

    def _toggle(self):
        from PySide6.QtMultimedia import QMediaPlayer
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _stop(self):
        self.player.pause()
        self.player.setPosition(0)
        self._position(0)

    def stop(self):
        """Silence (the dialog closes or shows another result)."""
        self._tick.stop()
        for pl, _o in self.players.values():
            pl.stop()

    def _state(self, st):
        from PySide6.QtMultimedia import QMediaPlayer
        on = st == QMediaPlayer.PlayingState
        self.play_btn.setText("❚❚  Pause" if on else "▶  Play")
        if on:
            self._tick.start(50)
        else:
            self._tick.stop()

    def _position(self, ms):
        if not self._drag:
            self.pos.setValue(int(ms))
        self.time.setText(f"{_fmt(ms)} / {_fmt(self.player.duration())}")
        self.head.setValue(ms / 1000.0)

    def _seek_release(self):
        self._drag = False
        self.player.setPosition(self.pos.value())

    def _click_wave(self, ev):
        pi = self.wave.getPlotItem()
        if pi.sceneBoundingRect().contains(ev.scenePos()):
            x = pi.vb.mapSceneToView(ev.scenePos()).x()
            if x >= 0:
                self.player.setPosition(int(1000 * x))
