"""The measurement setup: what a datasheet or test-bench curve was measured under, applied to a simulated driver so
the two compare like for like. Nothing is measured here; the reference curves come from files (post/reference.py).

A setup is a baffle (endless, or the front of a closed test box of a given size with the driver at a given place),
the microphone (distance, angles in the horizontal plane), a time gate, fractional-octave smoothing, the drive
voltage and the air temperature. apply() takes the driver's pressure per unit acceleration at 1 m on an endless
baffle (the device previews' 2D solve) and returns the level at the microphone:

  baffle     the test box's effect as a factor on the endless-baffle response: the boundary-element solver (fem/bem.py,
             the box with the driver as a disc patch) up to the frequency its element cap allows, the edge-diffraction
             model (fem/analytic.py, each point of the front's outline re-radiates -1/2 of the sound arriving there)
             above, blended over a third of an octave. The edge model alone is within ~1 dB on axis but up to 2.5 dB
             off at 60 degrees through the baffle step (checked against a 2D solve of a piston on a closed can);
  gate       the impulse response (bulk delay removed) is cut after gate_ms with a 0.5 ms half-Hann fade, as a gated
             measurement does: below about 1 / gate the curve smears out the way the real measurement does;
  splice     a near-field measurement below splice_hz: close to the cone the microphone hears the cone itself, not
             the baffle or the room, so below the splice the curve has the endless-baffle shape (no baffle step,
             no gate), its level matched to the far-field curve at the splice, crossfaded over a third of an
             octave around it (as measurement software splices);
  smoothing  power average over 1/N octave (the phase is kept);
  level      the driver's acceleration at the setup's voltage from its T/S data (lumped.reference.infinite_baffle)
             and the air density at the setup's temperature.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

from ..constants import C0, RHO0

IN = 0.0254


@dataclass
class Setup:
    name: str = "Endless baffle"
    baffle: str = "infinite"          # "infinite" | "box" (the front of a closed test box)
    width: float = 0.0                # m, the box front (baffle)
    height: float = 0.0
    depth: float = 0.0                # m, the box behind it
    x: float = 0.5                    # driver centre across the front, as a fraction of the width (from the left)
    y: float = 0.5                    # ... and of the height (from the bottom)
    distance: float = 1.0             # m, microphone from the driver's centre
    gate_ms: float = 0.0              # 0: no gate
    smoothing: int = 0                # 1/N octave, 0: none
    splice_hz: float = 0.0            # near-field measurement below this frequency, spliced; 0: none
    voltage: float = 2.83
    temperature: float = 20.0         # deg C

    def to_record(self) -> dict:
        return asdict(self)

    @classmethod
    def from_record(cls, d: dict | None) -> "Setup":
        if not d:
            return cls()
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    def check(self):
        if self.baffle not in ("infinite", "box"):
            raise ValueError(f"unknown baffle {self.baffle!r}")
        if self.baffle == "box" and min(self.width, self.height, self.depth) <= 0:
            raise ValueError("the test box needs a width, height and depth")
        if not 0 < self.x < 1 or not 0 < self.y < 1:
            raise ValueError("the driver must sit inside the baffle")
        if self.distance <= 0.05:
            raise ValueError("the microphone distance must be more than 5 cm")
        if self.gate_ms < 0 or self.smoothing < 0 or self.splice_hz < 0:
            raise ValueError("gate, smoothing and splice can't be negative")


# The presets name what they are; the box sizes are the user's to check against the source they compare with.
PRESETS = {
    "endless": Setup("Endless baffle (2π)"),
    "large": Setup("Large baffle 1.35 × 1.65 m (IEC 60268-5 size)", "box", 1.35, 1.65, 0.5),
    "bench": Setup("Small test box 8 × 15 in, gated 6 ms, 1/6 oct", "box", 8 * IN, 15 * IN, 10 * IN, 0.5, 0.65,
                   1.0, 6.0, 6),
}


def air(temperature: float) -> tuple[float, float]:
    """(c, rho) of air at the temperature (deg C), sea-level pressure."""
    T = 273.15 + float(temperature)
    return 331.3 * math.sqrt(T / 273.15), 101325.0 / (287.05 * T)


def _mic_points(s: Setup, angles):
    """Microphone positions (nang, 3) in the box frame (front face at z = depth, driver at (x W, y H)) and the
    driver's center."""
    c = np.array([s.x * s.width, s.y * s.height, s.depth])
    th = np.radians(np.asarray(angles, float))
    pts = c + s.distance * np.c_[np.sin(th), np.zeros_like(th), np.cos(th)]
    return pts, c


def _direct(a, k, w, pts, c):
    """The piston alone on an endless baffle at pts (nf, nang), per unit velocity."""
    from ..fem.analytic import _field
    return _field(c, [0, 0, 1.0], a, k, w, pts, np.zeros((0, 3)), np.zeros(0))


def _direct_1m(a, k, w, angles):
    th = np.radians(np.asarray(angles, float))
    pts = np.c_[np.sin(th), np.zeros_like(th), np.cos(th)]
    return _direct(a, k, w, pts, np.zeros(3))


