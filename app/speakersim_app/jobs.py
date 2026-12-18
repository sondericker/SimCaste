"""Qt wrapper around speakersim.project.jobs.SimulationJob (polled with a timer)."""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from speakersim.project.jobs import ParamSweepJob, SimulationJob

CANCELED = "Simulation canceled"      # the failed() message of a run the user stopped (not an error)

STAGE_WEIGHT = {"geometry": (0.00, 0.03), "mesh": (0.03, 0.12), "assemble": (0.12, 0.15),
                "solve": (0.15, 0.98), "extend": (0.98, 0.98), "save": (0.98, 1.00)}


def stage_weights(after_share=None) -> dict:
    """Progress bar ranges per stage. after_share: the estimated fraction of the solving time spent above the 3D
    range (transient solver, BEM, resonance search); the 3D sweep ("solve") and that work ("extend") split the
    solving part of the bar accordingly."""
    w = dict(STAGE_WEIGHT)
    if after_share:
        a = min(max(float(after_share), 0.0), 0.95)
        mid = 0.15 + 0.83 * (1 - a)
        w["solve"], w["extend"] = (0.15, mid), (mid, 0.98)
    return w


class JobRunner(QObject):
    progress = Signal(float, str)  # overall fraction 0..1, message
    log = Signal(str, str)  # level, text
    finished = Signal(object)  # RunRecord
    failed = Signal(str, str)  # message, traceback
    sweepFinished = Signal(list)  # [RunRecord] of a parameter sweep

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: SimulationJob | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._poll)
        self._t0 = 0.0
        self._solve_t0 = None
        self._weights = dict(STAGE_WEIGHT)
        self._total = 0.0

    @property
    def running(self) -> bool:
        return self.job is not None and self.job.running

    def start(self, doc, name=None, workers=None, solver="cpu", after_share=None):
        self.job = SimulationJob(doc, name=name, workers=workers, solver=solver)
        self.job.start()
        self._t0 = time.time()
        self._solve_t0 = None
        self._weights = stage_weights(after_share)
        self._total = 0.0
        self.timer.start()
        self.progress.emit(0.0, "starting simulation process")

    def start_sweep(self, doc, path, vals, names, workers=None, solver="cpu"):
        self.job = ParamSweepJob(doc, path, vals, names, workers=workers, solver=solver)
        self.job.start()
        self._t0 = time.time()
        self._solve_t0 = None
        self._weights = dict(STAGE_WEIGHT)
        self._total = 0.0
        self.timer.start()
        self.progress.emit(0.0, f"starting a sweep of {len(vals)} runs")

    def cancel(self):
        if self.job:
            self.timer.stop()
            self.job.cancel()
            self.failed.emit(CANCELED, "")
            self.job = None

    def _poll(self):
        if not self.job:
            return
        for m in self.job.poll():
            kind = m[0]
            if kind == "progress":
                stage, frac, text = m[1], m[2], m[3]
                lo, hi = self._weights.get(stage, (0, 1))
                if frac < 0:                       # text only: keep the bar where it is
                    total = max(self._total, lo)
                else:
                    total = max(self._total, lo + (hi - lo) * frac)   # never runs backwards
                self._total = total
                if stage == "solve":
                    if self._solve_t0 is None:
                        self._solve_t0 = time.time()
                    elif frac > 0.02:
                        el = time.time() - self._solve_t0
                        text += f" · about {el / frac * (1 - frac):.0f} s left"
                self.progress.emit(total, text)
            elif kind == "log":
                self.log.emit(m[1], m[2])
            elif kind == "step":
                self._solve_t0 = None
                self.log.emit("INFO", f"sweep step {m[1] + 1}/{m[2]}: {m[3]}")
            elif kind == "run_done":
                self.log.emit("OK", f"{m[1]['name']} finished")
            elif kind == "done":
                self.timer.stop()
                self.progress.emit(1.0, f"finished in {time.time() - self._t0:.0f} s")
                job, self.job = self.job, None
                if isinstance(job, ParamSweepJob):
                    self.sweepFinished.emit(list(job.results))
                else:
                    self.finished.emit(job.result)
                return
            elif kind == "error":
                self.timer.stop()
                self.job = None
                self.failed.emit(m[1], m[2])
                return
