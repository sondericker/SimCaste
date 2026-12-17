"""Cut list for a wizard enclosure: every board a carpenter has to cut, with driver cut-outs, port holes and
openings, grouped into identical parts. Qt-free; used by post/plans.py (the build-plans PDF).

Joinery convention (plain butt joints, the usual flat-pack/DIY layout):
  - the two SIDES are full outside height x full outside depth;
  - TOP and BOTTOM sit between the sides (outside width - 2 t) and run the full outside depth;
  - FRONT (baffle) and BACK sit between the sides and between top and bottom.
Internal panels (partitions, shelves, the para-flex driver panel, a slot port's shelf) are exactly the wizard's
internal boxes, which already fit between those inner faces.

Coordinates are the wizard's (geometry/wizard.py): outer corner at the origin, x = width, y = height,
z = depth with the front baffle at z = D (outer). All lengths in meters.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import wizard

TOL = 5e-4  # 0.5 mm: positions closer than this are "the same"


@dataclass
class Hole:
    u: float          # centre, from the board's left edge (drawing coordinates)
    v: float          # centre, from the board's bottom edge
    d: float          # diameter
    what: str         # "driver cut-out", "port tube"
    note: str = ""


@dataclass
class Cutout:
    u0: float
    v0: float
    u1: float
    v1: float
    what: str


@dataclass
class Board:
    name: str
    lo: np.ndarray          # world box
    hi: np.ndarray
    taxis: int              # thickness axis (0 x, 1 y, 2 z)
    holes: list = field(default_factory=list)
    cutouts: list = field(default_factory=list)
    role: str = "internal"  # side | topbottom | front | back | internal | chamber | cavity
    letter: str = ""
    notes: list = field(default_factory=list)

    @property
    def thickness(self):
        return float(self.hi[self.taxis] - self.lo[self.taxis])

    # in-plane drawing axes: (u axis, v axis, u flipped?, v flipped?)
    #   thickness z (front, back, partitions): seen from the front  -> u = x, v = y
    #   thickness x (sides):                 seen from the right   -> u = z (front on the right), v = y
    #   thickness y (top, bottom, shelves):  seen from above       -> u = x, v = z flipped (front edge at the bottom)
    @property
    def axes(self):
        return {2: (0, 1, False, False), 0: (2, 1, False, False), 1: (0, 2, False, True)}[self.taxis]

    @property
    def size(self):
        ua, va, _, _ = self.axes
        return float(self.hi[ua] - self.lo[ua]), float(self.hi[va] - self.lo[va])

    def to_uv(self, p):
        ua, va, fu, fv = self.axes
        u = (self.hi[ua] - p[ua]) if fu else (p[ua] - self.lo[ua])
        v = (self.hi[va] - p[va]) if fv else (p[va] - self.lo[va])
        return float(u), float(v)

    def contains(self, p, slack=TOL):
        return bool(np.all(p >= self.lo - slack) and np.all(p <= self.hi + slack))

    def key(self):
        """Identity for grouping identical parts (sizes and holes to the nearest 0.5 mm)."""
        r = lambda x: round(x / TOL)  # noqa: E731
        u, v = self.size
        dims = tuple(sorted((r(u), r(v)))) + (r(self.thickness),)
        holes = tuple(sorted((r(h.u), r(h.v), r(h.d)) for h in self.holes))
        cuts = tuple(sorted((r(c.u0), r(c.v0), r(c.u1), r(c.v1)) for c in self.cutouts))
        return dims, holes, cuts


@dataclass
class PortTube:
    inner_d: float
    outer_d: float
    length: float
    board: str        # which part it passes through
    center: tuple | None = None   # middle of its opening on the outside face (world), for the drawings
    axis: tuple | None = None     # outward direction


@dataclass
class CutList:
    boards: list
    groups: list            # [(letter, [boards], qty)] in drawing order
    tubes: list
    outer: tuple
    wall: float
    kind: str
    warnings: list
    removed: float = 0.0    # volume of wall removed by openings (m^3), for the consistency check


def _box(lo, hi):
    return np.array(lo, float), np.array(hi, float)


def _taxis(lo, hi):
    return int(np.argmin(np.asarray(hi) - np.asarray(lo)))


def _internal_boxes(p):
    """(name, lo, hi) of the wizard's internal panels, and rectangular openings (lo, hi) cut through walls."""
    kind = p["type"]
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    fr = wizard.frame(p)
    zf = fr["baffle_z_outer"]
    boxes, openings = [], []
    if kind == "ported" and p["port"].get("shape", "round") == "slot":
        hs = p["port"]["slot_height"]
        L = wizard.describe(p)["port_length"]
        boxes.append(("Slot-port shelf", (t, t + hs, zf - L), (t + w, t + hs + t, zf - t)))
        openings.append(((t, t, zf - t - 0.001), (t + w, t + hs, zf + 0.001)))
    elif kind == "tl":
        lay = wizard._tl_layout(p)
        for i in range(lay["N"]):
            y_hi = lay["chans"][i][0]
            y_lo = y_hi - lay["tp"]
            z0, z1 = (t + lay["gap"], t + d) if i % 2 == 0 else (t, t + d - lay["gap"])
            boxes.append(("Line partition", (t, y_lo, z0), (t + w, y_hi, z1)))
        lo, hi = lay["chans"][-1]
        if lay["mouth_front"]:
            openings.append(((t, lo, d + t - 0.001), (t + w, hi, d + 2 * t + 0.001)))
        else:
            openings.append(((t, lo, -0.001), (t + w, hi, t + 0.001)))
    elif kind == "paraflex":
        G = wizard._pf_geom(p)
        for i, (lo, hi) in enumerate(G["boxes"]):
            boxes.append((f"Para-flex panel {i + 1}", lo, hi))
        (mlo, mhi) = G["mouth"]
        # the simulation leaves a hair (4 mm) of wall around the mouth; a builder cuts it the full inner width
        openings.append(((t, mlo[1] - 0.004, mlo[2]), (t + w, mhi[1] + 0.004, mhi[2])))
    elif kind == "bandpass4":
        bp = p["bandpass"]
        tp = bp.get("panel", t)
        dr = d * bp.get("rear_fraction", 0.4)
        boxes.append(("Bandpass inner panel", (t, t, t + dr), (t + w, t + h, t + dr + tp)))
    return boxes, openings


