"""Frequency sweep + drive-independent result storage.

The FEM sweep stores, per frequency, only what is needed to re-evaluate ANY
drive (voltages, polarity, delay, gain, crossover) instantly:
    Za  (nw x nw)  woofer mutual acoustic impedance (force per unit velocity)
    D   (nw x nc)  force on woofer pistons per unit CD source pressure
    H   (nobs x nsrc) observation pressure per unit excitation of each source
plus unit pressure fields at mesh vertices for a set of snapshot frequencies
(for the 3D animation).
"""
from __future__ import annotations

import logging

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..constants import C0
from .solver import FEMModel, Source


log = logging.getLogger("speakersim.sweep")

def log_frequencies(f_min: float, f_max: float, ppo: int = 24) -> np.ndarray:
    n = int(np.ceil(np.log2(f_max / f_min) * ppo)) + 1
    return np.geomspace(f_min, f_max, n)


@dataclass
class Observation:
    """Far-field observation set: on-axis point, horizontal/vertical polar arcs
    and (optionally) a full sphere for sound power / directivity index.

    ref: acoustic reference point (e.g. baffle or horn mouth center)
    forward/up: unit vectors defining on-axis and the vertical plane.
    r_eval: evaluation radius (must be outside the FEM sphere); results are
        normalized to 1 m by spherical spreading (far-field convention).
    sphere_n: number of quasi-uniform (Fibonacci) points on the full sphere;
        equal-area, so sound power is the plain mean of |p|^2.
    """
    ref: np.ndarray
    forward: np.ndarray
    up: np.ndarray
    r_eval: float
    angles_deg: np.ndarray = field(default_factory=lambda: np.arange(-180, 180, 5.0))
    sphere_n: int = 0
    planes: list = field(default_factory=list)  # rigid mirror planes [(axis 0/1/2, coordinate m)]

    @property
    def solid_angle(self) -> float:
        """Radiation space: 4pi free field, halved by each (orthogonal) boundary."""
        return 4 * np.pi / 2 ** len(self.planes)

    def frame(self):
        fwd = self.forward / np.linalg.norm(self.forward)
        up = self.up - np.dot(self.up, fwd) * fwd
        up /= np.linalg.norm(up)
        side = np.cross(up, fwd)
        return fwd, up, side

    def sphere_dirs(self) -> np.ndarray:
        """Unit directions (n, 3) in the global frame."""
        n = self.sphere_n
        if n <= 0:
            return np.zeros((0, 3))
        k = np.arange(n) + 0.5
        z = 1 - 2 * k / n
        phi = np.pi * (1 + 5 ** 0.5) * k
        r = np.sqrt(1 - z * z)
        local = np.c_[r * np.cos(phi), r * np.sin(phi), z]  # x=fwd, y=side, z=up
        fwd, up, side = self.frame()
        return local[:, :1] * fwd + local[:, 1:2] * side + local[:, 2:3] * up

    def points(self):
        fwd, up, side = self.frame()
        a = np.radians(self.angles_deg)
        hor = self.ref + self.r_eval * (np.cos(a)[:, None] * fwd + np.sin(a)[:, None] * side)
        ver = self.ref + self.r_eval * (np.cos(a)[:, None] * fwd + np.sin(a)[:, None] * up)
        sph = self.ref + self.r_eval * self.sphere_dirs()
        return np.vstack([self.ref + self.r_eval * fwd, hor, ver, sph])

    def split(self, arr):
        """(on_axis, horizontal, vertical) for backward compatibility."""
        n = len(self.angles_deg)
        return arr[0], arr[1:1 + n], arr[1 + n:1 + 2 * n]

    def sphere(self, arr):
        n = len(self.angles_deg)
        return arr[1 + 2 * n:1 + 2 * n + self.sphere_n]


