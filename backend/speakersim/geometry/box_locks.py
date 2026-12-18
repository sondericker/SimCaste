"""Locks for the wizard's box values (sealed, ported, passive, transmission line, 4th-order bandpass).

Each box type has a few values the user sees as sliders (outside width / height / depth, volume, tuning, line
length...). They are linked: the box's volume follows its sides, a line's length sets the box depth. Any value can
be locked. When a slider moves, its value and every locked value are held and the unlocked ones follow, as little
as they can. The para-flex has its own exact solver (`wizard_design._build_paraflex`); this module is the shared
form for the other types:

- `keys(c)`: the lockable values of the box type, in slider order.
- `values(c, lib)`: their current values (from the built box).
- `solve(c, lib, key, value)`: move one value, hold the locked ones, change the box inputs (Choice fields) to suit.
  Returns the values reached; a value that can't be reached is left as close as the box allows.
- `ranges(c, lib)`: the span each slider can reach with the others locked (sealed / ported / passive, closed form
  on the net volume = inside product - displaced volume).

The solve is a small least-squares fit in log space over the builder's inputs. A light pull toward the current
inputs keeps the unlocked values where they are unless they must move (two free sides change by the same factor).
"""
from __future__ import annotations

import copy
import warnings

import numpy as np

from . import wizard_design as wd
from . import wizard_elements as we

MULTI = ("w", "h", "d", "volume")
NAMES = {"w": "Width", "h": "Height", "d": "Depth", "volume": "Net volume", "fb": "Tuning",
         "line_length": "Line length", "line_area_ratio": "Line area", "rear_volume": "Rear chamber",
         "front_volume": "Front chamber"}
MAX_OUTER = 2.5           # m, the side sliders' top


def keys(c) -> tuple:
    bk = we.base_kind(c)
    if bk in wd.MULTI_KINDS:
        return MULTI + (("fb",) if (we.of_role(c, "port") or we.of_role(c, "radiator")) else ())
    if bk == "tl":
        return ("w", "h", "d", "line_length", "line_area_ratio")
    if bk == "bandpass4":
        return ("w", "h", "d", "rear_volume", "front_volume")
    return ()


def locks(c) -> set:
    return {k for k in (c.pf_locks or []) if k in keys(c)}


def active(c) -> bool:
    """The lock solver is in charge: some box value other than the tuning is locked."""
    return bool(locks(c) - {"fb"})


def _build(c, lib):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return we.build(copy.deepcopy(c), lib)


def _outputs(c, p, info) -> dict:
    bk = we.base_kind(c)
    t = c.wall
    out = {k: float(x) + 2 * t for k, x in zip(("w", "h", "d"), p["inner"])}
    if bk in wd.MULTI_KINDS:
        out["volume"] = float(info["net_volume"])
        if info.get("fb") is not None and np.isfinite(info["fb"]):
            out["fb"] = float(info["fb"])
    elif bk == "tl":
        out["line_length"] = float(info["line_length"])
        out["line_area_ratio"] = float(c.line_area_ratio)
    elif bk == "bandpass4":
        out["rear_volume"] = float(info["rear_volume"])
        out["front_volume"] = float(info["front_volume"])
    return out


def values(c, lib) -> dict:
    p, _i, info = _build(c, lib)
    return _outputs(c, p, info)


# ---------------------------------------------------------------- builder inputs per type
def _inputs(c, cur: dict) -> tuple[list, list]:
    """(names, starting values) of the continuous builder inputs the solver may change."""
    bk = we.base_kind(c)
    if bk in wd.MULTI_KINDS:
        return ["iw", "ih", "id"], [cur["w"] - 2 * c.wall, cur["h"] - 2 * c.wall, cur["d"] - 2 * c.wall]
    if bk == "tl":
        return ["line_length", "line_area_ratio"], [c.line_length, c.line_area_ratio]
    if bk == "bandpass4":     # the shape as built (a side held at the driver's size is not where the ratio put it)
        r = [cur["w"] - 2 * c.wall, cur["h"] - 2 * c.wall, cur["d"] - 2 * c.wall]
        return ["rear_volume", "front_volume", "rw", "rh", "rd"], [c.rear_volume, c.front_volume, *r]
    return [], []


def _ratios(c):
    if isinstance(c.proportions, (list, tuple)) and len(c.proportions) == 3:
        return [float(x) for x in c.proportions]
    return [float(x) for x in wd.PROPORTIONS.get(c.proportions, (0.618, 1.0, 0.618))]


def _apply(c, names, x, folds=None):
    bk = we.base_kind(c)
    if bk in wd.MULTI_KINDS:
        c.proportions, c.fixed_dims, c.prop_preset = [float(v) for v in x], True, None
    elif bk == "tl":
        c.line_length, c.line_area_ratio = float(x[0]), float(x[1])
        if folds is not None:
            c.folds = folds
    elif bk == "bandpass4":
        c.rear_volume, c.front_volume = float(x[0]), float(x[1])
        c.proportions, c.prop_preset = [float(v) for v in x[2:5]], None


def _hold_ports(c, lib, hold: bool):
    """Ported / passive with the tuning unlocked: the ports keep their built length (the tuning follows the box).
    Locked again: the ports the lock held go back to following the tuning."""
    if hold:
        _p, _i, info = _build(c, lib)
        for e, ln in zip(we.of_role(c, "port"), info.get("port_lengths", [])):
            if e.get("length") is None and np.isfinite(ln):
                e["length"], e["held_by_lock"] = float(ln), True
    else:
        for e in we.of_role(c, "port"):
            if e.pop("held_by_lock", False):
                e["length"] = None