def _edge_model(s: Setup, a, f, angles):
    """(nf, nang): the box front's edge diffraction at the microphone, per unit velocity."""
    from ..fem.analytic import _field, baffle_outline
    k = 2 * np.pi * f / C0
    w = 2 * np.pi * f
    pts, c = _mic_points(s, angles)
    edges, ew = baffle_outline(c, [0, 0, 1.0], np.zeros(3), np.array([s.width, s.height, s.depth]), n=192)
    return _field(c, [0, 0, 1.0], a, k, w, pts, edges, ew)


PREVIEW_BEM_CAP = 4000   # elements: the test box is a quick preview (seconds); above its top the edge model takes over


def bem_top(s: Setup) -> float:
    """The highest frequency the boundary-element solver reaches for this test box (the preview's element cap, not
    the computer's: with the RAM-sized cap of a full run, 78,000 elements on 32 GB, one preview took many minutes)."""
    from ..fem import bem
    return bem.max_freq(np.zeros(3), np.array([s.width, s.height, s.depth]), PREVIEW_BEM_CAP)


def _bem_model(s: Setup, a, f, angles, progress=None):
    """(nf, nang): the test box with the driver as a disc patch, per unit velocity (meshed per half-octave band)."""
    from ..fem import bem
    pts, c = _mic_points(s, angles)
    lo, hi = np.zeros(3), np.array([s.width, s.height, s.depth])
    patch = {"center": c, "normal": np.array([0, 0, 1.0]), "kind": "disc", "radius": a, "area": math.pi * a * a}
    out = np.zeros((len(f), len(pts)), complex)
    surfaces = {}
    for i, fi in enumerate(f):
        band = int(np.floor(2 * np.log2(fi / 50.0)))
        if band not in surfaces:
            top = 50.0 * 2 ** ((band + 1) / 2)
            h = min(bem.mesh_size(top), 0.25 * min(s.width, s.height, s.depth), 1.5 * a)
            surfaces[band] = bem.box_surface(lo, hi, h, [patch])
        srf = surfaces[band]
        vn = np.zeros((srf.N, 1), complex)
        vn[srf.patch == 0, 0] = srf.scale[0]
        ps = bem.solve_surface(srf, fi, vn)
        out[i] = bem.field(srf, fi, ps, vn, pts)[:, 0]
        if progress:
            progress((i + 1) / len(f))
    return out


_CACHE: dict = {}


def baffle_factor(s: Setup, a: float, f, angles=(0.0,), progress=None) -> np.ndarray:
    """(nf, nang): the setup's pressure at the microphone over the endless-baffle pressure at 1 m on the same angle
    (a rigid piston of radius a); 1 / distance for an endless baffle."""
    f = np.asarray(f, float)
    k = 2 * np.pi * f / C0
    w = 2 * np.pi * f
    ref = _direct_1m(a, k, w, angles)
    if s.baffle == "infinite":
        th = np.radians(np.asarray(angles, float))
        pts = s.distance * np.c_[np.sin(th), np.zeros_like(th), np.cos(th)]
        return _direct(a, k, w, pts, np.zeros(3)) / ref
    # only what the field depends on: a new gate, smoothing, voltage or temperature reuses the box
    geo = (s.width, s.height, s.depth, s.x, s.y, s.distance)
    key = (geo, round(a, 6), tuple(np.round(f, 4)), tuple(angles))
    if key in _CACHE:
        return _CACHE[key]
    edge = _edge_model(s, a, f, angles)
    top = bem_top(s)
    lo = top / 2 ** (1 / 3)
    sel = f <= top
    out = edge.copy()
    if sel.any():
        bm = _bem_model(s, a, f[sel], angles, progress)
        t = np.clip((np.log(f[sel]) - np.log(lo)) / (np.log(top) - np.log(lo)), 0, 1)[:, None]
        out[sel] = (1 - t) * bm + t * edge[sel]
    out = out / ref
    _CACHE[key] = out
    return out


