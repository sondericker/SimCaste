"""Analysis ▸ Large-signal behavior: distortion, compression, DC offset, heating and port compression of the shown
run, from its stored solve (post/large_signal.py; improvement plan Phase 2)."""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QStackedWidget, QVBoxLayout,
                               QWidget)

from .. import theme
from . import plotkit
from ..units import temp_rise_label, to_temp_rise

ANALYSES = (("sine", "Distortion at one level (stepped sine)"),
            ("levels", "Compression vs level"),
            ("maxspl", "Max SPL at a THD limit"),
            ("twotone", "Intermodulation (two tones)"),
            ("multitone", "Multitone distortion"),
            ("noise", "Pink noise: heating and power compression"),
            ("wav", "Listen: music through the model (WAV)"))
NONLIN = (("Bl", "Force factor Bl(x)"), ("Kms", "Suspension Kms(x)"), ("Le", "Inductance Le(x)"),
          ("thermal", "Heating (coil temperature)"), ("port", "Port compression"))
PORT_K = (("Sharp edges (K 1.5)", 1.5), ("Small flare (K 0.8)", 0.8), ("Full flare (K 0.3)", 0.3))


def _spin(lo, hi, val, dec=1, step=1.0, suffix=""):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(val)
    if suffix:
        s.setSuffix(suffix)
    return s


def _arr(x):
    return np.array([np.nan if v is None else v for v in x], float) if isinstance(x, list) else np.asarray(x, float)


def _fmt_secs(s: float) -> str:
    s = max(0, int(round(s)))
    return f"{s} s" if s < 60 else f"{s // 60}:{s % 60:02d} min" if s < 3600 else f"{s // 3600} h {s % 3600 // 60:02d} min"


def _timing_text(elapsed: float, frac: float, pace, now: float) -> str:
    """'42 % · 1:10 min so far · about 1:30 min left': the time left from the pace since the main work started
    (the one-off load fit and compile don't count), once there is enough of it to go on."""
    parts = [f"{100 * frac:.0f} %"] if pace is not None else []
    parts.append(f"{_fmt_secs(elapsed)} so far")
    if pace is not None:
        t1, f1 = pace
        dt, df = now - t1, frac - f1
        if dt >= 3.0 and df >= 0.02:
            left = dt * (1.0 - frac) / df
            parts.append(f"about {_fmt_secs(left)} left" if left >= 10 else "almost done")
        else:
            parts.append("working out the time left…")
    return " · ".join(parts)


