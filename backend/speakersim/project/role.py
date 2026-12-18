"""What a speaker design is for: its role (subwoofer, full range, mid-bass, midrange, top) and its passband.

The role says which frequency band the speaker covers, not how it is built: a horn-loaded woofer pair is a sub or a
mid-bass, not a top. It decides which key metrics and graphs the analysis offers (F3/F6/F10 for subs; both band
edges, coverage and directivity index for the others) and the default frequency range of a new run.

`Project.role` is "auto" (worked out here from the drivers, the crossover and the enclosure) or a fixed role the
user picked; `Project.band` can pin either band edge. Qt-free.
"""
from __future__ import annotations

ROLES = ("sub", "full", "bassmid", "mid", "top")

LABEL = {
    "sub": "Subwoofer",
    "full": "Full-range system",
    "bassmid": "Woofer / mid-bass",
    "mid": "Midrange",
    "top": "Top (high frequency)",
}

SHORT = {"sub": "Sub", "full": "Full-range system", "bassmid": "Mid-bass", "mid": "Midrange", "top": "Top"}

EXAMPLES = {
    "sub": "Below about 120 Hz. Deep bass only, used with other speakers above it.",
    "full": "The whole audible range in one cabinet: bookshelf, tower, monitor, or a single full-range driver.",
    "bassmid": "Bass up to the lower midrange (about 40 Hz to 1–3 kHz): the woofer section of a 2- or 3-way, or "
               "a mid-bass horn.",
    "mid": "The midrange only (about 200 Hz to 3–5 kHz), between a woofer and a tweeter.",
    "top": "The high frequencies (about 1 kHz and up): a tweeter or compression driver on its own or on a horn.",
}

HF_KINDS = ("tweeter", "compression")

# bands used when no crossover or user setting gives one (only for the default frequency range of a run)
TYPICAL_BAND = {"sub": (20.0, 120.0), "full": (40.0, 20000.0), "bassmid": (40.0, 2000.0),
                "mid": (200.0, 5000.0), "top": (1000.0, 20000.0)}


def _drivers(project, lib):
    """(instance, Driver or None) for the drivers that play (all of them when none is switched on)."""
    from ..drivers.library import DriverLibrary
    lib = lib or DriverLibrary()
    insts = [i for i in project.drivers if getattr(i.drive, "enabled", True)] or list(project.drivers)
    out = []
    for i in insts:
        try:
            out.append((i, lib.get(i.driver_id)))
        except Exception:  # noqa: BLE001  (missing from this library: still counts as a cone driver)
            out.append((i, None))
    return out


def _fc(spec):
    try:
        return float(spec[2]) if spec else None
    except (TypeError, ValueError, IndexError):
        return None


def _active_edges(ch):
    """(hp fc, lp fc) of an active channel: its filters, else the filter blocks of its DSP chain."""
    from ..crossover.dsp import edges
    hp, lp = _fc(ch.get("hp")), _fc(ch.get("lp"))
    dhp, dlp = edges(ch.get("dsp"))
    return hp or dhp, lp or dlp


def _passive_edges(ch, xo):
    """(hp fc, lp fc) of a passive channel: its design targets, else the network's shape at the crossover's fc."""
    hp, lp = _fc(ch.get("hp")), _fc(ch.get("lp"))
    types = [str(p.get("type", "")) for p in (ch.get("network") or []) if isinstance(p, dict)]
    fc = xo.get("fc")
    try:
        fc = float(fc) if fc else None
    except (TypeError, ValueError):
        fc = None
    if hp is None and "series_C" in types and fc:
        hp = fc
    if lp is None and "series_L" in types and fc:
        lp = fc
    return hp, lp


def filter_edges(project) -> tuple:
    """(low edge, high edge) in Hz of the whole speaker from its filters, each None when open.

    The speaker has a low edge only when every channel (or every playing driver) is high-passed: the lowest
    high-pass. Likewise the high edge is the highest low-pass when every channel is low-passed. A 2-way
    (woofer low-passed, tweeter high-passed) is open at both ends."""
    xo = project.crossover or {}
    pairs = []
    if xo.get("enabled") and xo.get("channels"):
        passive = xo.get("type") == "passive"
        for ch in xo["channels"]:
            if not ch.get("drivers"):
                continue
            pairs.append(_passive_edges(ch, xo) if passive else _active_edges(ch))
    else:
        for i in project.drivers:
            if getattr(i.drive, "enabled", True):
                pairs.append((_fc(i.drive.hp), _fc(i.drive.lp)))
    if not pairs:
        return None, None
    hps = [h for h, _ in pairs]
    lps = [lo for _, lo in pairs]
    low = min(hps) if all(h for h in hps) else None
    high = max(lps) if all(v for v in lps) else None
    return low, high