def gate(f, p, gate_ms: float, distance: float = 1.0, c: float = C0, fade_ms: float = 0.5):
    """Gate responses (nf, ...) known at f: the impulse response (flight time removed) cut after gate_ms with a
    half-Hann fade, back to f. Outside f the magnitude carries on at the end levels and fades out above the top."""
    if gate_ms <= 0:
        return p
    f = np.asarray(f, float)
    p = np.asarray(p, complex)
    shp = p.shape
    P = p.reshape(len(f), -1) * np.exp(1j * 2 * np.pi * f * distance / c)[:, None]   # take out the flight time
    fs = 4.0 * f[-1]
    n = int(2 ** np.ceil(np.log2(fs / 2.0)))                 # ~1-2 Hz bins
    fg = np.linspace(0, fs / 2, n + 1)
    lf, lg = np.log(f), np.log(np.maximum(fg, f[0] * 1e-3))
    taper = np.where(fg <= f[-1], 1.0, np.where(fg >= 2 * f[-1], 0.0,
                                                0.5 * (1 + np.cos(np.pi * (fg - f[-1]) / f[-1]))))
    out = np.zeros_like(P)
    T = gate_ms * 1e-3
    tf = fade_ms * 1e-3
    for j in range(P.shape[1]):
        mag = np.interp(lg, lf, np.log(np.abs(P[:, j]) + 1e-300))
        ph = np.interp(fg, f, np.unwrap(np.angle(P[:, j])), left=np.angle(P[0, j]))
        G = np.exp(mag + 1j * ph) * taper
        G[0] = abs(G[1])
        h = np.fft.irfft(G, 2 * n)                           # e^{+jwt}: the inverse transform
        t = np.arange(2 * n) / fs
        t = np.where(t < t[-1] / 2, t, t - t[-1] - 1 / fs)    # negative times at the end
        win = np.where(t <= T - tf, 1.0, np.where(t >= T, 0.0, 0.5 * (1 + np.cos(np.pi * (t - (T - tf)) / tf))))
        win = np.where(t < -1e-3, 0.0, win)                  # 1 ms of pre-ringing kept (the piston's), not more
        Gg = np.fft.rfft(h * win)
        out[:, j] = np.interp(f, fg, Gg.real) + 1j * np.interp(f, fg, Gg.imag)
    out = out * np.exp(-1j * 2 * np.pi * f * distance / c)[:, None]
    return out.reshape(shp)


def smooth(f, p, n: int):
    """1/n-octave power smoothing of responses (nf, ...) on a log grid; the phase is kept."""
    if not n:
        return p
    f = np.asarray(f, float)
    p = np.asarray(p, complex)
    lf = np.log2(f)
    P2 = np.abs(p.reshape(len(f), -1)) ** 2
    out = np.empty_like(P2)
    half = 0.5 / n
    for i, x in enumerate(lf):
        sel = np.abs(lf - x) <= half + 1e-12
        out[i] = P2[sel].mean(axis=0)
    mag = np.sqrt(out).reshape(p.shape)
    return mag * np.exp(1j * np.angle(p))


def is_plain(s: Setup) -> bool:
    """True when the setup changes nothing: an endless baffle at 1 m, no gate, no smoothing, 20 deg C (the voltage
    is applied by the caller)."""
    return (s.baffle == "infinite" and abs(s.distance - 1.0) < 1e-9 and not s.gate_ms and not s.smoothing
            and not s.splice_hz and abs(s.temperature - 20.0) < 1e-9)


def apply(s: Setup, f, H, a: float, accel=None, angles=(0.0,), progress=None, factor=None):
    """The level at the setup's microphone: H (nf, nang) is the pressure per unit cone acceleration at 1 m on an
    endless baffle; accel (nf,) the cone's acceleration per volt (None: per unit acceleration); factor a
    baffle_factor() already computed for these angles. Returns complex pressure (nf, nang)."""
    f = np.asarray(f, float)
    H = np.asarray(H, complex).reshape(len(f), -1)
    if factor is None:
        factor = baffle_factor(s, a, f, angles, progress)
    p = H
    if accel is not None:
        p = p * (s.voltage * np.asarray(accel, complex))[:, None]
    c, rho = air(s.temperature)
    p = p * (rho / RHO0)
    near = p.copy() if s.splice_hz else None          # before the baffle factor: the cone alone
    p = p * np.asarray(factor).reshape(len(f), -1)
    p = gate(f, p, s.gate_ms, s.distance, c)
    if near is not None:
        p = splice(f, near, p, s.splice_hz)
    return smooth(f, p, s.smoothing)


def splice(f, near, far, f_s: float, width_oct: float = 1.0 / 3.0):
    """near below f_s, far above, near's level matched to far's at f_s (per column), crossfaded over width_oct
    (raised cosine in log frequency). The level match uses the curves' magnitudes at f_s. Level (in log) and
    unwrapped phase are blended separately, near's phase shifted by whole turns to meet far's at f_s, so two curves
    out of phase in the band don't cancel into a false notch."""
    f = np.asarray(f, float)
    near = np.asarray(near, complex)
    far = np.asarray(far, complex)
    lf = np.log2(f / f_s)
    tiny = 1e-300
    out = np.empty_like(far)
    t = np.clip(lf / width_oct + 0.5, 0.0, 1.0)
    wf = 0.5 - 0.5 * np.cos(np.pi * t)                    # 0 below the band, 1 above
    for j in range(near.shape[1]):
        a = np.interp(0.0, lf, np.abs(far[:, j]))
        b = np.interp(0.0, lf, np.abs(near[:, j]))
        k = a / b if b > 0 else 1.0
        ln = np.log(np.maximum(np.abs(near[:, j]) * k, tiny))
        lfar = np.log(np.maximum(np.abs(far[:, j]), tiny))
        pn, pf = np.unwrap(np.angle(near[:, j])), np.unwrap(np.angle(far[:, j]))
        pn = pn + 2 * np.pi * np.round((np.interp(0.0, lf, pf) - np.interp(0.0, lf, pn)) / (2 * np.pi))
        out[:, j] = np.exp((1 - wf) * ln + wf * lfar + 1j * ((1 - wf) * pn + wf * pf))
    return out
