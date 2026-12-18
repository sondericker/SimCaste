"""Preflight: everything that should be true before a (minutes-long) simulation starts.

Each check returns (level, message, fix) with level in ok | warn | error and fix a
short action id the UI can offer as a button ("add_driver", "set_axis", ...).
Errors block the run; warnings are shown but allowed.
"""
from __future__ import annotations

import numpy as np

from ..drivers import DriverLibrary
from .model import Project


def _units(msg: str, units: str) -> str:
    """The engine's device messages give lengths as "N.N mm"; in an inch project say them in inches, and volumes
    given as "N L (M ft³)" cubic feet first."""
    if units != "in":
        return msg
    import re as _re
    msg = _re.sub(r"(\d+(?:\.\d+)?) mm\b", lambda m_: f"{float(m_.group(1)) / 25.4:.3f} in", msg)
    return _re.sub(r"(\d+(?:\.\d+)?) L \((\d+(?:\.\d+)?) ft³\)", r"\2 ft³ (\1 L)", msg)


def listening_axis(p: Project):
    """(ref, forward, up, source) as the simulation will use them."""
    s = p.sweep
    if s.forward:
        return s.ref, s.forward, s.up or [0.0, 1.0, 0.0], "custom"
    if p.drivers:
        # as the simulation takes it (pipeline.observation_for): the drivers' mean direction, from the middle of
        # their fronts
        import numpy as np
        ax = np.mean([np.asarray(d.axis, float) for d in p.drivers], axis=0)
        if np.linalg.norm(ax) < 1e-9:
            ax = np.asarray(p.drivers[0].axis, float)
        src = f"from {p.drivers[0].label}" if len(p.drivers) == 1 else "from the middle of the drivers"
        return None, [float(x) for x in ax / np.linalg.norm(ax)], [0.0, 1.0, 0.0], src
    return None, None, None, "undefined"


