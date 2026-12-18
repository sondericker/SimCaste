"""Collision check for the solid parts of a design, before meshing.

Every driver brings solid parts into the air: its frame ring and disc in the mounting hole, a real cone's motor, a
phase plug, and on the baffle a horn, slotted cover or front plug. The mesher cuts them all out of the air ball.
When two parts overlap, or nearly touch, the cut leaves slivers (thin wedges of air, faces a fraction of a mm apart)
and netgen stops with "boundary mesh is overlapping", or runs for many minutes and then stops. When a part sits on a
driver's exit, the driver has no air in front of it.

`check` finds these with manifold3d booleans on the parts' facets (overlap volume, shortest distance) and says them plainly. Each
problem is an `Issue`. Small, harmless fixes (moving a driver by a millimeter or two, so a horn stands clear of a
panel edge or another horn) come as `Issue.nudge`, which the mesher applies when it repairs a failed mesh
(`apply_nudges`). Everything is SI (m)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

log = logging.getLogger(__name__)

NEAR = 0.0015          # m: parts closer than this (but not touching) leave a slit netgen can't mesh
OVERLAP_VOL = 1e-9     # m^3 (1 mm^3): below this an overlap is round-off
EDGE_OVERHANG = 0.002  # m: a part standing past a panel edge by more than this is worth saying


@dataclass
class Part:
    owner: int                 # index of the placement it belongs to
    label: str                 # "Tweeter 1's horn"
    kind: str                  # disc | motor | plug | horn | cover | front_plug
    solid: object              # manifold3d.Manifold
    lo: np.ndarray = field(default=None)
    hi: np.ndarray = field(default=None)


@dataclass
class Issue:
    kind: str                  # overlap | near | blocked | edge | overhang | plug_in_horn | seat
    level: str                 # error | warn | ok  (as preflight items; "warn" = the mesher repairs it)
    message: str
    labels: tuple = ()
    nudge: dict = field(default_factory=dict)   # placement index -> move (m, 3-vector) that clears it
    slit: dict = field(default_factory=dict)    # placement index -> width (m) of a thin slit its plug's mesh must fit

    def item(self):
        """As a preflight item (level, text, action)."""
        return (self.level, self.message, "edit_driver")


SEGMENTS = 96             # facets round a revolved part: the chord sag of a 50 mm radius is 0.03 mm


def _bounds(m):
    bb = m.bounding_box()
    return np.array(bb[:3], float), np.array(bb[3:], float)


def _name(kind: str) -> str:
    return {"disc": "frame", "motor": "motor", "plug": "phase plug", "horn": "horn", "cover": "slotted cover",
            "front_plug": "front plug"}.get(kind, kind)


def _disc(pl, z0: float, z1: float, r: float):
    """A cylinder on the placement's axis from z0 to z1 (m along the axis from front_center)."""
    from .cone import manifold_revolve
    return manifold_revolve([(0.0, z0), (r, z0), (r, z1), (0.0, z1)], pl.front_center, pl.axis, SEGMENTS)


def parts(placements, h_min: float = 0.002) -> list[Part]:
    """The solid parts of every placement, as the mesher builds them (occ_builder.build_air_mesh), as manifold3d
    meshes (exact booleans and distances on facets, milliseconds where OpenCASCADE takes seconds)."""
    from .cover import front_parts
    out = []
    for i, pl in enumerate(placements):
        for part, mod in front_parts(pl):
            k = getattr(part, "kind", "") or ""
            kind = "cover" if k == "cover" else "front_plug" if type(part).__name__ == "FrontPlug" else "horn"
            try:
                out.append(Part(i, f"{pl.label}'s {_name(kind)}", kind,
                                mod.manifold_body(part, pl.front_center, pl.axis, SEGMENTS)))
            except Exception as err:  # noqa: BLE001 - a part that can't be built is reported by the mesher
                log.debug("collide: %s %s not built (%s)", pl.label, kind, err)
        if getattr(pl, "cone", None) is not None:
            from .cone import manifold_body as cone_body
            g = pl.cone
            try:
                _shell, motor = cone_body(g, pl.front_center, pl.axis, SEGMENTS, max(h_min, 0.002))
                out.append(Part(i, f"{pl.label}'s {_name('motor')}", "motor", motor))
            except Exception as err:  # noqa: BLE001
                log.debug("collide: %s motor not built (%s)", pl.label, err)
            hr = max(pl.thickness, 1.5 * g.thickness)
            out.append(Part(i, f"{pl.label}'s {_name('disc')}", "disc",
                            _disc(pl, g.z_edge - hr, g.z_edge, float(pl.seal_radius))))
            if getattr(pl, "device", None) is not None:
                from .device import manifold_body as plug_body
                try:
                    out.append(Part(i, f"{pl.label}'s {_name('plug')}", "plug",
                                    plug_body(pl.device, g, pl.front_center, pl.axis, SEGMENTS)))
                except Exception as err:  # noqa: BLE001
                    log.debug("collide: %s plug not built (%s)", pl.label, err)
        else:
            out.append(Part(i, f"{pl.label}'s {_name('disc')}", "disc",
                            _disc(pl, -float(pl.thickness), 0.0, float(pl.seal_radius))))
    for p in out:
        p.lo, p.hi = _bounds(p.solid)
    return out