@dataclass
class SweepResult:
    freqs: np.ndarray
    source_labels: list
    source_kinds: list
    Za: np.ndarray  # (nf, nw, nw)
    D: np.ndarray  # (nf, nw, nc)
    H: np.ndarray  # (nf, nobs, nsrc)
    obs: Observation
    snap_freqs: np.ndarray
    snap_fields: np.ndarray  # (nsnap, nverts, nsrc)
    timings: dict
    mesh_summary: dict
    # probes (see fem/probes.py): G[f, row, src] per unit excitation; layout per probe
    probes: list = field(default_factory=list)  # [ProbeSpec dict + {"rows": [start, stop], "kind_rows": ...}]
    G: np.ndarray = None  # (nf, nrows, nsrc)
    # real cones (geometry/cone.py): extra air mass of the real shape over the flat disc the driver's Mmd assumes,
    # per source in kg (fem/airload.py); evaluate() takes it off Mmd so Fs stays where the datasheet puts it
    mass_correction: list = None
    # cone flex per source (geometry/cone.ConeGeometry.flex_record + "top": the highest frequency whose solver
    # modelled the flex), or None; evaluate() lowers the moving mass the coil carries accordingly
    flex: list = None
    # compression drivers: mean pressure over each throat per unit source pressure in its own (matched rho c) solve,
    # (nf, nc); the throat load z_L = rho c Pt / (1 - Pt) for the source model (drivers/compression.py). None: older
    # results (evaluate() then assumes a matched load)
    Pt: np.ndarray = None

    def save(self, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        G = self.G if self.G is not None else np.zeros((len(self.freqs), 0, len(self.source_labels)), complex)
        extra = {"Pt": self.Pt} if self.Pt is not None else {}
        np.savez_compressed(folder / "sweep.npz", freqs=self.freqs, Za=self.Za, D=self.D, H=self.H, G=G, **extra,
                            snap_freqs=self.snap_freqs, snap_fields=np.asarray(self.snap_fields, np.complex64),
                            obs_ref=self.obs.ref, obs_forward=self.obs.forward, obs_up=self.obs.up,
                            obs_r=self.obs.r_eval, obs_angles=self.obs.angles_deg, obs_sphere_n=self.obs.sphere_n,
                            obs_planes=np.array(self.obs.planes, float).reshape(-1, 2))
        (folder / "sweep.json").write_text(json.dumps({
            "source_labels": self.source_labels, "source_kinds": self.source_kinds,
            "timings": self.timings, "mesh": self.mesh_summary, "probes": self.probes,
            "mass_correction": self.mass_correction, "flex": self.flex}, indent=2))

    @staticmethod
    def load(folder):
        folder = Path(folder)
        z = np.load(folder / "sweep.npz")
        meta = json.loads((folder / "sweep.json").read_text())
        sn = int(z["obs_sphere_n"]) if "obs_sphere_n" in z else 0
        planes = [(int(a), float(c)) for a, c in z["obs_planes"]] if "obs_planes" in z else []
        obs = Observation(z["obs_ref"], z["obs_forward"], z["obs_up"], float(z["obs_r"]), z["obs_angles"], sn, planes)
        G = z["G"] if "G" in z else None
        return SweepResult(z["freqs"], meta["source_labels"], meta["source_kinds"], z["Za"], z["D"], z["H"], obs,
                           z["snap_freqs"], z["snap_fields"], meta["timings"], meta["mesh"],
                           meta.get("probes", []), G, meta.get("mass_correction"), meta.get("flex"),
                           z["Pt"] if "Pt" in z else None)


def default_workers() -> int:
    """Parallel frequency solves: leave a couple of cores free, cap for memory."""
    n = os.cpu_count() or 2
    return max(1, min(n - 2, 12))


def image_points(pts, planes):
    """All mirror images of the observation points for orthogonal rigid planes (2^n sets, first = direct)."""
    out = [np.asarray(pts, float)]
    for axis, c in planes:
        new = []
        for P in out:
            Q = P.copy()
            Q[:, axis] = 2 * c - Q[:, axis]
            new.append(Q)
        out += new
    return out


REDUCED_KEEP_MAX = 150_000   # unknowns: up to this, a reduced group's factorisation stays for the extra points
CLUSTER_OCTAVES = 1.5     # one factorisation serves frequencies up to this span (GMRES ~10-20 iterations)
REFACTOR_ITERS = 60       # a member needing more GMRES iterations than this gets its own factorisation


def frequency_clusters(freqs, span_oct=CLUSTER_OCTAVES):
    """Group sorted frequencies into clusters no wider than span_oct octaves."""
    out, cur = [], []
    for f in sorted(freqs):
        if cur and np.log2(f / cur[0]) > span_oct:
            out.append(cur)
            cur = []
        cur.append(float(f))
    if cur:
        out.append(cur)
    return out


def release_reduced(model) -> None:
    """Free the reduced groups kept on the model by run_sweep(method="reduced") (their factorisations)."""
    for g in model.__dict__.pop("_rb_keep", []):
        _free(g["lus"])


def _free(lus):
    for lu in lus:
        if hasattr(lu, "free"):
            lu.free()


def run_sweep(model: FEMModel, freqs: np.ndarray, obs: Observation, snap_freqs=(), progress=None,
              workers: int | None = None, probes=(), method: str = "auto") -> SweepResult:
    """probes: list of fem.probes.ProbeSpec, sampled at every frequency (drive-independent).

    method: "direct" = one LU per frequency; "cluster" = one factorisation per CLUSTER_OCTAVES group at its
    geometric center, every member solved by GMRES preconditioned with it (the same accuracy; a factorisation costs
    as much as hundreds of preconditioned solves, so few factorisations is what makes a sweep fast);
    "reduced" = cluster, but within each group a reduced-basis model built from a few full solves gives the other
    members (fem/reduced.py; groups it doesn't suit are solved as "cluster");
    "auto" = reduced when there are enough frequencies to benefit (or the method in $SIMCASTE_SWEEP)."""
    from .probes import build_probe_operator
    srcs = model.sources
    widx = [j for j, s in enumerate(srcs) if not s.is_cd]
    cidx = [j for j, s in enumerate(srcs) if s.is_cd]
    pts = obs.points()
    rmax = np.linalg.norm(pts - model.mesh.domain_center, axis=1).min()
    if rmax <= model.mesh.domain_radius * 1.05:
        raise ValueError("observation radius must be outside the FEM domain sphere")

    snap_freqs = np.array(sorted(set(float(f) for f in snap_freqs)))
    vdofs = model.vertex_dofs()
    nf = len(freqs)
    Za = np.zeros((nf, len(widx), len(widx)), complex)
    D = np.zeros((nf, len(widx), len(cidx)), complex)
    Pt = np.zeros((nf, len(cidx)), complex)
    thr = [(model.load[f"front_{srcs[j].index}"], float(model.load[f"front_{srcs[j].index}"].sum())) for j in cidx]
    H = np.zeros((nf, len(pts), len(srcs)), complex)
    snaps = np.zeros((len(snap_freqs), len(vdofs), len(srcs)), complex)
    R, probe_meta = build_probe_operator(model, list(probes))
    G = np.zeros((nf, R.shape[0], len(srcs)), complex)
    t0 = time.time()
    all_f = np.union1d(freqs, snap_freqs)
    snap_set, freq_set = set(snap_freqs.tolist()), set(np.asarray(freqs).tolist())

    def post(f, P):
        # each call writes only its own frequency slots -> no locking needed
        tf = 0.0
        if f in snap_set:
            snaps[np.searchsorted(snap_freqs, f)] = P[vdofs]
        if f in freq_set:
            i = np.searchsorted(freqs, f)
            F = model.piston_forces(P, f)
            Za[i] = F[np.ix_(widx, widx)]
            D[i] = F[np.ix_(widx, cidx)]
            for c, j in enumerate(cidx):          # mean throat pressure of each compression driver's own solve
                Pt[i, c] = (thr[c][0] @ P[:, j]) / thr[c][1]
            t1 = time.time()
            if obs.planes:  # rigid room boundaries: direct + image contributions
                H[i] = sum(model.far_field(P, f, q) for q in image_points(pts, obs.planes))
            else:
                H[i] = model.far_field(P, f, pts)
            if R.shape[0]:
                G[i] = R @ P
            tf = time.time() - t1
        return tf

    # the systems to solve: the model itself, or its mirror-symmetry parts (fem/symmetry.py), whose fields add up
    from . import symmetry
    parts = symmetry.parts(model, float(all_f[0]), float(all_f[-1]))
    subs = parts or [model]
    nmax = max(m.ndofs for m in subs)

    def total(Ys):
        return sum(m.lift(Y) for m, Y in zip(subs, Ys)) if parts else Ys[0]

    def each(fn, par=1):
        """fn(part index) for every part, in parallel threads when there are some to spare."""
        if par > 1 and len(subs) > 1 and not gpu and nmax <= FEMModel.CPU_PARALLEL_MAX:
            with ThreadPoolExecutor(max_workers=min(par, len(subs))) as ex3:
                return list(ex3.map(fn, range(len(subs))))
        return [fn(i) for i in range(len(subs))]

    workers = workers or default_workers()
    gpu = getattr(model, "backend", "cpu") == "gpu"
    if gpu:
        # one GPU does all factorisations (they take turns); a few CPU threads keep it busy with
        # GMRES and far-field work without holding many factors in GPU memory at once
        workers = min(workers, 4 if nmax <= 250_000 else 1)  # big systems: one factor in GPU memory at a time
    elif nmax > 150_000:
        workers = 1   # each live CPU factorisation of a big mesh takes many GB of RAM
    if method == "auto":
        # reduced-basis groups (fem/reduced.py) by default; SIMCASTE_SWEEP=cluster / direct picks a plain method
        import os
        pick = os.environ.get("SIMCASTE_SWEEP", "").strip().lower()
        if pick in ("cluster", "direct", "reduced"):
            method = pick
        else:
            method = "reduced" if len(all_f) >= 4 else "direct"
    reduced_on = method == "reduced"
    if reduced_on:
        method = "cluster"
    # reduced: groups kept from an earlier sweep of this model (their factorisation and basis) take the frequencies
    # inside their range (the extra points around sharp resonances); the rest is grouped as usual
    kept = list(getattr(model, "_rb_keep", [])) if reduced_on else []
    reuse = []
    rest = [float(f) for f in all_f]
    for g in kept:
        inside = [f for f in rest if g["lo"] <= f <= g["hi"]]
        if inside:
            reuse.append((inside, g))
            rest = [f for f in rest if not (g["lo"] <= f <= g["hi"])]
    clusters = (frequency_clusters(rest) if method == "cluster" else [[float(f)] for f in rest]) if rest else []
    keep_ok = reduced_on and not gpu and nmax <= REDUCED_KEEP_MAX
    stats = {"factorisations": 0, "gmres_iterations": 0}
    done = [0]

    def solve_direct(f):
        got = each(lambda i: subs[i].solve_unit_fields(f), workers_inner)
        stats["factorisations"] += len(subs)
        return total([Y for Y, _tl in got]), sum(tl for _Y, tl in got)

    def task(cluster, g=None):
        out = []
        if g is not None:
            return reduced_task(cluster, g["lus"], g["fc"], 0.0, g["bases"])
        if len(cluster) == 1:
            P, tl = solve_direct(cluster[0])
            out.append((cluster[0], tl, post(cluster[0], P)))
            return out
        t0 = time.time()
        fc = float(np.exp(np.mean(np.log(cluster))))
        lus = each(lambda i: subs[i].factor(fc), workers_inner)
        stats["factorisations"] += len(subs)
        tl0 = time.time() - t0
        where = "GPU" if "GpuLU" in (type(lus[0]).__name__, type(getattr(lus[0], "inner", None)).__name__) else "CPU"
        log.info("factorised at %.1f Hz on the %s in %.2f s; solving %d frequencies %.1f-%.1f Hz",
                 fc, where, tl0, len(cluster), cluster[0], cluster[-1])
        from . import reduced
        if reduced_on and all(reduced.applicable(m, len(cluster)) for m in subs):
            return reduced_task(cluster, lus, fc, tl0, None)
        its = {}
        full = [make_full(i, lus[i]) for i in range(len(subs))]

        def member(f):
            got = [fn(f) for fn in full]
            its[f] = sum(it for _Y, _tl, it in got)
            return f, sum(tl for _Y, tl, _it in got) + tl0 / len(cluster), post(f, total([g_[0] for g_ in got]))
        # the members share the factorisation and run in parallel (the sparse solves release the GIL)
        inner = max(1, min(len(cluster), workers_inner))
        if inner > 1:
            with ThreadPoolExecutor(max_workers=inner) as ex2:
                out = list(ex2.map(member, cluster))
        else:
            out = [member(f) for f in cluster]
        _free(lus)
        log.info("group %.1f-%.1f Hz done: GMRES %s iterations", cluster[0], cluster[-1],
                 "/".join(str(its[f]) for f in cluster))
        return out

    def make_full(i, lu):
        m = subs[i]

        def full(f):
            P, tl, it = m.solve_unit_fields_precond(f, lu)
            if it > REFACTOR_ITERS * max(1, len(m.sources)):   # too far from the factorisation: its own one
                P, tl2 = m.solve_unit_fields(f)
                stats["factorisations"] += 1
                tl += tl2
            stats["gmres_iterations"] += it
            return P, tl, it
        return full

    def reduced_task(cluster, lus, fc, tl0, bases):
        from . import reduced
        t1 = time.time()
        inner = max(1, min(len(cluster), workers_inner))
        got = each(lambda i: reduced.solve_group(subs[i], cluster, lus[i], fc, make_full(i, lus[i]), workers=inner,
                                                 basis=bases[i] if bases else None), workers_inner)
        snap = max(st["snapshots"] for _Y, st in got)
        stats["full_solves"] = stats.get("full_solves", 0) + snap
        stats["reduced_solves"] = stats.get("reduced_solves", 0) + len(cluster) - snap
        per = (time.time() - t1 + tl0) / len(cluster)

        def finish(f):
            return post(f, total([fields[f] for fields, _st in got]))
        if inner > 1:     # the far field of every member, in parallel like the plain path
            with ThreadPoolExecutor(max_workers=inner) as ex2:
                tfs = list(ex2.map(finish, cluster))
        else:
            tfs = [finish(f) for f in cluster]
        if bases is None:
            if keep_ok:     # kept for later sweeps of this model (released by release_reduced)
                model.__dict__.setdefault("_rb_keep", []).append(
                    {"lo": cluster[0], "hi": cluster[-1], "fc": fc, "lus": lus,
                     "bases": [st["basis_obj"] for _Y, st in got]})
            else:
                _free(lus)
        return [(f, per, tf) for f, tf in zip(cluster, tfs)]

    workers_outer = max(1, min(workers, len(clusters) + len(reuse)))
    workers_inner = max(1, workers // workers_outer)
    workers = workers_outer
    if clusters:
        log.info("solving %d frequencies (%.1f-%.1f Hz) in %d group%s on %s, %d x %d worker threads%s",
                 len(all_f), all_f[0], all_f[-1], len(clusters), "" if len(clusters) == 1 else "s",
                 "the GPU" if gpu else "the CPU", workers_outer, workers_inner,
                 f", plus {len(reuse)} group{'' if len(reuse) == 1 else 's'} from the reduced models of the first pass" if reuse else "")
    else:       # the extra points (around sharp resonances) all fall in groups of the first pass (was "in 0 groups")
        log.info("solving %d frequencies (%.1f-%.1f Hz) from the reduced models of the first pass "
                 "(%d group%s, no new factorisation)", len(all_f), all_f[0], all_f[-1], len(reuse),
                 "" if len(reuse) == 1 else "s")

    t_lu = t_ff = 0.0  # summed over threads (CPU-ish seconds)
    from .threads import blas_single
    with blas_single(workers_outer * workers_inner > 1), ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(task, c) for c in clusters] + [ex.submit(task, c, g) for c, g in reuse]
        for fut in as_completed(futs):
            try:
                res = fut.result()
            except BaseException:
                for other in futs:   # stop promptly: don't start the remaining groups after a failure
                    other.cancel()
                raise
            for f, tl, tf in res:
                t_lu += tl
                t_ff += tf
                done[0] += 1
                if progress:
                    progress(done[0], len(all_f), f)
    timings = {"setup_s": model.setup_time, "lu_s": t_lu, "farfield_s": t_ff, "total_s": time.time() - t0,
               "ndofs": int(model.ndofs), "workers": workers, "method": method,
               "backend": getattr(model, "backend", "cpu"), **stats}
    if parts:
        timings["symmetry"] = [int(m.ndofs) for m in subs]
    if reduced_on:
        timings["method"] = "reduced"
    log.info("sweep finished in %.1f s (%d factorisations, %d GMRES iterations)", timings["total_s"],
             stats["factorisations"], stats["gmres_iterations"])
    return SweepResult(freqs, [s.placement.label for s in srcs], [s.driver.kind for s in srcs], Za, D, H, obs,
                       snap_freqs, snaps, timings, model.mesh.summary(), probe_meta, G, Pt=Pt)
