"""Transient solver against the 3D FEM on a sealed box without and with a loading device (waveguide, slotted covers),
with conformal (cut-cell) and staircase walls: how far each is off, at several cube sizes. Developer check (improvement
plan A5), about 10 minutes on a laptop.

    PYTHONPATH=backend python tools/fdtd_device_gate.py [cube size in mm ...]"""
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "tests"))


def main():
    from test_fdtd import _sealed_doc
    from speakersim.fdtd import backend as FB
    from speakersim.fdtd import engine
    from speakersim.fdtd.grid import build_grid
    from speakersim.fem.simulation import SweepResult
    from speakersim.geometry import cover as cv
    from speakersim.geometry import horn as hm
    from speakersim.project import pipeline as pp
    sizes = [float(x) / 1000 for x in sys.argv[1:]] or [0.004, 0.003]

    def db(x):
        return 20 * np.log10(np.abs(x))
    base = {}
    for name in ("none", "horn", "parallel", "center"):
        doc = _sealed_doc(f_max=700.0)
        p = doc.project
        p.mesh.cone_model = "flat"
        pls, drv = pp.resolve_drivers(p)
        a = pls[0].seal_radius + 0.002
        if name == "horn":
            p.drivers[0].horn = hm.Horn(profile="os", throat_radius=a, mouth_radius=a + 0.05, length=0.07,
                                        rim=0.012).to_record()
        elif name != "none":
            p.drivers[0].cover = cv.Cover(pattern=name, chamber_radius=a, rim=0.012, chamber_depth=0.012, plate=0.008,
                                          slot_width=0.012, count=2, open_radius=drv[0].piston_radius
                                          if name != "center" else 0.025).to_record()
        p.sweep.engines = {"preset": "all3d"}
        p.sweep.fem_fmax = 700.0
        t = time.time()
        fem = SweepResult.load(doc.results_dir(pp.run(doc, "FEM").id))
        pls, drv = pp.resolve_drivers(p)
        f = np.asarray(fem.freqs)
        cols = [0, 1 + int(np.argmin(np.abs(np.asarray(fem.obs.angles_deg) - 60)))]
        print(f"{name}: FEM {time.time() - t:.0f} s, {len(f)} frequencies", flush=True)
        for h in sizes:
            for conf in (False, True):
                t = time.time()
                g = build_grid(doc, pls, h, conformal=conf)
                tg = time.time() - t
                res = engine.run(g, pls, drv, f, fem.obs, f_top=2000.0, window=0.02, use_gpu=FB.available())
                e = db(res.H[:, cols, 0]) - db(fem.H[:, cols, 0])
                za = np.abs(res.Za[:, 0, 0] / fem.Za[:, 0, 0] - 1)
                line = (f"  {h * 1000:.1f} mm {'conformal' if conf else 'staircase'}: on axis max {np.abs(e[:, 0]).max():.2f}"
                        f" median {np.median(np.abs(e[:, 0])):.2f} dB, 60 deg max {np.abs(e[:, 1]).max():.2f} dB,"
                        f" cone load median {100 * np.median(za):.1f} %")
                if name == "none":
                    base[h, conf] = (f, e)
                else:
                    f0, e0 = base[h, conf]
                    d = np.stack([np.interp(np.log(f0), np.log(f), e[:, j]) for j in (0, 1)], 1) - e0
                    line += f"; device effect off by max {np.abs(d).max():.2f}, median {np.median(np.abs(d)):.2f} dB"
                print(line + f"  (grid {tg:.0f} s, all {time.time() - t:.0f} s)", flush=True)
    sys.stdout.flush()
    os._exit(0)                       # netgen's leftovers can abort Python at exit on a Mac


if __name__ == "__main__":
    main()
