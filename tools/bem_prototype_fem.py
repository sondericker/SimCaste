"""A3 cabinet gate: BEM radiation from the cabinet (each option) vs the full 3D FEM in the overlap band.

The sealed 10" bookshelf example (one driver, rigid sealed box: the pressure outside per unit cone velocity is a
pure exterior quantity in both solvers). The 3D FEM (exact DtN outer boundary, P2) is solved at 1/6-octave points
from F_LO to F_HI; each BEM option solves the cabinet's outside surface the way project/engines.py does (box
surface meshed per half-octave band at 7 elements per wavelength, the cone as a flat disc patch) and is evaluated at
the same far-field points. Writes docs/benchmarks/a3/cabinet.json.

    python tools/bem_prototype_fem.py [--fhi 1200] [--opts dense,C,B,A]
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import warnings
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
OUT = ROOT / "docs" / "benchmarks" / "a3"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--flo", type=float, default=300.0)
    ap.add_argument("--fhi", type=float, default=1200.0)
    ap.add_argument("--opts", default="dense,C,B,A")
    a = ap.parse_args()
    warnings.filterwarnings("ignore")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    from speakersim.drivers import DriverLibrary
    from speakersim.fem import bem as B
    from speakersim.fem.simulation import run_sweep
    from speakersim.fem.solver import FEMModel, Source
    from speakersim.project import ProjectDocument, engines, examples, pipeline
    from speakersim.geometry import wizard
    lib = DriverLibrary()
    p = examples.sealed_bookshelf()
    p.sweep.f_min, p.sweep.f_max, p.mesh.f_max, p.sweep.fem_fmax = a.flo, a.fhi, a.fhi, 0
    p.sweep.engines = {"preset": "all3d", "modes": {"on": False}}
    doc = ProjectDocument(p)
    placements, drivers = pipeline.resolve_drivers(p, lib)
    fr = wizard.frame(engines._wizard(p))
    print("outer box (m):", np.round(fr["outer"], 3), "cone radius", placements[0].radius,
          "real cone:", getattr(placements[0], "cone", None) is not None, flush=True)
    t0 = time.time()
    mesh = pipeline.build_mesh(doc, placements)
    model = FEMModel(mesh, [Source(pl, d, i) for i, (pl, d) in enumerate(zip(placements, drivers))],
                     order=p.sweep.order, boundary_losses=False, exterior=engines.exterior(p), f_top=a.fhi)
    print(f"FEM: {len(mesh.tets)} tets, {model.ndofs} dofs, built in {time.time() - t0:.0f} s", flush=True)
    freqs = np.geomspace(a.flo, a.fhi, int(round(6 * np.log2(a.fhi / a.flo))) + 1)
    obs = pipeline.observation_for(p, placements, mesh)
    assert not obs.planes
    t0 = time.time()
    sw = run_sweep(model, freqs, obs, workers=2)
    t_fem = time.time() - t0
    print(f"FEM sweep: {len(freqs)} frequencies in {t_fem:.0f} s", flush=True)
    pts = obs.points()
    Hf = sw.H[:, :, 0]
    res = {"project": "sealed_bookshelf (examples.py)", "outer_m": list(map(float, fr["outer"])),
           "fem_dofs": int(model.ndofs), "fem_s": round(t_fem, 1), "freqs": freqs.tolist(), "r_eval": float(obs.r_eval),
           "npts": len(pts), "opts": {}}
    for opt in a.opts.split(","):
        Hb = np.zeros_like(Hf)
        ts, ns = [], []
        for i, f in enumerate(freqs):
            band = int(np.floor(2 * np.log2(f / 50.0)))
            h = B.mesh_size(50.0 * 2 ** ((band + 1) / 2))
            s, patches = engines._bem_surface(p, placements, [True], None, h)
            vn = np.zeros((s.N, 1))
            for kp, ptc in enumerate(patches):
                vn[s.patch == kp, 0] = s.scale[kp]
            t1 = time.perf_counter()
            if opt == "dense":
                ps = B.solve_surface(s, f, vn)
                Hb[i] = B.field(s, f, ps, vn, pts)[:, 0]
            elif opt == "C":
                from speakersim.fem.bem_proto import bem_sym as BS
                ps = BS.solve_surface(BS.Surface(s.V, s.F, s.patch), f, vn)
                Hb[i] = B.field(s, f, ps, vn, pts)[:, 0]
            elif opt == "B":
                from speakersim.fem.bem_proto import hmat
                ps = hmat.Solver(s, f).solve(vn)
                Hb[i] = B.field(s, f, ps, vn, pts)[:, 0]
            else:
                from speakersim.fem.bem_proto import bempp_option as BA
                so = BA.Solver(s.V, s.F, f)
                so.solve(vn)
                Hb[i] = so.field(pts)[:, 0]
            ts.append(time.perf_counter() - t1)
            ns.append(s.N)
        d = 20 * np.log10(np.abs(Hb) / np.abs(Hf))
        on = d[:, 0]
        res["opts"][opt] = {"elements": ns, "time_s": [round(x, 2) for x in ts], "on_axis_db": on.round(3).tolist(),
                            "median_abs_db_all_points": float(np.median(np.abs(d))),
                            "max_abs_on_axis_db": float(np.abs(on).max()),
                            "p90_abs_db_all_points": float(np.percentile(np.abs(d), 90)),
                            "Hb_re": Hb.real.tolist(), "Hb_im": Hb.imag.tolist()}
        print(opt, "on-axis dB vs FEM:", np.round(on, 2), "median |dB| all points %.3f, p90 %.3f, time %.1f s" % (
            np.median(np.abs(d)), np.percentile(np.abs(d), 90), sum(ts)), flush=True)
    res["Hf_re"], res["Hf_im"] = Hf.real.tolist(), Hf.imag.tolist()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "cabinet.json").write_text(json.dumps(res))


if __name__ == "__main__":
    import os
    main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)          # netgen-using processes can crash while exiting (a macOS error dialog each time)
