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

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..constants import C0
from .solver import FEMModel, Source


def log_frequencies(f_min: float, f_max: float, ppo: int = 24) -> np.ndarray:
    n = int(np.ceil(np.log2(f_max / f_min) * ppo)) + 1
    return np.geomspace(f_min, f_max, n)


@dataclass
class Observation:
    """Observation set: on-axis point + horizontal/vertical polar arcs.

    ref: acoustic reference point (e.g. baffle or horn mouth centre)
    forward/up: unit vectors defining on-axis and the vertical plane.
    r_eval: evaluation radius (must be outside the FEM sphere); results are
        normalised to 1 m by spherical spreading (far-field convention).
    """
    ref: np.ndarray
    forward: np.ndarray
    up: np.ndarray
    r_eval: float
    angles_deg: np.ndarray = field(default_factory=lambda: np.arange(-180, 180, 5.0))

    def points(self):
        fwd = self.forward / np.linalg.norm(self.forward)
        up = self.up - np.dot(self.up, fwd) * fwd
        up /= np.linalg.norm(up)
        side = np.cross(up, fwd)
        a = np.radians(self.angles_deg)
        hor = self.ref + self.r_eval * (np.cos(a)[:, None] * fwd + np.sin(a)[:, None] * side)
        ver = self.ref + self.r_eval * (np.cos(a)[:, None] * fwd + np.sin(a)[:, None] * up)
        return np.vstack([self.ref + self.r_eval * fwd, hor, ver])

    def split(self, arr):
        n = len(self.angles_deg)
        return arr[0], arr[1:1 + n], arr[1 + n:1 + 2 * n]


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

    def save(self, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(folder / "sweep.npz", freqs=self.freqs, Za=self.Za, D=self.D, H=self.H,
                            snap_freqs=self.snap_freqs, snap_fields=self.snap_fields,
                            obs_ref=self.obs.ref, obs_forward=self.obs.forward, obs_up=self.obs.up,
                            obs_r=self.obs.r_eval, obs_angles=self.obs.angles_deg)
        (folder / "sweep.json").write_text(json.dumps({
            "source_labels": self.source_labels, "source_kinds": self.source_kinds,
            "timings": self.timings, "mesh": self.mesh_summary}, indent=2))

    @staticmethod
    def load(folder):
        folder = Path(folder)
        z = np.load(folder / "sweep.npz")
        meta = json.loads((folder / "sweep.json").read_text())
        obs = Observation(z["obs_ref"], z["obs_forward"], z["obs_up"], float(z["obs_r"]), z["obs_angles"])
        return SweepResult(z["freqs"], meta["source_labels"], meta["source_kinds"], z["Za"], z["D"], z["H"], obs,
                           z["snap_freqs"], z["snap_fields"], meta["timings"], meta["mesh"])


def default_workers() -> int:
    """Parallel frequency solves: leave a couple of cores free, cap for memory."""
    n = os.cpu_count() or 2
    return max(1, min(n - 2, 12))


def run_sweep(model: FEMModel, freqs: np.ndarray, obs: Observation, snap_freqs=(), progress=None,
              workers: int | None = None) -> SweepResult:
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
    H = np.zeros((nf, len(pts), len(srcs)), complex)
    snaps = np.zeros((len(snap_freqs), len(vdofs), len(srcs)), complex)
    t0 = time.time()
    all_f = np.union1d(freqs, snap_freqs)
    snap_set, freq_set = set(snap_freqs.tolist()), set(np.asarray(freqs).tolist())

    def one(f):
        # each task writes only its own frequency slots -> no locking needed
        P, tl = model.solve_unit_fields(f)
        tf = 0.0
        if f in snap_set:
            snaps[np.searchsorted(snap_freqs, f)] = P[vdofs]
        if f in freq_set:
            i = np.searchsorted(freqs, f)
            F = model.piston_forces(P)
            Za[i] = F[np.ix_(widx, widx)]
            D[i] = F[np.ix_(widx, cidx)]
            t1 = time.time()
            H[i] = model.far_field(P, f, pts)
            tf = time.time() - t1
        return f, tl, tf

    workers = workers or default_workers()
    t_lu = t_ff = 0.0  # summed over threads (CPU-ish seconds)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(one, float(f)) for f in all_f]
        for n, fut in enumerate(as_completed(futs)):
            f, tl, tf = fut.result()
            t_lu += tl
            t_ff += tf
            if progress:
                progress(n + 1, len(all_f), f)
    timings = {"setup_s": model.setup_time, "lu_s": t_lu, "farfield_s": t_ff, "total_s": time.time() - t0,
               "ndofs": int(model.ndofs), "workers": workers}
    return SweepResult(freqs, [s.placement.label for s in srcs], [s.driver.kind for s in srcs], Za, D, H, obs,
                       snap_freqs, snaps, timings, model.mesh.summary())
