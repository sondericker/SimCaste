"""Active DSP blocks for a crossover channel, and their export as digital biquads.

A channel of an active crossover can carry a chain of DSP blocks ("dsp": [block, ...]) ahead of its amplifier. Each
block is a dict with a "type", its values in SI units (Hz, dB, seconds) and "on" (False bypasses it):

    peq {fc, gain_db, q}            parametric EQ (RBJ cookbook "peakingEQ")
    low_shelf / high_shelf {fc, gain_db, q}
    lp1 / hp1 {fc}                  first-order low / high pass
    lp2 / hp2 {fc, q}               second-order low / high pass
    notch {fc, q}                   band reject
    ap1 {fc} / ap2 {fc, q}          all-pass (phase only)
    lt {f0, q0, fp, qp}             Linkwitz transform: moves a closed box's (f0, Q0) to (fp, Qp)
    xover {kind, order, fc, high}   Butterworth ("bw"), Linkwitz-Riley ("lr", even orders) or Bessel ("bessel") of any
                                    order, low pass (high False) or high pass (high True); Bessel is -3 dB at fc
    delay {delay_s}  gain {gain_db}  polarity {invert}
    fir {taps, fs}                  a finite impulse response, e.g. imported from a WAV or text file

The simulation uses each block's ANALOG prototype (the transfer function the block stands for), evaluated in the
frequency domain like the passive networks, so it combines with everything else and updates live.

Export to a DSP (``export_biquads``): every filter block is broken into second-order sections in s, and each section
becomes one digital biquad at the DSP's sample rate fs. The plain bilinear transform maps the analog frequency axis
onto the digital one with the warping f_analog = (fs / pi) tan(pi f / fs): exact at DC and at the one frequency it is
pre-warped to (the block's fc), but squeezed towards fs / 2, so a 10 kHz filter at 48 kHz comes out visibly
different. SimCaste therefore starts from the pre-warped bilinear biquad and then refines its five coefficients so
its magnitude matches the analog section's over 10 Hz ... 0.45 fs (weighted minimax on the dB error, then poles and
zeros reflected inside the unit circle: the result is stable and minimum phase like the analog section). All-pass
sections keep the pre-warped bilinear coefficients (their magnitude is exactly 1 either way). ``biquad_check``
reports the remaining deviation from the analog prototype for the whole chain.
"""
from __future__ import annotations

import math

import numpy as np

# type: (label, {param: (label, unit, display scale, default)})
BLOCKS = {
    "peq": ("Parametric EQ", {"fc": ("Freq", "Hz", 1.0, 1000.0), "gain_db": ("Gain", "dB", 1.0, -3.0),
                              "q": ("Q", "", 1.0, 1.0)}),
    "low_shelf": ("Low shelf", {"fc": ("Freq", "Hz", 1.0, 200.0), "gain_db": ("Gain", "dB", 1.0, 3.0),
                                "q": ("Q", "", 1.0, 0.707)}),
    "high_shelf": ("High shelf", {"fc": ("Freq", "Hz", 1.0, 5000.0), "gain_db": ("Gain", "dB", 1.0, -2.0),
                                  "q": ("Q", "", 1.0, 0.707)}),
    "lp1": ("Low pass, 1st order", {"fc": ("Freq", "Hz", 1.0, 2000.0)}),
    "hp1": ("High pass, 1st order", {"fc": ("Freq", "Hz", 1.0, 2000.0)}),
    "lp2": ("Low pass, 2nd order", {"fc": ("Freq", "Hz", 1.0, 2000.0), "q": ("Q", "", 1.0, 0.707)}),
    "hp2": ("High pass, 2nd order", {"fc": ("Freq", "Hz", 1.0, 2000.0), "q": ("Q", "", 1.0, 0.707)}),
    "notch": ("Notch", {"fc": ("Freq", "Hz", 1.0, 1000.0), "q": ("Q", "", 1.0, 2.0)}),
    "ap1": ("All-pass, 1st order", {"fc": ("Freq", "Hz", 1.0, 1000.0)}),
    "ap2": ("All-pass, 2nd order", {"fc": ("Freq", "Hz", 1.0, 1000.0), "q": ("Q", "", 1.0, 0.707)}),
    "lt": ("Linkwitz transform", {"f0": ("Box f0", "Hz", 1.0, 50.0), "q0": ("Box Q0", "", 1.0, 0.9),
                                  "fp": ("Target fp", "Hz", 1.0, 30.0), "qp": ("Target Qp", "", 1.0, 0.707)}),
    "xover": ("Crossover filter", {"fc": ("Freq", "Hz", 1.0, 2000.0), "order": ("Order", "", 1.0, 4)}),
    "delay": ("Delay", {"delay_s": ("Delay", "ms", 1e3, 0.0)}),
    "gain": ("Gain", {"gain_db": ("Gain", "dB", 1.0, 0.0)}),
    "polarity": ("Polarity invert", {}),
    "fir": ("FIR filter", {}),
}
XOVER_KINDS = {"bw": "Butterworth", "lr": "Linkwitz-Riley", "bessel": "Bessel"}
SAMPLE_RATES = (48000, 96000)


