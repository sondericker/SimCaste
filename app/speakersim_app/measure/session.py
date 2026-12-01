"""Measure session: which measurements are shown, their gating, calibration, and an optional simulation overlay.

It provides the same interface as the Analyze session (datasets, view options, markers, linked cursor), so the graph
panels, tools and exports work unchanged on measurements.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict

import numpy as np

from speakersim.measure.analysis import Gate, MeasureOptions, analyze_measurement

from ..analysis.session import AnalysisSession, Dataset

log = logging.getLogger("speakersim.app.measure")


def gate_of(rec) -> Gate:
    g = Gate()
    for k, v in (rec.gate or {}).items():
        if hasattr(g, k):
            setattr(g, k, type(getattr(g, k))(v))
    return g


class MeasureSession(AnalysisSession):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.sim_run: str | None = None
        self._sim_cache: dict = {}

    # ------------------------------------------------------------------ setup
    def _ids(self):
        return [m.id for m in self.doc.project.measurements] if self.doc else []

    def set_document(self, doc, mid=None):
        self.doc = doc
        self._cache.clear()
        self._sim_cache.clear()
        ids = self._ids()
        self.primary = mid if mid in ids else (self.primary if self.primary in ids else (ids[-1] if ids else None))
        self.overlays = [o for o in self.overlays if o in ids and o != self.primary]
        runs = [r.id for r in doc.project.runs] if doc else []
        if self.sim_run not in runs:
            self.sim_run = None
        self.markers.clear()
        self.changed.emit()

    def set_sim_run(self, run_id):
        self.sim_run = run_id or None
        self._cache.clear()
        self.changed.emit()

    def options(self) -> MeasureOptions:
        ms = (self.doc.project.measure_settings or {}) if self.doc else {}
        return MeasureOptions(level_offset_db=float(ms.get("level_offset_db", 0.0)),
                              mic_cal=ms.get("mic_cal") or None)

    def record(self, mid):
        return next((m for m in self.doc.project.measurements if m.id == mid), None) if self.doc else None

    # ------------------------------------------------------------------ data
    def run_name(self, mid):
        r = self.record(mid)
        return r.name if r else mid

    def _sim_overlay(self):
        if not self.sim_run or not self.doc:
            return None
        if self.sim_run not in self._sim_cache:
            from speakersim.project.pipeline import analyze_run
            try:
                _, A = analyze_run(self.doc, self.sim_run, self.opts, self.lib)
                name = next((r.name for r in self.doc.project.runs if r.id == self.sim_run), "simulation")
                self._sim_cache[self.sim_run] = (A["freqs"], A["frequency"]["spl"], name)
            except Exception as e:  # noqa: BLE001
                log.error("simulation overlay failed: %s", e)
                self._sim_cache[self.sim_run] = None
        return self._sim_cache[self.sim_run]

    def _key(self, mid):
        r = self.record(mid)
        mic = (r.meta or {}).get("mic") if r else None
        return (mid, json.dumps(r.gate if r else {}, sort_keys=True), json.dumps(mic, sort_keys=True, default=str),
                json.dumps(asdict(self.options()), sort_keys=True, default=str), self.sim_run)

    def get(self, mid):
        k = self._key(mid)
        if k not in self._cache:
            r = self.record(mid)
            try:
                ir, noise = self.doc.load_measurement(mid)
                opts = self.options()
                opts.gate = gate_of(r)
                mic = (r.meta or {}).get("mic")
                if mic and mic.get("cal"):            # the microphone this measurement was made with
                    opts.mic_cal = mic["cal"]
                meta = dict(r.meta or {})
                extras = self.doc.load_measurement_extras(mid)
                A = analyze_measurement(ir, float(r.fs), noise, opts, meta, self._sim_overlay(), extras)
                self._cache[k] = ({}, A)
            except Exception as e:  # noqa: BLE001
                log.error("analysis of measurement %s failed: %s", self.run_name(mid), e)
                self._cache[k] = None
        return self._cache[k]

    def datasets(self) -> list[Dataset]:
        if not self.doc or not self.primary:
            return []
        out = []
        for i, mid in enumerate([self.primary] + self.overlays):
            got = self.get(mid)
            if got:
                out.append(Dataset(mid, self.run_name(mid), got[0], got[1], i == 0, i))
        return out

    def primary_analysis(self):
        got = self.get(self.primary) if self.primary else None
        return got[1] if got else None


def is_finite_array(x) -> bool:
    return x is not None and np.size(x) and np.isfinite(x).all()
