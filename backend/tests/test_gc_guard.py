"""Garbage collection stays on the GUI thread (speakersim_app/gc_guard.py).

The failure it prevents: a closed device dialog left in a reference cycle, then the cyclic collector running in a
solver thread, destroys Qt widgets off the GUI thread and the process aborts. This was the intermittent crash of the
threaded 2D sweeps in the test suite (and could happen in the app after closing a designer)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SCRIPT = r"""
import gc, sys, threading
sys.path[:0] = [{app!r}, {backend!r}]
from PySide6.QtWidgets import QApplication
app = QApplication([])
guard = {guard}
if not guard and sys.platform == "darwin":       # this one is meant to crash: no crash dialog on the user's screen
    import ctypes
    lib = ctypes.CDLL(None)
    lib.task_set_exception_ports(ctypes.c_uint.in_dll(lib, "mach_task_self_").value, 1 << 1 | 1 << 10, 0, 1, 0)
if guard:
    from speakersim_app import gc_guard
    gc_guard.install(app)
    assert not gc.isenabled()
from speakersim.drivers.library import DriverLibrary
from speakersim.project.model import DriverInstance
from speakersim_app.devices.plug_dialog import PlugDialog
drv = DriverLibrary().get("generic-6.5-mid")
for _ in range(3):
    dlg = PlugDialog(drv, DriverInstance(label="W", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1]), "mm")
    dlg.done(0)
    del dlg


def churn():                     # what a solver thread does: allocate (tuples, closures, arrays)
    if not guard:
        gc.collect()             # without the guard, this is what an automatic collection does here
    junk = [[(i, j) for j in range(50)] for i in range(20000)]
    return len(junk)


t = threading.Thread(target=churn)
t.start(); t.join()
if guard:
    from speakersim_app.gc_guard import collect
    for _ in range(3):
        collect()                # the timer's step, on the GUI thread
    gc.collect()
print("ok")
"""


def _run(guard: bool):
    code = SCRIPT.format(app=str(ROOT / "app"), backend=str(ROOT / "backend"), guard=guard)
    env = {"QT_QPA_PLATFORM": "offscreen"}
    import os
    env = {**os.environ, **env}
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=180, env=env)


def test_collection_only_on_the_gui_thread_keeps_closed_dialogs_safe():
    r = _run(guard=True)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr[-2000:]


def test_the_failure_it_prevents_is_real():
    """Without the guard the same script aborts (if Qt ever stops aborting here, this test says the guard may no
    longer be needed)."""
    r = _run(guard=False)
    assert r.returncode != 0, "collecting Qt widgets in a worker thread no longer aborts"