def new_block(t: str) -> dict:
    b = {"type": t, "on": True}
    for k, (_l, _u, _s, d) in BLOCKS[t][1].items():
        b[k] = d
    if t == "xover":
        b.update(kind="lr", order=4, high=False)
    if t == "polarity":
        b["invert"] = True
    if t == "fir":
        b.update(taps=[1.0], fs=48000.0, name="")
    return b


def describe(b: dict) -> str:
    """One line for the block list."""
    t = b["type"]
    if t == "xover":     # the app's short names: LR4, BW2, Bessel 3
        k = b.get("kind", "lr")
        short = {"lr": "LR", "bw": "BW"}.get(k, f"{XOVER_KINDS.get(k, k)} ")
        return (f"{short}{int(b.get('order', 4))} {'high' if b.get('high') else 'low'}-pass {b['fc']:.0f} Hz")
    if t == "lt":
        return f"Linkwitz transform {b['f0']:.0f} Hz Q {b['q0']:.2f} to {b['fp']:.0f} Hz Q {b['qp']:.2f}"
    if t == "delay":
        return f"Delay {b['delay_s'] * 1e3:.3f} ms"
    if t == "gain":
        return f"Gain {b['gain_db']:+.1f} dB"
    if t == "polarity":
        return "Polarity inverted" if b.get("invert", True) else "Polarity normal"
    if t == "fir":
        return f"FIR {len(b.get('taps') or [])} taps at {float(b.get('fs', 48000)) / 1e3:g} kHz {b.get('name', '')}".strip()
    label = BLOCKS[t][0]
    parts = [f"{b['fc']:.0f} Hz"]
    if "gain_db" in BLOCKS[t][1]:
        parts.append(f"{b['gain_db']:+.1f} dB")
    if "q" in BLOCKS[t][1]:
        parts.append(f"Q {b['q']:.2f}")
    return f"{label} " + ", ".join(parts)


# ------------------------------------------------------------------ analog sections
def _prototype_poles(kind: str, n: int) -> np.ndarray:
    """Poles of the normalized (1 rad/s) low-pass prototype: Butterworth (-3 dB at 1), Bessel (-3 dB at 1)."""
    from scipy import signal
    if kind == "bessel":
        _z, p, _k = signal.bessel(n, 1.0, analog=True, output="zpk", norm="mag")
        return np.asarray(p)
    k = np.arange(n)
    return np.exp(1j * np.pi * (2 * k + n + 1) / (2 * n))


def _pair(poles: np.ndarray) -> list:
    """Real-coefficient factors of prod (s - p): [(a2, a1, a0)] normalized so a0 = 1 at w = 1 (s^2 + s/Q + 1 or
    s + 1 forms)."""
    out, used = [], np.zeros(len(poles), bool)
    order = np.argsort(np.abs(poles.imag))
    for i in order:
        if used[i]:
            continue
        p = poles[i]
        used[i] = True
        if abs(p.imag) < 1e-9 * max(1.0, abs(p)):
            out.append((0.0, 1.0, -p.real))            # s - p
            continue
        j = next(j for j in range(len(poles)) if not used[j] and abs(poles[j] - p.conjugate()) < 1e-6 * abs(p))
        used[j] = True
        out.append((1.0, -2 * p.real, abs(p) ** 2))     # s^2 - 2 Re(p) s + |p|^2
    return out