def _apart(a: Part, b: Part, gap: float) -> bool:
    return bool(np.any(a.lo > b.hi + gap) or np.any(b.lo > a.hi + gap))


_UNITS = "mm"          # display units of the messages (set by check)


def _mm(x: float) -> str:
    """A length in the user's units."""
    if _UNITS == "in":
        v = x / 0.0254
        return f"{v:.3f} in" if v < 1 else f"{v:.1f} in"
    return f"{x * 1000:.1f} mm"


def _cc(v: float) -> str:
    """A volume (m^3) in the user's units."""
    return f"{v / 0.0254 ** 3:.2f} in³" if _UNITS == "in" else f"{v * 1e6:.1f} cm³"


def _push(pa, pb, a: Part, b: Part, dist: float) -> np.ndarray:
    """Move for placement a (in its own panel plane) that takes part a NEAR + a bit away from part b."""
    ca, cb = 0.5 * (a.lo + a.hi), 0.5 * (b.lo + b.hi)
    v = ca - cb
    v = v - np.dot(v, pa.axis) * pa.axis             # stay on the panel
    n = np.linalg.norm(v)
    if n < 1e-9:
        return np.zeros(3)
    return v / n * (NEAR + 0.0005 - dist)


def _same_owner_conflict(a: Part, b: Part) -> bool:
    """Parts of one driver that are meant to touch (the plug through the cone and frame, the motor in the frame)
    don't count; a phase plug reaching into its own horn's or cover's walls does."""
    kinds = {a.kind, b.kind}
    return "plug" in kinds and bool(kinds & {"horn", "cover"})


def check(placements, cabinet=None, h_min: float = 0.002, units: str = "mm") -> list[Issue]:
    """Problems between the solid parts of the design (and the cabinet, an OCC solid with its driver holes cut), most
    serious first, lengths in `units` ("in" or "mm"). Never raises: a check that can't run says nothing."""
    global _UNITS
    _UNITS = "in" if units == "in" else "mm"
    try:
        return _check(placements, cabinet, h_min)
    except Exception as err:  # noqa: BLE001 - the check helps; it must never stop a run
        log.warning("collision check skipped (%s)", err)
        return []


