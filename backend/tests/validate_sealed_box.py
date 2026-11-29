"""Validation: sealed box FEM vs analytic closed-box model (prints a table + saves a plot).

Run:  python tests/validate_sealed_box.py [out_dir]
"""
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from speakersim.drivers import DriverLibrary  # noqa: E402
from speakersim.fem.simulation import Observation, log_frequencies, run_sweep  # noqa: E402
from speakersim.fem.solver import FEMModel, Source  # noqa: E402
from speakersim.geometry import occ_builder as ob  # noqa: E402
from speakersim.geometry.scene import DriverPlacement, MeshSettings  # noqa: E402
from speakersim.lumped.reference import closed_box  # noqa: E402
from speakersim.post.response import Drive, evaluate, spl  # noqa: E402


def build(f_max=400.0, order=2):
    lib = DriverLibrary()
    drv = lib.get("lavoce-wan102.50-8")
    w, h, d, wall = 0.25, 0.35, 0.30, 0.019
    solid = ob.sealed_box((w, h, d), wall)
    cx, cy = w / 2 + wall, h / 2 + wall
    zb = d + wall + wall / 2  # middle of the front baffle
    solid = ob.cut_hole(solid, (cx, cy, zb), (0, 0, 1), 0.115, 0.1)
    pl = DriverPlacement("woofer", drv.id, (cx, cy, zb), (0, 0, 1), drv.piston_radius, 0.125, thickness=0.01)
    t0 = time.time()
    mesh = ob.build_air_mesh(solid, [pl], MeshSettings(f_max=f_max))
    t_mesh = time.time() - t0
    model = FEMModel(mesh, [Source(pl, drv, 0)], order=order)
    # net internal volume: cavity minus the piston plug intrusion
    Vb = w * h * d - np.pi * 0.125**2 * (0.005 - 0.0) * 0  # plug sits in the baffle; no intrusion
    obs = Observation(np.array([cx, cy, d + 2 * wall]), np.array([0, 0, 1.0]), np.array([0, 1.0, 0]),
                      r_eval=max(3.0, 2 * mesh.domain_radius))
    return drv, mesh, model, obs, Vb, t_mesh


def main(out=None):
    drv, mesh, model, obs, Vb, t_mesh = build()
    print("mesh:", mesh.summary(), f"mesh time {t_mesh:.1f}s, dofs {model.ndofs}")
    freqs = log_frequencies(20, 400, 12)
    sw = run_sweep(model, freqs, obs)
    print("timings:", sw.timings)
    res = evaluate(sw, [drv], [Drive(voltage=2.83)])
    ref = closed_box(drv, Vb, freqs, V=2.83)
    Zf = res["drivers"]["woofer"]["impedance"]
    print(f"\n analytic fc = {ref['fc']:.1f} Hz | FEM impedance peak = {freqs[np.nanargmax(np.abs(Zf))]:.1f} Hz "
          f"| analytic peak = {freqs[np.argmax(np.abs(ref['Z']))]:.1f} Hz")
    print(f"{'f':>7} {'SPL_fem':>8} {'SPL_ref':>8} {'dSPL':>6} {'|Z|fem':>7} {'|Z|ref':>7} {'x_fem mm':>9} {'x_ref mm':>9}")
    for i in range(0, len(freqs), 3):
        print(f"{freqs[i]:7.1f} {spl(res['on_axis'][i]):8.2f} {spl(ref['p'][i]):8.2f} "
              f"{spl(res['on_axis'][i]) - spl(ref['p'][i]):6.2f} {abs(Zf[i]):7.2f} {abs(ref['Z'][i]):7.2f} "
              f"{abs(res['drivers']['woofer']['excursion'][i]) * 1e3 * np.sqrt(2):9.3f} "
              f"{abs(ref['x'][i]) * 1e3 * np.sqrt(2):9.3f}")
    if out:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
        ax[0].semilogx(freqs, spl(res["on_axis"]), label="FEM (free field, 1 m)")
        ax[0].semilogx(freqs, spl(ref["p"]), "--", label="Analytic closed box (4pi)")
        ax[0].set_ylabel("SPL dB @2.83V/1m"); ax[0].legend(); ax[0].grid(which="both", alpha=.3)
        ax[1].semilogx(freqs, np.abs(Zf), label="FEM"); ax[1].semilogx(freqs, np.abs(ref["Z"]), "--", label="Analytic")
        ax[1].set_ylabel("|Z| ohm"); ax[1].legend(); ax[1].grid(which="both", alpha=.3)
        Path(out).mkdir(parents=True, exist_ok=True)
        fig.savefig(Path(out) / "sealed_box_validation.png", dpi=100)
    return freqs, res, ref


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
