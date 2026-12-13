"""Stress test of the threaded 2D (axisymmetric) sweeps: many sweeps back to back, each batch in a child process,
so a native crash (abort / access violation inside SuperLU, BLAS or skfem) is counted instead of killing the run.

    .venv/Scripts/python tools/stress_axisym.py [runs] [batch] [--parallel P] [--blas-all] [--numba]

runs: total sweeps (default 300); batch: sweeps per child process (default 25). Mixes the three loads the app
previews: a cone mid horn (flexing cone), a compression driver (slots with narrow-slit losses, plane-wave tube
absorber) and the cone ring sweep (break-up fit). --parallel P: P sweeps at once in one process (overlapping
previews, more pressure on BLAS). --blas-all: without the single-threaded BLAS of fem/threads.py (the old
behaviour, for an A/B). --numba: start numba's parallel pool first (as the test suite does). Prints crashes, wall time and the time per sweep. Not part of the test suite (minutes)."""
from __future__ import annotations

import os
import subprocess
import sys
import time


def child(n: int, seed: int, par: int = 1) -> None:
    import numpy as np
    from speakersim.drivers.library import DriverLibrary
    from speakersim.fem import axisym
    from speakersim.geometry import horn as hm
    from speakersim.geometry.cd_design import CDDesign
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.horn_dialog import preview, throat_of
    from speakersim_app.devices.plug_dialog import driver_cone
    drv = DriverLibrary().get("generic-6.5-mid")
    inst = DriverInstance(label="M", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1])
    g = driver_cone(drv, inst)
    a = throat_of(drv, g)
    kinds = list(hm.MID_TEMPLATES)
    cd = CDDesign()
    def work(i):
        j = (seed + i) % 4
        if j < 2:
            preview(hm.mid_horn(kinds[(seed + i) % len(kinds)], a, 400.0), g, drv.piston_radius, None, f_min=200.0)
        elif j == 2:
            axisym.sweep(cd.axi_design(), np.geomspace(500, 12000, 24), angles_deg=(0.0,))
        else:
            axisym.ring_sweep(axisym.cone_in_baffle(g, R=max(0.3, 4 * g.r_sur), flex=True),
                              np.geomspace(300, 8000, 16))
    if os.environ.get("STRESS_NUMBA"):         # numba's parallel pool loaded first (as in the test suite)
        from numba import njit, prange, threading_layer

        @njit(parallel=True)
        def busy(x):
            s = 0.0
            for i in prange(x.shape[0]):
                s += np.sin(x[i])
            return s
        busy(np.ones(10 ** 6))
        print("numba layer", threading_layer(), flush=True)
    t0 = time.perf_counter()
    if par <= 1:
        for i in range(n):
            work(i)
    else:                       # overlapping sweeps in one process (previews started while others run)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=par) as ex:
            list(ex.map(work, range(n)))
    print(f"OK {n} {time.perf_counter() - t0:.2f}", flush=True)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    runs = int(args[0]) if args else 300
    batch = int(args[1]) if len(args) > 1 else 25
    env = dict(os.environ)
    par = sys.argv[sys.argv.index("--parallel") + 1] if "--parallel" in sys.argv else "1"
    if "--blas-all" in sys.argv:             # the old behaviour: many-threaded BLAS inside the sweeps
        env["SIMCASTE_SWEEP_BLAS"] = "all"
    if "--numba" in sys.argv:                # numba's parallel thread pool running in the same process first
        env["STRESS_NUMBA"] = "1"
    crashes, done, busy = 0, 0, 0.0
    t0 = time.perf_counter()
    seed = 0
    while done < runs:
        n = min(batch, runs - done)
        p = subprocess.run([sys.executable, __file__, "--child", str(n), str(seed), par], env=env,
                           capture_output=True, text=True)
        line = [ln for ln in p.stdout.splitlines() if ln.startswith("OK ")]
        if p.returncode != 0 or not line:
            crashes += 1
            tail = (p.stderr or "").strip().splitlines()[-6:]
            print(f"CRASH batch at seed {seed} (exit {p.returncode}):", *tail, sep="\n  ", flush=True)
        else:
            busy += float(line[0].split()[2])
        done += n
        seed += n
        print(f"{done}/{runs} sweeps, {crashes} crashed batches", flush=True)
    print(f"done: {runs} sweeps in {time.perf_counter() - t0:.0f} s, {crashes} crashed batches, "
          f"{busy / max(runs, 1):.2f} s per sweep (successful batches)")
    return 1 if crashes else 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 1)
    else:
        sys.exit(main())