def set_lock(c, lib, key, on: bool) -> None:
    c.pf_locks = [k for k in (c.pf_locks or []) if k != key] + ([key] if on else [])
    if key == "fb" and we.base_kind(c) in wd.MULTI_KINDS:
        _hold_ports(c, lib, hold=not on)


def solve(c, lib, key, value, extra_locks=()) -> dict:
    """Move `key` to `value`, hold the locked values, let the rest follow. Changes `c`; returns the values reached."""
    bk = we.base_kind(c)
    if key == "fb" and bk in wd.MULTI_KINDS:
        c.fb = float(value)                    # the ports follow the tuning again
        for e in we.of_role(c, "port"):
            if e.pop("held_by_lock", False):
                e["length"] = None
        if "fb" not in locks(c):
            _hold_ports(c, lib, hold=True)
        return values(c, lib)
    p0, _i, info0 = _build(c, lib)
    cur = _outputs(c, p0, info0)
    held = (locks(c) | set(extra_locks) | {key}) - {"fb"}
    target = {k: cur[k] for k in held if k in cur}
    target[key] = float(value)
    names, x0 = _inputs(c, cur)
    if not names:
        return cur
    if bk in wd.MULTI_KINDS and "fb" not in locks(c):
        _hold_ports(c, lib, hold=True)
    x0 = np.log(np.maximum(np.array(x0, float), 1e-6))
    folds_opts = [c.folds]
    if bk == "tl":
        n0 = c.folds if c.folds is not None else max(0, int(np.ceil(c.line_length / 0.45)) - 1)
        folds_opts = sorted({max(0, n0 + d) for d in (-2, -1, 0, 1, 2)} | {n0})
        if not ({"h", "d"} & held):
            folds_opts = [c.folds]         # nothing holds the box's height / depth: keep the fold setting
    base = copy.deepcopy(c)
    best = None
    starts = [x0]
    if bk == "tl" and key == "w":       # the line is as wide as it is tall: a wider box needs that line area
        dr = lib.get(c.driver_id)
        starts.append(np.log(np.maximum(np.array([c.line_length, (value - 2 * c.wall) ** 2 / dr.Sd]), 1e-6)))
    for nf, xs in [(nf, xs) for nf in folds_opts for xs in starts]:
        trial = copy.deepcopy(base)

        def resid(lx, trial=trial, nf=nf):
            _apply(trial, names, np.exp(lx), nf)
            try:
                p, _ii, info = _build(trial, lib)
                out = _outputs(trial, p, info)
            except Exception:  # noqa: BLE001
                return np.full(len(target) + len(lx), 10.0)
            # locked values come first, then the one being moved (it goes as far as the locks allow)
            r = [(np.log(max(out[k], 1e-9)) - np.log(v)) * (10.0 if k == key else 60.0) for k, v in target.items()]
            return np.array(r + list(0.05 * (lx - x0)))

        from scipy.optimize import least_squares
        try:
            sol = least_squares(resid, xs, method="trf", jac="3-point", diff_step=1e-3, max_nfev=60 * (len(x0) + 1),
                                bounds=(x0 - 4.0, x0 + 4.0))
        except Exception:  # noqa: BLE001
            continue
        cost = float(np.sum(sol.fun ** 2))
        if best is None or cost < best[0]:
            best = (cost, sol.x, nf)
    if best is None:
        return cur
    _apply(c, names, np.exp(best[1]), best[2])
    if bk == "tl" and best[2] is not None and c.folds is None and folds_opts != [None]:
        c.folds = best[2]
    out = values(c, lib)
    if any(abs(out[k] / target[k] - 1) > 0.01 for k in target if k != key and k in out):
        c.__dict__.update(copy.deepcopy(base).__dict__)     # a locked value would move: nothing changes
        return cur
    if bk in wd.MULTI_KINDS:
        c.volume = out["volume"]
    return out


def ranges(c, lib) -> dict:
    """Reachable span per slider with the other locked values held (sealed / ported / passive).
    Net volume = inside product - displaced, the displaced part taken from the built box."""
    bk = we.base_kind(c)
    if bk not in wd.MULTI_KINDS:
        return {}
    p, _i, info = _build(c, lib)
    t = c.wall
    inner = np.array(p["inner"], float)
    disp = float(np.prod(inner) - info["net_volume"])
    lo = np.array(we.min_outer(c, lib), float) - 2 * t
    hi = np.full(3, MAX_OUTER - 2 * t)
    lk = locks(c)
    out = {}
    sides = ("w", "h", "d")
    # volume: the unlocked sides scale together between their limits
    free = [i for i, k in enumerate(sides) if k not in lk]
    if free:
        s_lo = max(lo[i] / inner[i] for i in free)
        s_hi = min(hi[i] / inner[i] for i in free)
        v = lambda s: float(np.prod([inner[i] * (s if i in free else 1) for i in range(3)]) - disp)  # noqa: E731
        out["volume"] = (max(v(s_lo), 1e-5), v(s_hi))
    for j, k in enumerate(sides):
        if "volume" not in lk:
            out[k] = (lo[j] + 2 * t, hi[j] + 2 * t)
            continue
        fr = [i for i in range(3) if i != j and sides[i] not in lk]
        if not fr:
            out[k] = (inner[j] + 2 * t, inner[j] + 2 * t)
            continue
        # side j with the volume held: the free sides take up the rest, within their limits
        rest = np.prod([inner[i] for i in range(3) if i != j and i not in fr])
        need = info["net_volume"] + disp
        prod_lo = np.prod([lo[i] for i in fr]) * rest
        prod_hi = np.prod([hi[i] for i in fr]) * rest
        a = max(lo[j], need / prod_hi)
        b = min(hi[j], need / prod_lo)
        out[k] = (a + 2 * t, max(a, b) + 2 * t)
    return out
