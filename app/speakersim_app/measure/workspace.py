"""Measure workspace: MLS captures and imported impulse responses, analysed with the same graph panels as Analyze."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
                               QSizePolicy, QToolButton)

import numpy as np

from speakersim.measure import fileio

from ..analysis.mgraphs import MEASURE_LAYOUT, MEASURE_PRESETS
from ..analysis.workspace import AnalysisWorkspace, _section
from .session import MeasureSession

log = logging.getLogger("speakersim.app.measure")


class MeasureWorkspace(AnalysisWorkspace):
    SESSION = MeasureSession
    PRESETS = MEASURE_PRESETS
    LAYOUT = MEASURE_LAYOUT
    DEFAULTS = ["m_dashboard", "m_spl", "m_impulse", "csd"]
    FIRST_PRESET = "Overview"
    SHOW_CONTRIBUTIONS = False
    changedProject = Signal(str)      # a measurement was added / removed / edited: mark the project dirty

    def __init__(self, parent=None):
        self.doc = None
        super().__init__(parent)

    # ------------------------------------------------------------------ left: measurements
    def _build_source(self, lv):
        lv.addWidget(_section("Measurement"))
        self.run_combo = QComboBox()                      # (name kept: the base class wires it to the primary)
        self.run_combo.currentIndexChanged.connect(self._run_changed)
        lv.addWidget(self.run_combo)
        self.warn_lab = QLabel(""); self.warn_lab.setWordWrap(True); self.warn_lab.setVisible(False)
        self.warn_lab.setTextFormat(Qt.RichText)
        lv.addWidget(self.warn_lab)
        g = QGridLayout(); g.setHorizontalSpacing(6); g.setVerticalSpacing(6)
        self.b_new = QPushButton("New measurement…"); self.b_new.setObjectName("primary")
        self.b_import = QPushButton("Import WAV…")
        self.b_rename = QPushButton("Rename…")
        self.b_delete = QPushButton("Delete")
        self.b_export = QToolButton(); self.b_export.setText("Export ▾"); self.b_export.setPopupMode(QToolButton.InstantPopup)
        self.b_export.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        m = QMenu(self.b_export)
        m.addAction("Impulse response (WAV)…", lambda: self._export("wav"))
        m.addAction("Frequency response (FRD)…", lambda: self._export("frd"))
        m.addAction("Frequency response (CSV)…", lambda: self._export("csv"))
        self.b_export.setMenu(m)
        self.b_combine = QToolButton(); self.b_combine.setText("Combine ▾")
        self.b_combine.setPopupMode(QToolButton.InstantPopup)
        self.b_combine.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        cm = QMenu(self.b_combine)
        cm.addAction("Average measurements…", self.average)
        cm.addAction("Merge near-field + far-field…", self.merge)
        self.b_combine.setMenu(cm)
        for b in (self.b_new, self.b_import, self.b_rename, self.b_delete):
            b.setAutoDefault(False); b.setMinimumWidth(1)
        g.addWidget(self.b_new, 0, 0, 1, 2)
        g.addWidget(self.b_import, 1, 0); g.addWidget(self.b_export, 1, 1)
        g.addWidget(self.b_rename, 2, 0); g.addWidget(self.b_delete, 2, 1)
        g.addWidget(self.b_combine, 3, 0, 1, 2)
        lv.addLayout(g)
        self.b_new.clicked.connect(self.new_measurement)
        self.b_import.clicked.connect(self.import_wav)
        self.b_rename.clicked.connect(self._rename)
        self.b_delete.clicked.connect(self._delete)
        lv.addWidget(_section("Compare with"))
        self.overlay_list = QListWidget()
        self.overlay_list.setMaximumHeight(100)
        self.overlay_list.itemChanged.connect(self._overlays_changed)
        lv.addWidget(self.overlay_list)
        lv.addWidget(_section("Compare with simulation"))
        self.sim_combo = QComboBox()
        self.sim_combo.currentIndexChanged.connect(lambda *_: self.session.set_sim_run(self.sim_combo.currentData()))
        lv.addWidget(self.sim_combo)

    def _tag_source(self):
        from ..explain import tag
        for w, k in ((self.run_combo, "meas:pick"), (self.b_new, "meas:new"), (self.b_import, "meas:import"),
                     (self.b_export, "meas:export"), (self.b_rename, "meas:pick"), (self.b_delete, "meas:pick"),
                     (self.overlay_list, "meas:compare"), (self.sim_combo, "meas:sim"), (self.b_combine, "meas:combine")):
            tag(w, k)

    # ------------------------------------------------------------------ right: gate + calibration
    def _build_tools(self, tv):
        tv.addWidget(_section("Gate (time window)"))
        f = QFormLayout()
        self.g_auto = QCheckBox("Automatic: end before the first reflection")
        self.g_len = QDoubleSpinBox(); self.g_len.setRange(0.5, 500); self.g_len.setDecimals(2); self.g_len.setSuffix(" ms")
        self.g_pre = QDoubleSpinBox(); self.g_pre.setRange(0.05, 20); self.g_pre.setDecimals(2); self.g_pre.setSuffix(" ms")
        self.g_taper = QDoubleSpinBox(); self.g_taper.setRange(5, 80); self.g_taper.setDecimals(0); self.g_taper.setSuffix(" %")
        tv.addWidget(self.g_auto)
        f.addRow("Length", self.g_len)
        f.addRow("Before onset", self.g_pre)
        f.addRow("Fade-out", self.g_taper)
        tv.addLayout(f)
        self.g_info = QLabel(""); self.g_info.setObjectName("dim"); self.g_info.setWordWrap(True)
        tv.addWidget(self.g_info)
        tv.addWidget(_section("Calibration"))
        cf = QFormLayout()
        self.mic_combo = QComboBox()
        self.mic_combo.setMinimumWidth(50); self.mic_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        cf.addRow("Microphone", self.mic_combo)
        crow = QHBoxLayout()
        self.b_cal = QPushButton("Add…"); self.b_cal_clear = QPushButton("Remove")
        self.b_cal.setToolTip("Add a microphone and its calibration file")
        for b in (self.b_cal, self.b_cal_clear):
            b.setAutoDefault(False); b.setMinimumWidth(1)
        crow.addWidget(self.b_cal, 2); crow.addWidget(self.b_cal_clear, 1)
        cf.addRow("", crow)
        self.offset = QDoubleSpinBox(); self.offset.setRange(-200, 200); self.offset.setDecimals(1); self.offset.setSuffix(" dB")
        self.offset.setKeyboardTracking(False)
        cf.addRow("Level offset", self.offset)
        tv.addLayout(cf)
        self.cal_lab = QLabel(""); self.cal_lab.setObjectName("dim"); self.cal_lab.setWordWrap(True)
        tv.addWidget(self.cal_lab)
        self.mic_combo.currentIndexChanged.connect(self._mic_chosen)
        for w in (self.g_len, self.g_pre, self.g_taper, self.offset):
            w.setKeyboardTracking(False); w.setMinimumWidth(50); w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.g_auto.toggled.connect(self._gate_edited)
        for w in (self.g_len, self.g_pre, self.g_taper):
            w.valueChanged.connect(self._gate_edited)
        self.offset.valueChanged.connect(self._offset_edited)
        self.b_cal.clicked.connect(self._add_mic)
        self.b_cal_clear.clicked.connect(self._remove_mic)
        from ..explain import tag
        for w, k in ((self.g_auto, "meas:gate_auto"), (self.g_len, "meas:gate_length"), (self.g_pre, "meas:gate_pre"),
                     (self.g_taper, "meas:gate_taper"), (self.b_cal, "meas:mic_cal"), (self.b_cal_clear, "meas:mic_cal"),
                     (self.cal_lab, "meas:mic_cal"), (self.mic_combo, "meas:mic_cal"), (self.offset, "meas:level_offset")):
            tag(w, k)
        self.session.changed.connect(self._refresh_gate)

    # ------------------------------------------------------------------ document
    def set_document(self, doc, mid=None):
        self.doc = doc
        self._fill_measurements(mid)
        self.session.set_document(doc, mid)
        if self.session.primary:
            self.run_combo.blockSignals(True)
            self.run_combo.setCurrentIndex(max(self.run_combo.findData(self.session.primary), 0))
            self.run_combo.blockSignals(False)
        self._fill_overlays()
        self._fill_sims()
        self._refresh_settings()
        self._refresh_gate()

    def _fill_measurements(self, mid=None):
        self.run_combo.blockSignals(True)
        self.run_combo.clear()
        for m in self.doc.project.measurements:
            self.run_combo.addItem(m.name, m.id)
        if not self.doc.project.measurements:
            self.run_combo.addItem("(no measurements yet)", None)
        self.run_combo.blockSignals(False)
        has = bool(self.doc.project.measurements)
        for b in (self.b_rename, self.b_delete, self.b_export):
            b.setEnabled(has)
        self.b_combine.setEnabled(len(self.doc.project.measurements) >= 2)

    def _fill_overlays(self):
        self.overlay_list.blockSignals(True)
        self.overlay_list.clear()
        for m in self.doc.project.measurements:
            if m.id == self.session.primary:
                continue
            it = QListWidgetItem(m.name)
            it.setData(Qt.UserRole, m.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if m.id in self.session.overlays else Qt.Unchecked)
            self.overlay_list.addItem(it)
        if not self.overlay_list.count():
            it = QListWidgetItem("(measure more to compare)")
            it.setFlags(Qt.NoItemFlags)
            self.overlay_list.addItem(it)
        self.overlay_list.blockSignals(False)

    def _fill_sims(self):
        self.sim_combo.blockSignals(True)
        self.sim_combo.clear()
        self.sim_combo.addItem("None", None)
        for r in self.doc.project.runs:
            self.sim_combo.addItem(r.name, r.id)
        self.sim_combo.setCurrentIndex(max(self.sim_combo.findData(self.session.sim_run), 0))
        self.sim_combo.setEnabled(bool(self.doc.project.runs))
        self.sim_combo.blockSignals(False)

    def _refresh_settings(self):
        ms = self.doc.project.measure_settings or {}
        self.offset.blockSignals(True)
        self.offset.setValue(float(ms.get("level_offset_db", 0.0)))
        self.offset.blockSignals(False)
        self._fill_mics()

    def _refresh_gate(self):
        rec = self.session.record(self.session.primary) if self.session.primary else None
        A = self.session.primary_analysis() if rec else None
        for w in (self.g_auto, self.g_len, self.g_pre, self.g_taper):
            w.setEnabled(rec is not None)
        if rec is None:
            self.g_info.setText("Measure or import a response to set its gate.")
            self.warn_lab.setVisible(False)
            return
        from .session import gate_of
        g = gate_of(rec)
        for w, val in ((self.g_auto, g.auto), (self.g_pre, g.pre_ms), (self.g_taper, g.taper * 100)):
            w.blockSignals(True)
            w.setChecked(val) if isinstance(w, QCheckBox) else w.setValue(val)
            w.blockSignals(False)
        self.g_len.blockSignals(True)
        self.g_len.setValue(A["measure"]["gate"]["length_ms"] if (A and g.auto) else g.length_ms)
        self.g_len.blockSignals(False)
        self.g_len.setEnabled(not g.auto)
        warns = [m for lvl, m in (A["measure"].get("checks", []) if A else []) if lvl != "ok"]
        if warns:
            from .. import theme
            t = theme.current()
            self.warn_lab.setText(f'<span style="color:{t.warn}">⚠ {len(warns)} check'
                                  f'{"s" if len(warns) > 1 else ""}:</span> ' + " ".join(warns[:2])
                                  + (" …" if len(warns) > 2 else "") + " (see Measurement summary)")
        self.warn_lab.setVisible(bool(warns))
        if A:
            G = A["measure"]["gate"]
            how = ("ends at the first reflection" if G["reflection_found"] else "no reflection found (20 ms)") \
                if g.auto else "manual"
            self.g_info.setText(f"{G['length_ms']:.2f} ms, {how}. The gated response is valid above "
                                f"{G['valid_lo']:.0f} Hz.")

    # ------------------------------------------------------------------ edits
    def _run_changed(self):
        mid = self.run_combo.currentData()
        if mid and mid != self.session.primary:
            self.session.set_primary(mid)
            self._fill_overlays()
            self._refresh_gate()
            self._fill_mics()

    def _gate_edited(self, *_):
        rec = self.session.record(self.session.primary)
        if rec is None:
            return
        rec.gate = {"auto": self.g_auto.isChecked(), "length_ms": float(self.g_len.value()),
                    "pre_ms": float(self.g_pre.value()), "taper": float(self.g_taper.value()) / 100.0}
        self.session.invalidate()
        self.changedProject.emit("gate")

    def _offset_edited(self, v):
        self.doc.project.measure_settings = {**(self.doc.project.measure_settings or {}), "level_offset_db": float(v)}
        self.session.invalidate()
        self.changedProject.emit("calibration")

    # ------------------------------------------------------------------ microphones
    def _fill_mics(self):
        """None, the saved microphones, and the one stored with the selected measurement (if not in the library)."""
        from . import mics
        rec = self.session.record(self.session.primary) if self.session.primary else None
        cur = ((rec.meta or {}).get("mic") or {}) if rec else {}
        self.mic_combo.blockSignals(True)
        self.mic_combo.clear()
        self.mic_combo.addItem("None (flat)", None)
        lib = mics.load()
        for m in lib:
            self.mic_combo.addItem(m["name"], m["name"])
        if cur.get("name") and not any(m["name"] == cur["name"] for m in lib):
            self.mic_combo.addItem(f"{cur['name']} (stored in this measurement)", cur["name"])
        self.mic_combo.setCurrentIndex(max(self.mic_combo.findData(cur.get("name")), 0))
        self.mic_combo.setEnabled(rec is not None)
        self.mic_combo.blockSignals(False)
        self.b_cal_clear.setEnabled(any(m["name"] == cur.get("name") for m in lib))
        info = []
        if cur.get("serial"):
            info.append(f"serial {cur['serial']}")
        if cur.get("sens_db") is not None:
            info.append(f"sensitivity factor {cur['sens_db']:+.2f} dB in the file (use Level offset for absolute SPL)")
        if cur.get("cal"):
            info.insert(0, f"Calibration applied ({len(cur['cal'])} points)")
        self.cal_lab.setText(" · ".join(info) if info else ("No microphone calibration: the mic is assumed flat."
                                                            if rec else ""))

    def _mic_chosen(self, *_):
        from . import mics
        rec = self.session.record(self.session.primary)
        if rec is None:
            return
        name = self.mic_combo.currentData()
        meta = dict(rec.meta or {})
        if name is None:
            meta.pop("mic", None)
        else:
            entry = mics.get(name)
            if entry is not None:            # (an entry only stored in the measurement keeps its own copy)
                meta["mic"] = mics.for_record(entry)
        rec.meta = meta
        mics.set_last(name)
        self._fill_mics()
        self.session.invalidate()
        self.changedProject.emit("microphone")

    def _add_mic(self):
        from . import mics
        path, _ = QFileDialog.getOpenFileName(self, "Microphone calibration file", "",
                                              "Calibration files (*.txt *.cal *.frd *.csv);;All files (*)")
        if not path:
            return
        try:
            cal = fileio.read_cal_file(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Microphone calibration", f"Could not read {Path(path).name}: {e}")
            return
        suggestion = f"Microphone {cal['serial']}" if cal["serial"] else Path(path).stem
        name, ok = QInputDialog.getText(self, "Add microphone", "Name (for example the model and serial number)",
                                        text=suggestion)
        if not ok or not name.strip():
            return
        mics.add({"name": name.strip(), "cal": [list(x) for x in cal["points"]], "file": Path(path).name,
                  "sens_db": cal["sens_db"], "serial": cal["serial"]})
        self._fill_mics()
        if self.session.primary:
            self.mic_combo.setCurrentIndex(max(self.mic_combo.findData(name.strip()), 0))   # applies it
        else:
            mics.set_last(name.strip())

    def _remove_mic(self):
        from . import mics
        name = self.mic_combo.currentData()
        if not name or QMessageBox.question(
                self, "Remove microphone", f"Remove '{name}' from your microphone list? Measurements made with it "
                                           "keep their copy of its calibration.") != QMessageBox.Yes:
            return
        mics.remove(name)
        self._fill_mics()

    # ------------------------------------------------------------------ add / remove
    def _add(self, name, ir, noise, fs, meta, source, extras=None, gate=None):
        from . import mics
        meta = dict(meta)
        if "mic" not in meta and (m := mics.for_record(mics.get(mics.last()))):
            meta["mic"] = m                    # new measurements use the last microphone chosen
        rec = self.doc.project.new_measurement(name=name, fs=int(fs), source=source, meta=meta, gate=dict(gate or {}))
        self.doc.save_measurement(rec, ir, noise, extras)
        self._fill_measurements(rec.id)
        self.session.set_document(self.doc, rec.id)
        self.run_combo.setCurrentIndex(max(self.run_combo.findData(rec.id), 0))
        self._fill_overlays()
        self._refresh_gate()
        self._fill_mics()
        self.changedProject.emit("measurement")

    def new_measurement(self):
        from .capture_dialog import CaptureDialog
        dlg = CaptureDialog(f"Measurement {len(self.doc.project.measurements) + 1}", self)
        if dlg.exec() and dlg.result is not None:
            r = dlg.result
            self._add(dlg.name, r.ir, r.noise, r.fs, r.meta, "capture", r.extras)

    # ------------------------------------------------------------------ combine
    def average(self):
        from speakersim.measure import combine
        from .combine_dialog import AverageDialog
        recs = list(self.doc.project.measurements)
        dlg = AverageDialog(recs, self)
        if not dlg.exec():
            return
        chosen = [self.session.record(i) for i in dlg.ids]
        fs = chosen[0].fs
        try:
            if dlg.method == "vector":
                if any(r.fs != fs for r in chosen):
                    raise ValueError("a vector average needs the same sample rate for every measurement")
                ir = combine.vector_average([self.doc.load_measurement(r.id)[0] for r in chosen])
                gate = dict(chosen[0].gate or {})
                mphase = False
            else:
                As = [self._analysis_of(r.id) for r in chosen]
                f = As[0]["freqs"]
                key = (lambda A: A["frequency"]["spl"]) if dlg.use_gated else (lambda A: A["measure"]["spl_full"])
                curves = [np.interp(np.log(f), np.log(A["freqs"]), key(A)) for A in As]
                lo = max(A["measure"]["gate"]["valid_lo"] for A in As) if dlg.use_gated else f[0]
                db = combine.rms_average_db(curves)
                db = np.where(f < lo, db - 12 * np.log2(lo / f), db)   # below the gate limit: don't invent bass
                ir = combine.minimum_phase_ir(f, db, fs)
                gate = {"auto": False, "length_ms": 300.0}
                mphase = True
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Average measurements", str(e))
            return
        meta = {"source": "average", "derived": True, "method": dlg.method, "from": [r.name for r in chosen],
                "min_phase": mphase, "gated": bool(dlg.use_gated)}
        self._add(dlg.name, ir, None, fs, meta, "average", gate=gate)

    def merge(self):
        from speakersim.measure import combine
        from .combine_dialog import MergeDialog
        recs = list(self.doc.project.measurements)
        A_far = self.session.primary_analysis()
        splice = float(np.clip(1.5 * A_far["measure"]["gate"]["valid_lo"], 100, 600)) if A_far else 300.0
        dlg = MergeDialog(recs, round(splice), self)
        if not dlg.exec():
            return
        try:
            An, Af = self._analysis_of(dlg.near_id), self._analysis_of(dlg.far_id)
            f = Af["freqs"]
            near = np.interp(np.log(f), np.log(An["freqs"]), An["measure"]["spl_full"])
            if dlg.splice_hz < Af["measure"]["gate"]["valid_lo"]:
                raise ValueError(f"The splice ({dlg.splice_hz:.0f} Hz) is below the far field's gate limit "
                                 f"({Af['measure']['gate']['valid_lo']:.0f} Hz): raise it, or use a longer gate.")
            db, off = combine.merge_near_far(f, near, Af["frequency"]["spl"], dlg.splice_hz)
            fs = self.session.record(dlg.far_id).fs
            ir = combine.minimum_phase_ir(f, db, fs)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Merge near-field and far-field", str(e))
            return
        meta = {"source": "merge", "derived": True, "min_phase": True, "splice_hz": dlg.splice_hz,
                "near_offset_db": off, "from": [self.session.run_name(dlg.near_id), self.session.run_name(dlg.far_id)]}
        self._add(dlg.name, ir, None, fs, meta, "merge", gate={"auto": False, "length_ms": 300.0})

    def _analysis_of(self, mid):
        got = self.session.get(mid)
        if not got:
            raise ValueError(f"Couldn't analyse '{self.session.run_name(mid)}'.")
        return got[1]

    def import_wav(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import an impulse response", "", "WAV files (*.wav);;All files (*)")
        if not path:
            return
        try:
            ir, fs = fileio.load_wav_ir(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Import impulse response", f"Could not read {Path(path).name}: {e}")
            return
        self._add(Path(path).stem, ir, None, fs, {"source": "import", "file": Path(path).name}, "import")

    def _rename(self):
        rec = self.session.record(self.session.primary)
        if rec is None:
            return
        name, ok = QInputDialog.getText(self, "Rename measurement", "Name", text=rec.name)
        if ok and name.strip():
            rec.name = name.strip()
            self._fill_measurements(rec.id)
            self.run_combo.setCurrentIndex(max(self.run_combo.findData(rec.id), 0))
            self._fill_overlays()
            self.session.changed.emit()
            self.changedProject.emit("measurement")

    def _delete(self):
        rec = self.session.record(self.session.primary)
        if rec is None:
            return
        if QMessageBox.question(self, "Delete measurement", f"Delete '{rec.name}'? This can't be undone.") \
                != QMessageBox.Yes:
            return
        self.doc.delete_measurement(rec.id)
        self._fill_measurements()
        self.session.set_document(self.doc)
        if self.session.primary:
            self.run_combo.setCurrentIndex(max(self.run_combo.findData(self.session.primary), 0))
        self._fill_overlays()
        self._refresh_gate()
        self.changedProject.emit("measurement")

    def _export(self, kind):
        rec = self.session.record(self.session.primary)
        A = self.session.primary_analysis()
        if rec is None or A is None:
            return
        flt = {"wav": "WAV (*.wav)", "frd": "FRD (*.frd)", "csv": "CSV (*.csv)"}[kind]
        path, _ = QFileDialog.getSaveFileName(self, "Export measurement", f"{rec.name}.{kind}", flt)
        if not path:
            return
        try:
            if kind == "wav":
                ir, _ = self.doc.load_measurement(rec.id)
                fileio.save_wav_ir(path, ir, rec.fs)
            else:
                f, F = A["freqs"], A["frequency"]
                if kind == "frd":
                    fileio.save_frd(path, f, F["spl"], F["phase_deg"], rec.name)
                else:
                    fileio.save_csv(path, {"freq_hz": f, "gated_db": F["spl"], "phase_deg": F["phase_deg"],
                                           "in_room_db": A["measure"]["spl_full"]})
        except OSError as e:
            QMessageBox.warning(self, "Export measurement", f"Could not write the file: {e}")