def analog_sections(b: dict) -> list:
    """The block as a cascade of analog sections [(num[3], den[3])], coefficients of s^2, s, 1 in rad/s. Empty for
    blocks that are not filters (delay, gain, polarity, FIR) or are switched off."""
    if not b.get("on", True):
        return []
    t = b["type"]
    if t in ("delay", "gain", "polarity", "fir"):
        return []
    if t == "lt":
        w0, wp = 2 * math.pi * float(b["f0"]), 2 * math.pi * float(b["fp"])
        return [([1.0, w0 / float(b["q0"]), w0 * w0], [1.0, wp / float(b["qp"]), wp * wp])]
    w = 2 * math.pi * float(b["fc"])
    if t == "xover":
        kind, n, high = b.get("kind", "lr"), int(b.get("order", 4)), bool(b.get("high"))
        if kind == "lr":
            if n % 2:
                raise ValueError("Linkwitz-Riley filters have even orders")
            base = _pair(_prototype_poles("bw", n // 2)) * 2
        else:
            base = _pair(_prototype_poles(kind, n))
        secs = []
        for a2, a1, a0 in base:
            if a2 == 0.0:    # first order a0 / (sn + a0): low pass sn = s / w, high pass sn = w / s
                num, den = ([0.0, 1.0, 0.0], [0.0, 1.0, w / a0]) if high else ([0.0, 0.0, a0 * w],
                                                                                 [0.0, 1.0, a0 * w])
            else:
                if high:     # lp -> hp: s -> w / s: s^2 + a1 s + a0 -> (a0 s^2 + a1 w s + w^2) / s^2
                    den = [1.0, a1 * w / a0, w * w / a0]
                    num = [1.0, 0.0, 0.0]
                else:
                    den = [1.0, a1 * w, a0 * w * w]
                    num = [0.0, 0.0, a0 * w * w]
            secs.append((num, den))
        return secs
    q = float(b.get("q", 0.707) or 0.707)
    if t == "lp1":
        return [([0.0, 0.0, w], [0.0, 1.0, w])]
    if t == "hp1":
        return [([0.0, 1.0, 0.0], [0.0, 1.0, w])]
    if t == "ap1":
        return [([0.0, -1.0, w], [0.0, 1.0, w])]
    if t == "lp2":
        return [([0.0, 0.0, w * w], [1.0, w / q, w * w])]
    if t == "hp2":
        return [([1.0, 0.0, 0.0], [1.0, w / q, w * w])]
    if t == "notch":
        return [([1.0, 0.0, w * w], [1.0, w / q, w * w])]
    if t == "ap2":
        return [([1.0, -w / q, w * w], [1.0, w / q, w * w])]
    A = 10 ** (float(b.get("gain_db", 0.0)) / 40)
    if t == "peq":
        return [([1.0, w * A / q, w * w], [1.0, w / (A * q), w * w])]
    sa = math.sqrt(A)
    if t == "low_shelf":     # A (s^2 + sqrt(A)/Q s + A) / (A s^2 + sqrt(A)/Q s + 1), s normalised
        return [([A, A * sa * w / q, A * A * w * w], [A, sa * w / q, w * w])]
    if t == "high_shelf":    # A (A s^2 + sqrt(A)/Q s + 1) / (s^2 + sqrt(A)/Q s + A)
        return [([A * A, A * sa * w / q, A * w * w], [1.0, sa * w / q, A * w * w])]
    raise ValueError(f"unknown DSP block {t!r}")


def _sec_tf(num, den, s):
    return (num[0] * s * s + num[1] * s + num[2]) / (den[0] * s * s + den[1] * s + den[2])


def fir_tf(taps, fs, f):
    """Response of an FIR at frequencies f (Hz); above fs / 2 it holds its value at fs / 2 (the DSP cannot produce
    anything there)."""
    h = np.asarray(taps, float)
    ff = np.minimum(np.asarray(f, float), 0.5 * fs)
    n = np.arange(len(h))
    return np.exp(-2j * np.pi * np.outer(ff / fs, n)) @ h


def block_tf(b: dict, f: np.ndarray) -> np.ndarray:
    """Complex response of one block (its analog prototype; an FIR's own response)."""
    f = np.asarray(f, float)
    one = np.ones(len(f), complex)
    if not b.get("on", True):
        return one
    t = b["type"]
    if t == "delay":
        return np.exp(-2j * np.pi * f * float(b.get("delay_s", 0.0)))
    if t == "gain":
        return one * 10 ** (float(b.get("gain_db", 0.0)) / 20)
    if t == "polarity":
        return -one if b.get("invert", True) else one
    if t == "fir":
        return fir_tf(b.get("taps") or [1.0], float(b.get("fs", 48000.0)), f)
    s = 2j * np.pi * f
    h = one
    for num, den in analog_sections(b):
        h = h * _sec_tf(num, den, s)
    return h


def edges(blocks) -> tuple:
    """(high-pass fc, low-pass fc) in Hz set by the chain's filter blocks (None where there is none): the highest
    high-pass and the lowest low-pass."""
    hps, lps = [], []
    for b in blocks or []:
        if not b.get("on", True):
            continue
        t = b.get("type")
        if t in ("hp1", "hp2") or (t == "xover" and b.get("high")):
            hps.append(float(b["fc"]))
        elif t in ("lp1", "lp2") or t == "xover":
            lps.append(float(b["fc"]))
    return (max(hps) if hps else None), (min(lps) if lps else None)


def chain_tf(blocks, f: np.ndarray) -> np.ndarray:
    f = np.asarray(f, float)
    h = np.ones(len(f), complex)
    for b in blocks or []:
        h = h * block_tf(b, f)
    return h


# ------------------------------------------------------------------ digital export
def _bilinear_prewarped(num, den, fs, f_warp):
    """One analog section -> digital biquad (b[3], a[3], a[0] = 1) by the bilinear transform pre-warped at
    f_warp (exact there)."""
    wd = 2 * math.pi * f_warp
    K = wd / math.tan(wd / (2 * fs)) if f_warp > 0 else 2 * fs
    # s = K (1 - z^-1) / (1 + z^-1); multiply through by (1 + z^-1)^2 (a first-order section: by (1 + z^-1))
    first = num[0] == 0.0 and den[0] == 0.0

    def poly(c):
        c2, c1, c0 = c
        if first:
            return np.array([c1 * K + c0, -c1 * K + c0, 0.0])
        return np.array([c2 * K * K + c1 * K + c0, -2 * c2 * K * K + 2 * c0, c2 * K * K - c1 * K + c0])
    bz, az = poly(num), poly(den)
    return bz / az[0], az / az[0]


def _dig_tf(bz, az, f, fs):
    z1 = np.exp(-2j * np.pi * np.asarray(f) / fs)
    return (bz[0] + bz[1] * z1 + bz[2] * z1 * z1) / (az[0] + az[1] * z1 + az[2] * z1 * z1)


def _min_phase(bz, az):
    """Reflect zeros and poles outside the unit circle to their mirror images (stable, minimum phase) keeping the
    magnitude response."""
    def refl(c):
        c = np.asarray(c, float)
        if abs(c[2]) < 1e-15 * max(1.0, abs(c[0])):
            if abs(c[0]) > 0 and abs(c[1] / c[0]) > 1.0:       # c0 + c1 z^-1 with |root| > 1
                return np.array([c[1], c[0], 0.0])               # |c1 + c0 e^-jw| = |c0 + c1 e^-jw|
            return c
        roots = np.roots(c)
        g = 1.0
        new = []
        for r in roots:
            if abs(r) > 1.0:
                g *= abs(r)
                r = 1.0 / np.conj(r)
            new.append(r)
        return np.real(np.poly(new)) * c[0] * g
    bz, az = refl(bz), refl(az)
    bz, az = bz / az[0], az / az[0]
    if abs(az[2]) > 1e-15 or abs(az[1]) > 1e-15:       # keep poles clear of the unit circle (fixed-point DSPs)
        r = np.roots(az) if abs(az[2]) > 1e-15 else np.array([-az[1]])
        if np.abs(r).max() > R_MAX:
            r = np.where(np.abs(r) > R_MAX, r * R_MAX / np.maximum(np.abs(r), 1e-300), r)
            az = np.real(np.poly(r)) if len(r) == 2 else np.array([1.0, -r[0].real, 0.0])
    return bz, az


R_MAX = 0.9995         # largest pole radius in an exported biquad


BAND_DB = 20.0          # the tolerance band: TOL_DB of the response in its top BAND_DB, the same absolute band below
TOL_DB = 0.05


def band_error(ha, hd):
    """Deviation of |hd| from |ha| in the tolerance band's units: |(|hd| - |ha|)| / max(|ha|, max|ha| at -BAND_DB),
    i.e. relative within the top BAND_DB of the response and absolute (as at -BAND_DB) further down, where a
    crossover's stop band no longer matters. 0.05 dB is 10^(0.05/20) - 1 = 0.0058."""
    ha, hd = np.abs(ha), np.abs(hd)
    ref = np.maximum(ha, ha.max() * 10 ** (-BAND_DB / 20))
    return np.abs(hd - ha) / ref


FIT_TOP = 0.4          # the fit (and the check) runs to FIT_TOP * fs


def _irls(err, p, nb):
    """Weighted minimax on err(p) by iteratively reweighted least squares; nb biquads in p (5 numbers each),
    each kept stable and minimum phase. Returns (best p, its max |err|)."""
    from scipy import optimize

    def fix(q):
        out = []
        for k in range(nb):
            c = q[5 * k:5 * k + 5]
            bz, az = _min_phase(c[:3], np.r_[1.0, c[3:]])
            out.append(np.r_[bz, az[1:]])
        return np.concatenate(out)
    best, best_e = p.copy(), np.abs(err(p)).max()
    wt = None
    for _ in range(6):
        w_ = 1.0 if wt is None else wt
        try:
            r = optimize.least_squares(lambda q: w_ * err(q), p, method="lm", xtol=1e-13, ftol=1e-13,
                                       max_nfev=1500 * nb)
        except Exception:   # noqa: BLE001 - keep what we have
            break
        p = fix(r.x)
        e = np.abs(err(p))
        if not np.all(np.isfinite(e)):
            break
        if e.max() < best_e:
            best, best_e = p.copy(), e.max()
        if best_e < 1e-4:
            break
        wt = 1.0 + 8.0 * (e / (e.max() + 1e-15)) ** 2
    return best, best_e


def _matched(num, den, fs, f_warp, allow_split=True, share=1.0):
    """Digital biquads (one, or two where one cannot do it) whose magnitude matches the analog section from 10 Hz
    to FIT_TOP * fs within the tolerance band (see the module notes). Returns [(b, a), ...]."""
    bz0, az0 = _bilinear_prewarped(num, den, fs, f_warp)
    f = np.geomspace(10.0, FIT_TOP * fs, 260)
    fw = min(f_warp, FIT_TOP * fs)            # dense around the section's own frequency (a notch's bottom)
    f = np.unique(np.r_[f, np.geomspace(fw / 1.5, min(fw * 1.5, FIT_TOP * fs), 121), fw])
    ha = np.abs(_sec_tf(num, den, 2j * np.pi * f))
    ref = np.maximum(ha, ha.max() * 10 ** (-BAND_DB / 20))
    tol = (10 ** (TOL_DB / 20) - 1.0) * share

    def err1(p):
        return (np.abs(_dig_tf(p[:3], np.r_[1.0, p[3:]], f, fs)) - ha) / ref

    p0 = np.r_[bz0, az0[1:]]
    if np.abs(err1(p0)).max() < 1e-4:
        return [(bz0, az0)]
    p1, e1 = _irls(err1, p0, 1)
    if e1 <= 0.8 * tol or not allow_split:
        return [(p1[:3], np.r_[1.0, p1[3:]])]

    def err2(p):
        h = _dig_tf(p[:3], np.r_[1.0, p[3:]], f, fs) * _dig_tf(p[5:8], np.r_[1.0, p[8:]], f, fs)
        return (np.abs(h) - ha) / ref
    p2, e2 = _irls(err2, np.r_[p1, 1.0, 0.0, 0.0, 0.0, 0.0], 2)
    if e2 < e1:
        return [(p2[:3], np.r_[1.0, p2[3:5]]), (p2[5:8], np.r_[1.0, p2[8:]])]
    return [(p1[:3], np.r_[1.0, p1[3:]])]


def export_biquads(blocks, fs: float, allow_split: bool = True) -> dict:
    """{"fs", "biquads": [{"b": [b0, b1, b2], "a": [1, a1, a2], "block": index, "label"}], "gain_db", "invert",
    "delay_s", "fir": [block index, ...]}: the chain as digital biquads for a DSP at sample rate fs, plus the plain
    gain / polarity / delay settings (most DSPs set those apart from the biquads). FIR blocks are listed, not
    converted (export their taps as they are)."""
    out = {"fs": float(fs), "biquads": [], "gain_db": 0.0, "invert": False, "delay_s": 0.0, "fir": []}
    for i, b in enumerate(blocks or []):
        if not b.get("on", True):
            continue
        t = b["type"]
        if t == "gain":
            out["gain_db"] += float(b.get("gain_db", 0.0))
            continue
        if t == "polarity":
            out["invert"] ^= bool(b.get("invert", True))
            continue
        if t == "delay":
            out["delay_s"] += float(b.get("delay_s", 0.0))
            continue
        if t == "fir":
            out["fir"].append(i)
            continue
        fw = float(b.get("fc", b.get("fp", 1000.0)))
        allpass = t in ("ap1", "ap2")
        secs = analog_sections(b)
        for num, den in secs:
            if allpass:
                sec = [_bilinear_prewarped(num, den, fs, min(fw, 0.45 * fs))]
            else:
                sec = _matched(num, den, fs, min(fw, 0.45 * fs), allow_split, 1.0 / len(secs))
            for bz, az in sec:
                out["biquads"].append({"b": [float(x) for x in bz], "a": [float(x) for x in az], "block": i,
                                       "label": describe(b) + (" (correction)" if len(sec) > 1 and bz is sec[1][0]
                                                               else "")})
    return out


def biquads_tf(exp: dict, f: np.ndarray) -> np.ndarray:
    """Response of an exported (or re-imported) biquad set, with its gain, polarity and delay."""
    f = np.asarray(f, float)
    h = np.ones(len(f), complex) * 10 ** (exp.get("gain_db", 0.0) / 20) * (-1 if exp.get("invert") else 1)
    h = h * np.exp(-2j * np.pi * f * exp.get("delay_s", 0.0))
    for q in exp["biquads"]:
        h = h * _dig_tf(q["b"], q["a"], f, exp["fs"])
    return h


def biquad_check(blocks, exp: dict, f_lo=10.0) -> dict:
    """Deviation of the exported biquads from the analog chain (FIR blocks left out of both) from f_lo to 0.4 fs, in
    the tolerance band's dB (band_error: plain dB in the top 20 dB of the response, the same absolute band below):
    {"max_db", "f_at", "f_top", "ok"} (ok: within TOL_DB)."""
    fs = exp["fs"]
    f = np.geomspace(f_lo, 0.4 * fs, 800)
    ha = chain_tf([b for b in blocks or [] if b.get("type") != "fir"], f)
    hd = biquads_tf(exp, f)
    e = band_error(ha, hd)
    i = int(np.argmax(e))
    db = float(20 * np.log10(1.0 + e[i]))
    # phase: where the response matters, in the audio band (the bilinear all-pass is exact only at its fc)
    top = (np.abs(ha) >= np.abs(ha).max() * 10 ** (-BAND_DB / 20)) & (f <= 20000.0)
    dph = np.degrees(np.abs(np.angle(hd[top] / ha[top]))) if top.any() else np.zeros(1)
    return {"max_db": db, "f_at": float(f[i]), "f_top": float(0.4 * fs), "ok": db <= TOL_DB,
            "max_phase_deg": float(dph.max())}


# ------------------------------------------------------------------ text formats
def format_text(exp: dict, name: str = "") -> str:
    """Generic text: one biquad per line, 'b0 b1 b2 a0 a1 a2' (a0 = 1), the usual sign convention
    y[n] = b0 x[n] + b1 x[n-1] + b2 x[n-2] - a1 y[n-1] - a2 y[n-2]."""
    lines = [f"# SimCaste DSP export{': ' + name if name else ''}",
             f"# sample rate {exp['fs']:.0f} Hz; {len(exp['biquads'])} biquads in series",
             "# columns: b0 b1 b2 a0 a1 a2   with y[n] = b0 x[n] + b1 x[n-1] + b2 x[n-2] - a1 y[n-1] - a2 y[n-2]",
             f"# gain {exp['gain_db']:+.2f} dB, polarity {'inverted' if exp['invert'] else 'normal'}, "
             f"delay {exp['delay_s'] * 1e3:.4f} ms (set these on the DSP's own controls)"]
    for q in exp["biquads"]:
        lines.append(f"# {q['label']}")
        lines.append(" ".join(f"{x:.12g}" for x in (*q["b"], *q["a"])))
    return "\n".join(lines) + "\n"


def format_minidsp(exp: dict) -> str:
    """miniDSP 'advanced biquad' paste format: biquad1, b0=..., b1=..., b2=..., a1=..., a2=... . miniDSP's a1 and
    a2 are the NEGATED usual coefficients (their recursion adds a1 y[n-1] + a2 y[n-2])."""
    out = []
    for i, q in enumerate(exp["biquads"], 1):
        b0, b1, b2 = q["b"]
        _a0, a1, a2 = q["a"]
        out.append(f"biquad{i},\nb0={b0:.15g},\nb1={b1:.15g},\nb2={b2:.15g},\na1={-a1:.15g},\na2={-a2:.15g}"
                   + ("," if i < len(exp["biquads"]) else ""))
    return "\n".join(out) + "\n"


def parse_biquads(text: str, fs: float) -> dict:
    """Read biquads back from either format above (gain / polarity / delay from the generic header if present)."""
    import re
    exp = {"fs": float(fs), "biquads": [], "gain_db": 0.0, "invert": False, "delay_s": 0.0, "fir": []}
    if "biquad" in text and "b0=" in text:
        for blk in re.split(r"biquad\d+\s*,", text)[1:]:
            v = dict(re.findall(r"(b0|b1|b2|a1|a2)\s*=\s*([-+0-9.eE]+)", blk))
            exp["biquads"].append({"b": [float(v["b0"]), float(v["b1"]), float(v["b2"])],
                                   "a": [1.0, -float(v["a1"]), -float(v["a2"])], "label": ""})
        return exp
    for ln in text.splitlines():
        s = ln.strip()
        m = re.match(r"#\s*gain\s*([-+0-9.]+)\s*dB,\s*polarity\s*(\w+),\s*delay\s*([-+0-9.eE]+)\s*ms", s)
        if m:
            exp["gain_db"], exp["invert"], exp["delay_s"] = float(m[1]), m[2] == "inverted", float(m[3]) / 1e3
            continue
        if not s or s.startswith("#"):
            continue
        c = [float(x) for x in s.replace(",", " ").split()]
        if len(c) == 6:
            exp["biquads"].append({"b": [x / c[3] for x in c[:3]], "a": [x / c[3] for x in c[3:]], "label": ""})
        elif len(c) == 5:
            exp["biquads"].append({"b": c[:3], "a": [1.0, c[3], c[4]], "label": ""})
    return exp


# ------------------------------------------------------------------ FIR import
def read_fir(path) -> dict:
    """An FIR filter from a WAV file (mono, or the first channel; any sample format) or a text file (one tap per
    line, or separated by commas / spaces; an optional '# fs = 48000' line). Returns {"taps", "fs", "name"}."""
    from pathlib import Path
    p = Path(path)
    if p.suffix.lower() == ".wav":
        from scipy.io import wavfile
        fs, data = wavfile.read(str(p))
        x = np.asarray(data)
        if x.ndim > 1:
            x = x[:, 0]
        if x.dtype.kind == "i":
            x = x / float(np.iinfo(x.dtype).max)
        elif x.dtype.kind == "u":
            x = (x - 128.0) / 128.0
        taps = [float(v) for v in x]
        return {"taps": taps, "fs": float(fs), "name": p.name}
    import re
    fs = 48000.0
    taps = []
    for ln in p.read_text(errors="replace").splitlines():
        m = re.search(r"fs\s*[=:]\s*([0-9.]+)", ln, re.I)
        if m and ln.lstrip().startswith(("#", ";", "//")):
            fs = float(m[1])
            continue
        s = ln.split("#")[0].strip()
        if not s:
            continue
        for tok in re.split(r"[,\s;]+", s):
            if tok:
                taps.append(float(tok))
    if not taps:
        raise ValueError(f"{p.name}: no filter taps found")
    return {"taps": taps, "fs": fs, "name": p.name}