def checks(p: Project, lib: DriverLibrary | None = None) -> list[tuple[str, str, str]]:
    lib = lib or DriverLibrary()
    out = []
    enc = p.enclosure
    if enc.kind == "wizard" and not enc.params:
        out.append(("error", "No enclosure yet.", "new_enclosure"))
    elif enc.kind == "mesh":
        out.append(("ok", f"Enclosure: imported mesh {enc.asset} ({enc.units}); solved in 3D over the whole sweep.",
                    ""))
    elif enc.kind in ("step", "stl"):
        out.append(("ok", f"Enclosure: {enc.asset} ({enc.units}).", "orient"))
        if enc.kind == "stl" and enc.voxel_pitch and enc.voxel_pitch < 0.0045:
            out.append(("warn", f"Repair resolution {enc.voxel_pitch * 1000:.0f} mm is very fine: slanted walls become "
                                "tiny steps, so meshing can take many minutes and the run gets much longer. "
                                "6 mm is plenty below about 1 kHz.", "repair"))
    else:
        out.append(("ok", "Enclosure from the design wizard.", ""))
    if not p.drivers:
        out.append(("error", "No drivers placed: click a panel to mount one.", "add_driver"))
    else:
        bad = []
        for d in p.drivers:
            try:
                lib.get(d.driver_id)
            except KeyError:
                bad.append(d.label)
        if bad:
            out.append(("error", f"Unknown driver model for {', '.join(bad)}.", "edit_driver"))
        else:
            out.append(("ok", f"{len(p.drivers)} driver(s) placed.", "add_driver"))
        # overlapping drivers
        for i, a in enumerate(p.drivers):
            for b in p.drivers[i + 1:]:
                try:
                    ra, rb = lib.get(a.driver_id).piston_radius, lib.get(b.driver_id).piston_radius
                except KeyError:
                    continue
                if np.linalg.norm(np.subtract(a.center, b.center)) < 0.9 * (ra + rb):
                    out.append(("error", f"{a.label} and {b.label} overlap.", "edit_driver"))
        if len({d.label for d in p.drivers}) != len(p.drivers):
            out.append(("error", "Two drivers share a label; rename one.", "edit_driver"))
    ref, fwd, up, src = listening_axis(p)
    if fwd is None:
        out.append(("warn", "Listening axis not defined yet (uses the first driver's axis once placed).", "set_axis"))
    else:
        out.append(("ok", f"Listening axis: {src}.", "set_axis"))
    probes = list(p.sweep.probes)
    if enc.kind in ("step", "stl") and not any(pr.get("role") == "port" for pr in probes):
        out.append(("warn", "No port / line-mouth probe: port air speed and port output won't be available "
                            "(optional for sealed boxes).", "add_port_probe"))
    s = p.sweep
    if s.f_min >= s.f_max:
        out.append(("error", "Sweep start must be below its end.", "edit_sweep"))
    if p.drivers:
        try:
            fss = [lib.get(d.driver_id).Fs for d in p.drivers]
            fss = [f for f in fss if f]                  # compression drivers have no Fs
            fs = min(fss) if fss else None
            if fs and s.f_min > 0.6 * fs:
                out.append(("warn", f"The sweep starts at {s.f_min:.0f} Hz, above the bass region of the drivers "
                                    f"(lowest Fs {fs:.0f} Hz).", "edit_sweep"))
        except KeyError:
            pass
    for d in p.drivers:                       # loading devices (phase plugs): do they fit the driver at Xmax?
        if not getattr(d, "device", None):
            continue
        try:
            from ..geometry import cone as conemod
            from ..geometry import device as devmod
            drv = lib.get(d.driver_id)
            dev = devmod.from_record(d.device)
            if dev.mount != "pole" and dev.gap < 3e-4:
                out.append(("error", f"{d.label}: the phase plug's gap over the cone is "
                                     f"{_units(f'{dev.gap * 1000:.1f} mm', p.units)}: the plug touches the cone, "
                                     "which can't move or be meshed. Give it a gap larger than Xmax.", "edit_driver"))
                continue
            if drv.kind == "tweeter":         # a plug in front of the dome: placed by an estimated dome
                from ..geometry import front_plug as fpm
                fp = fpm.for_driver(drv, dev, getattr(d, "seal_radius", None))
                if fp is not None:
                    assumed = "" if drv.Xmax else " (the library has no Xmax for it: 0.5 mm assumed)"
                    for msg in dev.fit(fp.geom, float(drv.Xmax or 0.0005)):
                        msg = msg.replace("the cone", "the dome")
                        out.append(("warn", f"{d.label}: {_units(msg + assumed, p.units)}.", "edit_driver"))
                    out.append(("ok", f"{d.label}: phase plug placed over an estimated dome (the tweeter itself "
                                      "stays a flat piston).", "edit_driver"))
                continue
            shape = drv.cone_shape()
            if shape is None or drv.kind != "woofer":
                out.append(("warn", f"{d.label}: a phase plug needs a cone or dome driver; it is left out.",
                            "edit_driver"))
                continue
            geom = conemod.resolve(shape, drv.Sd)
            try:
                from .pipeline import resolve_drivers
                pls_, _ = resolve_drivers(p, lib)
                geom = next((pl.cone for pl in pls_ if pl.label == d.label and pl.cone is not None), geom)
            except (KeyError, ValueError):
                pass
            if dev.min_gap(geom) < 2e-4:
                out.append(("error", f"{d.label}: the phase plug touches or cuts into the cone at rest, so the cone "
                                     "can't move (and the air between can't be meshed). Make the plug smaller or "
                                     "give it more gap.", "edit_driver"))
                continue
            assumed = "" if drv.Xmax else " (the library has no Xmax for it: 0.5 mm assumed)"
            for msg in dev.fit(geom, float(drv.Xmax or 0.0005)):
                out.append(("warn", f"{d.label}: {_units(msg + assumed, p.units)}.", "edit_driver"))
        except KeyError:
            pass                                  # an unknown driver: said above
        except ValueError as e:
            out.append(("error", f"{d.label}: the phase plug can't be built ({_units(str(e), p.units)}): edit or "
                                 "remove it.", "edit_driver"))
    for d in p.drivers:                       # horns: does the throat match the driver?
        if not getattr(d, "horn", None):
            continue
        try:
            from ..geometry import horn as hornmod
            drv = lib.get(d.driver_id)
            for msg in hornmod.from_record(d.horn).fit(drv.piston_radius):
                out.append(("warn", f"{d.label}: {msg}.", "edit_driver"))
            if getattr(d, "mount", "wall") == "behind":
                out.append(("warn", f"{d.label}: a horn needs the driver in the wall; it is left out.",
                            "edit_driver"))
        except (KeyError, ValueError) as e:
            out.append(("warn", f"{d.label}: the horn can't be used ({e}).", "edit_driver"))
    out += _horn_overlaps(p, lib)
    out += _collisions(p, lib)
    out += _wizard_layout(p, lib)
    for d in p.drivers:                       # slotted covers: chamber over the cone, plate clear of it
        if not getattr(d, "cover", None):
            continue
        try:
            from ..geometry import cover as covmod
            drv = lib.get(d.driver_id)
            c = covmod.from_record(d.cover)
            if getattr(d, "horn", None):
                out.append(("error", f"{d.label}: a driver takes a horn or a slotted cover, not both; remove one.",
                            "edit_driver"))
            if getattr(d, "mount", "wall") == "behind":
                out.append(("warn", f"{d.label}: a slotted cover needs the driver in the wall; it is left out.",
                            "edit_driver"))
            from .pipeline import resolve_drivers
            geom = None
            try:
                pls, _ = resolve_drivers(p, lib)
                geom = next((pl.cone for pl in pls if pl.label == d.label), None)
            except (KeyError, ValueError):
                pass
            for msg in c.fit(drv.piston_radius, covmod.cone_protrusion(geom)):
                out.append(("warn", f"{d.label}: {_units(msg, p.units)}.", "edit_driver"))
        except (KeyError, ValueError) as e:
            out.append(("warn", f"{d.label}: the slotted cover can't be used ({e}).", "edit_driver"))
    if p.drivers:
        out += _cone_items(p, lib)
    n = int(np.ceil(np.log2(s.f_max / s.f_min) * s.points_per_octave)) + 1 if s.f_min < s.f_max else 0
    out.append(("ok", f"{n} frequencies, {s.f_min:g}–{s.f_max:g} Hz.", "edit_sweep"))
    return out