def _check(placements, cabinet, h_min) -> list[Issue]:
    ps = parts(placements, h_min)
    issues: list[Issue] = []
    seen = set()
    clashes: dict = {}
    for x in range(len(ps)):
        for y in range(x + 1, len(ps)):
            a, b = ps[x], ps[y]
            same = a.owner == b.owner
            if same and not _same_owner_conflict(a, b):
                continue
            if _apart(a, b, NEAR):
                continue
            vol = float((a.solid ^ b.solid).volume())
            if same:
                plug, other = (a, b) if a.kind == "plug" else (b, a)
                if vol > OVERLAP_VOL:
                    # into a slotted cover's plate: the parts can't both be there (and it rarely meshes); into a
                    # horn's wall: the plug's edge is buried in the wall, which meshes and is said as a warning
                    cover = other.kind == "cover"
                    issues.append(Issue("plug_in_horn", "error" if cover else "warn",
                                        f"{plug.label} reaches into the walls of its {_name(other.kind)} "
                                        f"({_cc(vol)} overlap): make the plug smaller" +
                                        (" or leave out one of the two." if cover else " or the throat wider."),
                                        (plug.label, other.label)))
                    continue
                dist = float(a.solid.min_gap(b.solid, NEAR))
                if 5e-5 < dist < NEAR:
                    issues.append(Issue("near", "warn",
                                        f"{plug.label} is only {_mm(dist)} from the wall of its {_name(other.kind)}: "
                                        f"the plug is meshed finer to fit that slit (slower); a slightly smaller "
                                        f"plug meshes faster.",
                                        (plug.label, other.label), slit={a.owner: dist}))
                continue
            pa, pb = placements[a.owner], placements[b.owner]
            if vol > OVERLAP_VOL:
                clashes.setdefault((a.label, b.kind), []).append((pb.label, b.label, vol))
                continue
            if a.kind == "disc" and b.kind == "disc":
                continue                           # two frames close together: solid wall between them, no slit
            key = (a.owner, b.owner)
            if key in seen:
                continue
            dist = float(a.solid.min_gap(b.solid, NEAR))
            if 5e-5 < dist < NEAR:                 # (facets of touching parts can sit a hair apart)
                seen.add(key)
                issues.append(Issue("near", "warn",
                                    f"{a.label} and {b.label} are only {_mm(dist)} apart: a slit that thin can't "
                                    f"be meshed; {pa.label} is moved {_mm(NEAR + 0.0005 - dist)} for the mesh.",
                                    (a.label, b.label), {a.owner: _push(pa, pb, a, b, dist)}))
    for (alabel, bkind), hits in clashes.items():
        vol = sum(v for _o, _b, v in hits)
        if len(hits) == 1:
            what = hits[0][1]
        else:
            names = [o for o, _b, _v in hits]
            what = f"the {_name(bkind)}s of {', '.join(names[:-1])} and {names[-1]}"
        issues.append(Issue("overlap", "warn",
                            f"{alabel} runs into {what} ({_cc(vol)} overlap): they are joined into one "
                            f"part for the mesh; move them apart if that is not meant.",
                            (alabel,) + tuple(b for _o, b, _v in hits)))
    issues += _blocked(placements, ps, cabinet)
    if cabinet is not None:
        issues += _edges(placements, ps, cabinet)
    order = {"error": 0, "warn": 1, "ok": 2}
    issues.sort(key=lambda s: order.get(s.level, 3))
    return issues


def _blocked(placements, ps, cabinet) -> list[Issue]:
    """A thin disc just in front of each driver's radiating face: whatever covers it (another driver's part, the
    driver's own horn vanes) leaves the driver without air."""
    out = []
    for i, pl in enumerate(placements):
        r = 0.9 * float(pl.radius)
        t = max(5e-4, min(0.002, 0.1 * r))
        if getattr(pl, "cone", None) is not None:
            continue          # a real cone stands in front of the frame plane; its own exit is the cone surface
        exit_disc = _disc(pl, 1e-4, 1e-4 + t, r)
        full = float(exit_disc.volume())
        away = _off_cabinet(pl, cabinet)
        if away is not None:
            out.append(Issue("off_panel", "error",
                             f"{pl.label} isn't mounted in the cabinet: it sits {_mm(away)} away from it. Put it back "
                             f"on a panel (Design, or the wizard's position fields).", (pl.label,)))
            continue
        buried = _in_cabinet(pl, cabinet, r, t)
        if buried > 0.02:
            out.append(Issue("blocked", "error" if buried > 0.5 else "warn",
                             f"{buried:.0%} of {pl.label}'s front is inside the cabinet's wall (it sits off its panel "
                             f"or too close to an edge or corner): move it onto the panel, further from the edge.",
                             (pl.label,)))
            continue
        lo, hi = _bounds(exit_disc)
        for p in ps:
            if p.owner == i and p.kind in ("disc", "motor", "plug"):
                continue
            if np.any(lo > p.hi) or np.any(p.lo > hi):
                continue
            cov = float((exit_disc ^ p.solid).volume()) / full
            if cov <= 0.02:
                continue
            if p.owner == i and p.kind == "front_plug" and cov <= 0.5:
                continue      # a plug over a dome sits low at its rim by design; only one that shuts it off matters
            if p.owner == i:
                if getattr(p, "kind", "") == "horn":
                    msg = (f"{p.label} covers {cov:.0%} of {pl.label}'s exit (its vanes start at the throat): "
                           f"start the vanes deeper in the horn.")
                else:
                    msg = f"{p.label} covers {cov:.0%} of {pl.label}'s exit: give it a wider opening."
            else:
                msg = (f"{p.label} covers {cov:.0%} of {pl.label}'s exit, so {pl.label} has little or no air in "
                       f"front of it: move the drivers apart or make the part smaller.")
            out.append(Issue("blocked", "error" if cov > 0.5 else "warn", msg, (pl.label, p.label)))
    return out


