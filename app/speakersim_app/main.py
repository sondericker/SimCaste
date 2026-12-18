"""Application entry point.

    python -m speakersim_app [project.ssim] [--example] [--screenshot out.png]

--screenshot renders the window once loaded, saves a PNG and exits (used for
visual checks and docs).
"""
from __future__ import annotations

import argparse
import logging
import multiprocessing as mp
import os
import sys

os.environ.setdefault("QT_API", "pyside6")


def main(argv=None):
    mp.freeze_support()  # PyInstaller: spawned simulation workers re-enter here
    if len(sys.argv) > 1 and sys.argv[1] == "--mesh-child":  # the frozen app as an isolated netgen mesher
        from speakersim.geometry.ng_isolate import child_main
        return child_main(*sys.argv[2:5])
    ap = argparse.ArgumentParser(prog="simcaste")
    ap.add_argument("project", nargs="?")
    ap.add_argument("--example", action="store_true", help="start with the ported-subwoofer example")
    ap.add_argument("--screenshot", help="save a window screenshot to this PNG and exit")
    ap.add_argument("--select", help="select this Design tree item at start, e.g. role, crossover, driver:Woofer (developer aid)")
    ap.add_argument("--mode", choices=["design", "crossover", "simulate", "analysis"], help="start in this mode")
    ap.add_argument("--gpu-check", metavar="OUT.txt",
                    help="detect the optional NVIDIA GPU add-on, write the result to this file, then exit")
    ap.add_argument("--fdtd-check", metavar="OUT.txt",
                    help="run a tiny transient (FDTD) simulation on the GPU (if any) and the CPU, write the result "
                         "to this file, then exit")
    ap.add_argument("--preset", help="analysis preset name (with --mode analysis)")
    ap.add_argument("--run", action="store_true", help="run the simulation after opening (with --screenshot: wait for it)")
    ap.add_argument("--help-topic", metavar="KEY",
                    help="open the Help Center on this topic, e.g. graph:spl (with --screenshot: capture it)")
    a = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    if sys.platform == "win32":  # own taskbar identity + icon instead of python.exe's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SubcasteSound.SimCaste")
        except Exception:
            pass
    if a.gpu_check:  # the frozen app has no console: write the result to a file (used by the build smoke test)
        from speakersim.fem import gpu
        st = gpu.status()
        with open(a.gpu_check, "w", encoding="utf-8") as fh:
            fh.write(("GPU OK: " if st["available"] else "GPU unavailable: ")
                     + (f"{st['device']} ({st['memory_gb']:.0f} GB)" if st["available"] else st["reason"]) + "\n")
        return 0 if st["available"] else 1
    if a.fdtd_check:  # build smoke test: the transient solver's GPU (CuPy / Metal) and CPU (numba) kernels in the frozen app
        return _fdtd_check(a.fdtd_check)
    from PySide6.QtCore import QSettings, QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from .theme import COMPANY, PRODUCT, brand_path
    QApplication.setApplicationName(PRODUCT)
    QApplication.setOrganizationName(COMPANY)
    QApplication.setApplicationDisplayName(PRODUCT)
    app = QApplication(sys.argv[:1])
    _crash_log()
    from . import gc_guard
    gc_guard.install(app)      # collect garbage on the GUI thread only (Qt widgets die in a solver thread otherwise)
    from . import enter_guard
    enter_guard.install(app)   # Enter takes a typed value; it never presses a dialog's OK
    from . import theme
    theme.apply(app, "dark")   # SimCaste is dark-only
    app.setWindowIcon(QIcon(brand_path("app.ico" if sys.platform == "win32" else "app_icon.png")))
    from .brand_ui import Splash
    splash = Splash()
    splash.show()
    splash.status("Loading 3D engine…")
    app.processEvents()
    from .main_window import MainWindow  # heavy: VTK, PyVista, solver modules
    splash.status("Preparing workspace…")
    app.processEvents()

    w = MainWindow()
    if a.project:
        w.open_path(a.project, confirm=False)
    elif a.example:
        w.new_document(example=True)
    if a.mode:
        w.set_mode(a.mode)
    if a.preset:
        w.analysis.apply_preset(a.preset)
    if a.select:
        kind, _, key = a.select.partition(":")
        if kind == "driver" and key:              # driver:<label>
            key = next((d.id for d in w.doc.project.drivers if d.label == key), key)
        w.tree.select(kind, key or None)
    w.show()
    splash.finish(w)

    if a.help_topic:
        QTimer.singleShot(600, lambda: w.help_center(a.help_topic))
    if a.screenshot:
        def grab():
            app.processEvents()
            w.viewport.plotter.render()
            import os
            frac = os.environ.get("SIMCASTE_SHOT_SCROLL")      # developer aid: scroll visible pages (0..1)
            if frac:
                from PySide6.QtWidgets import QScrollArea
                for sa in w.findChildren(QScrollArea):
                    if sa.isVisible() and sa.verticalScrollBar().maximum() > 0:
                        sb = sa.verticalScrollBar()
                        sb.setValue(int(float(frac) * sb.maximum()))
                app.processEvents()
            from .helpcenter import HelpCenter
            target = HelpCenter._instance if a.help_topic and HelpCenter._instance is not None else w
            target.grab().save(a.screenshot)
            w.dirty = False
            w.close()

        if a.run:
            w.runner.finished.connect(lambda *_: QTimer.singleShot(1500, grab))
            w.runner.failed.connect(lambda *_: QTimer.singleShot(500, grab))
            QTimer.singleShot(800, w.run_simulation)
        else:
            # developer aid: wait longer, e.g. for the mesh to be measured on the Simulation page
            QTimer.singleShot(int(os.environ.get("SIMCASTE_SHOT_DELAY", 2500)), grab)
    elif a.run:
        QTimer.singleShot(500, w.run_simulation)
    elif not a.help_topic:
        QTimer.singleShot(700, w.show_tour)  # welcome tour (until "Don't show this again")
    code = app.exec()
    _finish(code)
    return code


