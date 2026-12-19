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


def _exit_worker(q, code=0):
    """End a worker process without Python's interpreter teardown.

    Netgen's static destructors can abort at exit ("mutex lock failed"), which macOS reports as "Python/SimCaste quit
    unexpectedly" even though the run finished. Flush the message queue to the parent first, then exit directly."""
    import os
    try:
        q.close()
        q.join_thread()
        logging.shutdown()
    finally:
        os._exit(code)


def end_with_parent():
    """In a worker process: end it when the app's process is gone (a crash, or stopped in Task Manager), so no worker
    stays behind using memory or the GPU."""
    import os
    import threading
    parent = mp.parent_process()
    if parent is None:
        return

    def watch():
        parent.join()
        os._exit(1)
    threading.Thread(target=watch, name="parent-watch", daemon=True).start()


CRASH_FILE = "crash.txt"


def _crash_trace(workdir: str):
    """Write the Python stack of every thread to <workdir>/crash.txt if native code crashes the worker (a solver
    library running out of memory, for example), so the parent can tell where it stopped."""
    import faulthandler
    try:
        f = open(Path(workdir) / CRASH_FILE, "w", encoding="utf-8")
        faulthandler.enable(file=f, all_threads=True)
        return f   # kept open for the life of the process
    except Exception:  # noqa: BLE001
        return None


