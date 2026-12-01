"""Qt wrapper around speakersim.project.jobs.SimulationJob (polled with a timer)."""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from speakersim.project.jobs import ParamSweepJob, SimulationJob

STAGE_WEIGHT = {"geometry": (0.00, 0.03), "mesh": (0.03, 0.12), "assemble": (0.12, 0.15),
                "solve": (0.15, 0.98), "save": (0.98, 1.00)}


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

    @property
    def running(self) -> bool:
        return self.job is not None and self.job.running

    def start(self, doc, name=None, workers=None, solver="cpu"):
        self.job = SimulationJob(doc, name=name, workers=workers, solver=solver)
        self.job.start()
        self._t0 = time.time()
        self._solve_t0 = None
        self.timer.start()
        self.progress.emit(0.0, "starting simulation process")

    def start_sweep(self, doc, path, vals, names, workers=None, solver="cpu"):
        self.job = ParamSweepJob(doc, path, vals, names, workers=workers, solver=solver)
        self.job.start()
        self._t0 = time.time()
        self._solve_t0 = None
        self.timer.start()
        self.progress.emit(0.0, f"starting a sweep of {len(vals)} runs")

    def cancel(self):
        if self.job:
            self.timer.stop()
            self.job.cancel()
            self.failed.emit("Simulation cancelled", "")
            self.job = None

    def _poll(self):
        if not self.job:
            return
        for m in self.job.poll():
            kind = m[0]
            if kind == "progress":
                stage, frac, text = m[1], m[2], m[3]
                lo, hi = STAGE_WEIGHT.get(stage, (0, 1))
                total = lo + (hi - lo) * frac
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