def _name_internal(board, kind):
    if kind == "paraflex":
        if any(h.what == "driver cut-out" for h in board.holes):
            return "Driver panel"
        return {1: "Shelf", 2: "Partition", 0: "Divider"}[board.taxis]
    return board.name


def _outer_board(boards, axis, W, H, D):
    """The outer wall a port with this outward axis goes through."""
    a = int(np.argmax(np.abs(axis)))
    pos = axis[a] > 0
    if a == 2:
        return next(b for b in boards if b.role == ("front" if pos else "back"))
    if a == 1:
        return next(b for b in boards if b.role == "topbottom" and (b.lo[1] > H / 2) == pos)
    return next(b for b in boards if b.role == "side" and (b.lo[0] > W / 2) == pos)


def build_cutlist(params: dict, drivers: list) -> CutList:
    """drivers: [(DriverInstance or its dict with label/center/axis, Driver)]."""
    p = params
    kind = p["type"]
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    W, H, D = wizard.frame(p)["outer"]
    warnings = []
    boards = [
        Board("Side", *_box((0, 0, 0), (t, H, D)), 0, role="side"),
        Board("Side", *_box((W - t, 0, 0), (W, H, D)), 0, role="side"),
        Board("Bottom", *_box((t, 0, 0), (W - t, t, D)), 1, role="topbottom"),
        Board("Top", *_box((t, H - t, 0), (W - t, H, D)), 1, role="topbottom"),
        Board("Back", *_box((t, t, 0), (W - t, H - t, t)), 2, role="back"),
        Board("Front baffle", *_box((t, t, D - t), (W - t, H - t, D)), 2, role="front"),
    ]
    inner, openings = _internal_boxes(p)
    for name, lo, hi in inner:
        lo, hi = np.array(lo, float), np.array(hi, float)
        boards.append(Board(name, lo, hi, _taxis(lo, hi)))

    # rectangular openings through walls: a full-width opening at an edge shortens the board, others are cut-outs
    removed = 0.0
    for olo, ohi in openings:
        olo, ohi = np.array(olo, float), np.array(ohi, float)
        for b in boards:
            if b.role in ("front", "back") or (b.role == "internal"):
                ilo, ihi = np.maximum(b.lo, olo), np.minimum(b.hi, ohi)
                if np.any(ihi - ilo <= TOL):
                    continue
                ua, va, _, _ = b.axes
                removed += float(np.prod(ihi - ilo))
                full_u = ilo[ua] <= b.lo[ua] + TOL and ihi[ua] >= b.hi[ua] - TOL
                if full_u and ilo[va] <= b.lo[va] + TOL:      # opening along the bottom edge
                    b.lo = b.lo.copy(); b.lo[va] = ihi[va]
                    b.notes.append("Shortened at the bottom: the opening below it is the "
                                   + ("slot port." if kind == "ported" else "mouth."))
                elif full_u and ihi[va] >= b.hi[va] - TOL:    # along the top edge
                    b.hi = b.hi.copy(); b.hi[va] = ilo[va]
                    b.notes.append("Shortened at the top: the opening above it is the mouth.")
                else:
                    u0, v0 = b.to_uv(ilo)
                    u1, v1 = b.to_uv(ihi)
                    b.cutouts.append(Cutout(min(u0, u1), min(v0, v1), max(u0, u1), max(v0, v1), "opening"))

    # driver cut-outs (front-mounted holes; screw holes and a wire hole are deliberately left out)
    for inst, drv in drivers:
        get = (lambda k: inst[k]) if isinstance(inst, dict) else (lambda k: getattr(inst, k))  # noqa: E731
        c = np.array(get("center"), float)
        a = np.abs(np.array(get("axis"), float))
        label = get("label")
        host = [b for b in boards if b.contains(c, slack=0.002) and int(np.argmax(a)) == b.taxis]
        if not host:
            warnings.append(f"Driver '{label}' is not on a flat panel of the box; cut its hole by hand.")
            continue
        b = host[0]
        if drv.cutout_diameter:
            dia, note = drv.cutout_diameter, "from the datasheet"
        else:
            dia = 2 * drv.piston_radius
            note = "datasheet gives no cut-out: this is the cone diameter, check against the real driver"
            warnings.append(f"{drv.manufacturer} {drv.model}: no cut-out diameter in the library; the plan uses the "
                            f"cone diameter ({dia * 1e3:.0f} mm). Measure the driver before cutting.")
        u, v = b.to_uv(c)
        b.holes.append(Hole(u, v, dia, "driver cut-out", f"{label}: {drv.manufacturer} {drv.model} ({note})"))

    # round port tubes through the baffle
    tubes = []
    port = p.get("port") if kind == "ported" else (p.get("bandpass", {}).get("port") if kind == "bandpass4" else None)
    if port and port.get("shape", "round") == "round":
        L = wizard.describe(p)["port_length"]
        r = port["radius"]
        od = 2 * (r + wizard.PORT_TUBE_WALL)
        rear = port.get("face") == "back"
        host = next(b for b in boards if b.role == ("back" if rear else "front"))
        u, v = host.to_uv(np.array([port["x"], port["y"], 0.0 if rear else D]))
        host.holes.append(Hole(u, v, od, "port tube",
                               f"for a tube of {2 * r * 1e3:.0f} mm inside / {od * 1e3:.0f} mm outside diameter"
                               + (" (position seen from the front of the box)" if rear else "")))
        tubes.append(PortTube(2 * r, od, L, host.name, (port["x"], port["y"], 0.0 if rear else D),
                              (0.0, 0.0, -1.0 if rear else 1.0)))

    # general ports (the design wizard's element list): a hole or slot in their panel, a tube or duct behind it
    if p.get("ports"):
        lens = wizard.describe(p)["port_lengths"]
        s = wizard.PORT_TUBE_WALL
        for k, (pt, ln) in enumerate(zip(p["ports"], lens)):
            name = pt.get("name") or f"Port {k + 1}"
            host = _outer_board(boards, pt["axis"], W, H, D)
            c = np.array(pt["center"], float)
            if not np.isfinite(ln):
                warnings.append(f"{name}: no length tunes the box; it is left out of the plan.")
                continue
            if pt.get("shape", "round") == "round":
                r = pt["radius"]
                od = 2 * (r + s)
                u, v = host.to_uv(c)
                host.holes.append(Hole(u, v, od, "port tube",
                                       f"{name}: tube {2 * r * 1e3:.0f} mm inside / {od * 1e3:.0f} mm outside"))
                tubes.append(PortTube(2 * r, od, float(ln), host.name, tuple(c), tuple(pt["axis"])))
            else:
                a, ua, va = wizard._gp_axes(pt)
                hu, hv = wizard._gp_halves(pt)
                lo, hi = c.copy(), c.copy()
                lo[ua], hi[ua] = c[ua] - hu - s, c[ua] + hu + s
                lo[va], hi[va] = c[va] - hv - s, c[va] + hv + s
                u0, v0 = host.to_uv(lo)
                u1, v1 = host.to_uv(hi)
                host.cutouts.append(Cutout(min(u0, u1), min(v0, v1), max(u0, u1), max(v0, v1), "slot port"))
                host.notes.append(f"{name}: slot duct {2 * hu * 1e3:.0f} × {2 * hv * 1e3:.0f} mm inside, "
                                  f"{float(ln) * 1e3:.0f} mm long, walls {s * 1e3:.0f} mm; the cut-out is its "
                                  f"outside size.")

    # midrange chambers: a closed box of five boards behind the midrange; the sixth side is the cabinet panel
    for i, ch in enumerate(p.get("chambers") or []):
        (olo, ohi), (ilo, ihi) = wizard.pod_boxes(ch)
        olo, ohi, ilo, ihi = (np.array(x, float) for x in (olo, ohi, ilo, ihi))
        ax, side = int(ch["open"][0]), int(ch["open"][1])
        u_, v_ = [j for j in range(3) if j != ax]
        lab = ch.get("name") or f"Chamber {i + 1}"
        if len(p.get("chambers")) > 1 and not ch.get("name"):
            lab = f"Midrange chamber {i + 1}"

        def bx(lo_ax, hi_ax, lo_u, hi_u, lo_v, hi_v):
            lo, hi = np.zeros(3), np.zeros(3)
            lo[ax], hi[ax] = lo_ax, hi_ax
            lo[u_], hi[u_] = lo_u, hi_u
            lo[v_], hi[v_] = lo_v, hi_v
            return lo, hi
        back = (olo[ax], ilo[ax]) if side > 0 else (ihi[ax], ohi[ax])     # the closed end, across the whole pod
        run = (ilo[ax], ohi[ax]) if side > 0 else (olo[ax], ihi[ax])      # the four walls, from it to the panel
        names = {0: "side", 1: "top / bottom", 2: "front / back"}
        pod = [Board(f"{lab}: back", *bx(*back, olo[u_], ohi[u_], olo[v_], ohi[v_]), ax, role="chamber"),
               Board(f"{lab}: {names[u_]}", *bx(*run, olo[u_], ilo[u_], olo[v_], ohi[v_]), u_, role="chamber"),
               Board(f"{lab}: {names[u_]}", *bx(*run, ihi[u_], ohi[u_], olo[v_], ohi[v_]), u_, role="chamber"),
               Board(f"{lab}: {names[v_]}", *bx(*run, ilo[u_], ihi[u_], olo[v_], ilo[v_]), v_, role="chamber"),
               Board(f"{lab}: {names[v_]}", *bx(*run, ilo[u_], ihi[u_], ihi[v_], ohi[v_]), v_, role="chamber")]
        vol = float(np.prod(ihi - ilo))
        for b in pod:
            b.notes.append(f"{lab}: glued to the inside of the panel the midrange sits in, airtight; "
                           f"{vol * 1e3:.2f} L ({vol / 0.0283168466:.3f} ft³) inside.")
        boards += pod

    # band-stop cavities (geometry/cavity.py): a closed pod of five boards on a side, a neck through the side wall
    from . import cavity
    for i, c in enumerate(p.get("cavities") or [] if kind in cavity.KINDS else []):
        try:
            L = cavity.layout(p, {**c, "index": i + 1})
        except (ValueError, KeyError) as e:
            warnings.append(f"Cavity {i + 1}: {e}")
            continue
        olo, ohi = np.array(L["outer"][0]), np.array(L["outer"][1])
        ilo, ihi = np.array(L["inner"][0]), np.array(L["inner"][1])
        lab = L["label"]
        if L["side"] == "left":
            far = (olo, np.array([ilo[0], ohi[1], ohi[2]]))
        else:
            far = (np.array([ihi[0], olo[1], olo[2]]), ohi)
        pod = [Board(f"{lab}: outer panel", *_box(*far), 0, role="cavity"),
               Board(f"{lab}: top / bottom", *_box((ilo[0], olo[1], olo[2]), (ihi[0], ilo[1], ohi[2])), 1,
                     role="cavity"),
               Board(f"{lab}: top / bottom", *_box((ilo[0], ihi[1], olo[2]), (ihi[0], ohi[1], ohi[2])), 1,
                     role="cavity"),
               Board(f"{lab}: front / back", *_box((ilo[0], ilo[1], olo[2]), (ihi[0], ihi[1], ilo[2])), 2,
                     role="cavity"),
               Board(f"{lab}: front / back", *_box((ilo[0], ilo[1], ihi[2]), (ihi[0], ihi[1], ohi[2])), 2,
                     role="cavity")]
        for b in pod:
            b.notes.append(f"{lab}: glued on the outside of the {L['side']} side, airtight; "
                           f"{L['volume'] * 1e3:.2f} L ({L['volume'] / 0.0283168466:.3f} ft³) inside, tuned to {L['f']:.0f} Hz.")
        boards += pod
        side = next(b for b in boards if b.role == "side" and (b.lo[0] < 1e-9) == (L["side"] == "left"))
        tube = L["neck_length"] > t + 0.002
        dia = 2 * (L["radius"] + (wizard.PORT_TUBE_WALL if tube else 0.0))
        u, v = side.to_uv(np.array([0.0, L["neck"][1], L["neck"][2]]))
        side.holes.append(Hole(u, v, dia, "cavity neck", f"{lab}: " + (
            f"tube {2 * L['radius'] * 1e3:.0f} mm inside, {L['neck_length'] * 1e3:.0f} mm long (into the pod)"
            if tube else f"plain hole, {2 * L['radius'] * 1e3:.0f} mm")))
        if tube:
            tubes.append(PortTube(2 * L["radius"], dia, L["neck_length"], side.name))

    for b in boards:
        if b.role == "internal":
            b.name = _name_internal(b, kind)
    # group identical boards; order: outer walls first (front, back, sides, top/bottom), then internal
    order = {"front": 0, "back": 1, "side": 2, "topbottom": 3, "internal": 4, "chamber": 5, "cavity": 6}
    groups: list = []
    for b in sorted(boards, key=lambda b: (order[b.role], -b.size[0] * b.size[1])):
        for g in groups:
            if g[0].key() == b.key():
                g.append(b)
                break
        else:
            groups.append([b])
    out = []
    for i, g in enumerate(groups):
        letter = chr(ord("A") + i) if i < 26 else f"A{chr(ord('A') + i - 26)}"
        names = []
        for b in g:
            b.letter = letter
            if b.name not in names:
                names.append(b.name)
        out.append((letter, g, len(g), " / ".join(names)))
    return CutList(boards, out, tubes, (W, H, D), t, kind, warnings, removed)


def wall_volume_check(params: dict, cl: CutList) -> float:
    """Sum of board volumes minus the enclosure's solid volume (should be ~0): used by the tests."""
    W, H, D = cl.outer
    w, h, d = params["inner"]
    walls = W * H * D - w * h * d
    inner = sum(float(np.prod(b.hi - b.lo)) for b in cl.boards if b.role == "internal")
    shells = sum(float(np.prod(b.hi - b.lo)) for b in cl.boards if b.role not in ("internal", "cavity", "chamber"))
    return shells + inner - (walls - cl.removed + inner)