def _fdtd_check(out_path: str) -> int:
    """Run the transient solver on a small sealed box (coarse cubes, short window) on the GPU when one is usable and
    on the CPU, and write one line per path to out_path. Returns 0 when every path that should work did."""
    import time

    import numpy as np
    from speakersim.fdtd import backend as fb
    from speakersim.fdtd import engine as fe
    from speakersim.fdtd.grid import build_grid
    from speakersim.project.examples import sealed_bookshelf
    from speakersim.project.io import ProjectDocument
    from speakersim.project.pipeline import resolve_drivers

    class _Obs:
        planes = []

        def __init__(self, pt):
            self.pt = pt

        def points(self):
            return self.pt[None, :]

    lines, ok = [], True
    try:
        doc = ProjectDocument(sealed_bookshelf())
        placements, drivers = resolve_drivers(doc.project)
        g = build_grid(doc, placements, 0.012)
        obs = _Obs(placements[0].center + 2.0 * np.asarray(placements[0].axis, float))
        paths = (["GPU"] if fb.available() else []) + ["CPU"]
        if not fb.available():
            lines.append(f"GPU unavailable: {fb.reason() or 'no GPU add-on / NVIDIA GPU'}")
            from speakersim.fem import gpu
            if gpu.status()["available"]:      # the GPU component works for the 3D FEM solver: it must work here too
                ok = False
                lines.append("FDTD GPU FAILED: the GPU component is installed and working, but the transient "
                             "solver cannot use it")
            import platform
            if sys.platform == "darwin" and platform.machine() == "arm64":    # every Apple Silicon Mac has Metal
                ok = False
                lines.append("FDTD GPU FAILED: this Mac's GPU (Metal) should run the transient solver")
        Hs = {}
        for name in paths:
            t = time.time()
            res = fe.run(g, placements, [d.kind for d in drivers], np.array([200.0, 400.0]), obs, f_top=1000.0,
                         window=0.003, use_gpu=(name == "GPU"))
            good = bool(np.all(np.isfinite(res.H)) and np.abs(res.H).max() > 0)
            ok &= good
            Hs[name] = res.H
            lines.append(f"FDTD {name} {'OK' if good else 'FAILED'}: {g.ncells / 1e6:.2f} M cubes, "
                         f"{time.time() - t:.1f} s" + (f" ({fb.name()})" if name == "GPU" else ""))
        if len(Hs) == 2:                       # the GPU kernels must give the CPU's answer
            d = float(np.abs(Hs["GPU"] - Hs["CPU"]).max() / max(np.abs(Hs["CPU"]).max(), 1e-30))
            ok &= d < 1e-3
            lines.append(f"FDTD GPU vs CPU {'OK' if d < 1e-3 else 'FAILED'}: largest difference {d:.1e}")
    except Exception as e:  # noqa: BLE001
        ok = False
        lines.append(f"FDTD FAILED: {type(e).__name__}: {e}")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0 if ok else 1


def _crash_log() -> None:
    """Write the Python stack of a hard crash (a fault inside Qt, VTK or a solver library, which closes the app with
    no message) to crash.log in the user's SimCaste folder."""
    import faulthandler
    import time
    if faulthandler.is_enabled():
        return
    try:
        from speakersim import __version__
        from speakersim.drivers.library import user_data_dir
        path = user_data_dir() / "crash.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        big = path.exists() and path.stat().st_size > 1_000_000
        _crash_log.file = open(path, "w" if big else "a", encoding="utf-8")    # kept open: written while crashing
        _crash_log.file.write(f"--- SimCaste {__version__} started {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        _crash_log.file.flush()
        faulthandler.enable(_crash_log.file)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).info("no crash log", exc_info=True)


def _finish(code: int) -> None:
    """End the process without Python's interpreter teardown.

    By now the main window's closeEvent has saved the settings and closed the project. Letting Python finalise would
    run PySide6's shutdown clean-up, which on macOS can delete Qt widgets a second time and segfault ("Python quit
    unexpectedly" on Cmd-Q). Flush what matters, stop any worker processes, then exit directly.

    On Windows even os._exit runs every DLL's unload code (ExitProcess), and a native library with a live thread
    (the GPU thread's CUDA context, a solver pool) could crash there: an access violation on 3 of 4 quits after a
    run. Everything worth keeping is written by then, so the process ends with TerminateProcess, which skips that."""
    import logging
    import multiprocessing
    from PySide6.QtCore import QSettings
    try:
        QSettings().sync()
        for ch in multiprocessing.active_children():   # simulation workers
            ch.terminate()
            ch.join(2)
        logging.shutdown()
        sys.stdout.flush(); sys.stderr.flush()
    finally:
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                k32 = ctypes.WinDLL("kernel32")
                k32.GetCurrentProcess.restype = wintypes.HANDLE
                k32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
                k32.TerminateProcess(k32.GetCurrentProcess(), code & 0xFFFFFFFF)
            except Exception:  # noqa: BLE001 - fall back to the plain exit
                pass
        os._exit(code)


if __name__ == "__main__":
    sys.exit(main())
