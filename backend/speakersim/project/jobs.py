"""Run simulations in a separate process so the UI stays responsive and Cancel is clean.

The parent saves the document's working folder state (project.json), the child
reopens that folder, runs the pipeline, writes results into the same folder and
reports progress/log/result messages over a multiprocessing queue. Cancel =
terminate the child (its partial results folder is removed by the parent).

Message tuples on the queue:
    ("progress", stage, fraction, text)
    ("log", level, text)
    ("done", run_record_dict)
    ("error", message, traceback_text)
"""
from __future__ import annotations

import json
import logging
import multiprocessing as mp
import queue as _queue
import shutil
import traceback
from pathlib import Path

from .io import PROJECT_JSON, ProjectDocument
from .model import Project, RunRecord, _build


class _QueueLog(logging.Handler):
    def __init__(self, q):
        super().__init__()
        self.q = q

    def emit(self, record):
        try:
            self.q.put(("log", record.levelname, self.format(record)))
        except Exception:
            pass


def _child(workdir: str, name: str | None, workers: int | None, q):
    h = _QueueLog(q)
    h.setFormatter(logging.Formatter("%(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.INFO)
    try:
        from . import pipeline
        wd = Path(workdir)
        doc = ProjectDocument.__new__(ProjectDocument)  # reuse the parent's folder, don't make a temp dir
        doc.workdir, doc.path = wd, None
        doc.project = Project.from_dict(json.loads((wd / PROJECT_JSON).read_text(encoding="utf-8")))
        doc.close = lambda: None  # never delete the parent's folder from the child
        rec = pipeline.run(doc, name=name, workers=workers,
                           progress=lambda s, f, t: q.put(("progress", s, float(f), t)))
        q.put(("done", rec.__dict__))
    except BaseException as e:  # noqa: BLE001 - report everything to the parent
        q.put(("error", f"{type(e).__name__}: {e}", traceback.format_exc()))


class SimulationJob:
    """Start with .start(); poll() returns new messages (non-blocking)."""

    def __init__(self, doc: ProjectDocument, name: str | None = None, workers: int | None = None):
        self.doc = doc
        self.name = name
        self.workers = workers
        self._ctx = mp.get_context("spawn")
        self.q = self._ctx.Queue()
        self.proc = None
        self.result: RunRecord | None = None
        self.error: str | None = None
        self._known_runs = {p.name for p in (doc.workdir / "results").iterdir()}

    def start(self):
        (self.doc.workdir / PROJECT_JSON).write_text(json.dumps(self.doc.project.to_dict(), indent=2),
                                                     encoding="utf-8")
        self.proc = self._ctx.Process(target=_child, args=(str(self.doc.workdir), self.name, self.workers, self.q),
                                      daemon=True)
        self.proc.start()

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.is_alive() and self.result is None and self.error is None

    def poll(self) -> list[tuple]:
        msgs = []
        while True:
            try:
                m = self.q.get_nowait()
            except _queue.Empty:
                break
            if m[0] == "done":
                self.result = _build(RunRecord, m[1])
                self.doc.project.runs.append(self.result)
            elif m[0] == "error":
                self.error = m[1]
            msgs.append(m)
        if not msgs and self.proc is not None and not self.proc.is_alive() and self.result is None \
                and self.error is None:
            self.error = f"simulation process exited unexpectedly (code {self.proc.exitcode})"
            msgs.append(("error", self.error, ""))
        return msgs

    def cancel(self):
        if self.proc is not None and self.proc.is_alive():
            self.proc.terminate()
            self.proc.join(5)
        # remove any partial results folder the child created
        for p in (self.doc.workdir / "results").iterdir():
            if p.name not in self._known_runs and not any(r.id == p.name for r in self.doc.project.runs):
                shutil.rmtree(p, ignore_errors=True)
        self.error = self.error or "cancelled"

    def wait(self, timeout: float | None = None, on_message=None) -> RunRecord:
        """Blocking helper for CLI/tests."""
        import time
        t0 = time.time()
        while True:
            for m in self.poll():
                if on_message:
                    on_message(m)
            if self.result or self.error:
                break
            if timeout and time.time() - t0 > timeout:
                self.cancel()
                break
            time.sleep(0.1)
        if self.error:
            raise RuntimeError(self.error)
        return self.result