class LargeSignalDialog(QDialog):
    """Settings on the left, the graphs on the right; every result is stored in the run's folder."""

    def __init__(self, doc, run_id, lib, parent=None):
        super().__init__(parent)
        from speakersim.post import large_signal as ls
        from speakersim.post import ls_ports
        self.ls, self.doc, self.run_id, self.lib = ls, doc, run_id, lib
        rec = next(r for r in doc.project.runs if r.id == run_id)
        self.setWindowTitle(f"Large-signal behavior · {rec.name}")
        self.resize(1240, 720)
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job = None
        self._stop = False
        self._frac = 0.0
        self._res = None
        self._name = None
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._check)

        left = QVBoxLayout()
        g = QGroupBox("Analysis")
        f = QFormLayout(g)
        self.kind = QComboBox()
        for k, lab in ANALYSES:
            self.kind.addItem(lab, k)
        f.addRow(self.kind)
        self.level = _spin(0.001, 400.0, 2.83, 2, 1.0, " V")
        self.level.setToolTip("Amplifier voltage (rms) at the speaker's input")
        f.addRow("Level", self.level)
        self.f_lo = _spin(0.0, 20000.0, 0.0, 0, 5.0, " Hz")
        self.f_lo.setSpecialValueText("auto")
        self.f_hi = _spin(0.0, 20000.0, 0.0, 0, 50.0, " Hz")
        self.f_hi.setSpecialValueText("auto")
        band = QHBoxLayout()
        band.addWidget(self.f_lo)
        band.addWidget(QLabel("to"))
        band.addWidget(self.f_hi)
        f.addRow("Band", band)
        self.ppo = QSpinBox()
        self.ppo.setRange(1, 24)
        self.ppo.setValue(6)
        self.ppo.setToolTip("Stepped-sine points per octave")
        f.addRow("Points / octave", self.ppo)
        left.addWidget(g)

        # per-analysis settings
        self.extra = QStackedWidget()
        self._pages = {}
        for k, _ in ANALYSES:
            w = QWidget()
            fl = QFormLayout(w)
            fl.setContentsMargins(0, 0, 0, 0)
            self._pages[k] = (w, fl)
            self.extra.addWidget(w)
        fl = self._pages["sine"][1]
        self.heat = QCheckBox("Let the coil heat up")
        self.heat.setToolTip("Steady heating at each frequency (slower)")
        fl.addRow(self.heat)
        fl = self._pages["levels"][1]
        self.levels = QLineEdit("1, 2.83, 8, 20, 40")
        self.levels.setToolTip("Amplifier voltages (V rms), comma separated")
        fl.addRow("Levels (V)", self.levels)
        fl = self._pages["maxspl"][1]
        self.thd = _spin(0.5, 50.0, 10.0, 1, 1.0, " %")
        fl.addRow("THD limit", self.thd)
        self.vmax = _spin(1.0, 400.0, 100.0, 0, 10.0, " V")
        self.vmax.setToolTip("The amplifier's maximum (V rms)")
        fl.addRow("Amplifier limit", self.vmax)
        fl = self._pages["twotone"][1]
        self.f1 = _spin(0.0, 2000.0, 0.0, 1, 1.0, " Hz")
        self.f1.setSpecialValueText("auto")
        self.f1.setToolTip("The low tone (auto: the first impedance peak)")
        fl.addRow("Low tone f1", self.f1)
        fl = self._pages["noise"][1]
        self.dur = _spin(1.0, 600.0, 10.0, 0, 5.0, " s")
        fl.addRow("Duration", self.dur)
        self.accel = _spin(1.0, 1000.0, 30.0, 0, 10.0, " ×")
        self.accel.setToolTip("Heats the coil this many times faster")
        fl.addRow("Heating speed-up", self.accel)
        fl = self._pages["wav"][1]
        self.wav = QLineEdit()
        self.wav.setPlaceholderText("a music clip (WAV)")
        b = QPushButton("Choose…")
        b.clicked.connect(self._pick_wav)
        row = QHBoxLayout()
        row.addWidget(self.wav, 1)
        row.addWidget(b)
        fl.addRow("Clip", row)
        self.secs = _spin(1.0, 120.0, 15.0, 0, 5.0, " s")
        fl.addRow("Seconds", self.secs)
        for k in ("multitone",):
            self._pages[k][1].addRow(QLabel("A sparse comb of tones over the band at the level above."))
        left.addWidget(self.extra)
        self.kind.currentIndexChanged.connect(self._kind_changed)

        g2 = QGroupBox("Nonlinearities")
        f2 = QFormLayout(g2)
        self.nl = {}
        for k, lab in NONLIN:
            c = QCheckBox(lab)
            c.setChecked(True)
            self.nl[k] = c
            f2.addRow(c)
        self.portk = QComboBox()
        for lab, K in PORT_K:
            self.portk.addItem(lab, K)
        self.portk.setToolTip("Loss of the port's ends (jet)")
        f2.addRow("Port ends", self.portk)
        snap = self._snapshot()
        why = ls_ports.available(snap)
        if why is not None:
            self.nl["port"].setChecked(False)
            self.nl["port"].setEnabled(False)
            self.portk.setEnabled(False)
            self.nl["port"].setToolTip(why[:60] if len(why) <= 60 else "Wizard ported or bandpass designs only")
        self.missing = ls.missing_data(doc, run_id, lib)
        self.est = QCheckBox("Estimate missing curves (ESTIMATED)")
        self.est.setToolTip("Generic shapes from Xmax for drivers without data")
        self.est.setChecked(bool(self.missing))
        f2.addRow(self.est)
        left.addWidget(g2)

        self.run_btn = QPushButton("Run")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self._run_clicked)
        left.addWidget(self.run_btn)
        self.saved = QComboBox()
        self.saved.setToolTip("Results stored with this run")
        self.saved.activated.connect(self._open_saved)
        left.addWidget(QLabel("Stored results"))
        left.addWidget(self.saved)
        left.addStretch(1)
        msg = "Uses this run's solve: nothing is simulated again."
        if self.missing:
            msg += (" No large-signal data for: " + ", ".join(self.missing) +
                    ". Without it those drivers stay linear (add curves in the driver library, or estimate).")
        self.status = QLabel(msg)
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(340)
        left.addWidget(self.status)
        from PySide6.QtWidgets import QProgressBar
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        left.addWidget(self.bar)
        self.timing = QLabel("")
        self.timing.setObjectName("dim")
        self.timing.setWordWrap(True)
        left.addWidget(self.timing)

        right = QVBoxLayout()
        top = QHBoxLayout()
        self.graph_lab = QLabel("Graph")
        top.addWidget(self.graph_lab)
        self.curve = QComboBox()
        self.curve.currentIndexChanged.connect(self._draw)
        top.addWidget(self.curve, 1)
        self.open_btn = QPushButton("Open the WAV folder")
        self.open_btn.clicked.connect(self._open_folder)
        self.open_btn.setVisible(False)
        from PySide6.QtWidgets import QSizePolicy
        self.open_btn.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        top.addStretch(0)
        top.addWidget(self.open_btn)
        right.addLayout(top)
        self.plot_holder = QVBoxLayout()
        right.addLayout(self.plot_holder, 1)
        self.plot = None
        self._new_plot("freq")
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        right.addWidget(self.summary)

        lay = QHBoxLayout(self)
        lay.addLayout(left, 0)
        lay.addLayout(right, 1)
        self._kind_changed()
        self._refresh_saved()
        from ..explain import tag
        tag(self, "act:large_signal")

    # ---------------------------------------------------------------- helpers
    def _snapshot(self):
        from speakersim.project.model import Project
        rec = next(r for r in self.doc.project.runs if r.id == self.run_id)
        return Project.from_dict({**rec.snapshot, "runs": []}) if rec.snapshot else self.doc.project

    def _kind_changed(self, *_):
        k = self.kind.currentData()
        self.extra.setCurrentWidget(self._pages[k][0])
        self.level.setEnabled(k != "maxspl" and k != "levels")
        self.ppo.setEnabled(k in ("sine", "levels", "maxspl"))

    def _pick_wav(self):
        p, _ = QFileDialog.getOpenFileName(self, "Music clip", "", "WAV files (*.wav)")
        if p:
            self.wav.setText(p)

    def _folder(self):
        return Path(self.doc.results_dir(self.run_id)) / "large_signal"

    def _open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._folder())))

    def _refresh_saved(self, select=None):
        res = self.ls.load_results(self.doc.results_dir(self.run_id))
        self._stored = res
        self.saved.blockSignals(True)
        self.saved.clear()
        names = dict(ANALYSES)
        for k in sorted(res, reverse=True):
            self.saved.addItem(f"{names.get(res[k].get('analysis'), k)} · {k.split('_')[-1]}", k)
        if select:
            self.saved.setCurrentIndex(max(0, self.saved.findData(select)))
        self.saved.blockSignals(False)

    def _open_saved(self, *_):
        k = self.saved.currentData()
        if k and k in self._stored:
            self._show(self._stored[k], k)

    def spec(self):
        ls = self.ls
        try:
            levels = [float(x) for x in self.levels.text().replace(";", ",").split(",") if x.strip()]
        except ValueError:
            levels = [1.0, 2.83, 8.0, 20.0, 40.0]
        snap = self._snapshot()
        names = ["Port"] if snap.enclosure.kind == "wizard" else []
        return ls.LSSpec(analysis=self.kind.currentData(), level=self.level.value(), levels=levels or [2.83],
                         f_lo=self.f_lo.value() or None, f_hi=self.f_hi.value() or None, ppo=self.ppo.value(),
                         thd_limit=self.thd.value(), v_max=self.vmax.value(), f1=self.f1.value() or None,
                         duration=self.dur.value(), accel=self.accel.value(), heating=self.heat.isChecked(),
                         wav_path=self.wav.text().strip(), wav_seconds=self.secs.value(),
                         nonlin={k: c.isChecked() for k, c in self.nl.items()},
                         port_k={n: self.portk.currentData() for n in names},
                         estimate_missing=self.est.isChecked())

    # ---------------------------------------------------------------- run
    def _run_clicked(self):
        if self._job is not None:
            self._stop = True
            self.run_btn.setEnabled(False)
            self.run_btn.setText("Stopping…")
            return
        spec = self.spec()
        if spec.analysis == "wav" and not os.path.isfile(spec.wav_path):
            self.status.setText("Choose a WAV file first.")
            return
        self._stop, self._frac, self._t0 = False, 0.0, time.monotonic()
        self._msg, self._pace = "Starting…", None        # _pace: (time, fraction) when the main work started

        def report(x, msg=None):
            self._frac = float(x)
            if msg:
                self._msg = msg
        def work():
            return self.ls.run(self.doc, self.run_id, spec, lib=self.lib, progress=report, cancel=lambda: self._stop)
        self._job = self._pool.submit(work)
        self.run_btn.setText("Stop")
        self.bar.setValue(0)
        self.bar.setRange(0, 0)               # busy until the first real fraction arrives
        self.bar.setVisible(True)
        self._poll.start(200)

    def _check(self):
        if self._job is None:
            self._poll.stop()
            return
        now = time.monotonic()
        el = now - self._t0
        if not self._job.done():
            f = self._frac
            self.status.setText(self._msg)
            if f > 0 and self._pace is None:
                self._pace = (now, f)
                self.bar.setRange(0, 1000)
            if self._pace is not None:
                self.bar.setValue(int(1000 * f))
            self.timing.setText(_timing_text(el, f, self._pace, now))
            return
        self._poll.stop()
        self.bar.setVisible(False)
        self.timing.setText("")
        job, self._job = self._job, None
        self.run_btn.setText("Run")
        self.run_btn.setEnabled(True)
        try:
            res, path = job.result()
        except Exception as e:  # noqa: BLE001 - a failed analysis never closes the dialog
            self.status.setText(f"The analysis failed: {e}")
            return
        self.status.setText(f"Done in {el:.0f} s{' (stopped early)' if self._stop else ''}. Stored with the run as "
                            f"{Path(path).stem}.")
        self._refresh_saved(Path(path).stem)
        stored = self.ls.load_results(self.doc.results_dir(self.run_id)).get(Path(path).stem, res)
        self._show(stored, Path(path).stem)

    # ---------------------------------------------------------------- results
    def _show(self, res, name):
        self._res, self._name = res, name
        a = res.get("analysis")
        ki = self.kind.findData(a)
        if ki >= 0:              # the settings on the left describe the result on the right (Run repeats it)
            self.kind.setCurrentIndex(ki)
        items = {
            "sine": ["SPL: nonlinear vs linear", "THD", "Harmonics H2–H5", "DC offset of the cone",
                     "Peak excursion", "Coil current", "Port air velocity", "Coil temperature"],
            "levels": ["Compression vs level", "SPL at each level", "THD vs level", "Peak excursion vs level"],
            "maxspl": ["Max SPL", "Voltage needed"],
            "twotone": ["Intermodulation"],
            "multitone": ["Multitone spectrum", "Multitone distortion"],
            "noise": ["Coil temperature vs time", "Power compression per band"],
            "wav": ["Files"],
        }.get(a, [])
        if a == "sine" and not (res.get("sine") or {}).get("port"):
            items.remove("Port air velocity")
        if a == "sine" and not (res.get("spec") or {}).get("heating"):
            items.remove("Coil temperature")
        keep = self.curve.currentText()
        self.curve.blockSignals(True)
        self.curve.clear()
        self.curve.addItems(items)
        i = self.curve.findText(keep)
        self.curve.setCurrentIndex(max(i, 0))
        self.curve.blockSignals(False)
        self.open_btn.setVisible(a == "wav")
        self.graph_lab.setVisible(a != "wav")         # the WAV result is the player, nothing to pick
        self.curve.setVisible(a != "wav")
        warn = res.get("warnings") or []
        ld = res.get("load") or {}
        txt = f"Acoustic load fitted with {ld.get('order', '?')} poles (worst error {100 * (ld.get('max_err') or 0):.1f} %)."
        if warn:
            txt += " Notes: " + "; ".join(dict.fromkeys(warn)) + "."
        self.summary.setText(txt)
        self._draw()

    def _drop_plot(self):
        if self.plot is not None:
            if hasattr(self.plot, "stop"):          # the WAV player: silence it first
                self.plot.stop()
            self.plot_holder.removeWidget(self.plot)
            self.plot.hide()
            self.plot.setParent(None)
            self.plot.deleteLater()
            self.plot = None

    def _new_plot(self, kind, title=None, ylabel=None, xlabel=None):
        self._drop_plot()
        if kind == "freq":
            self.plot = plotkit.freq_plot(title, ylabel)
        else:
            t = theme.current()
            self.plot = pg.PlotWidget(background=t.plot_bg)
            pi = self.plot.getPlotItem()
            plotkit.style_plot(pi, title, xlabel, ylabel)
            if kind == "loglevel":
                pi.setLogMode(x=True, y=False)
            plotkit.add_legend(pi)
        self.plot_holder.addWidget(self.plot, 1)
        return self.plot.getPlotItem()

    def _line(self, pi, x, y, i=0, name=None, style=None, color=None, width=2.0):
        x, y = _arr(x), _arr(y)
        ok = np.isfinite(x) & np.isfinite(y) & (x > 0 if pi.ctrl.logXCheck.isChecked() else True)
        pi.addItem(pg.PlotDataItem(x[ok], y[ok], pen=plotkit.pen(i, width=width, style=style, color=color),
                                   name=name, symbol="o" if ok.sum() < 12 else None, symbolSize=5,
                                   symbolBrush=pg.mkBrush(color or plotkit.series_color(i))))

    def _draw(self, *_):
        r = self._res
        if r is None:
            return
        c = self.curve.currentText()
        a = r.get("analysis")
        labels = [lab for lab, k in zip(r.get("labels", []), r.get("kinds", [])) if k != "plug"]
        cone = [q for q, k in enumerate(r.get("kinds", [])) if k != "plug"]
        t = theme.current()
        if a == "sine":
            s = r["sine"]
            if not s:
                return
            f = _arr(s["f"])
            if c.startswith("SPL"):
                lv = (r.get("spec") or {}).get("level")
                pi = self._new_plot("freq", f"On-axis SPL at 1 m, {lv:g} V" if lv else "On-axis SPL at 1 m",
                                    "SPL (dB)")
                self._line(pi, f, s["spl_lin"], color=t.text, name="Linear (small-signal model)", style="dash")
                self._line(pi, f, s["spl"], color=theme.BRAND_RED, name="Large signal")
            elif c == "THD":
                pi = self._new_plot("freq", "Total harmonic distortion", "THD (%)")
                self._line(pi, f, s["thd"], color=theme.BRAND_RED, name="THD")
            elif c.startswith("Harmonics"):
                pi = self._new_plot("freq", "Harmonics (SPL at 1 m, plotted at the fundamental)", "SPL (dB)")
                self._line(pi, f, s["spl"], color=t.text, name="Fundamental")
                H = np.array([_arr(h) for h in s["harm_db"]])
                for k in range(H.shape[1]):
                    self._line(pi, f, H[:, k], i=k % 2, name=f"H{k + 2}", style=(None, "dash")[k // 2 % 2])
            elif c.startswith("DC offset") or c.startswith("Peak") or c.startswith("Coil current") or \
                    c.startswith("Coil temperature"):
                key, yl = {"DC offset of the cone": ("x_dc", "DC offset (mm)"),
                           "Peak excursion": ("x_peak", "Peak excursion (mm)"),
                           "Coil current": ("i_rms", "Current (A rms)"),
                           "Coil temperature": ("T_coil", f"Coil temperature rise ({temp_rise_label()})")}[c]
                pi = self._new_plot("freq", c, yl)
                X = np.array([_arr(v) for v in s[key]])
                if key == "T_coil":          # rises in K, shown in the unit from Settings ▸ General
                    X = to_temp_rise(X)
                for n, q in enumerate(cone):
                    self._line(pi, f, X[:, q], i=n, name=labels[n])
                if key == "x_peak":
                    for n, lab in enumerate(labels):
                        xm = (r.get("xmax") or {}).get(lab)
                        if xm:
                            plotkit.add_xmax_line(pi, xm, f"Xmax {lab}")
            elif c.startswith("Port"):
                pi = self._new_plot("freq", "Port air velocity (rms)", "Air velocity (m/s)")
                for n, (name, v) in enumerate(s["port"].items()):
                    self._line(pi, f, v, i=n, name=name)
                pi.addItem(pg.InfiniteLine(pos=17.0, angle=0, pen=pg.mkPen(t.error, width=1, style=Qt.DashLine),
                                           label="~17 m/s: chuffing likely", labelOpts={"color": t.error,
                                                                                         "position": 0.9}))
        elif a == "levels":
            vl = r["vs_level"]
            from speakersim.post import large_signal as ls
            L = _arr(vl["level"])
            if c.startswith("Compression"):
                pi = self._new_plot("loglevel", "Compression: output below the linear prediction", "Compression (dB)",
                                    "Amplifier voltage (V rms)")
                ys = []
                for n, fq in enumerate(vl["f"]):
                    y = ls.compression_db(vl, n)
                    ys.append(y)
                    self._line(pi, L, y, i=n, name=plotkit.fmt_hz(fq))
                # at least +-1 dB: a linear driver's 0.0003 dB of rounding is not drawn as if it were structure
                fin = np.concatenate([np.asarray(y, float) for y in ys]) if ys else np.zeros(1)
                fin = fin[np.isfinite(fin)]
                lo_, hi_ = (float(fin.min()), float(fin.max())) if fin.size else (0.0, 0.0)
                pi._y_floor = (min(lo_ - 0.2, -1.0), max(hi_ + 0.2, 1.0))     # applied after the auto range
            elif c.startswith("THD"):
                pi = self._new_plot("loglevel", "THD vs level", "THD (%)", "Amplifier voltage (V rms)")
                for n, fq in enumerate(vl["f"]):
                    self._line(pi, L, vl["thd"][n], i=n, name=plotkit.fmt_hz(fq))
            elif c.startswith("Peak"):
                pi = self._new_plot("loglevel", "Peak excursion vs level", "Peak excursion (mm)",
                                    "Amplifier voltage (V rms)")
                for n, fq in enumerate(vl["f"]):
                    self._line(pi, L, vl["x_peak"][n], i=n, name=plotkit.fmt_hz(fq))
                for lab in labels:
                    xm = (r.get("xmax") or {}).get(lab)
                    if xm:
                        plotkit.add_xmax_line(pi, xm, f"Xmax {lab}")
            else:
                pi = self._new_plot("freq", "On-axis SPL at each level", "SPL (dB)")
                for n, lv in enumerate(r["levels"]):
                    s = lv["sine"]
                    if s:
                        self._line(pi, s["f"], s["spl_lin"], i=n, style="dash", width=1.2)
                        self._line(pi, s["f"], s["spl"], i=n, name=f"{lv['level']:g} V")
        elif a == "maxspl":
            m = r["maxspl"]
            if c == "Max SPL":
                pi = self._new_plot("freq", f"Max SPL at {m.get('thd_limit', 10):g} % THD (or the amplifier limit)",
                                    "SPL (dB)")
                self._line(pi, m["f"], m["spl"], color=theme.BRAND_RED, name="Max SPL")
            else:
                pi = self._new_plot("freq", "Amplifier voltage at the limit", "Voltage (V rms)")
                self._line(pi, m["f"], m["v"], color=theme.BRAND_RED, name="Voltage")
        elif a == "twotone":
            m = r["twotone"]
            pi = self._new_plot("freq", f"Intermodulation with f1 = {m['f1']:.3g} Hz (f2 swept)", "IMD (%)")
            self._line(pi, m["f2"], m["imd2"], i=0, name="2nd order (f2 ± f1)")
            self._line(pi, m["f2"], m["imd3"], i=1, name="3rd order (f2 ± 2 f1)")
        elif a == "multitone":
            m = r["multitone"]
            if c.endswith("spectrum"):
                pi = self._new_plot("freq", "Multitone response (tones and the distortion between them)", "SPL (dB)")
                f, spl = _arr(m["f"]), _arr(m["spl"])
                tone = np.zeros(len(f), bool)
                tone[np.asarray(m["tone"], int)] = True
                self._line(pi, f[~tone], spl[~tone], color=theme.BRAND_DEEP, name="Distortion", width=1.0)
                pi.addItem(pg.PlotDataItem(f[tone], spl[tone], pen=None, symbol="o", symbolSize=6,
                                           symbolBrush=pg.mkBrush(theme.BRAND_RED), name="Tones"))
            else:
                pi = self._new_plot("freq", "Multitone distortion relative to the tones", "Level (dB)")
                self._line(pi, m["band_f"], m["mtnd_db"], color=theme.BRAND_RED, name="Distortion")
        elif a == "noise":
            m = r["noise"]
            if c.startswith("Coil"):
                pi = self._new_plot("time", "Coil temperature rise (pink noise)",
                                    f"Temperature rise ({temp_rise_label()})",
                                    f"Time (s, heating {m.get('accel', 1):g}× faster)")
                T = to_temp_rise(np.array([_arr(v) for v in m["Tv"]]))
                tt = _arr(m["t"])
                for n, q in enumerate(cone):
                    self._line(pi, tt, T[:, q], i=n, name=labels[n])
            else:
                pi = self._new_plot("freq", "Power compression (output below linear, per 1/3 octave)",
                                    "Compression (dB)")
                self._line(pi, m.get("band_f", []), m.get("compression_db", []), color=theme.BRAND_RED,
                           name="Compression")
        elif a == "wav":
            m = r["wav"]
            files = m.get("files", {})
            from .wav_player import WavPlayer
            if not isinstance(self.plot, WavPlayer) or self.plot.files_key != (str(self._folder()), tuple(files.values())):
                self._drop_plot()
                self.plot = WavPlayer(self._folder(), files, self)
                self.plot_holder.addWidget(self.plot, 1)
            self.summary.setText(f"Clip at {m.get('level', 0):g} V. The WAV files are stored with the run "
                                 "(Open the WAV folder) to play elsewhere.")
            return
        pi.autoRange()
        if getattr(pi, "_y_floor", None):
            pi.setYRange(*pi._y_floor, padding=0)

    def done(self, r):
        if self.plot is not None and hasattr(self.plot, "stop"):
            self.plot.stop()
        self._stop = True
        self._poll.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().done(r)