def driver_highpass(project, inst):
    """The high-pass (Hz) feeding one driver: its crossover channel's, else its own drive filter, else the speaker's
    low band edge; None when nothing high-passes it."""
    xo = project.crossover or {}
    if xo.get("enabled") and xo.get("channels"):
        for ch in xo["channels"]:
            if inst.id in (ch.get("drivers") or []):
                hp = _passive_edges(ch, xo)[0] if xo.get("type") == "passive" else _active_edges(ch)[0]
                if hp:
                    return hp
    hp = _fc(getattr(inst.drive, "hp", None))
    return hp or passband(project)[0]


def passband(project) -> tuple:
    """(low, high) band edges in Hz: the user's setting where given, else the filters; None = open."""
    lo_f, hi_f = filter_edges(project)
    band = list(getattr(project, "band", None) or [None, None]) + [None, None]
    lo = band[0] or lo_f
    hi = band[1] or hi_f
    if lo and hi and hi <= lo * 1.05:   # nonsense band (e.g. a typo): ignore the user's values
        lo, hi = lo_f, hi_f
    return lo, hi


def infer_role(project, lib=None) -> tuple:
    """(role, reason): the role suggested by the drivers, the filters and the enclosure type."""
    drv = _drivers(project, lib)
    if not drv:
        return "full", "no drivers yet"
    kinds = [(d.kind if d is not None else "woofer") for _, d in drv]
    n_hf = sum(k in HF_KINDS for k in kinds)
    n_cone = len(kinds) - n_hf
    if n_hf and n_cone:
        return "full", "cone and high-frequency drivers together"
    if n_hf:
        return "top", ("compression driver" if "compression" in kinds else "tweeter") + " only"
    lo, hi = passband(project)
    if hi and hi <= 200:
        return "sub", f"low-passed at {hi:.0f} Hz"
    if lo and lo >= 250:
        return "mid", f"high-passed at {lo:.0f} Hz"
    if hi and hi <= 3000:
        return "bassmid", f"low-passed at {hi:.0f} Hz"
    if len(drv) > 1:
        # cone drivers split by a crossover (a woofer low-passed, a midrange high-passed): the speaker reaches into
        # the midrange whatever the box is (a para-flex or band-pass sub with a mid on top is not a sub)
        hps = [driver_highpass(project, i) for i, _d in drv]
        mid_hp = max((h for h in hps if h), default=None)
        if mid_hp and mid_hp >= 150:
            return "bassmid", f"a woofer and a midrange split at {mid_hp:.0f} Hz"
    enc = project.enclosure
    btype = (enc.params or {}).get("type") if enc.kind == "wizard" else None
    if btype in ("bandpass4", "paraflex"):
        return "sub", "band-pass enclosure"
    ds = [d for _, d in drv if d is not None]
    sd = max((d.Sd or 0.0 for d in ds), default=0.0)
    fs = min((d.Fs or 1e9 for d in ds), default=1e9)
    if sd >= 0.045 or (sd >= 0.03 and fs <= 30):
        return "sub", "large, low-resonance woofer" + ("s" if len(drv) > 1 else "")
    if len(drv) == 1 and 0 < sd < 0.0075:
        return "full", "one small driver with no crossover"
    return "bassmid", "woofer" + ("s" if len(drv) > 1 else "") + " with no crossover"


def effective_role(project, lib=None) -> str:
    r = getattr(project, "role", "auto") or "auto"
    return r if r in ROLES else infer_role(project, lib)[0]


def describe(project, lib=None) -> str:
    """'Mid-bass (auto: woofers with no crossover)' or 'Subwoofer'."""
    r = getattr(project, "role", "auto") or "auto"
    if r in ROLES:
        return LABEL[r]
    role, why = infer_role(project, lib)
    return f"{LABEL[role]} (automatic: {why})"
