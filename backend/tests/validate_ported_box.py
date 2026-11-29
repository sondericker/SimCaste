"""Validation: single-driver, single-port subwoofer, FEM vs analytic vented-box model.

Box: ~60 L internal, 12" woofer (library placeholder 'generic-12-woofer'),
one round 100 mm port through the front baffle, tuned to ~38 Hz.

Run:  python tests/validate_ported_box.py [out_dir]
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
from speakersim.lumped.reference import port_length_for, vented_box  # noqa: E402
from speakersim.post.response import Drive, evaluate, spl  # noqa: E402

DRIVER_ID = "generic-12-woofer"
INNER = (0.38, 0.55, 0.29)  # w, h, d (m) -> 60.6 L gross
WALL = 0.019
PORT_R = 0.05  # 100 mm bore
PORT_WALL = 0.004  # tube wall thickness used by occ_builder.add_port
FB_TARGET = 38.0


def design():
    """Port length and net volume (net = gross minus the port tube inside the cavity)."""
    w, h, d = INNER
    gross = w * h * d
    Lp = 0.2
    for _ in range(20):
        Vb = gross - np.pi * (PORT_R + PORT_WALL) ** 2 * (Lp - WALL)
        Lp = port_length_for(FB_TARGET, Vb, PORT_R)
    if Lp > d - PORT_R:
        raise ValueError(f"port ({Lp:.3f} m) does not fit in box depth")
    return Lp, Vb


def build(f_max=300.0, order=2):
    drv = DriverLibrary().get(DRIVER_ID)
    w, h, d = INNER
    Lp, Vb = design()
    solid = ob.sealed_box(INNER, WALL)
    z_out = d + 2 * WALL  # baffle outer face
    zb = d + WALL + WALL / 2  # middle of the baffle
    cx = w / 2 + WALL
    cy_drv = WALL + 0.17
    cy_port = WALL + 0.45
    a = drv.piston_radius
    seal = a + 0.015
    solid = ob.cut_hole(solid, (cx, cy_drv, zb), (0, 0, 1), seal - 0.005, 0.1)
    solid = ob.add_port(solid, (cx, cy_port, z_out), (0, 0, 1), PORT_R, Lp)
    pl = DriverPlacement("woofer", drv.id, (cx, cy_drv, zb), (0, 0, 1), a, seal, thickness=0.01)
    t0 = time.time()
    mesh = ob.build_air_mesh(solid, [pl], MeshSettings(f_max=f_max))
    t_mesh = time.time() - t0
    model = FEMModel(mesh, [Source(pl, drv, 0)], order=order)
    obs = Observation(np.array([cx, (cy_drv + cy_port) / 2, z_out]), np.array([0, 0, 1.0]),
                      np.array([0, 1.0, 0]), r_eval=max(3.0, 2 * mesh.domain_radius))
    return drv, mesh, model, obs, Vb, Lp, t_mesh


def main(out=None):
    drv, mesh, model, obs, Vb, Lp, t_mesh = build()
    print(f"driver {drv.id}: Fs={drv.Fs:.1f} Hz Qts={drv.Qts:.3f} Vas={drv.Vas * 1e3:.1f} L Sd={drv.Sd * 1e4:.0f} cm2")
    print(f"box: Vb(net)={Vb * 1e3:.1f} L, port d={2 * PORT_R * 1e3:.0f} mm, L={Lp * 1e3:.0f} mm")
    print("mesh:", mesh.summary(), f"mesh time {t_mesh:.1f}s, dofs {model.ndofs}")
    freqs = log_frequencies(15, 300, 12)
    sw = run_sweep(model, freqs, obs)
    print("timings:", {k: round(v, 1) if isinstance(v, float) else v for k, v in sw.timings.items()})
    res = evaluate(sw, [drv], [Drive(voltage=2.83)])
    ref = vented_box(drv, Vb, PORT_R, Lp, freqs, V=2.83)
    Zf = np.abs(res["drivers"]["woofer"]["impedance"])
    xf = np.abs(res["drivers"]["woofer"]["excursion"]) * 1e3 * np.sqrt(2)
    xr = np.abs(ref["x"]) * 1e3 * np.sqrt(2)

    # tuning = impedance minimum between the two peaks (FEM, interpolated finely)
    fi = np.geomspace(freqs[0], freqs[-1], 2000)
    lo, hi = np.searchsorted(fi, 20), np.searchsorted(fi, 70)
    fb_fem = fi[lo + np.argmin(np.interp(fi, freqs, Zf)[lo:hi])]
    fb_ref = fi[lo + np.argmin(np.interp(fi, freqs, np.abs(ref["Z"]))[lo:hi])]
    print(f"\n fb design = {ref['fb']:.1f} Hz | Zmin FEM = {fb_fem:.1f} Hz | Zmin analytic = {fb_ref:.1f} Hz")
    print(f"{'f':>7} {'SPL_fem':>8} {'SPL_ref':>8} {'dSPL':>6} {'|Z|fem':>7} {'|Z|ref':>7} {'x_fem mm':>9} {'x_ref mm':>9}")
    for i in range(0, len(freqs), 3):
        print(f"{freqs[i]:7.1f} {spl(res['on_axis'][i]):8.2f} {spl(ref['p'][i]):8.2f} "
              f"{spl(res['on_axis'][i]) - spl(ref['p'][i]):6.2f} {Zf[i]:7.2f} {abs(ref['Z'][i]):7.2f} "
              f"{xf[i]:9.3f} {xr[i]:9.3f}")
    if out:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 3, figsize=(16, 4.5))
        ax[0].semilogx(freqs, spl(res["on_axis"]), label="FEM (free field, 1 m)")
        ax[0].semilogx(freqs, spl(ref["p"]), "--", label="Analytic vented box (4pi)")
        ax[0].set_ylabel("SPL dB @2.83V/1m")
        ax[1].semilogx(freqs, Zf, label="FEM")
        ax[1].semilogx(freqs, np.abs(ref["Z"]), "--", label="Analytic")
        ax[1].set_ylabel("|Z| ohm")
        ax[2].semilogx(freqs, xf, label="FEM")
        ax[2].semilogx(freqs, xr, "--", label="Analytic")
        ax[2].set_ylabel("cone excursion, peak mm")
        for a in ax:
            a.set_xlabel("Hz"); a.legend(); a.grid(which="both", alpha=.3)
        fig.suptitle(f"Ported sub: {drv.id}, Vb={Vb * 1e3:.0f} L, port {2 * PORT_R * 1e3:.0f} mm x {Lp * 1e3:.0f} mm")
        fig.tight_layout()
        Path(out).mkdir(parents=True, exist_ok=True)
        fig.savefig(Path(out) / "ported_box_validation.png", dpi=100)
    return freqs, res, ref


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
