"""Acoustic field snapshots for 3D visualisation (drive-dependent, no FEM solve).

The sweep stores, at a few snapshot frequencies, the vertex pressure field per
unit excitation of each source. Combined with the driver velocities from
evaluate() this gives the actual complex pressure (Pa rms) at every mesh vertex.
"""
from __future__ import annotations

import numpy as np

from ..mesh.acoustic_mesh import AcousticMesh


def load_mesh(path) -> AcousticMesh:
    z = np.load(path, allow_pickle=False)
    return AcousticMesh(z["points"], z["tets"], z["tris"], z["tri_tag"], [str(s) for s in z["tag_names"]],
                        z["domain_center"], float(z["domain_radius"]), z["tet_region"])


def snapshot_pressures(sweep, res) -> list[tuple[float, np.ndarray]]:
    """[(f, p_vertices complex (nverts,))] for each snapshot frequency."""
    X = _excitations(sweep, res)
    lf = np.log(np.asarray(res["freqs"], float))
    out = []
    for n, fs in enumerate(sweep.snap_freqs):
        excit = np.zeros(len(sweep.source_kinds), complex)
        for j, u in X.items():
            excit[j] = np.interp(np.log(fs), lf, u.real) + 1j * np.interp(np.log(fs), lf, u.imag)
        out.append((float(fs), sweep.snap_fields[n] @ excit))
    return out


def _cone_velocity(res, label):
    """A cone's velocity per frequency from evaluate(): driven cones are under "drivers", passive radiators under
    "passive"."""
    el = (res.get("drivers") or {}).get(label) or (res.get("passive") or {}).get(label)
    if el is None:
        raise KeyError(f"no evaluated velocity for '{label}'")
    return np.asarray(el["velocity"])


def _excitations(sweep, res) -> dict:
    """{source index: excitation per frequency}: cone velocity for cone drivers, source pressure p_s for compression
    drivers (results evaluated before evaluate() returned "excitation": the cone drivers only)."""
    kinds = list(sweep.source_kinds)
    ex = res.get("excitation")
    if ex is not None and len(ex) == len(kinds):
        return {j: np.asarray(ex[j]) for j in range(len(kinds))}
    return {j: _cone_velocity(res, sweep.source_labels[j]) for j, k in enumerate(kinds) if k != "compression"}


def balloon_triangles(dirs: np.ndarray) -> np.ndarray:
    """Triangulate quasi-uniform unit directions (convex hull)."""
    from scipy.spatial import ConvexHull
    return ConvexHull(dirs).simplices


class FieldInterpolator:
    """Pressure at the mesh vertices for ANY frequency inside the stored range (fine frequency slider).

    The FEM stores unit-excitation fields at the snapshot frequencies (normally every simulated frequency).
    Between two snapshots the unit fields are blended linearly in log-frequency; the drivers' velocities come from
    the evaluated response at the exact frequency. At a stored frequency the result is exact; in between it is a
    smooth visual approximation (narrow resonances between two snapshots are not resolved by blending)."""

    def __init__(self, sweep, res):
        self.kinds = list(sweep.source_kinds)
        self.labels = list(sweep.source_labels)
        self.f_snap = np.asarray(sweep.snap_freqs, float)
        self.fields = sweep.snap_fields            # (nsnap, nverts, nsrc), complex64
        self.widx = [j for j, k in enumerate(self.kinds) if k != "compression"]
        self._lf = np.log(np.asarray(res["freqs"], float))
        self._u = {j: _cone_velocity(res, self.labels[j]) for j in self.widx}
        self._x = _excitations(sweep, res)

    @property
    def fmin(self):
        return float(self.f_snap[0])

    @property
    def fmax(self):
        return float(self.f_snap[-1])

    def __len__(self):
        return len(self.f_snap)

    def velocity(self, f):
        """Complex cone velocity of every woofer source at f (m/s per the current drive), {source index: u}."""
        lf = np.log(f)
        return {j: complex(np.interp(lf, self._lf, u.real) + 1j * np.interp(lf, self._lf, u.imag))
                for j, u in self._u.items()}

    def excitation(self, f):
        """{source index: complex excitation at f}: cone velocity, or a compression driver's source pressure (what
        the stored unit fields are per)."""
        lf = np.log(f)
        return {j: complex(np.interp(lf, self._lf, x.real) + 1j * np.interp(lf, self._lf, x.imag))
                for j, x in self._x.items()}

    def excursion(self, f):
        """Complex cone excursion (m) of every woofer source at f: u / (j w)."""
        w = 2 * np.pi * f
        return {j: u / (1j * w) for j, u in self.velocity(f).items()}

    def nearest_snapshot(self, f):
        k = int(np.argmin(np.abs(np.log(self.f_snap) - np.log(f))))
        return k, float(self.f_snap[k])

    def is_simulated(self, f, rel=2e-3):
        return abs(self.nearest_snapshot(f)[1] / f - 1) < rel

    def pressure(self, f):
        """Complex pressure at every mesh vertex at frequency f (clamped to the stored range)."""
        f = float(np.clip(f, self.fmin, self.fmax))
        lf, ls = np.log(f), np.log(self.f_snap)
        i = int(np.clip(np.searchsorted(ls, lf) - 1, 0, max(len(ls) - 2, 0)))
        if len(ls) == 1:
            U = self.fields[0]
        else:
            t = float(np.clip((lf - ls[i]) / (ls[i + 1] - ls[i]), 0.0, 1.0))
            U = self.fields[i] if t < 1e-6 else (self.fields[i + 1] if t > 1 - 1e-6 else
                                                (1 - t) * self.fields[i] + t * self.fields[i + 1])
        excit = np.zeros(len(self.kinds), complex)
        for j, u in self.excitation(f).items():
            excit[j] = u
        return np.asarray(U @ excit)