def _cone_items(p: Project, lib) -> list:
    """How each cone driver is modeled (real shape or flat disc, and why), and what to watch for."""
    from .pipeline import cone_choice, resolve_drivers
    out = []
    try:
        placements, drivers = resolve_drivers(p, lib)
    except (KeyError, ValueError):
        return out
    est = []
    for pl, drv in zip(placements, drivers):
        if drv.kind != "woofer":
            continue
        geom, why = cone_choice(p, drv, pl, device=getattr(pl, "device", None) is not None)
        out.append(("ok", f"{pl.label}: {why}.", "edit_sweep"))
        if geom is not None:
            out.append(("ok", f"{pl.label}: the {geom.shape.material} cone breaks up from about "
                              f"{geom.flex_onset():.0f} Hz (modeled: its edge moves less and lags above that).",
                        "edit_driver"))
        if geom is not None and not drv.cone:
            est.append(pl.label)
    if est:
        out.append(("warn", f"Cone shape estimated from Sd for {', '.join(est)}: add the measured cone sizes in "
                            "the driver library for results above about 1 kHz.", "edit_driver"))
    from . import engines
    if engines.has_device(p):
        if engines.settings(p)["device_forced"]:
            what = engines.device_names(p)
            out.append(("ok", f"{what[0].upper() + what[1:]} fitted: above the 3D FEM range the transient solver runs "
                              "(the other engines would not see it).", "edit_sweep"))
        fd = engines.fdtd_plan(p, lib, on=engines.settings(p)["preset"] == "fdtd")
        if fd.get("gap_note"):
            lvl = "warn" if "approximate" in fd["gap_note"] else "ok"
            out.append((lvl, f"Transient solver: {fd['gap_note']}.", "edit_driver"))
    return out


def blocking(items) -> bool:
    return any(l == "error" for l, _, _ in items)


_COLLIDE_CACHE: dict = {}


def _collisions(p, lib) -> list:
    """The solid parts checked against each other and the cabinet (geometry/collide.py): overlaps, slivers too thin
    to mesh, covered driver exits, drivers off their panel. Wizard cabinets only (an imported model needs its file);
    cached by the design, so the checks list can refresh often."""
    import json
    if p.enclosure.kind != "wizard" or not p.enclosure.params or not p.drivers:
        return []
    try:
        key = json.dumps([p.enclosure.params, [d.to_dict() if hasattr(d, "to_dict") else d.__dict__
                                                for d in p.drivers], p.units], sort_keys=True, default=str)
    except (TypeError, ValueError):
        key = None
    if key is not None and key in _COLLIDE_CACHE:
        return list(_COLLIDE_CACHE[key])
    out = []
    try:
        from ..geometry import collide
        from .io import ProjectDocument
        from .pipeline import enclosure_geometry, resolve_drivers
        pls, _drv = resolve_drivers(p, lib)
        doc = ProjectDocument.__new__(ProjectDocument)
        doc.project = p
        kind, solid = enclosure_geometry(doc, pls)
        if kind == "occ":
            out = [it.item() for it in collide.check(pls, solid, units=p.units) if it.level in ("error", "warn")]
    except Exception as err:  # noqa: BLE001 - a check that can't run says nothing
        import logging
        logging.getLogger(__name__).debug("collision check skipped: %s", err)
    if key is not None:
        if len(_COLLIDE_CACHE) > 16:
            _COLLIDE_CACHE.clear()
        _COLLIDE_CACHE[key] = list(out)
    return out


