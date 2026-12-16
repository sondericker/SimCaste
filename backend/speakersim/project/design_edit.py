"""Applying a design-wizard result to a project: the first creation (wizard_crossover) and later edits
(apply_wizard_edit), so the drivers keep their identity and the crossover stays in step with them.

Edits keep everything the user set up elsewhere (drive, crossover parts, simulation settings, runs). The driver
instances are matched by role (woofers to woofers in order, the tweeter to the tweeter), not by position, because
adding a second woofer to a 2-way puts it where the tweeter was in the list. The crossover follows the edit:
removed drivers leave their channels, added drivers join the channel of their role (a High channel is made for
a first tweeter), and the wizard's own crossover settings (frequency, type, tweeter level and polarity, woofer
wiring) are written into the channels only when they were changed in the wizard, so filters adjusted on the
Crossover page are not overwritten by an unrelated edit."""
from __future__ import annotations

from ..geometry import wizard_design as wd
from .model import DriverInstance

HIGH_KINDS = ("tweeter", "compression")


def _role(lib, driver_id) -> str:
    try:
        return "high" if lib.get(driver_id).kind in HIGH_KINDS else "low"
    except Exception:  # noqa: BLE001 - a driver missing from the library: treat as a woofer
        return "low"


def _is_radiator(lib, driver_id) -> bool:
    try:
        return lib.get(driver_id).kind == "passive"
    except Exception:  # noqa: BLE001
        return False


def wizard_crossover(c, insts, lib) -> dict | None:
    """The crossover a new wizard design starts with (None for a single driver): a Low channel for the woofers
    and, in a 2-way, a High channel, with the wizard's crossover settings."""
    if getattr(c, "elements", None):          # an element-list design: one channel per way
        from ..geometry import wizard_elements as we
        return we.crossover(c, insts)
    two = wd.is_two_way(c)
    woofers = [i for i in insts if _role(lib, i.driver_id) == "low" and not _is_radiator(lib, i.driver_id)]
    tweets = [i for i in insts if _role(lib, i.driver_id) == "high"]
    if not (two or len(woofers) > 1):
        return None
    chans = [] if not woofers else [
             {"name": "Low (woofers)" if len(woofers) > 1 else "Low (woofer)", "role": "low",
              "drivers": [i.id for i in woofers], "wiring": c.woofer_wiring,
              "hp": None, "lp": wd.xo_spec(c, False) if two else None,
              "gain_db": 0.0, "delay_s": 0.0, "polarity": 1}]
    if two:
        chans.append({"name": "High (tweeter)", "role": "high", "drivers": [i.id for i in tweets],
                      "wiring": "parallel", "hp": wd.xo_spec(c, True), "lp": None,
                      "gain_db": float(c.tweeter_level_db), "delay_s": 0.0, "polarity": int(c.tweeter_polarity)})
    return {"enabled": True, "voltage": 2.83, "channels": chans}


def apply_wizard_edit(p, result: dict, lib) -> list[str]:
    """Apply an Edit design result ({"params", "insts", "name", "choice"}) to project p. Returns short notes on
    what changed in the crossover (for the status bar)."""
    if (result.get("choice") or {}).get("elements"):     # an element-list design: matched by element
        from ..geometry import wizard_elements as we
        return we.apply_edit(p, result, lib)
    old_c = wd.choice_from_dict(p.enclosure.wizard_choice) if p.enclosure.wizard_choice else None
    new_c = wd.choice_from_dict(result["choice"])
    p.enclosure.params = result["params"]
    p.enclosure.wizard_choice = result["choice"]
    if result.get("name"):
        p.name = result["name"]
    if result.get("damping"):          # step 4: walls, lining, stuffing
        p.sweep.damping = dict(result["damping"])
    # ---- drivers: reuse the old instances by role, in order
    pools = {"low": [], "high": []}
    for o in p.drivers:
        pools[_role(lib, o.driver_id)].append(o)
    out = []
    for d in result["insts"]:
        ni = DriverInstance(**d)
        pool = pools[_role(lib, ni.driver_id)]
        if pool:
            o = pool.pop(0)
            for f in ("label", "driver_id", "center", "axis", "seal_radius", "thickness", "cut_hole", "hole_depth"):
                setattr(o, f, getattr(ni, f))
            if _role(lib, ni.driver_id) == "high" and (old_c is None or old_c.tweeter_horn != new_c.tweeter_horn):
                o.horn = ni.horn            # the wizard's tweeter waveguide changed (a hand-edited horn stays)
            out.append(o)
        else:
            out.append(ni)
    p.drivers = out
    return _sync_crossover(p, old_c, new_c, lib)


