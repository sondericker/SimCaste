"""netgen in a child process, so a crash is a failed attempt instead of the end of the run.

netgen sometimes dies outright on a shape it can't mesh (an access violation or heap corruption, often on the attempt
right after one that gave up: it keeps the unfinished mesh in a global). Inside the simulation worker that kills the
run, and the retries with other cell sizes and the repair steps never happen. Here each attempt runs in its own
process: the OCC geometry (with its face names and sizes) is pickled to a file, the child meshes it and pickles the
mesh back. A crash comes back as NgCrash, which the callers treat like netgen's own NgException.

The child is `python -m speakersim.geometry.ng_isolate IN OUT` (the frozen app: `SimCaste.exe --mesh-child IN OUT`,
dispatched first thing in speakersim_app.main). $SIMCASTE_MESH_ISOLATE=off meshes in the calling process."""
from __future__ import annotations

import os
import pickle
import subprocess
import sys
import tempfile
from pathlib import Path

CHILD_FLAG = "--mesh-child"


class NgCrash(RuntimeError):
    """netgen took the child process down (or it ran out of time)."""


def enabled() -> bool:
    return os.environ.get("SIMCASTE_MESH_ISOLATE", "").strip().lower() not in ("off", "0", "no")


def _cmd(inp: str, out: str) -> list[str]:
    pid = str(os.getpid())
    if getattr(sys, "frozen", False):
        return [sys.executable, CHILD_FLAG, inp, out, pid]
    return [sys.executable, "-m", "speakersim.geometry.ng_isolate", inp, out, pid]


def _watch_parent(pid: int):
    """Exit when the parent process is gone (a canceled run kills the worker; its mesher mustn't keep running)."""
    import threading
    import time

    def alive() -> bool:
        if sys.platform == "win32":
            import ctypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x00100000, False, pid)          # SYNCHRONIZE
            if not h:
                return False
            try:
                return k.WaitForSingleObject(h, 0) == 0x00000102  # WAIT_TIMEOUT: still running
            finally:
                k.CloseHandle(h)
        try:
            os.kill(pid, 0)
            return os.getppid() == pid
        except OSError:
            return False

    def run():
        while True:
            time.sleep(1.0)
            if not alive():
                os._exit(3)
    threading.Thread(target=run, daemon=True).start()


def generate(shape, timeout: float | None = None, **opts):
    """OCCGeometry(shape).GenerateMesh(**opts) in a child process; returns the netgen Mesh (with its geometry)."""
    import netgen.occ as occ
    geo = occ.OCCGeometry(shape)
    with tempfile.TemporaryDirectory(prefix="simcaste_mesh_") as tmp:
        inp, out = str(Path(tmp) / "in.pkl"), str(Path(tmp) / "out.pkl")
        with open(inp, "wb") as fh:
            pickle.dump((geo, opts), fh, protocol=pickle.HIGHEST_PROTOCOL)
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            p = subprocess.run(_cmd(inp, out), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout,
                               creationflags=flags)
        except subprocess.TimeoutExpired as err:
            raise NgCrash(f"the mesher took longer than {timeout:.0f} s") from err
        if not os.path.exists(out):
            tail = (p.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
            raise NgCrash(f"the mesher crashed (exit code 0x{(p.returncode or 0) & 0xFFFFFFFF:08X}) {tail[0]}".strip())
        with open(out, "rb") as fh:
            ok, payload = pickle.load(fh)
    if not ok:
        raise RuntimeError(payload)            # netgen's own message (NgException in the child)
    return payload


def child_main(inp: str, out: str, parent: str | None = None) -> int:
    if parent:
        _watch_parent(int(parent))
    with open(inp, "rb") as fh:
        geo, opts = pickle.load(fh)
    from netgen.meshing import Mesh
    try:
        mesh = geo.GenerateMesh(mesh=Mesh(3), **opts)
        res = (True, mesh)
    except Exception as err:  # noqa: BLE001 - reported to the parent
        res = (False, str(err) or type(err).__name__)
    with open(out + ".part", "wb") as fh:
        pickle.dump(res, fh, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(out + ".part", out)
    sys.stdout.flush()
    os._exit(0)          # skip netgen's teardown (it can abort on a failed mesh's leftovers)


if __name__ == "__main__":
    sys.exit(child_main(*sys.argv[1:4]))