class FdtdField:
    """The transient solver's 3D pressure fields (fdtd_field.npz): unit-velocity fields per source on a regular grid
    of sampled cubes at a few frequencies per octave above the 3D FEM range. pressure(f, excitation) blends the two
    nearest stored frequencies in log f like FieldInterpolator and drives them with the cone velocities (and the
    compression drivers' source pressures: FieldInterpolator.excitation)."""

    def __init__(self, path):
        z = np.load(path)
        self.f_snap = np.asarray(z["freqs"], float)
        self.fields = z["re"].astype(np.complex64) + 1j * z["im"].astype(np.complex64)   # (nf, nx, ny, nz, ns)
        self.origin = np.asarray(z["origin"], float)
        self.spacing = float(z["spacing"])
        self.solid = np.asarray(z["solid"], bool)
        self.shape = self.solid.shape

    @property
    def fmin(self):
        return float(self.f_snap[0])

    @property
    def fmax(self):
        return float(self.f_snap[-1])

    def pressure(self, f, velocity: dict):
        f = float(np.clip(f, self.fmin, self.fmax))
        ls = np.log(self.f_snap)
        lf = np.log(f)
        i = int(np.clip(np.searchsorted(ls, lf) - 1, 0, max(len(ls) - 2, 0)))
        if len(ls) == 1:
            U = self.fields[0]
        else:
            t = float(np.clip((lf - ls[i]) / (ls[i + 1] - ls[i]), 0, 1))
            U = (1 - t) * self.fields[i] + t * self.fields[i + 1]
        ex = np.zeros(U.shape[-1], complex)
        for j, u in velocity.items():
            if j < len(ex):
                ex[j] = u
        p = U @ ex
        p[self.solid] = np.nan
        return p


class FdtdMovie:
    """The transient solver's time movie (fdtd_movie.npz): pressure on sampled cubes at moments after each driver's
    pulse starts: closely spaced while the pulse passes the cabinet, then further apart while the box rings and the
    sound settles (frame times in `times`; older movies are evenly spaced by dt)."""

    def __init__(self, path):
        z = np.load(path)
        self.frames = z["frames"]                  # (ns, nt, nx, ny, nz) float16
        self.dt = float(z["dt"])
        nt = self.frames.shape[1]
        t = np.asarray(z["times"], float) if "times" in z.files else np.zeros(0)
        self.times = t if len(t) == nt else np.arange(nt) * self.dt
        self.origin = np.asarray(z["origin"], float)
        self.spacing = float(z["spacing"])
        self.solid = np.asarray(z["solid"], bool)
        self.t_start = float(z["t0"]) - 3 * float(z["tau"])     # when the cone visibly starts to move
        self.f_show = float(z["f_show"]) if "f_show" in z.files else 0.0   # band the frames show (Hz)
        self.scale = [float(np.percentile(np.abs(self.frames[j].astype(np.float32)), 99.7)) or 1.0
                      for j in range(self.frames.shape[0])]

    @property
    def nframes(self):
        return self.frames.shape[1]

    def time_ms(self, k):
        return (self.times[int(k)] - self.t_start) * 1000