def _sync_crossover(p, old_c, c, lib) -> list[str]:
    notes = []
    xo = p.crossover or {}
    chans = xo.get("channels") or []
    if not chans:
        new = wizard_crossover(c, p.drivers, lib)
        if new:
            p.crossover = new
            notes.append("crossover created")
        return notes
    for ch in chans:
        ch.setdefault("role", "high" if any(_role(lib, i.driver_id) == "high" for i in p.drivers
                                            if i.id in ch.get("drivers", [])) else "low")
    ids = {i.id for i in p.drivers}
    for ch in chans:
        ch["drivers"] = [d for d in ch.get("drivers", []) if d in ids]
    two = wd.is_two_way(c)
    lows = [ch for ch in chans if ch["role"] == "low"]
    highs = [ch for ch in chans if ch["role"] == "high"]
    # a removed tweeter: its channel goes, and the low-pass it needed (the wizard's) with it
    if not any(_role(lib, i.driver_id) == "high" for i in p.drivers) and highs:
        chans = [ch for ch in chans if ch["role"] != "high"]
        highs = []
        old_lp = wd.xo_spec(old_c, False) if old_c is not None else None
        for ch in lows:
            if ch.get("lp") and (old_lp is None or list(ch["lp"]) == list(old_lp)):
                ch["lp"] = None
        notes.append("tweeter channel removed")
    # drivers not in any channel join the channel of their role
    assigned = {d for ch in chans for d in ch.get("drivers", [])}
    for inst in p.drivers:
        if inst.id in assigned or _is_radiator(lib, inst.driver_id):   # radiators: no electrical channel
            continue
        role = _role(lib, inst.driver_id)
        group = highs if role == "high" else lows
        if not group:
            if role == "high":
                ch = {"name": "High (tweeter)", "role": "high", "drivers": [], "wiring": "parallel",
                      "hp": wd.xo_spec(c, True), "lp": None, "gain_db": float(c.tweeter_level_db), "delay_s": 0.0,
                      "polarity": int(c.tweeter_polarity)}
                for lo in lows:
                    lo["lp"] = lo.get("lp") or wd.xo_spec(c, False)
                notes.append("tweeter channel added")
            else:
                ch = {"name": "Low (woofer)", "role": "low", "drivers": [], "wiring": c.woofer_wiring, "hp": None,
                      "lp": wd.xo_spec(c, False) if two else None, "gain_db": 0.0, "delay_s": 0.0, "polarity": 1}
            chans.append(ch)
            group.append(ch)
        group[0]["drivers"].append(inst.id)
    chans = [ch for ch in chans if ch.get("drivers")] or chans[:1]
    # the wizard's crossover settings, where they were changed in the wizard
    if old_c is not None:
        def changed(*names):
            return any(getattr(old_c, n) != getattr(c, n) for n in names)
        if two and changed("xo_freq", "xo_type"):
            for ch in chans:
                if ch["role"] == "low":
                    ch["lp"] = wd.xo_spec(c, False)
                else:
                    ch["hp"] = wd.xo_spec(c, True)
            notes.append(f"crossover moved to {c.xo_freq:.0f} Hz")
        if two and changed("tweeter_level_db", "tweeter_polarity"):
            for ch in chans:
                if ch["role"] == "high":
                    ch["gain_db"], ch["polarity"] = float(c.tweeter_level_db), int(c.tweeter_polarity)
            notes.append("tweeter level / polarity updated")
        if changed("woofer_wiring", "n_woofers"):
            for ch in chans:
                if ch["role"] == "low":
                    ch["wiring"] = c.woofer_wiring
    for ch in chans:   # names follow the woofer count
        if ch["role"] == "low" and ch.get("name", "").startswith("Low ("):
            ch["name"] = "Low (woofers)" if len(ch["drivers"]) > 1 else "Low (woofer)"
    xo["channels"] = chans
    xo["enabled"] = bool(xo.get("enabled", True))
    p.crossover = xo
    return notes