_LAYOUT_CACHE: dict = {}


def _wizard_layout(p, lib) -> list:
    """The wizard's own layout problems (a motor inside another driver's chamber, a line partition through a pod):
    the wizard shows them while designing; they are said again here as warnings, so a design saved with one
    doesn't run without a word. Only while the saved wizard choice still builds this very cabinet (after edits elsewhere it may
    be stale)."""
    import json
    enc = p.enclosure
    if enc.kind != "wizard" or not enc.params or not getattr(enc, "wizard_choice", None):
        return []
    try:
        key = json.dumps([enc.wizard_choice, enc.params], sort_keys=True, default=str)
    except (TypeError, ValueError):
        return []
    if key in _LAYOUT_CACHE:
        return list(_LAYOUT_CACHE[key])
    out = []
    try:
        from ..geometry import wizard_design as wd
        from ..geometry import wizard_elements as we
        c = wd.choice_from_dict(enc.wizard_choice)
        if c.elements:
            params, _insts, info = we.build(c, lib)
            same = json.dumps(params, sort_keys=True, default=str) == json.dumps(enc.params, sort_keys=True,
                                                                                default=str)
            if same:
                # warnings: the wizard's check uses boxes around the parts, so some of these still mesh and
                # run (the exact parts are checked by _collisions)
                out = [("warn", "Design wizard: " + _units(m if m.endswith(".") else m + ".", p.units), "edit_box")
                       for m in info.get("layout_problems", [])]
    except Exception as err:  # noqa: BLE001 - a check that can't run says nothing
        import logging
        logging.getLogger(__name__).debug("wizard layout check skipped: %s", err)
    if len(_LAYOUT_CACHE) > 16:
        _LAYOUT_CACHE.clear()
    _LAYOUT_CACHE[key] = list(out)
    return out


def _horn_overlaps(p, lib) -> list:
    """A horn's body (its mouth and flange) sits on the baffle: when it reaches over another driver it covers that
    driver's cone, which then has no air to push (the transient solver stops). Said plainly, before the run."""
    import numpy as np
    from ..geometry import horn as hornmod
    from ..geometry.wizard_design import seal_radius
    out = []
    for d in p.drivers:
        if not getattr(d, "horn", None) or getattr(d, "mount", "wall") == "behind":
            continue
        try:
            h = hornmod.from_record(d.horn)
        except (KeyError, ValueError, TypeError):
            continue
        c0, ax = np.asarray(d.center, float), np.asarray(d.axis, float)
        ax = ax / (np.linalg.norm(ax) or 1.0)
        ew, eh, _a = hornmod.local_frame(ax, float(getattr(h, "rotation", 0.0) or 0.0))
        for o in p.drivers:
            if o is d:
                continue
            oa = np.asarray(o.axis, float)
            oa = oa / (np.linalg.norm(oa) or 1.0)
            v = np.asarray(o.center, float) - c0
            if float(np.dot(oa, ax)) < 0.9 or abs(float(np.dot(v, ax))) > 0.05:
                continue                                  # not on the same panel
            try:
                r = seal_radius(lib.get(o.driver_id))
            except KeyError:
                continue
            x, y = abs(float(np.dot(v, ew))), abs(float(np.dot(v, eh)))
            if hornmod.is_rect(h):
                X, Y = h.outer
                dx, dy = max(x - X, 0.0), max(y - Y, 0.0)
                hit = dx * dx + dy * dy < r * r
            else:
                hit = np.hypot(x, y) < hornmod.outer_radius(h) + r
            if hit:
                out.append(("error", f"{d.label}'s horn covers {o.label}: the horn's mouth and flange reach over "
                                     f"it on the baffle, so {o.label} would have no air in front of it. Make the "
                                     f"horn smaller or move the drivers further apart.", "edit_driver"))
    return out