def _child(workdir: str, name: str | None, workers: int | None, q, solver: str = "cpu"):
    end_with_parent()
    _trace = _crash_trace(workdir)  # noqa: F841
    h = _QueueLog(q)
    h.setFormatter(logging.Formatter("%(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.INFO)
    for noisy in ("skfem", "matplotlib", "nvmath"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:
        from . import pipeline
        wd = Path(workdir)
        doc = ProjectDocument.__new__(ProjectDocument)  # reuse the parent's folder, don't make a temp dir
        doc.workdir, doc.path = wd, None
        doc.project = Project.from_dict(json.loads((wd / PROJECT_JSON).read_text(encoding="utf-8")))
        doc.close = lambda: None  # never delete the parent's folder from the child
        rec = pipeline.run(doc, name=name, workers=workers, solver=solver,
                           progress=lambda s, f, t: q.put(("progress", s, float(f), t)))
        q.put(("done", rec.__dict__))
    except BaseException as e:  # noqa: BLE001 - report everything to the parent
        msg = str(e) if isinstance(e, MemoryError) and str(e) else f"{type(e).__name__}: {e}"  # plain-language memory stops
        q.put(("error", msg, traceback.format_exc()))
    _exit_worker(q)


def _child_sweep(workdir: str, path: str, vals: list, names: list, workers: int | None, q, solver: str = "cpu"):
    """One worker process runs every step of a parameter sweep in turn."""
    end_with_parent()
    _trace = _crash_trace(workdir)  # noqa: F841
    h = _QueueLog(q)
    h.setFormatter(logging.Formatter("%(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.INFO)
    for noisy in ("skfem", "matplotlib", "nvmath"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:
        from . import param_sweep, pipeline
        wd = Path(workdir)
        doc = ProjectDocument.__new__(ProjectDocument)
        doc.workdir, doc.path = wd, None
        base = Project.from_dict(json.loads((wd / PROJECT_JSON).read_text(encoding="utf-8")))
        doc.close = lambda: None
        n = len(vals)
        for i, (v, name) in enumerate(zip(vals, names)):
            doc.project = param_sweep.variant(base, path, v)
            q.put(("step", i, n, name))
            try:
                rec = pipeline.run(doc, name=name, workers=workers, solver=solver,
                                   progress=lambda s, f, t, i=i: q.put(("progress", s, float(f), f"[{i + 1}/{n}] {t}")))
            except Exception as e:  # noqa: BLE001 - an impossible step (e.g. port too long) is skipped
                q.put(("log", "WARNING", f"{name}: skipped ({e})"))
                continue
            q.put(("run_done", rec.__dict__))
        q.put(("done", None))
    except BaseException as e:  # noqa: BLE001
        msg = str(e) if isinstance(e, MemoryError) and str(e) else f"{type(e).__name__}: {e}"  # plain-language memory stops
        q.put(("error", msg, traceback.format_exc()))
    _exit_worker(q)


def crash_message(code, last: str, crash_file: Path | None = None) -> tuple[str, str]:
    """(plain-language message, technical detail) for a worker process that died without reporting an error."""
    trace = ""
    try:
        if crash_file is not None and crash_file.exists():
            trace = crash_file.read_text(encoding="utf-8", errors="replace").strip()
    except Exception:  # noqa: BLE001
        pass
    u = (code or 0) & 0xFFFFFFFF
    native = u in (0xC0000005, 0xC0000409, 0xC0000374, 0xC00000FD) or (code is not None and code < 0) \
        or trace.startswith(("Windows fatal exception", "Fatal Python error"))
    where = f" It stopped at: \"{last.strip()[:160]}\"." if last.strip() else ""
    if native:
        gpu = "nvmath" in trace or "cudss" in trace.lower() or "gpu" in last.lower() or "hybrid" in last.lower()
        lib = "the NVIDIA GPU solver library" if gpu else "a solver library"
        err = f"Windows error 0x{u:08X}" if u > 0xFF else f"exit code {code}"
        if "meshing" in last.lower() or "build_air_mesh" in trace or "GenerateMesh" in trace:
            msg = (f"The simulation stopped: the 3D FEM mesher crashed ({err}) while meshing the air around the "
                   f"cabinet.{where} This is usually a shape it can't mesh (thin slivers where parts meet, or "
                   "parts that just touch), not memory. Move the part named in the design checks a little, or "
                   "change the 3D FEM mesh setting, and run it again.")
            return msg, trace
        msg = (f"The simulation stopped: {lib} crashed ({err}), almost always because the computer "
               f"ran out of memory.{where} Lower the 3D FEM limit or choose a coarser 3D FEM mesh on the Simulate page, close "
               "other apps, and run it again.")
    else:
        msg = f"The simulation process exited unexpectedly (code {code}).{where}"
    return msg, trace


class SimulationJob:
    """Start with .start(); poll() returns new messages (non-blocking)."""

    def __init__(self, doc: ProjectDocument, name: str | None = None, workers: int | None = None,
                 solver: str = "cpu"):
        self.doc = doc
        self.name = name
        self.workers = workers
        self.solver = solver
        self._ctx = mp.get_context("spawn")
        self.q = self._ctx.Queue()
        self.proc = None
        self.result: RunRecord | None = None
        self.error: str | None = None
        self._known_runs = {p.name for p in (doc.workdir / "results").iterdir()}
        self.results: list[RunRecord] = []
        self._last = ""   # the last progress/log text, to say where a crashed worker stopped

    def start(self):
        (self.doc.workdir / PROJECT_JSON).write_text(json.dumps(self.doc.project.to_dict(), indent=2),
                                                     encoding="utf-8")
        self.proc = self._ctx.Process(target=_child, args=(str(self.doc.workdir), self.name, self.workers, self.q,
                                                           self.solver), daemon=True)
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
            if m[0] == "run_done":  # one step of a parameter sweep
                rec = _build(RunRecord, m[1])
                self.doc.project.runs.append(rec)
                self.results.append(rec)
            elif m[0] == "done" and m[1] is None:  # end of a parameter sweep
                if self.results:
                    self.result = self.results[-1]
                else:
                    self.error = "the sweep produced no runs"
            elif m[0] == "done":
                self.result = _build(RunRecord, m[1])
                self.doc.project.runs.append(self.result)
            elif m[0] == "error":
                self.error = m[1]
            elif m[0] in ("log", "progress") and len(m) > 2:
                self._last = str(m[-1])
            msgs.append(m)
        if not msgs and self.proc is not None and not self.proc.is_alive() and self.result is None \
                and self.error is None:
            self.error, trace = crash_message(self.proc.exitcode, self._last, self.doc.workdir / CRASH_FILE)
            msgs.append(("error", self.error, trace))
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


class ParamSweepJob(SimulationJob):
    """Runs the project once per value of one parameter (see project.param_sweep)."""

    def __init__(self, doc: ProjectDocument, path: str, vals: list, names: list, workers: int | None = None,
                 solver: str = "cpu"):
        super().__init__(doc, None, workers, solver)
        self.path, self.vals, self.names = path, list(vals), list(names)

    def start(self):
        (self.doc.workdir / PROJECT_JSON).write_text(json.dumps(self.doc.project.to_dict(), indent=2),
                                                     encoding="utf-8")
        self.proc = self._ctx.Process(target=_child_sweep,
                                      args=(str(self.doc.workdir), self.path, self.vals, self.names, self.workers,
                                            self.q, self.solver), daemon=True)
        self.proc.start()


# ---------------------------------------------------------------------------------------------- mesh sizing
# Counting the unknowns means building the mesh. netgen holds the GIL while it meshes, so in a GUI thread it freezes
# the window for as long as that takes (tens of seconds for a large 3D FEM range): it runs in a worker process instead.
_MESH_POOL = None


def _measure_mesh(workdir: str, project_json: str):
    from . import engines, estimate
    from .pipeline import build_mesh, resolve_drivers
    import numpy as np
    doc = ProjectDocument.__new__(ProjectDocument)
    doc.workdir, doc.path = Path(workdir), None
    doc.project = Project.from_dict(json.loads(project_json))
    doc.close = lambda: None
    pl, _ = resolve_drivers(doc.project)
    mesh = build_mesh(doc, pl)
    wall = mesh.walls()
    P = mesh.points[np.unique(wall)] if len(wall) else mesh.points
    air = max(4.19 * mesh.domain_radius ** 3 - float(np.prod(P.max(0) - P.min(0))), 1e-3)
    n = estimate.mesh_ndofs(mesh, doc.project.sweep.order)
    return (n, air, [float(x) for x in (P.max(0) - P.min(0))],
            estimate.split_sizes(n, mesh.info.get("mirror"), mesh.info.get("mirror_pairs")),
            None if doc.project.enclosure.kind == "wizard" else engines.outside(doc, pl))


def measure_mesh(doc):
    """(unknowns, air volume m^3, cabinet extent [m], unknowns of each symmetry part, an imported
    cabinet's outside for the BEM (engines.outside; None for wizard designs)) of the project's mesh, built in
    a worker process (blocks the calling thread, not the GUI; call it from a background thread)."""
    global _MESH_POOL
    import atexit
    from concurrent.futures import ProcessPoolExecutor
    if _MESH_POOL is None:
        _MESH_POOL = ProcessPoolExecutor(max_workers=1, mp_context=mp.get_context("spawn"))
        atexit.register(shutdown_mesh_pool)
    fut = _MESH_POOL.submit(_measure_mesh, str(doc.workdir), json.dumps(doc.project.to_dict()))
    return fut.result()


def shutdown_mesh_pool():
    """Stop the sizing process (at exit, without waiting for a mesh in progress)."""
    global _MESH_POOL
    pool, _MESH_POOL = _MESH_POOL, None
    if pool is None:
        return
    for pr in list(getattr(pool, "_processes", {}).values()):
        try:
            pr.terminate()
        except Exception:  # noqa: BLE001
            pass
    pool.shutdown(wait=False, cancel_futures=True)