def _off_cabinet(pl, cabinet):
    """Distance (m) from a driver's frame to the cabinet when it doesn't touch it at all (a driver floating in the
    air), else None. Only with an OCC cabinet; imported meshes and drivers mounted behind a panel aren't tested."""
    if cabinet is None or not hasattr(cabinet, "faces") or getattr(pl, "behind", False):
        return None
    try:
        import netgen.occ as occ
        base = pl.center - 0.5 * pl.thickness * pl.axis
        frame = occ.Cylinder(occ.Pnt(*map(float, base)), occ.Vec(*map(float, pl.axis)), r=float(pl.seal_radius),
                             h=float(pl.thickness))
        if float((frame * cabinet).mass) > 1e-12:
            return None                         # in a wall (OCC's Distance is between surfaces: a frame wholly
        d = float(frame.Distance(cabinet))      # inside a wall would read as apart)
        return d if d > 1e-4 else None
    except Exception as err:  # noqa: BLE001
        log.debug("collide: cabinet distance failed (%s)", err)
        return None


def _in_cabinet(pl, cabinet, r: float, t: float) -> float:
    """Share of a thin disc in front of a driver that lies inside the cabinet (an OCC solid with its holes cut);
    0 when there's no OCC cabinet to test."""
    if cabinet is None or not hasattr(cabinet, "faces"):
        return 0.0
    try:
        import netgen.occ as occ
        disc = occ.Cylinder(occ.Pnt(*map(float, pl.front_center + 1e-4 * pl.axis)), occ.Vec(*map(float, pl.axis)),
                            r=r, h=t)
        return float((disc * cabinet).mass) / float(disc.mass)
    except Exception as err:  # noqa: BLE001
        log.debug("collide: cabinet test failed (%s)", err)
        return 0.0


def _edges(placements, ps, cabinet) -> list[Issue]:
    """Front parts (horns, covers) whose side comes within a hair of a cabinet edge leave a sliver between their
    wall and the panel's side; nudged clear. Larger overhangs are said as a note."""
    out = []
    clo, chi = cabinet_bounds(cabinet)
    for p in ps:
        if p.kind not in ("horn", "cover", "front_plug"):
            continue
        pl = placements[p.owner]
        ax = np.abs(pl.axis)
        move = np.zeros(3)
        over = []
        for k in range(3):
            if ax[k] > 0.5:
                continue                         # along the axis: the part stands out of the panel, as meant
            for side, gap in ((-1, p.lo[k] - clo[k]), (1, chi[k] - p.hi[k])):
                # gap > 0: inside the cabinet's outline; < 0: past the edge
                if abs(gap) < NEAR and abs(gap) > 1e-6:
                    want = NEAR + 0.0005          # clear inside the edge, or ...
                    d_in = want - gap
                    d_out = -want - gap           # ... clearly past it, whichever is the smaller move
                    d = d_in if abs(d_in) <= abs(d_out) else d_out
                    move[k] += -side * d
                elif gap < -EDGE_OVERHANG:
                    over.append(-gap)
        horn = getattr(pl, "horn", None)
        if p.kind == "horn" and getattr(horn, "shaped", False):
            # a horn-shaped shell whose base starts a few mm inside the panel (the wizard seats the driver in the
            # middle of the wall): the panel's face would cut the sloping spline shell at a glancing angle, which
            # crashes netgen. Seated on the face instead (the driver moves with it, still in its hole).
            k = int(np.argmax(ax))
            face = chi[k] if pl.axis[k] > 0 else clo[k]
            sink = (face - float(pl.front_center[k])) * np.sign(pl.axis[k])
            if 1e-4 < sink < 0.01:
                out.append(Issue("seat", "ok",
                                 f"{p.label} is seated on the baffle's face ({pl.label} moved {_mm(sink)} out) so its "
                                 f"shaped shell meets the panel cleanly.", (p.label,),
                                 {p.owner: np.asarray(pl.axis, float) * sink}))
        if np.any(move):
            out.append(Issue("edge", "warn",
                             f"{p.label} comes within a hair of the cabinet's edge (a sliver the mesh can't "
                             f"resolve): {pl.label} is moved {_mm(float(np.linalg.norm(move)))} for the mesh.",
                             (p.label,), {p.owner: move}))
        if over:
            big = max(over) > 0.01
            out.append(Issue("overhang", "warn" if big else "ok",
                             f"{p.label} stands {_mm(max(over))} past the cabinet's edge" +
                             (": it hangs in the air off the box, and is simulated that way (make it smaller or the "
                              "box bigger if that's not meant)." if big else "."), (p.label,)))
    return out


