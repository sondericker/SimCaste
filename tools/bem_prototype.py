"""A3 "BEM at scale" prototype: gates and scaling for option A (bempp-cl) and option B (own BEM + H-matrix).

    python tools/bem_prototype.py sphere  [--opts dense,A,B]           pulsating / oscillating sphere, ka 0.1-40
    python tools/bem_prototype.py scaling [--opts A,B] [--n 3000,...]  bookshelf box, time + memory vs elements
    python tools/bem_prototype.py cabinet                              cabinet vs dense BEM and vs the 3D FEM
    python tools/bem_prototype.py report                               tables from the saved results

Every case runs in its own child process (peak memory = the child's peak RSS) and appends one JSON line to
docs/benchmarks/a3/<kind>.jsonl. Options: dense = fem/bem.py as it is today (main);
C = the same dense BEM split by mirror symmetry (branch a1-symmetry, copied to fem/bem_proto/bem_sym.py); A = bempp-cl Galerkin P1/DP0
Burton-Miller, dense Numba assembly; B = fem/bem_proto/hmat.py (ACA H-matrix + GMRES, Numba).
Prototype tooling for decision D6; nothing here is used by the product.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "benchmarks" / "a3"
sys.path.insert(0, str(ROOT / "backend"))

KA = [0.1, 0.5, 1.0, 3.141592653589793, 5.0, 10.0, 20.0, 40.0]
A_RADIUS = 0.1


def _peak_mb():
    import resource
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / 2 ** 20 if sys.platform == "darwin" else r / 1024


def sphere_level(ka, opt):
    """Octant subdivisions n (8 n^2 triangles): about 10 elements per wavelength, capped by memory."""
    lvl = 25 if ka <= 10 else (50 if ka <= 20 else 100)
    if opt == "dense":
        lvl = min(lvl, 25)             # 5,000 elements: 4 dense N x N complex matrices = 1.6 GB
    if opt == "A":
        lvl = min(lvl, 35)             # 9,800 elements / 4,902 P1 dofs: ~3-4 GB peak in bempp's dense assembly
    return lvl


def octasphere(n, a):
    """Sphere of radius a from the octahedron, each octant face split into n^2 triangles and projected; built in one
    octant and mirrored, so it is exactly symmetric about the three coordinate planes (option C can split it)."""
    import numpy as np
    P, T, idx = [], [], {}
    for i in range(n + 1):
        for j in range(n + 1 - i):
            idx[i, j] = len(P)
            v = np.array([n - i - j, i, j], float) / n
            P.append(v / np.linalg.norm(v))
    for i in range(n):
        for j in range(n - i):
            T.append((idx[i, j], idx[i + 1, j], idx[i, j + 1]))
            if i + j < n - 1:
                T.append((idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]))
    P, T = np.array(P), np.array(T)
    V, F = [], []
    for sx in (1, -1):
        for sy in (1, -1):
            for sz in (1, -1):
                base = sum(len(v) for v in V)
                V.append(P * [sx, sy, sz])
                t = T + base
                F.append(t if sx * sy * sz > 0 else t[:, ::-1])
    V, F = np.concatenate(V), np.concatenate(F)
    key = np.round(V * 1e9).astype(np.int64)
    _u, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    V = V[first] * a
    F = inv.ravel()[F]
    # outward orientation check
    c = V[F].mean(1)
    nrm = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    assert ((nrm * c).sum(1) > 0).all()
    return V, F


def memory_guard_gb(opt, N, dofs=None, sectors=1, live=1):
    """Rough peak memory of a dense solve (GB), to skip cases that would swap this shared machine."""
    if opt == "dense":
        return 5 * N * N * 16 / 1e9
    if opt == "C":
        n = N / sectors
        return live * n * n * 16 / 1e9 + 1.5        # + the row blocks being evaluated (measured ~1.3 GB at 41k)
    if opt == "A":
        return (6 * dofs * dofs * 16 + 3 * dofs * N * 16) / 1e9
    return 0.0


MEM_LIMIT_GB = float(os.environ.get("A3_MEM_LIMIT_GB", "7.0"))


# ------------------------------------------------------------------ child cases
def case_sphere(c):
    import numpy as np
    from scipy.special import spherical_jn, spherical_yn
    from speakersim.constants import C0, RHO0
    from speakersim.fem import bem as B
    a, ka, opt = A_RADIUS, c["ka"], c["opt"]
    lvl = c.get("level") or sphere_level(ka, opt)
    V, F = octasphere(lvl, a)
    s = B.Surface(V, F, -np.ones(len(F), int))
    est = memory_guard_gb(opt, s.N, dofs=len(V), sectors=8, live=2)
    if est > MEM_LIMIT_GB:
        return {"ka": ka, "opt": opt, "level": lvl, "elements": s.N, "skipped": f"needs ~{est:.0f} GB"}
    k = ka / a
    f = k * C0 / (2 * np.pi)
    ct = s.c[:, 2] / np.linalg.norm(s.c, axis=1)
    vn = np.c_[np.ones(s.N), ct]

    def hn(n, x, d=False):
        return spherical_jn(n, x, d) - 1j * spherical_yn(n, x, d)
    w = 2 * np.pi * f
    # analytic surface pressure per unit velocity (e^{+jwt}): p_n = -j w rho / k * h_n(ka) / h_n'(ka) (times P_n)
    coef = [-1j * w * RHO0 / (k * hn(n, ka, True)) * hn(n, ka) for n in (0, 1)]
    # far-field points: r = 10 a and 20 a, a meridian of 13 angles
    th = np.linspace(0, np.pi, 13)
    pts = np.concatenate([np.c_[r * np.sin(th), 0 * th, r * np.cos(th)] for r in (10 * a, 20 * a)])
    rr = np.linalg.norm(pts, axis=1)
    cth = pts[:, 2] / rr
    far_ex = np.c_[coef[0] * hn(0, k * rr) / hn(0, ka), coef[1] * hn(1, k * rr) / hn(1, ka) * cth]
    t0 = time.perf_counter()
    info = {}
    if opt in ("dense", "C"):
        if opt == "C":
            from speakersim.fem.bem_proto import bem_sym as B
            s = B.Surface(V, F, -np.ones(len(F), int))
            info = {"mirror_planes": len(B.mirror_maps(s))}
        ps = B.solve_surface(s, f, vn)
        t1 = time.perf_counter()
        far = B.field(s, f, ps, vn, pts)
        surf_pts, surf = s.c, ps
        ndof = s.N
    elif opt == "B":
        from speakersim.fem.bem_proto import hmat
        sol = hmat.Solver(s, f, eps=c.get("eps", 1e-4), dtype=np.complex64 if c.get("c64") else np.complex128,
                          leaf=c.get("leaf", 48))
        ps = sol.solve(vn)
        t1 = time.perf_counter()
        far = B.field(s, f, ps, vn, pts)
        surf_pts, surf = s.c, ps
        ndof = s.N
        info = {**{k_: round(v, 3) for k_, v in sol.timings.items()}, "iters": sol.iters,
                "hmat_mb": round(sol.nbytes / 2 ** 20, 1), "max_rank": int(max(sol.A.ranks + [0]))}
    else:
        from speakersim.fem.bem_proto import bempp_option as BA
        sol = BA.Solver(V, F, f)
        pv = sol.solve(vn)
        t1 = time.perf_counter()
        far = sol.field(pts)
        surf_pts, surf = V, pv
        ndof = sol.ndofs
        info = {k_: round(v, 3) for k_, v in sol.timings.items()}
    t2 = time.perf_counter()
    cz = surf_pts[:, 2] / np.linalg.norm(surf_pts, axis=1)
    surf_ex = np.c_[np.full(len(cz), coef[0]), coef[1] * cz]
    es = [float(np.linalg.norm(surf[:, j] - surf_ex[:, j]) / np.linalg.norm(surf_ex[:, j])) for j in (0, 1)]
    ef = [float(np.linalg.norm(far[:, j] - far_ex[:, j]) / np.linalg.norm(far_ex[:, j])) for j in (0, 1)]
    # the existing unit test's measures: mean monopole pressure, cos-projected dipole coefficient
    mono = abs(surf[:, 0].mean() - coef[0]) / abs(coef[0])
    return {"ka": ka, "opt": opt, "level": lvl, "elements": s.N, "dofs": ndof, "f_hz": f,
            "elems_per_wavelength": round(2 * np.pi / k / float(np.mean(np.linalg.norm(V[F[:, 0]] - V[F[:, 1]], axis=1))), 2),
            "err_surface_mono": es[0], "err_surface_dip": es[1], "err_far_mono": ef[0], "err_far_dip": ef[1],
            "err_mean_mono": float(mono), "solve_s": round(t1 - t0, 2), "field_s": round(t2 - t1, 2), **info}


def _bookshelf():
    from speakersim.drivers import DriverLibrary
    from speakersim.project import pipeline, published
    lib = DriverLibrary()
    p = published.project_for(published.BY_ID["sb-tifa6"], lib)
    placements, _d = pipeline.resolve_drivers(p, lib)
    return p, placements


def box_case_setup(n_target):
    """Bookshelf outer surface with about n_target triangles, the cone patches, and far-field points."""
    import numpy as np
    from speakersim.constants import C0
    from speakersim.geometry import wizard
    from speakersim.project import engines
    p, placements = _bookshelf()
    fr = wizard.frame(engines._wizard(p))
    o = np.asarray(fr["outer"], float)
    area = 2 * (o[0] * o[1] + o[1] * o[2] + o[0] * o[2])
    h = float(np.sqrt(2 * area / n_target))
    s, patches = engines._bem_surface(p, placements, [True] * len(placements), None, h)
    fwd = np.asarray(placements[0].axis, float)
    ref = np.mean([pl.front_center for pl in placements], axis=0)
    up = np.array([0.0, 1.0, 0.0])
    side = np.cross(up, fwd)
    ang = np.radians(np.arange(0, 181, 10))
    pts = ref + 2.0 * (np.cos(ang)[:, None] * fwd + np.sin(ang)[:, None] * side)     # horizontal, 2 m
    vn = np.zeros((s.N, len(placements)))
    for kp, ptc in enumerate(patches):
        vn[s.patch == kp, ptc["src"]] = s.scale[kp]
    f6 = C0 / (6 * h)              # the frequency this mesh resolves at 6 elements per wavelength
    return s, vn, pts, f6, h


def case_box(c):
    import numpy as np
    from speakersim.fem import bem as B
    s, vn, pts, f6, h = box_case_setup(c["n"])
    f = c.get("f") or f6
    opt = c["opt"]
    est = memory_guard_gb(opt, s.N, dofs=len(s.V), sectors=8, live=8)
    if est > MEM_LIMIT_GB:
        return {"opt": opt, "n_target": c["n"], "elements": s.N, "f_hz": round(f, 1), "skipped": f"needs ~{est:.0f} GB"}
    t0 = time.perf_counter()
    info = {}
    if opt in ("dense", "C"):
        if opt == "C":
            from speakersim.fem.bem_proto import bem_sym as BS
            s2 = BS.Surface(s.V, s.F, s.patch)
            info = {"mirror_planes": len(BS.mirror_maps(s2))}
            ps = BS.solve_surface(s2, f, vn)
        else:
            ps = B.solve_surface(s, f, vn)
        far = B.field(s, f, ps, vn, pts)
    elif opt == "B":
        from speakersim.fem.bem_proto import hmat
        sol = hmat.Solver(s, f, eps=c.get("eps", 1e-4), dtype=np.complex64 if c.get("c64") else np.complex128,
                          leaf=c.get("leaf", 48))
        ps = sol.solve(vn)
        far = B.field(s, f, ps, vn, pts)
        info = {**{k_: round(v, 2) for k_, v in sol.timings.items()}, "iters": sol.iters,
                "hmat_mb": round(sol.nbytes / 2 ** 20, 1), "max_rank": int(max(sol.A.ranks + [0])),
                "mean_rank": round(float(np.mean(sol.A.ranks)), 1) if sol.A.ranks else 0,
                "compression": round(sol.A.nbytes / sol.A.dense_bytes, 4)}
    else:
        from speakersim.fem.bem_proto import bempp_option as BA
        sol = BA.Solver(s.V, s.F, f)
        sol.solve(vn)
        far = sol.field(pts)
        info = {**{k_: round(v, 2) for k_, v in sol.timings.items()}, "dofs": sol.ndofs}
    t1 = time.perf_counter()
    return {"opt": opt, "n_target": c["n"], "elements": s.N, "h_mm": round(h * 1e3, 2), "f_hz": round(f, 1),
            "f6_hz": round(f6, 1), "time_s": round(t1 - t0, 2), "far_re": far.real.tolist(), "far_im": far.imag.tolist(),
            **info}


def child(spec):
    import logging
    logging.disable(logging.WARNING)
    import warnings
    warnings.filterwarnings("ignore")
    c = json.loads(spec)
    t0 = time.perf_counter()
    res = {"sphere": case_sphere, "box": case_box}[c["kind"]](c)
    res["wall_s"] = round(time.perf_counter() - t0, 2)
    res["peak_mb"] = round(_peak_mb(), 0)
    res["spec"] = c
    print("RESULT " + json.dumps(res))
    # netgen-using processes can crash while exiting (a macOS error dialog each time): leave without teardown
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


def run_child(c, log_name, timeout=7200):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend"), "QT_QPA_PLATFORM": "offscreen"}
    t0 = time.time()
    try:
        cp = subprocess.run([sys.executable, __file__, "--child", json.dumps(c)], capture_output=True, text=True,
                            env=env, timeout=timeout)
        lines = [ln for ln in cp.stdout.splitlines() if ln.startswith("RESULT ")]
        if lines:
            res = json.loads(lines[-1][7:])
        else:
            res = {"spec": c, "failed": True, "returncode": cp.returncode, "stderr": cp.stderr[-2000:]}
    except subprocess.TimeoutExpired:
        res = {"spec": c, "failed": True, "timeout_s": timeout}
    res["started"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0))
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"{log_name}.jsonl", "a") as fh:
        fh.write(json.dumps(res) + "\n")
    short = {k: v for k, v in res.items() if k not in ("far_re", "far_im", "stderr", "spec")}
    print(json.dumps(short) if not res.get("failed") else f"FAILED {c}: {res.get('stderr', '')[-600:]}", flush=True)
    return res


def _load(name):
    f = OUT / f"{name}.jsonl"
    return [json.loads(ln) for ln in open(f)] if f.exists() else []


def report():
    """Markdown tables from the saved results (the last record per case wins)."""
    import numpy as np
    rows = {}
    for r in _load("sphere"):
        sp = r.get("spec", {})
        rows[(round(sp.get("ka", r.get("ka", 0)), 2), sp.get("opt", r.get("opt")))] = r
    print("| ka | option | elements | dofs | surface mono | surface dipole | far mono | far dipole | time s | peak MB |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for (ka, o), r in sorted(rows.items()):
        if r.get("failed") or r.get("skipped"):
            print(f"| {ka} | {o} | {r.get('elements', '')} | | {r.get('skipped', 'failed')} | | | | | |")
            continue
        print(f"| {ka} | {o} | {r['elements']} | {r['dofs']} | {100 * r['err_surface_mono']:.2f} % | "
              f"{100 * r['err_surface_dip']:.2f} % | {100 * r['err_far_mono']:.2f} % | {100 * r['err_far_dip']:.2f} % | "
              f"{r['wall_s']:.0f} | {r['peak_mb']:.0f} |")
    print()
    rows = {}
    for r in _load("scaling"):
        sp = r.get("spec", {})
        rows[(sp.get("n"), sp.get("opt"), bool(sp.get("c64")))] = r
    print("| target N | option | elements | f (6/wavelength) | time s | peak MB | detail |")
    print("|---|---|---|---|---|---|---|")
    ref = {}
    for (n, o, c64), r in sorted(rows.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        if r.get("failed") or r.get("skipped"):
            print(f"| {n} | {o} | {r.get('elements', '')} | {r.get('f_hz', '')} | | | {r.get('skipped', 'failed')} |")
            continue
        far = np.array(r["far_re"]) + 1j * np.array(r["far_im"])
        ref.setdefault(n, far)
        dd = 20 * np.log10(np.abs(far) / np.abs(ref[n]))
        det = {k: r[k] for k in ("assembly_s", "solve_s", "iters", "max_rank", "compression", "mirror_planes",
                                 "dofs", "lu_s") if k in r}
        print(f"| {n} | {o}{' c64' if c64 else ''} | {r['elements']} | {r['f_hz']:.0f} | {r['time_s']:.1f} | "
              f"{r['peak_mb']:.0f} | {det}; max dB vs first option at this N {np.abs(dd).max():.4f} |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?")
    ap.add_argument("--child")
    ap.add_argument("--opts", default="dense,C,B,A")
    ap.add_argument("--ka", default=",".join(str(x) for x in KA))
    ap.add_argument("--n", default="3000,10000,30000,50000")
    ap.add_argument("--f", type=float, default=0.0)
    ap.add_argument("--eps", type=float, default=1e-4)
    ap.add_argument("--c64", action="store_true")
    ap.add_argument("--level", type=int, default=0)
    ap.add_argument("--leaf", type=int, default=48)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    if a.child:
        return child(a.child)
    opts = a.opts.split(",")
    if a.cmd == "sphere":
        for ka in [float(x) for x in a.ka.split(",")]:
            for o in opts:
                c = {"kind": "sphere", "opt": o, "ka": ka, "eps": a.eps, "c64": a.c64, "tag": a.tag, "leaf": a.leaf}
                if a.level:
                    c["level"] = a.level
                run_child(c, "sphere")
    elif a.cmd == "scaling":
        for n in [int(x) for x in a.n.split(",")]:
            for o in opts:
                run_child({"kind": "box", "opt": o, "n": n, "f": a.f, "eps": a.eps, "c64": a.c64, "tag": a.tag},
                          "scaling")
    elif a.cmd == "report":
        report()
    elif a.cmd == "cabinet":
        from bem_prototype_fem import main as cab   # noqa: F401  (see tools/bem_prototype_fem.py)
        cab()
    else:
        ap.print_help()


if __name__ == "__main__":
    sys.exit(main())