def cabinet_bounds(cabinet):
    """(lo, hi) of the cabinet: an OCC solid, a trimesh, or a (lo, hi) pair."""
    if isinstance(cabinet, tuple) and len(cabinet) == 2:
        return np.asarray(cabinet[0], float), np.asarray(cabinet[1], float)
    if hasattr(cabinet, "bounds") and not callable(getattr(cabinet, "bounds")):
        b = np.asarray(cabinet.bounds, float)
        return b[0], b[1]
    bb = cabinet.bounding_box
    return np.array([bb[0].x, bb[0].y, bb[0].z]), np.array([bb[1].x, bb[1].y, bb[1].z])


def apply_nudges(placements, issues) -> list[str]:
    """Move placements by the issues' nudges (in place); returns what was moved, for the log."""
    total: dict[int, np.ndarray] = {}
    for s in issues:
        for i, v in (s.nudge or {}).items():
            total[i] = total.get(i, np.zeros(3)) + np.asarray(v, float)
    said = []
    for i, v in total.items():
        n = float(np.linalg.norm(v))
        if n <= 0 or n > 0.01:                  # only small moves: anything bigger is the designer's call
            continue
        placements[i].center = placements[i].center + v
        said.append(f"{placements[i].label} moved {_mm(n)}")
    return said


MESH_KINDS = ("overlap", "near", "blocked", "edge", "plug_in_horn", "off_panel")   # what can stop a mesh


def summary(issues, limit: int = 3, mesh_only: bool = False) -> str:
    """The issues as one or two plain sentences (for an error message). mesh_only: only those that can stop the
    mesher (not a horn hanging off the box, say)."""
    msgs = [s.message for s in issues if s.level in ("error", "warn") and (not mesh_only or s.kind in MESH_KINDS)]
    if not msgs:
        return ""
    more = f" (and {len(msgs) - limit} more)" if len(msgs) > limit else ""
    return " ".join(msgs[:limit]) + more


def fine_features(placements, units: str = "mm") -> list[str]:
    """The finest features of the design's parts (thin vanes, narrow slots and gaps, thin shells), finest first: the
    likely reason when netgen fails and no parts clash."""
    global _UNITS
    _UNITS = "in" if units == "in" else "mm"
    out = []
    for pl in placements:
        h = getattr(pl, "horn", None)
        if h is not None:
            cells = int(getattr(h, "cells_w", 1) or 1) * int(getattr(h, "cells_h", 1) or 1)
            if cells > 1 and getattr(h, "vane", 0):
                out.append((float(h.vane), f"{pl.label}'s horn: {cells} cells split by {_mm(h.vane)} vanes"))
            if getattr(h, "shaped", False):
                out.append((float(h.shell), f"{pl.label}'s horn: a {_mm(h.shell)} shell"))
        d = getattr(pl, "device", None)
        if d is not None:
            if getattr(d, "slots", 0):
                out.append((float(d.slot_width), f"{pl.label}'s phase plug: {d.slots} slots {_mm(d.slot_width)} wide"))
            if getattr(d, "gap", 0):
                out.append((float(d.gap), f"{pl.label}'s phase plug: a {_mm(d.gap)} gap over the cone"))
        c = getattr(pl, "cover", None)
        if c is not None and getattr(c, "slot_width", 0):
            out.append((float(c.slot_width), f"{pl.label}'s cover: {_mm(c.slot_width)} slots"))
    out.sort(key=lambda x: x[0])
    return [m for w, m in out if w < 0.004]
