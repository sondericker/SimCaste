"""The design wizard's element list: drivers, passive radiators and ports, each with a role and a panel.

A wizard design is a list of elements (``Choice.elements``), every one a plain dict:

    {"uid", "role": "woofer" | "mid" | "tweeter" | "radiator" | "port", "driver_id" (not ports), "face",
     "locked" (part of the enclosure type: can't be removed or moved), "horn" / "cover" / "device" (loading
     devices, drivers only), "pos": [u, v] | None (its place on the panel, outer coordinates; None = automatic),
     ports: "shape" "round" | "slot", "diameter", "slot_w", "slot_h", "rot90", "length" (None = tuned),
     radiators: "fb" (its own tuning, None = the box tuning), mids: "chamber" (m^3, None = automatic) and
     "own_chamber" (False: the mid opens into the main box like a woofer; missing = True)}

Woofers, mids and tweeters are the ways of the speaker (1, 2 or 3 way; each way may have any number of drivers of
any model, each with its own loading device). Radiators and ports tune the box. Every midrange gets its own sealed
chamber inside the cabinet, so the woofers' box pressure can't drive its cone.

Sealed, ported and passive-radiator types are one family: a box with whatever ports and radiators the list holds
(the type only picks the starting list). The box grows to hold everything: each panel is big enough for what sits
on it, each pair of opposite panels far enough apart for what reaches inside from both, and the net volume is kept
where the room allows. Line types (transmission line, para-flex, bandpass) keep their own solved geometry with
their driver (and bandpass port) locked; extra mids and tweeters go on any panel, clear of the line's openings.

Designs made before the element list (no ``elements``) still build with wizard_design; from_legacy turns them into
an element list when they are opened in the wizard again. Qt-free, so it can be unit-tested."""
from __future__ import annotations

import copy
import uuid

import numpy as np

from ..drivers.model import Driver
from ..lumped import preview as pv
from . import wizard
from . import wizard_design as wd
from .wizard_design import Choice

ROLES = ("woofer", "mid", "tweeter", "radiator", "port")
WAYS = ("woofer", "mid", "tweeter")
ROLE_NAMES = {"woofer": "Woofer", "mid": "Midrange", "tweeter": "Tweeter", "radiator": "Passive radiator",
              "port": "Port"}
LINE_KINDS = ("tl", "paraflex", "bandpass4")
EXTRA_ROLES_LINE = ("mid", "tweeter")          # what a line design can take on top of its own driver
HF_KINDS = ("tweeter", "compression")
CH_GAP = 0.02                                  # clearance kept between bodies inside the box (m)


def _uid() -> str:
    return "e" + uuid.uuid4().hex[:8]


def new_element(role: str, driver_id: str | None = None, face: str = "front", **kw) -> dict:
    if role not in ROLES:           # build() only places known roles: an unknown one would vanish without a word
        raise ValueError(f"unknown element role {role!r} (one of {', '.join(ROLES)})")
    e = {"uid": _uid(), "role": role, "driver_id": driver_id, "face": face, "locked": False,
         "horn": None, "cover": None, "device": None, "pos": None}
    if role == "port":
        e.update(driver_id=None, shape="round", diameter=0.075, slot_w=0.20, slot_h=0.03, rot90=False, length=None)
    if role == "radiator":
        e["fb"] = None
    if role == "mid":
        e["chamber"] = None
        e["own_chamber"] = True
    e.update(kw)
    return e


def default_role(drv: Driver) -> str:
    if drv.kind in HF_KINDS:
        return "tweeter"
    if drv.kind == "passive":
        return "radiator"
    return "woofer"


def roles_for(drv: Driver) -> tuple:
    """The roles a library driver can take."""
    if drv.kind == "passive":
        return ("radiator",)
    if drv.kind == "compression":
        return ("tweeter", "mid")
    if drv.kind == "tweeter":
        return ("tweeter",)
    return ("woofer", "mid", "tweeter")


def allowed_roles(c: Choice) -> tuple:
    """Roles the user may add to this design."""
    return EXTRA_ROLES_LINE if base_kind(c) in LINE_KINDS else ("woofer", "mid", "tweeter", "radiator", "port")


def base_kind(c: Choice) -> str:
    """The enclosure type picked on the Type step (sealed / ported / passive are one family)."""
    return getattr(c, "template", None) or c.kind


def of_role(c: Choice, role: str) -> list:
    return [e for e in (c.elements or []) if e["role"] == role]


def ways(c: Choice) -> list:
    """The ways of the speaker, low to high (roles with at least one driver)."""
    return [r for r in WAYS if of_role(c, r)]


def labels(c: Choice) -> dict:
    """uid -> "Woofer", "Tweeter 2", "Port 1", ... (or the element's own "name": a driver named in the project)"""
    out = {}
    for r in ROLES:
        els = of_role(c, r)
        name = {"radiator": "Radiator", "mid": "Midrange"}.get(r, ROLE_NAMES[r])
        for k, e in enumerate(els):
            out[e["uid"]] = e.get("name") or (name if len(els) == 1 else f"{name} {k + 1}")
    return out


def _lib():
    from ..drivers import DriverLibrary
    return DriverLibrary()


def _drv(lib, e) -> Driver:
    return lib.get(e["driver_id"])


# ------------------------------------------------------------------ templates and legacy designs
def template(kind: str, drv: Driver, lib=None) -> Choice:
    """The starting design for an enclosure type: its recommended box and the elements it needs at least."""
    lib = lib or _lib()
    c = wd.recommended(kind, drv)
    c.template = kind
    if kind == "bandpass4":                       # the bandpass port must fit in its chamber
        wd.fit_port(c, drv)
    locked = kind in LINE_KINDS
    els = [new_element(default_role(drv) if drv.kind != "passive" else "woofer", drv.id, locked=locked)]
    if kind == "ported":
        els.append(new_element("port", diameter=float(c.port_diameter)))
    if kind == "bandpass4":
        els.append(new_element("port", diameter=float(c.port_diameter), locked=True))
    if kind == "passive":
        pid, n = wd.recommended_radiator(drv, lib, c.volume, c.fb)
        if pid:
            els += [new_element("radiator", pid) for _ in range(max(1, n))]
    c.elements = els
    sync(c, lib)
    if kind == "passive" and pid:
        # the radiators need panel room, so the built box often holds more air than asked: tune for that air
        try:
            _p, _i, info = build(c, lib)
            net = float(info.get("net_volume") or c.volume)
        except Exception:  # noqa: BLE001
            net = c.volume
        c.fb = _reachable_fb(c.fb, net, lib.get(pid), max(1, n))
    return c


def _reachable_fb(fb: float, volume: float, pr, n: int) -> float:
    """A tuning the radiators can reach: when even with no added mass they tune the box below fb (a light pro woofer
    in a small box), the start tunes a little below their own tuning instead, so the design opens without an
    error (the user can still pick another radiator, box or tuning)."""
    from ..lumped.reference import pr_added_mass_for
    try:
        if pr_added_mass_for(fb, volume, pr, n) >= 0:
            return fb
        lo, hi = 1.0, fb                          # the added mass falls as fb rises: bisect its zero
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if pr_added_mass_for(mid, volume, pr, n) >= 0:
                lo = mid
            else:
                hi = mid
        return float(max(10.0, np.floor(0.92 * lo)))
    except Exception:  # noqa: BLE001 - incomplete T/S data: leave the tuning as it was
        return fb


def from_legacy(c: Choice, lib=None) -> Choice:
    """An element list for a design made before there was one (the same drivers, panels, devices, port)."""
    lib = lib or _lib()
    c = copy.deepcopy(c)
    kind = c.kind
    c.template = kind
    els = []
    locked = kind in LINE_KINDS
    multi = wd.supports_multi(kind)
    lay = dict(c.layout or {})
    nw = wd.n_woofers(c) if multi else 1
    for k in range(nw):
        key = f"W{k + 1}"
        els.append(new_element("woofer", c.driver_id, face=wd.face_of(c, key) if multi else "front", locked=locked,
                               horn=copy.deepcopy(c.woofer_horn), cover=copy.deepcopy(c.woofer_cover),
                               device=copy.deepcopy(c.woofer_plug), pos=lay.get(key)))
    if multi and c.tweeter_id:
        for k in range(wd.n_tweeters(c)):
            key = f"T{k + 1}"
            els.append(new_element("tweeter", c.tweeter_id, face=wd.face_of(c, key), pos=lay.get(key),
                                   horn=copy.deepcopy(c.tweeter_horn), cover=copy.deepcopy(c.tweeter_cover),
                                   device=copy.deepcopy(c.tweeter_plug)))
        if nw == 0:
            c.top_hp = float(c.xo_freq)
    if kind == "passive" and c.pr_id:
        for k in range(max(1, int(c.n_pr))):
            els.append(new_element("radiator", c.pr_id, face=wd.face_of(c, f"R{k + 1}")))
    if kind == "ported":
        if c.port_shape == "slot":
            try:
                p, _i, _f = wd.build(c, lib.get(c.driver_id), lib.get(c.tweeter_id) if wd.is_two_way(c) else None)
                sw = float(p["inner"][0]) - 0.01
            except Exception:  # noqa: BLE001
                sw = 0.2
            els.append(new_element("port", shape="slot", slot_w=sw, slot_h=float(c.slot_height),
                                   face=wd.face_of(c, "P")))
        else:
            els.append(new_element("port", diameter=float(c.port_diameter), face=wd.face_of(c, "P"),
                                   pos=lay.get("P")))
    if kind == "bandpass4":
        els.append(new_element("port", diameter=float(c.port_diameter), locked=True))
    c.elements = els
    sync(c, lib)
    return c


def sync(c: Choice, lib=None) -> Choice:
    """Write the element list into the older single-model fields (driver_id, counts, port...) the analytic
    predictions and other parts of the app read."""
    lib = lib or _lib()
    bk = base_kind(c)
    woof, mids, tws = of_role(c, "woofer"), of_role(c, "mid"), of_role(c, "tweeter")
    rads, ports = of_role(c, "radiator"), of_role(c, "port")
    if bk in wd.MULTI_KINDS:
        c.kind = "ported" if ports else ("passive" if rads else "sealed")
    main = (woof or mids or tws or [None])[0]
    if main is not None:
        c.driver_id = main["driver_id"]
    c.n_woofers = len(woof)
    c.tweeter_id = tws[0]["driver_id"] if tws else None
    c.n_tweeters = max(1, len(tws))
    if tws:
        c.tweeter_horn, c.tweeter_cover, c.tweeter_plug = tws[0]["horn"], tws[0]["cover"], tws[0]["device"]
    if woof:
        c.woofer_horn, c.woofer_cover, c.woofer_plug = woof[0]["horn"], woof[0]["cover"], woof[0]["device"]
    c.pr_id = rads[0]["driver_id"] if rads else None
    c.n_pr = max(1, len(rads))
    if ports:
        a = sum(port_area(e) for e in ports)
        c.port_shape = "round"
        c.port_diameter = float(np.sqrt(4 * a / np.pi))
        if bk == "bandpass4":
            c.port_diameter = float(ports[0]["diameter"])
    return c


PR_AREA_MIN = 1.5    # total radiator cone area / total woofer cone area, at least (else the radiators run out of travel)


def radiator_area_ratio(c: Choice, lib=None, extra: list | None = None) -> float | None:
    """Total radiator cone area over the total woofer cone area (None without both). extra: elements about to be
    added (counted too)."""
    lib = lib or _lib()
    els = list(c.elements or []) + list(extra or [])
    try:
        rad = sum(_drv(lib, e).Sd for e in els if e["role"] == "radiator")
        woof = sum(_drv(lib, e).Sd for e in els if e["role"] == "woofer")
    except Exception:  # noqa: BLE001
        return None
    return rad / woof if rad > 0 and woof > 0 else None


def radiator_area_note(ratio: float | None) -> str:
    """One line on whether the radiators have enough cone area for the woofers."""
    if ratio is None:
        return ""
    s = f"Radiator cone area is {ratio:.1f}× the woofers'"
    if ratio < PR_AREA_MIN:
        return s + f": aim for at least {PR_AREA_MIN:.1f}× (a larger or a second radiator), or they run out of travel."
    return s + f" (at least {PR_AREA_MIN:.1f}× keeps their travel in check)."


def port_area(e: dict) -> float:
    if e.get("shape", "round") == "slot":
        return float(e["slot_w"] * e["slot_h"])
    return float(np.pi * (e["diameter"] / 2) ** 2)


# ------------------------------------------------------------------ sizes of the elements
def has_chamber(e: dict) -> bool:
    """A midrange in its own sealed chamber (the default); False: it shares the main box with the woofers."""
    return e.get("role") == "mid" and e.get("own_chamber", True) is not False


def mid_chamber_volume(e: dict, drv: Driver) -> float:
    """A midrange's sealed chamber (m^3): the user's, or one that gives the mid a Qtc of about 0.7."""
    if e.get("chamber"):
        return float(e["chamber"])
    if drv.kind == "compression":
        return 0.0005
    V = None
    if drv.Qts and drv.Vas and drv.Qts < 0.6:
        V = drv.Vas / ((0.7 / drv.Qts) ** 2 - 1)
    if V is None:
        V = (drv.Vas or 0.004) * 0.8
    return float(np.clip(V, 0.0006, 0.015))


def _pod_size(e, drv) -> tuple[float, float]:
    """(side of the square chamber, its depth) for a midrange (air sizes)."""
    V = mid_chamber_volume(e, drv)
    s = max(2 * wd.seal_radius(drv) + 0.01, (V / 1.3) ** (1 / 3))
    depth = max(V / s ** 2, wd._driver_depth(drv) + 0.015)
    return s, depth


def _half(e: dict, lib, horn: bool = True) -> tuple[float, float, bool]:
    """(half size across, half size up, round?) an element takes on its panel (holes, horns, plates, chambers).
    horn=False: what it needs on the wood itself. A horn stands in front of the panel and may reach past its
    edges, so it never makes the box bigger; it only keeps other parts on the panel out of its way."""
    if e["role"] == "port":
        tw = wizard.PORT_TUBE_WALL
        if e.get("shape", "round") == "slot":
            hu, hv = e["slot_w"] / 2 + tw, e["slot_h"] / 2 + tw
            return (hv, hu, False) if e.get("rot90") else (hu, hv, False)
        r = e["diameter"] / 2 + tw
        return r, r, True
    d = _drv(lib, e)
    r = wd._front_room(wd.seal_radius(d), e.get("horn") if horn else None, e.get("cover"))
    if has_chamber(e):
        s, _dp = _pod_size(e, d)
        h = max(r, s / 2 + wizard.POD_WALL)
        return h, h, h <= r + 1e-9
    return r, r, True


def _depth(e: dict, lib, port_len=None, t=0.019) -> float:
    """How far an element reaches into the box from the inside of its panel (m)."""
    if e["role"] == "port":
        return max((port_len or 0.0) - t, 0.0) + 0.02
    d = _drv(lib, e)
    if has_chamber(e):
        return _pod_size(e, d)[1] + wizard.POD_WALL
    return wd._driver_depth(d)


# ------------------------------------------------------------------ panel layout
ORDER = {"tweeter": 0, "mid": 1, "woofer": 2, "radiator": 3, "port": 4}


def _rows(items, arrangement="tweeter_top"):
    """Rows of (element, hu, hv, round) top to bottom on one panel."""
    items = sorted(items, key=lambda it: ORDER[it[0]["role"]])
    roles = [it[0]["role"] for it in items]
    if (arrangement == "mtm" and roles.count("woofer") == 2 and roles.count("tweeter") == 1
            and roles.count("mid") == 0):
        w = [it for it in items if it[0]["role"] == "woofer"]
        t = [it for it in items if it[0]["role"] == "tweeter"]
        rest = [it for it in items if it[0]["role"] not in ("woofer", "tweeter")]
        return [[w[0]], [t[0]], [w[1]]] + [[it] for it in rest]
    rows = []
    has_hf = "tweeter" in roles or "mid" in roles
    for role in ORDER:
        grp = [it for it in items if it[0]["role"] == role]
        if not grp:
            continue
        per = 2 if (len(grp) >= 3 and role in ("woofer", "radiator") and not has_hf) or role == "port" else 1
        if role == "port":
            per = len(grp)
        rows += [grp[i:i + per] for i in range(0, len(grp), per)]
    return rows


def _row_h(row):
    return max(2 * it[2] for it in row)


def _row_w(row):
    return sum(2 * it[1] for it in row) + wd.GAP * (len(row) - 1)


def _spare(it, mount, k):
    """How far an element's front (a horn) may reach past the panel's edge along u (k=0) or v (k=1)."""
    if not mount or it[0]["uid"] not in mount:
        return 0.0
    return max(0.0, it[1 + k] - mount[it[0]["uid"]][k])


def _row_spare_v(row, mount):
    return min(_spare(it, mount, 1) for it in row)


def _stack(items, arrangement, mount=None):
    """(width, height) the elements need on a panel. mount: uid -> (half u, half v) on the wood; what stands in
    front beyond that (a horn) may reach past the edges of the panel, never past another element."""
    rows = _rows(items, arrangement)
    if not rows:
        return 0.0, 0.0
    w = max(_row_w(r) - _spare(r[0], mount, 0) - _spare(r[-1], mount, 0) for r in rows)
    h = sum(_row_h(r) for r in rows) + wd.GAP * (len(rows) - 1)
    h -= _row_spare_v(rows[0], mount) + (_row_spare_v(rows[-1], mount) if len(rows) > 1 else
                                         _row_spare_v(rows[0], mount))
    return w, h


def _share(need, a, b):
    """The part of an overhang `need` taken on the side that may reach out by a (the other by b)."""
    return need * a / (a + b) if a + b > 1e-12 else need / 2


def _default_positions(items, U, V, t, arrangement, mount=None):
    free_lo, free_hi = t + wd.EDGE, V - t - wd.EDGE
    rows = _rows(items, arrangement)
    n = len(rows)
    room = free_hi - free_lo - sum(_row_h(r) for r in rows)
    gap = max(wd.GAP, room / (n + 1)) if n > 1 else 0.0
    left = room - gap * (n - 1)
    if left < 0 and rows:            # horns reach past the top / bottom edge
        y = free_hi + _share(-left, _row_spare_v(rows[0], mount), _row_spare_v(rows[-1], mount))
    else:
        y = free_hi - max(0.0, left / 2)
    pos = {}
    for rw in rows:
        h = _row_h(rw)
        yc = y - h / 2
        if len(rw) == 1:
            pos[rw[0][0]["uid"]] = [U / 2, yc]
        else:
            lo_, hi_ = t + wd.EDGE, U - t - wd.EDGE
            spare = hi_ - lo_ - _row_w(rw)
            if spare < 0:            # horns reach past the side edges
                g = wd.GAP
                x = lo_ - _share(-spare, _spare(rw[0], mount, 0), _spare(rw[-1], mount, 0))
            else:
                g = wd.GAP + spare / (len(rw) + 1)
                x = lo_ + spare / (len(rw) + 1)
            for e, hu, _hv, _r in rw:
                pos[e["uid"]] = [x + hu, yc]
                x += 2 * hu + g
        y -= h + gap
    return pos


def _overlap2d(a, pa, b, pb, gap) -> bool:
    (_ea, hua, hva, ra), (_eb, hub, hvb, rb) = a, b
    dx, dy = abs(pa[0] - pb[0]), abs(pa[1] - pb[1])
    if ra and rb:
        return float(np.hypot(dx, dy)) < hua + hub + gap - 1e-6
    return dx < hua + hub + gap - 1e-6 and dy < hva + hvb + gap - 1e-6


def _panel_problems(items, pos, U, V, t, names, face, obstacles=(), mount=None):
    out = []
    pre = "" if face == "front" else f"{wd.FACE_NAMES[face]} panel: "
    for it in items:
        e, hu, hv, _r = it
        x, y = pos[e["uid"]]
        if mount and e["uid"] in mount:          # a horn may reach past the edge; the driver's hole may not
            hu, hv = mount[e["uid"]]
        nm = names.get(e["uid"], ROLE_NAMES[e["role"]])
        if x - hu < t + wd.EDGE - 1e-6 or x + hu > U - t - wd.EDGE + 1e-6 or \
                y - hv < t + wd.EDGE - 1e-6 or y + hv > V - t - wd.EDGE + 1e-6:
            out.append(f"{pre}{nm} is too close to the edge: keep {wd.EDGE * 1000:.0f} mm of wood inside the walls.")
        for ob_name, ob in obstacles:
            if _overlap2d(it, (x, y), ob[0], ob[1], wd.GAP):
                out.append(f"{pre}{nm} overlaps the {ob_name}.")
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            if _overlap2d(a, pos[a[0]["uid"]], b, pos[b[0]["uid"]], wd.GAP):
                out.append(f"{pre}{names.get(a[0]['uid'])} and {names.get(b[0]['uid'])} overlap or are closer than "
                           f"{wd.GAP * 1000:.0f} mm.")
    return out


def _face_geom(face, inner, t):
    """(axis index, outward sign, u index, v index) of a panel."""
    iu, iv = wd.FACE_AXES[face]
    ax = [i for i in range(3) if i not in (iu, iv)][0]
    sgn = 1.0 if face in ("front", "right", "top") else -1.0
    return ax, sgn, iu, iv


def _world(face, u, v, inner, t):
    """Point on the panel's mid-plane for outer panel coordinates (u, v), and the outward axis."""
    w, h, d = inner
    _U, _V, to3d, axis = wd._face_frame(face, w, h, d, t)
    return np.array(to3d(u, v), float), np.array(axis, float)


def _inner_plane(face, inner, t):
    ax, sgn, _u, _v = _face_geom(face, inner, t)
    return ax, sgn, (t + inner[ax]) if sgn > 0 else t


def _body(e, pos_uv, inner, t, lib, port_len=None):
    """Axis-aligned box an element fills inside the cabinet (driver magnet, midrange chamber, port tube)."""
    face = e["face"]
    ax, sgn, iu, iv = _face_geom(face, inner, t)
    _ax, _s, plane = _inner_plane(face, inner, t)
    c, _a = _world(face, pos_uv[0], pos_uv[1], inner, t)
    if e["role"] == "port":
        hu, hv, _r = _half(e, lib)
        hu_, hv_ = hu, hv
    elif has_chamber(e):
        s, _dp = _pod_size(e, _drv(lib, e))
        hu_ = hv_ = s / 2 + wizard.POD_WALL
    else:
        # the frame ring the mesher seals the hole with (piston + 15 mm unless set), plus 2 mm: a cut that grazes an
        # inner panel by a fraction of a mm leaves a sliver netgen can't mesh (it can even crash)
        d = _drv(lib, e)
        hu_ = hv_ = max(wd.seal_radius(d), d.piston_radius + 0.015) + 0.002
    dep = _depth(e, lib, port_len, t)
    lo, hi = np.zeros(3), np.zeros(3)
    lo[iu], hi[iu] = c[iu] - hu_, c[iu] + hu_
    lo[iv], hi[iv] = c[iv] - hv_, c[iv] + hv_
    lo[ax], hi[ax] = (plane - dep, plane) if sgn > 0 else (plane, plane + dep)
    return lo, hi


def _boxes_overlap(a, b, gap=0.0):
    return all(a[0][i] < b[1][i] - gap and b[0][i] < a[1][i] - gap for i in range(3))


# ------------------------------------------------------------------ build
def build(c: Choice, lib=None) -> tuple[dict, list, dict]:
    """(wizard params, [driver instance dicts], info) for an element-list design."""
    lib = lib or _lib()
    sync(c, lib)
    if base_kind(c) in LINE_KINDS:
        return _build_line(c, lib)
    return _build_box(c, lib)


def _ratios(c):
    return (np.array(c.proportions, float) if isinstance(c.proportions, (list, tuple))
            else np.array(wd.PROPORTIONS.get(c.proportions, (0.618, 1.0, 0.618)), float))


def _port_params(e, face, uv, inner, t):
    c3, axis = _world(face, uv[0], uv[1], inner, t)
    c3 = c3 + axis * t / 2                       # the opening on the OUTER face
    _ax, _s, iu, iv = _face_geom(face, inner, t)
    pt = {"name": None, "shape": e.get("shape", "round"), "center": [float(x) for x in c3],
          "axis": [float(x) for x in axis], "length": e.get("length")}
    if pt["shape"] == "slot":
        pt.update(width=float(e["slot_w"]), height=float(e["slot_h"]), u_axis=int(iv if e.get("rot90") else iu))
    else:
        pt["radius"] = float(e["diameter"] / 2)
    return pt


def _chamber(e, face, uv, inner, t, lib, name):
    s, dep = _pod_size(e, _drv(lib, e))
    ax, sgn, iu, iv = _face_geom(face, inner, t)
    _a, _s, plane = _inner_plane(face, inner, t)
    c3, _x = _world(face, uv[0], uv[1], inner, t)
    lo, hi = np.zeros(3), np.zeros(3)
    lo[iu], hi[iu] = c3[iu] - s / 2, c3[iu] + s / 2
    lo[iv], hi[iv] = c3[iv] - s / 2, c3[iv] + s / 2
    lo[ax], hi[ax] = (plane - dep, plane) if sgn > 0 else (plane, plane + dep)
    return {"name": f"{name} chamber", "lo": [float(x) for x in lo], "hi": [float(x) for x in hi],
            "open": [int(ax), int(sgn)]}


def _assemble(c, lib, inner, t, positions, ptype="sealed", base=None):
    """Params with the elements' ports and chambers for a box of inner size, and the driver instances."""
    names = labels(c)
    p = dict(base) if base else {"type": ptype, "inner": [float(x) for x in inner], "wall": t}
    ports = [e for e in c.elements if e["role"] == "port" and not (base_kind(c) == "bandpass4" and e.get("locked"))]
    if ports:
        p["ports"] = []
        for e in ports:
            pt = _port_params(e, e["face"], positions[e["uid"]], inner, t)
            pt["name"] = names[e["uid"]]
            p["ports"].append(pt)
        p["ports_fb"] = float(c.fb)
    else:
        p.pop("ports", None)
        p.pop("ports_fb", None)
    ch = [_chamber(e, e["face"], positions[e["uid"]], inner, t, lib, names[e["uid"]])
          for e in c.elements if has_chamber(e) and e["uid"] in positions]
    if ch:
        p["chambers"] = ch
    else:
        p.pop("chambers", None)
    return p


def adopt_positions(c: Choice, drivers, lib=None, tol: float = 0.005, ref: Choice | None = None) -> list:
    """Drivers moved outside the wizard (Properties X / Y / Z, the 3D view): their element takes the panel and the
    spot the project has, so the next Edit design keeps the move instead of laying them out again. drivers: the
    project's driver instances (matched by id = element uid). Only a driver more than tol from where the wizard
    puts it, firing square to a panel, is adopted. ref: the design as the wizard last built it (default c), so a
    horn or plug added outside the wizard, which moves the wizard's layout, isn't taken for a move. Returns the
    labels adopted."""
    lib = lib or _lib()
    try:
        _p, insts, _i = build(copy.deepcopy(ref if ref is not None else c), lib)
    except Exception:  # noqa: BLE001 - a design the wizard can't build: nothing to compare with
        return []
    built = {i["id"]: i for i in insts}
    out = []
    for d in drivers:
        e = next((x for x in c.elements if x.get("uid") == d.id), None)
        b = built.get(d.id)
        if e is None or b is None:
            continue
        if float(np.dot(b["axis"], wd._face_frame(e["face"], 1, 1, 1, 0)[3])) < 0.999:
            continue                 # placed by the enclosure itself (a para-flex woofer on its line), not a panel
        ax = np.asarray(d.axis, float)
        ax = ax / (np.linalg.norm(ax) or 1.0)
        cen = np.asarray(d.center, float)
        if float(np.dot(ax, b["axis"])) > 0.999 and np.linalg.norm(cen - np.asarray(b["center"], float)) <= tol:
            continue                 # where the wizard puts it
        face = next((f for f in wd.FACES if float(np.dot(ax, wd._face_frame(f, 1, 1, 1, 0)[3])) > 0.999), None)
        if face is None:
            continue
        iu, iv = wd.FACE_AXES[face]
        e["face"], e["pos"] = face, [float(cen[iu]), float(cen[iv])]
        out.append(d.label)
    return out


def _instances(c, lib, inner, t, positions, net_volume):
    names = labels(c)
    rads = of_role(c, "radiator")
    out = []
    for e in (c.elements or []):
        if e["role"] == "port" or e["uid"] not in positions:
            continue
        c3, axis = _world(e["face"], positions[e["uid"]][0], positions[e["uid"]][1], inner, t)
        inst = {"label": names[e["uid"]], "driver_id": e["driver_id"], "center": [float(x) for x in c3],
                "axis": [float(x) for x in axis], "id": e["uid"]}
        for k in ("horn", "cover", "device"):
            if e.get(k):
                inst[k] = copy.deepcopy(e[k])
        if e["role"] == "radiator":
            inst["added_mass"] = float(max(radiator_mass(c, e, lib, net_volume), 0.0))
        out.append(inst)
    del rads
    return out


def radiator_mass(c: Choice, e: dict, lib, net_volume: float | None = None) -> float:
    """Add-on mass (kg) for one radiator at its own tuning (or the box's), all radiators sharing the box."""
    from ..lumped.reference import pr_added_mass_for
    pr = _drv(lib, e)
    n = max(1, len(of_role(c, "radiator")))
    return float(pr_added_mass_for(float(e.get("fb") or c.fb), float(net_volume or c.volume), pr, n))


def _build_box(c, lib):
    t = c.wall
    names = labels(c)
    els = [e for e in c.elements if e["role"] in ROLES]
    if not els:
        raise ValueError("the design has no drivers")
    items = {e["uid"]: (e,) + _half(e, lib) for e in els}
    mount = {e["uid"]: _half(e, lib, horn=False)[:2] for e in els}
    by_face = {}
    for e in els:
        by_face.setdefault(e["face"], []).append(items[e["uid"]])
    mins = [0.06, 0.06, 0.06]
    for face, its in by_face.items():
        iu, iv = wd.FACE_AXES[face]
        sw, sh = _stack(its, c.arrangement, mount)
        mins[iu] = max(mins[iu], sw + 2 * wd.EDGE)
        mins[iv] = max(mins[iv], sh + 2 * wd.EDGE)
    ratios = _ratios(c)
    if c.fixed_dims and isinstance(c.proportions, (list, tuple)) and len(c.proportions) == 3:
        inner = [float(x) for x in c.proportions]      # the sizes the user set, exactly (they only grow to fit)
    else:
        s = (max(c.volume, 1e-4) * 1.05 / ratios.prod()) ** (1 / 3)
        inner = list(ratios * s)
    port_len = {e["uid"]: None for e in els if e["role"] == "port"}
    floor = [0.0, 0.0, 0.0]       # sizes a port needed to fit: the volume match never goes back below them

    def depth_mins():
        m = [max(a, b) for a, b in zip(mins, floor)]
        for pair, ix in ((("front", "back"), 2), (("left", "right"), 0), (("top", "bottom"), 1)):
            dep = sum(max((_depth(e, lib, port_len.get(e["uid"]), t) for e, *_ in by_face.get(f, [])), default=0.0)
                      for f in pair)
            if dep > 0:
                m[ix] = max(m[ix], dep + CH_GAP)
        return m

    positions = {}
    p = info = None
    for _ in range(80):
        cur_mins = depth_mins()
        changed = False
        for i in range(3):
            if inner[i] < cur_mins[i] - 1e-9:
                inner[i], changed = cur_mins[i], True
        positions = {}
        for face, its in by_face.items():
            U, V, _f, _a = wd._face_frame(face, *inner, t)
            pos = _default_positions(its, U, V, t, c.arrangement, mount)
            for e, *_r in its:
                if e.get("pos") is not None:
                    pos[e["uid"]] = [float(e["pos"][0]), float(e["pos"][1])]
            positions.update(pos)
        p = _assemble(c, lib, inner, t, positions)
        info = wizard.describe(p)
        for e, ln in zip([e for e in els if e["role"] == "port"], info.get("port_lengths", [])):
            port_len[e["uid"]] = ln if np.isfinite(ln) else None
        # a port that doesn't fit: the box grows along it (the tuned length gets shorter as the box grows), and
        # that size becomes a floor, so matching the volume can't shrink it back (it would only flip-flop)
        for e, ok in zip([e for e in els if e["role"] == "port"], info.get("ports_fit", [])):
            if not ok:
                ax = _face_geom(e["face"], inner, t)[0]
                if np.isfinite(port_len[e["uid"]] or np.inf):
                    need = (port_len[e["uid"]] - t) + max(min(_half(e, lib)[:2]), 0.02) + 0.002
                    grow = max(inner[ax] + 0.5 * (need - inner[ax]), inner[ax] * 1.02)
                    floor[ax] = max(floor[ax], grow)
                    inner[ax] = max(inner[ax], floor[ax])
                else:                       # the tube alone would fill the box: grow it all round
                    inner = [x * 1.08 for x in inner]
                    floor = [max(f, x) for f, x in zip(floor, inner)]
                changed = True
        net = info["net_volume"]
        if not changed and not c.fixed_dims:
            if net <= 0:
                inner[2] *= 1.5
                changed = True
            elif abs(net / max(c.volume, 1e-6) - 1) > 0.002:
                k = c.volume / net
                cur_mins = depth_mins()
                # keep the proportions: scale all three, never below what the elements need
                new = [max(x * k ** (1 / 3), m) for x, m in zip(inner, cur_mins)]
                if k < 1 and all(abs(a - b) < 1e-6 for a, b in zip(new, inner)):
                    pass
                elif any(abs(a - b) > 1e-6 for a, b in zip(new, inner)):
                    inner, changed = new, True
        if not changed:
            break
    # parts placed automatically that run into something reaching in from another panel: find them a clear spot
    moved = False
    for e in sorted(els, key=lambda x: ORDER[x["role"]]):
        if e.get("pos") is not None:
            continue
        mine = _body(e, positions[e["uid"]], inner, t, lib, port_len.get(e["uid"]))
        others = [_body(o, positions[o["uid"]], inner, t, lib, port_len.get(o["uid"]))
                  for o in els if o["face"] != e["face"]]
        if not any(_boxes_overlap(mine, b) for b in others):
            continue
        U, V, _f, _a = wd._face_frame(e["face"], *inner, t)
        placed = [(names[o["uid"]], (items[o["uid"]], positions[o["uid"]])) for o in els
                  if o["face"] == e["face"] and o is not e]

        def clash(uv, e=e, others=others):
            b = _body(e, uv, inner, t, lib, port_len.get(e["uid"]))
            return any(_boxes_overlap(b, o) for o in others)
        uv = _free_spot(items[e["uid"]], placed, U, V, t, clash, mount)
        if not clash(uv):
            positions[e["uid"]] = uv
            moved = True
    if moved:
        p = _assemble(c, lib, inner, t, positions)
        info = wizard.describe(p)
    w, h, d = inner
    probs = []
    for face, its in by_face.items():
        U, V, _f, _a = wd._face_frame(face, w, h, d, t)
        probs += _panel_problems(its, positions, U, V, t, names, face, mount=mount)
    # bodies inside the box must not run into each other (magnets, chambers, port tubes on different panels)
    bodies = [(e, _body(e, positions[e["uid"]], inner, t, lib, port_len.get(e["uid"]))) for e in els]
    for i in range(len(bodies)):
        for j in range(i + 1, len(bodies)):
            (ea, ba), (eb, bb) = bodies[i], bodies[j]
            if ea["face"] == eb["face"]:
                continue
            if _boxes_overlap(ba, bb):
                probs.append(f"Inside the box, {names[ea['uid']]} runs into {names[eb['uid']]}: move one of them "
                             "or make the box bigger.")
    info = dict(info)
    insts = _instances(c, lib, inner, t, positions, info["net_volume"])
    m = depth_mins()
    info["min_inner"] = [float(x) for x in m]
    info["driver_fits"] = all(inner[i] >= m[i] - 1e-6 for i in range(3))
    info["layout_problems"] = probs
    info["positions"] = {k: [float(v[0]), float(v[1])] for k, v in positions.items()}
    info["port_uids"] = [e["uid"] for e in els if e["role"] == "port"]
    p["inner"] = [float(x) for x in inner]
    return p, insts, _clean(info)


def _vol(m3: float) -> str:
    """A volume in both units for messages (they don't know the display units): '28.3 L (1.00 ft³)'."""
    return f"{m3 * 1e3:.2f} L ({m3 / 0.0283168466:.3f} ft³)" if m3 < 1e-3 else f"{m3 * 1e3:.1f} L ({m3 / 0.0283168466:.2f} ft³)"


def _clean(info):
    return {k: (float(v) if isinstance(v, (np.floating, float)) else v) for k, v in info.items()}


def _line_choice(c, lib):
    """The legacy choice the line geometry is solved from (its locked driver, the bandpass port)."""
    lc = copy.deepcopy(c)
    lc.elements = []
    lc.kind = base_kind(c)
    main = [e for e in c.elements if e.get("locked") and e["role"] != "port"]
    if main:
        lc.driver_id = main[0]["driver_id"]
    lc.n_woofers = 1
    lc.tweeter_id = None
    port = [e for e in c.elements if e["role"] == "port" and e.get("locked")]
    if port:
        lc.port_diameter = float(port[0]["diameter"])
        lc.port_shape = "round"
    return lc, (main[0] if main else None)


def _build_line(c, lib):
    t = c.wall
    names = labels(c)
    lc, main = _line_choice(c, lib)
    drv = lib.get(lc.driver_id)
    p, insts, info = wd.build(lc, drv)
    if main is not None and insts:
        insts[0]["id"] = main["uid"]
        insts[0]["label"] = names[main["uid"]]
        for k in ("horn", "cover", "device"):
            if main.get(k):
                insts[0][k] = copy.deepcopy(main[k])
            else:
                insts[0].pop(k, None)
    inner = list(p["inner"])
    extras = [e for e in c.elements if not e.get("locked")]
    obstacles = {}                               # face -> [(name, ((e, hu, hv, round), (u, v)))]
    for op in wizard.openings(p):
        n = np.asarray(op["normal"], float)
        ax = int(np.argmax(np.abs(n)))
        face = {(2, 1): "front", (2, -1): "back", (0, 1): "right", (0, -1): "left", (1, 1): "top",
                (1, -1): "bottom"}[(ax, 1 if n[ax] > 0 else -1)]
        iu, iv = wd.FACE_AXES[face]
        cc = np.asarray(op["center"], float)
        if op["kind"] == "disc":
            it = ({"uid": "_o"}, op["radius"], op["radius"], True)
        else:
            hu, hv = op["half"]
            axes = op.get("axes", (iu, iv))
            if axes[0] != iu:
                hu, hv = hv, hu
            it = ({"uid": "_o"}, hu, hv, False)
        obstacles.setdefault(face, []).append((op["name"].lower(), (it, (cc[iu], cc[iv]))))
    for ins in insts[:1]:
        a = np.asarray(ins["axis"], float)
        ax = int(np.argmax(np.abs(a)))
        cc = np.asarray(ins["center"], float)
        for face in wd.FACES:
            fa, sgn, iu, iv = _face_geom(face, inner, t)
            on = fa == ax and np.sign(a[ax]) == sgn and abs(cc[ax] - (_inner_plane(face, inner, t)[2] + sgn * t / 2)) < t
            if on:
                r = wd._front_room(wd.seal_radius(drv), ins.get("horn"), ins.get("cover"))
                obstacles.setdefault(face, []).append(("main driver", (({"uid": "_m"}, r, r, True), (cc[iu], cc[iv]))))
    positions, probs = {}, []
    by_face = {}
    mount = {e["uid"]: _half(e, lib, horn=False)[:2] for e in extras}
    for e in extras:
        by_face.setdefault(e["face"], []).append((e,) + _half(e, lib))
    boxes = wizard.internal_boxes(p)
    for face, its in by_face.items():
        U, V, _f, _a = wd._face_frame(face, *inner, t)
        placed = list(obstacles.get(face, []))
        for it in sorted(its, key=lambda x: ORDER[x[0]["role"]]):
            e, hu, hv, _r = it
            if e.get("pos") is not None:
                uv = [float(e["pos"][0]), float(e["pos"][1])]
            else:
                def clash(uv, e=e):
                    b = _body(e, uv, inner, t, lib)
                    return any(_boxes_overlap(b, (blo, bhi)) for blo, bhi in boxes)
                uv = _free_spot(it, placed, U, V, t, clash, mount)
            positions[e["uid"]] = uv
            placed.append((names[e["uid"]], (it, uv)))
        probs += _panel_problems(its, positions, U, V, t, names, face, obstacles.get(face, []), mount)
    for e in extras:
        b = _body(e, positions[e["uid"]], inner, t, lib)
        if any(_boxes_overlap(b, (blo, bhi)) for blo, bhi in boxes):
            probs.append(f"Inside the box, {names[e['uid']]} runs into the enclosure's inner panels: drag it to "
                         "another spot or another panel.")
    if extras:
        ch = [_chamber(e, e["face"], positions[e["uid"]], inner, t, lib, names[e["uid"]])
              for e in extras if has_chamber(e)]
        if ch:
            p["chambers"] = ch
        insts = insts + _instances(c, lib, inner, t, positions, info.get("net_volume", c.volume))
        info = dict(wizard.describe(p), **{k: v for k, v in info.items() if k not in wizard.describe(p)})
    info["layout_problems"] = list(info.get("layout_problems", [])) + probs
    info["positions"] = {k: [float(v[0]), float(v[1])] for k, v in positions.items()}
    info["port_uids"] = []
    return p, insts, _clean(info)


def _free_spot(it, placed, U, V, t, clash=None, mount=None):
    """A place for an element on a panel clear of what is already there (and, with clash, of the enclosure's inner
    panels): from the top down, center out. A spot clear on the panel but not inside is the fallback."""
    e, hu, hv, _r = it
    if mount and e["uid"] in mount:              # its edges: the wood it needs (a horn may reach past the panel)
        hu, hv = mount[e["uid"]]
    fallback = None
    xs = [U / 2] + [U / 2 + s * k * 0.01 for k in range(1, int(U / 0.01)) for s in (-1, 1)]
    y = V - t - wd.EDGE - hv
    while y - hv >= t + wd.EDGE - 1e-9:
        for x in xs:
            if x - hu < t + wd.EDGE or x + hu > U - t - wd.EDGE:
                continue
            if not any(_overlap2d(it, (x, y), ob[0], ob[1], wd.GAP) for _n, ob in placed):
                if clash is None or not clash([x, y]):
                    return [float(x), float(y)]
                fallback = fallback or [float(x), float(y)]
        y -= 0.005
    return fallback or [U / 2, V - t - wd.EDGE - hv]


def outer_dims(c: Choice, lib=None) -> tuple[float, float, float]:
    p, _i, _f = build(c, lib)
    return tuple(float(x) for x in wizard.frame(p)["outer"])


def keep_box(c: Choice, old_id: str, lib=None) -> bool:
    """Another woofer model in a box the user already has: the box stays (its sides, tunings and line sizes) and
    only grows where the new driver doesn't fit. Sealed / ported / passive: the sides the box had with the old
    woofer are held (they only grow to hold the new one). Lines keep their cross-section (the ratio to Sd is
    rescaled). False when the box can't take the new driver (the caller then uses the recommendation)."""
    lib = lib or _lib()
    woof = of_role(c, "woofer")
    if not woof or not old_id or old_id == woof[0]["driver_id"]:
        return False
    try:
        old, new = lib.get(old_id), lib.get(woof[0]["driver_id"])
    except KeyError:
        return False
    bk = base_kind(c)
    before = copy.deepcopy(c)
    was = copy.deepcopy(c)                 # the box as it was, with the old woofer
    for e in of_role(was, "woofer"):
        e["driver_id"] = old_id
    sync(was, lib)
    try:
        p_old, _i, info_old = build(was, lib)
    except Exception:  # noqa: BLE001
        return False
    if old.Sd > 0 and new.Sd > 0:
        c.line_area_ratio = float(c.line_area_ratio) * old.Sd / new.Sd
    if bk in wd.MULTI_KINDS:
        c.proportions, c.prop_preset, c.fixed_dims = [float(x) for x in p_old["inner"]], None, True
    try:
        _p, _i, info = build(copy.deepcopy(c), lib)
    except Exception:  # noqa: BLE001
        if bk == "paraflex" and c.fixed_dims:          # the set size can't hold it: the tunings size the box
            c.fixed_dims, c.pf_free_dims = False, []
            try:
                _p, _i, info = build(copy.deepcopy(c), lib)
            except Exception:  # noqa: BLE001
                c.__dict__.update(before.__dict__)
                return False
        else:
            c.__dict__.update(before.__dict__)
            return False
    if bk in wd.MULTI_KINDS and info.get("net_volume"):
        c.volume = float(info["net_volume"])
    return True


def min_outer(c: Choice, lib=None) -> tuple[float, float, float]:
    """The smallest outside size that still holds every element."""
    _p, _i, info = build(c, lib)
    return tuple(float(x) + 2 * c.wall for x in info.get("min_inner", [0.06] * 3))


def set_outer_dims(c: Choice, outer, lib=None) -> None:
    """Make the box `outer` (W, H, D) outside, never smaller than the elements need; the volume follows."""
    lib = lib or _lib()
    t = c.wall
    mins = min_outer(c, lib)
    outer = [max(float(x), m) for x, m in zip(outer, mins)]
    inner = [x - 2 * t for x in outer]
    c.proportions = list(inner)
    c.fixed_dims = True
    p, _i, _f = build(c, lib)
    p["inner"] = list(inner)
    info = wizard.describe(p)
    # a smaller box needs longer tuned ports: if one no longer fits, its own axis stops growing smaller
    for _ in range(40):
        bad = [i for i, ok in enumerate(info.get("ports_fit") or []) if not ok]
        if not bad:
            break
        for i in bad:
            ax = wizard._gp_axes(p["ports"][i])[0]
            p["inner"][ax] *= 1.03
        info = wizard.describe(p)
    inner = [float(x) for x in p["inner"]]
    c.proportions = list(inner)
    c.volume = float(max(info["net_volume"], 2e-5))      # the box's real net volume (tweeter boxes are tiny)


# ------------------------------------------------------------------ prediction
def _bs(f, bw):
    return wd._baffle_step(f, bw)


def _woofer_band(c, lib, f, inner_w, info):
    """Complex pressure of the woofers (all as the first woofer's model) in the box, plus excursion, port speed,
    impedance, at 2.83 V and at the chosen power."""
    woof = of_role(c, "woofer")
    drv = _drv(lib, woof[0])
    lc = copy.deepcopy(c)
    if base_kind(c) in LINE_KINDS:
        lc, _m = _line_choice(c, lib)
    else:
        lc.kind = c.kind
        if info and info.get("net_volume", 0) > 0:
            # the air the built box really holds (what the 3D run uses): a box that grew to fit its parts holds more
            # than the Net volume asked for, and the woofer's bass follows the real one
            lc.volume = float(info["net_volume"])
        if info and info.get("port_area") and np.isfinite(info.get("fb", np.nan)):
            lc.port_diameter = float(np.sqrt(4 * info["port_area"] / np.pi))
            lc.port_shape = "round"
            lc.fb = float(info["fb"])
        rads = of_role(c, "radiator")
        if rads:
            lc.fb = float(np.mean([float(e.get("fb") or c.fb) for e in rads]))
    p = wd.preview_params(lc, drv, inner_w)
    if lc.kind == "paraflex" and info and "ltr_length" in info:
        p.update(wd._pf_targets(lc, drv, info))
    nw = max(1, len(woof))
    p1 = dict(p)
    if nw > 1:
        p1["volume"] = p["volume"] / nw
        if "port_area" in p1:
            p1["port_area"] = p["port_area"] / nw
    kv, kz = wd.wiring_factor(nw, c.woofer_wiring)
    r = pv.predict(lc.kind, drv, p1, V=2.83 * kv, f=f)
    pw = wd._complex_p(r) * nw
    Zc = (drv.nominal_impedance or drv.Re * 1.25) * kz
    Vp = float(np.sqrt(c.power_w * Zc))
    rp = pv.predict(lc.kind, drv, p1, V=Vp * kv, f=f)
    return {"p": pw, "p_cone": r["p_cone"] * nw, "Z": r["Z"] * kz, "x_mm": rp["x_peak_mm"], "port_v": rp["port_v_peak"], "voltage": Vp,
            "pr_x_mm": rp.get("pr_x_peak_mm"), "params": p, "drv": drv, "n": nw}


def _hf_driver(e, lib, f, V=2.83, box_volume=None):
    """(complex pressure, |Z|) of one tweeter or mid at 2.83 V on its own (its horn's gain included)."""
    d = _drv(lib, e)
    if d.kind == "compression":
        rt, pt = wd._cd_preview(d, f)
        return pt, np.abs(rt["Z"]), d
    vol = mid_chamber_volume(e, d) if has_chamber(e) else 1.0
    if e["role"] == "mid" and not has_chamber(e):
        vol = float(box_volume) if box_volume else 1.0     # its back works into the main box
    if e["role"] == "mid" and d.kind == "tweeter":
        vol = 1.0
    rt = pv.predict("sealed", d, {"volume": vol}, V=V, f=f)
    pt = wd._complex_p(rt)
    if e.get("horn"):
        try:
            pt = pt * wd.horn_gain(e["horn"], d.piston_radius, f)
        except Exception:  # noqa: BLE001
            pass
    return pt, np.abs(rt["Z"]), d


def xo_points(c: Choice) -> list:
    """Crossover frequencies between the ways, low to high."""
    n = len(ways(c))
    return [float(c.xo_freq), float(getattr(c, "xo_freq2", 3000.0))][:max(0, n - 1)]


def band_filters(c: Choice, f) -> dict:
    """role -> complex filter (high-pass from the way below, low-pass to the way above; with no woofer the lowest
    way gets the protective high-pass top_hp)."""
    from ..post.response import _filter
    t, order = wd.XO_TYPES.get(c.xo_type, ("lr", 4))
    ws = ways(c)
    xo = xo_points(c)
    out = {}
    for i, r in enumerate(ws):
        h = np.ones(len(f), complex)
        if i > 0:
            h = h * _filter((t, order, xo[i - 1]), f, high=True)
        elif r != "woofer":
            h = h * _filter((t, order, float(getattr(c, "top_hp", 1500.0))), f, high=True)
        if i < len(ws) - 1:
            h = h * _filter((t, order, xo[i]), f, high=False)
        out[r] = h
    return out


def band_spec(c: Choice) -> dict:
    """role -> (hp spec | None, lp spec | None) for the project crossover."""
    t, order = wd.XO_TYPES.get(c.xo_type, ("lr", 4))
    ws = ways(c)
    xo = xo_points(c)
    out = {}
    for i, r in enumerate(ws):
        hp = [t, order, xo[i - 1]] if i > 0 else ([t, order, float(c.top_hp)] if r != "woofer" else None)
        lp = [t, order, xo[i]] if i < len(ws) - 1 else None
        out[r] = (hp, lp)
    return out


def gains(c: Choice) -> dict:
    return {"woofer": (0.0, 1), "mid": (float(c.mid_level_db), int(c.mid_polarity)),
            "tweeter": (float(c.tweeter_level_db), int(c.tweeter_polarity))}


def predict(c: Choice, lib=None, info: dict | None = None, inner_w: float | None = None) -> dict:
    """Preview curves: every way through its crossover filters at 2.83 V (with a baffle step), the woofers' box
    behavior (excursion, port air speed, radiators) at the chosen power."""
    lib = lib or _lib()
    sync(c, lib)
    ws = ways(c)
    if not ws:
        raise ValueError("add a driver first")
    if inner_w is None and info is not None and info.get("inner_w"):
        inner_w = info["inner_w"]
    f = np.geomspace(10, 20000, 720)
    filt = band_filters(c, f)
    g = gains(c)
    bw = (info or {}).get("outer_w") or ((inner_w or 0.25) + 2 * c.wall)
    bs = _bs(f, bw)
    bands, Zs = {}, []
    parts = {}                     # uid -> (way, complex pressure before the filter): one curve per element
    out = {"f": f, "two_way": len(ws) > 1, "ways": ws, "top_only": "woofer" not in ws}
    if "woofer" in ws:
        wb = _woofer_band(c, lib, f, inner_w, info)
        bands["woofer"] = wb["p"] * bs
        woof = of_role(c, "woofer")
        cone = wb["p_cone"] * bs
        for e in woof:
            parts[e["uid"]] = ("woofer", cone / len(woof))
        vents = [e for e in c.elements or [] if e["role"] in ("port", "radiator")]
        if base_kind(c) in LINE_KINDS:          # the line mouth / bandpass port carries the rest
            vents = vents[:1]
        if vents:
            wts = np.array([port_area(e) if e["role"] == "port" else 1.0 for e in vents], float)
            if not np.all(wts > 0):
                wts = np.ones(len(vents))
            for e, wt in zip(vents, wts / wts.sum()):
                parts[e["uid"]] = ("woofer", (bands["woofer"] - cone) * wt)
        Zs.append(wb["Z"])
        out.update(x_mm=wb["x_mm"], port_v=wb["port_v"] if c.kind in ("ported", "bandpass4", "tl", "paraflex")
                   else None, voltage=wb["voltage"], pr_x_mm=wb["pr_x_mm"], params=wb["params"],
                   n_woofers=wb["n"], Z=wb["Z"])
        fs_low = wb["drv"].Fs
    else:
        out.update(x_mm=np.zeros(len(f)), port_v=None, pr_x_mm=None, params={"volume": c.volume}, n_woofers=0)
        fs_low = None
    for role in ("mid", "tweeter"):
        if role not in ws:
            continue
        tot = np.zeros(len(f), complex)
        zinv = np.zeros(len(f))
        for e in of_role(c, role):
            pt, z, d = _hf_driver(e, lib, f, box_volume=(info or {}).get("net_volume") or c.volume)
            pt = pt * (1.0 if d.kind == "compression" else bs)
            parts[e["uid"]] = (role, pt)
            tot += pt
            zinv += 1.0 / np.maximum(z, 1e-3)
        bands[role] = tot
        Zs.append(1.0 / np.maximum(zinv, 1e-9))
    total = np.zeros(len(f), complex)
    out["spl_bands"] = {}
    for role, pb in bands.items():
        gdb, pol = g[role]
        x = pb * filt[role] * 10 ** (gdb / 20) * (1 if pol >= 0 else -1)
        total += x
        out["spl_bands"][role] = 20 * np.log10(np.abs(x) / 2e-5 + 1e-30)
        out.setdefault("p_bands", {})[role] = x
    out["spl"] = 20 * np.log10(np.abs(total) / 2e-5 + 1e-30)
    out["spl_elements"] = {}
    for uid, (role, pe) in parts.items():
        gdb, pol = g[role]
        x = pe * filt[role] * 10 ** (gdb / 20) * (1 if pol >= 0 else -1)
        out["spl_elements"][uid] = 20 * np.log10(np.abs(x) / 2e-5 + 1e-30)
    if "Z" not in out:
        out["Z"] = Zs[0]
        zn = np.median(Zs[0][len(f) // 2:])
        out["voltage"] = float(np.sqrt(c.power_w * zn))
    if out["two_way"]:
        out["spl_woofer"] = out["spl_bands"].get(ws[0])
        out["spl_tweeter"] = out["spl_bands"].get(ws[-1])
    out["spl_power"] = out["spl"] + 20 * np.log10(out["voltage"] / 2.83)
    out["f3"], out["ref"] = pv.f3(f, out["spl"], fs_low if fs_low else float(getattr(c, "top_hp", 1500.0)) / 1.5)
    # sensitivity is at 2.83 V; 1 W goes into the rated impedance (IEC 60268-5), which is 2.83 V only at 8 ohm
    out["z_rated"] = pv.rated_impedance(f, out["Z"], out["f3"])
    # sensitivity: a woofer alone, its bass level (ref); woofers with mids / tweeters, the midband (the bass
    # band sits under the baffle step there, ~6 dB below the datasheet figure)
    out["sens"] = pv.midband(f, out["spl"]) if (fs_low and len(ws) > 1) else out["ref"]
    out["ref_1w"] = pv.spl_1w(out["sens"], out["z_rated"])
    m = f >= (out["f3"] or f[0])
    out["z_min"] = float(np.min(np.abs(out["Z"])[m] if m.any() else np.abs(out["Z"])))
    return out


def match_levels(c: Choice, lib=None, info=None) -> None:
    """Level the mid and tweeter ways with the way below them (rounded to 0.5 dB)."""
    lib = lib or _lib()
    ws = ways(c)
    if len(ws) < 2:
        return
    keep = (c.mid_level_db, c.tweeter_level_db)
    c.mid_level_db = c.tweeter_level_db = 0.0
    try:
        pr = predict(c, lib, info)
    except Exception:  # noqa: BLE001
        c.mid_level_db, c.tweeter_level_db = keep
        return
    f = pr["f"]
    xo = xo_points(c)
    for i in range(1, len(ws)):
        fx = xo[i - 1]
        lo = (f > fx / 4) & (f < fx / 1.6)
        hi = (f > fx * 1.6) & (f < min(fx * 4, 12000))
        if not lo.any() or not hi.any():
            continue
        below = pr["spl_bands"][ws[i - 1]] + (c.mid_level_db if ws[i - 1] == "mid" else 0.0)
        d = float(np.mean(below[lo]) - np.mean(pr["spl_bands"][ws[i]][hi]))
        val = float(np.clip(np.round(d * 2) / 2, -30, 6)) + 0.0
        if ws[i] == "mid":
            c.mid_level_db = val
        else:
            c.tweeter_level_db = val


def _dip_fix(pred: dict, lo: str, hi: str, band, ps) -> str:
    """What fixes a dip at a crossover: inverting the upper way, or (when neither polarity helps: one way's sound
    arrives late, e.g. a compression driver deep behind its horn) a delay on the earlier way."""
    pb = pred.get("p_bands") or {}
    up = ROLE_NAMES[hi].lower()
    if lo not in pb or hi not in pb:
        return f"try inverting the {up} polarity or another crossover point."
    f = pred["f"][band]
    a, b = pb[lo][band], pb[hi][band]

    def dip(x):
        return float(max(0.0, np.max(ps - 20 * np.log10(np.abs(x) / 2e-5 + 1e-30))))
    if dip(a - b) <= 3.0:
        return f"try inverting the {up} polarity or another crossover point."
    w = 2j * np.pi * f
    best = None
    for tau in np.linspace(-1e-3, 1e-3, 401):      # + delays the upper way, - the lower way
        for sg in (1, -1):
            d = dip(a + sg * b * np.exp(-w * tau)) + 0.5 * abs(tau) * 1e3
            if best is None or d < best[0]:
                best = (d, tau, sg)
    d, tau, sg = best
    if abs(tau) < 2e-5 or d - 0.5 * abs(tau) * 1e3 > 3.0:
        return f"neither {up} polarity fixes it; try another crossover point or a steeper filter."
    late, early = (ROLE_NAMES[lo].lower(), up) if tau > 0 else (up, ROLE_NAMES[lo].lower())
    return (f"the {late}'s sound arrives about {abs(tau) * 1e3:.2f} ms after the {early}'s (a horn, a compression "
            f"driver or a line sets it back), so neither polarity fixes it. Delay the {early} by that much (active "
            "crossover)" + (f" with the {up} inverted" if sg < 0 else "") + ", or try another crossover point.")


HOLE_DB = 10.0      # a crossover region this far below the speaker's typical level is a hole, not a dip


def _xo_hole(pred: dict, lo: str, hi: str, fx: float) -> str:
    """A warning when neither way plays around the crossover fx: the ways' power sum within fx/2..1.5 fx falls HOLE_DB
    below the quieter way's own typical level (a bandpass woofer that stops at 150 Hz crossed to a tweeter at 1.5 kHz).
    It names the way that doesn't reach the crossover. "" when there's no hole (a dip from phase is _dip_fix's)."""
    f = pred["f"]
    a, b = pred["spl_bands"][lo], pred["spl_bands"][hi]
    f3 = pred.get("f3") or f[0]
    la = (f >= max(1.5 * f3, f[0])) & (f <= fx)
    hb = (f >= 1.5 * fx) & (f <= max(10000.0, 3 * fx))
    win = (f > fx / 2) & (f < 1.5 * fx)
    if la.sum() < 3 or hb.sum() < 3 or not win.any():
        return ""
    ref_a, ref_b = float(np.percentile(a[la], 75)), float(np.median(b[hb]))
    ps = 10 * np.log10(10 ** (a / 10) + 10 ** (b / 10))
    k = int(np.argmin(np.where(win, ps, np.inf)))
    depth = min(ref_a, ref_b) - float(ps[k])
    if depth < HOLE_DB:
        return ""
    ix = int(np.argmin(abs(f - fx)))
    name = {r: ROLE_NAMES.get(r, r).lower() for r in (lo, hi)}
    head = f"A {depth:.0f} dB hole around {f[k]:.0f} Hz: "
    if ref_a - a[ix] >= ref_b - b[ix]:          # the lower way has given up before the crossover
        ok = la & (a >= ref_a - 6.0)
        if not ok.any() or f[ok][-1] > f[k]:      # a notch inside its own band (a line's), not a hole
            return ""
        return (head + f"the {name[lo]} stops near {float(f[ok][-1]):.0f} Hz, below the {fx:.0f} Hz crossover. Cross "
                f"over lower, where it still plays (if the {name[hi]} can go that low), or add a way that covers the "
                "gap.")
    ok = (f >= fx) & (b >= ref_b - 6.0)
    if not ok.any() or f[ok][0] < f[k]:
        return ""
    return (head + f"the {name[hi]} only starts near {float(f[ok][0]):.0f} Hz, above the {fx:.0f} Hz crossover. "
            f"Cross over higher (if the {name[lo]} can play that high), or add a way that covers the gap.")


def xo_dips(c: Choice, pred: dict) -> list[float]:
    """How deep (dB) the sum dips below the power sum of the two ways around each crossover point."""
    ws = ways(c)
    xo = xo_points(c)
    f = pred["f"]
    out = []
    for i in range(1, len(ws)):
        fx = xo[i - 1]
        band = (f > fx / 2) & (f < fx * 2)
        if not band.any():
            out.append(0.0)
            continue
        a, b = pred["spl_bands"][ws[i - 1]], pred["spl_bands"][ws[i]]
        ps = 10 * np.log10(10 ** (a[band] / 10) + 10 ** (b[band] / 10))
        out.append(float(max(0.0, np.max(ps - pred["spl"][band]))))
    return out


def pick_polarity(c: Choice, lib=None, info=None) -> None:
    """Mid and tweeter polarity that keeps the sum smooth through the crossovers: every combination is predicted
    (the horns' gains are cached, so a few ms each) and the one with the shallowest dips kept (the worst one counts
    most); the current one stays unless another is better by more than 1 dB."""
    import itertools
    lib = lib or _lib()
    ws = ways(c)
    if len(ws) < 2:
        return
    cur = (c.tweeter_polarity, c.mid_polarity)
    opts = list(itertools.product((1, -1) if "tweeter" in ws else (cur[0],), (1, -1) if "mid" in ws else (cur[1],)))
    best, best_dip, cur_dip = cur, None, None
    for tp, mp in opts:
        c.tweeter_polarity, c.mid_polarity = tp, mp
        try:
            ds = xo_dips(c, predict(c, lib, info)) or [0.0]
            d = max(ds) + 0.25 * sum(ds)            # the worst dip first, then all of them
        except Exception:  # noqa: BLE001
            c.tweeter_polarity, c.mid_polarity = cur
            return
        if (tp, mp) == cur:
            cur_dip = d
        if best_dip is None or d < best_dip - 1e-9:
            best, best_dip = (tp, mp), d
    if cur_dip is not None and best_dip is not None and cur_dip <= best_dip + 1.0:
        best = cur
    c.tweeter_polarity, c.mid_polarity = best


def recommend_crossover(c: Choice, lib=None) -> None:
    """Sensible starting crossover points for the ways present (and the high-pass of a speaker with no woofer)."""
    lib = lib or _lib()
    ws = ways(c)
    first = {r: _drv(lib, of_role(c, r)[0]) for r in ws}
    if "woofer" not in ws and ws:
        c.top_hp = wd.recommended_hp(first[ws[0]]) if first[ws[0]].kind in HF_KINDS or not first[ws[0]].Fs else \
            float(round(max(2.0 * first[ws[0]].Fs, 80.0) / 10) * 10)
    pts = []
    for lo, hi in zip(ws[:-1], ws[1:]):
        a, b = first[lo], first[hi]
        if hi == "tweeter":
            pts.append(wd.recommended_xo(a, b))
        else:          # woofer -> mid: low, below where the woofer beams, above twice the mid's resonance
            pts.append(wd.recommended_xo_low(a, b))
    if pts:
        c.xo_freq = pts[0]
    if len(pts) > 1:
        c.xo_freq2 = pts[1]


# ------------------------------------------------------------------ checks
def checks(c: Choice, lib, pred: dict, info: dict | None = None) -> list:
    """[(level, message)] with level ok | warn | error."""
    out = []
    names = labels(c)
    for msg in (info or {}).get("layout_problems", []):
        out.append(("error", msg))
    ws = ways(c)
    if not ws:
        return out + [("error", "Add at least one driver.")]
    xo = xo_points(c)
    for e in of_role(c, "tweeter") + of_role(c, "mid"):
        d = _drv(lib, e)
        if d.kind == "compression" and not e.get("horn"):
            out.append(("error", f"{names[e['uid']]} is a compression driver: it needs a horn or waveguide "
                                 "(Loading device)."))
    for e in (c.elements or []):
        if e.get("role") == "port" or e.get("uid") not in names:
            continue
        if e.get("horn") and e.get("cover"):
            out.append(("error", f"{names[e['uid']]} has both a horn and a slotted cover: a driver takes one or "
                                 "the other (the cover would be left out). Remove one."))
    # each way's high-pass against its drivers' limits, its low-pass against beaming
    spec = band_spec(c)
    for r in ws:
        hp, lp = spec[r]
        for e in of_role(c, r):
            d = _drv(lib, e)
            if hp:
                lim = 2.0 * d.Fs if d.Fs else 2.0 * (getattr(d, "f_low", None) or 500.0)
                if hp[2] < lim:
                    out.append(("warn", f"{names[e['uid']]}: its high-pass at {hp[2]:.0f} Hz is low for this driver; "
                                        f"aim for about {lim:.0f} Hz or more."))
            if lp and d.kind not in HF_KINDS and d.piston_radius:
                beam = 343.0 / (2 * d.piston_radius)
                if lp[2] > beam * 1.15:
                    out.append(("warn", f"{names[e['uid']]}: crossing over at {lp[2]:.0f} Hz is high for its size; "
                                        f"above about {beam:.0f} Hz its sound narrows (beams)."))
    if len(xo) == 2 and xo[1] < 1.6 * xo[0]:
        out.append(("warn", f"The two crossover points ({xo[0]:.0f} and {xo[1]:.0f} Hz) are close together: the "
                            "midrange plays only a narrow band. Spread them at least an octave apart."))
    if len(ws) > 1:
        tname = wd.XO_NAMES.get(c.xo_type, c.xo_type)
        out.append(("ok", f"{len(ws)}-way: {tname} at " + " and ".join(f"{x:.0f} Hz" for x in xo) + "."))
        for i in range(1, len(ws)):
            fx = xo[i - 1]
            f = pred["f"]
            band = (f > fx / 2) & (f < fx * 2)
            a, b = pred["spl_bands"][ws[i - 1]], pred["spl_bands"][ws[i]]
            if band.any():
                ps = 10 * np.log10(10 ** (a[band] / 10) + 10 ** (b[band] / 10))
                dip = float(max(0.0, np.max(ps - pred["spl"][band])))
                if dip > 6.0:
                    out.append(("warn", f"The sum dips {dip:.0f} dB at the {fx:.0f} Hz crossover: "
                                        + _dip_fix(pred, ws[i - 1], ws[i], band, ps)))
            hole = _xo_hole(pred, ws[i - 1], ws[i], fx)
            if hole:
                out.append(("warn", hole))
    if "woofer" not in ws:
        out.append(("ok", f"No woofer: the lowest way gets a protective high-pass at {c.top_hp:.0f} Hz."))
    woof = of_role(c, "woofer")
    if woof:
        ids = {e["driver_id"] for e in woof}
        if len(ids) > 1:
            out.append(("warn", "The woofers are different models: the quick prediction treats them all as the "
                                "first one (the 3D simulation uses each)."))
        drv = _drv(lib, woof[0])
        lc = copy.deepcopy(c)
        lc.tweeter_id = None
        if base_kind(c) in LINE_KINDS:
            lc, _m = _line_choice(c, lib)
        winfo = dict(info or {})
        winfo["layout_problems"] = []
        for lev, msg in wd.checks(lc, drv, pred, winfo, None):
            if "Bass extends" in msg or "driver does not fit" in msg:
                continue
            if lev == "error" and "port" in msg.lower() and of_role(c, "port") and base_kind(c) not in LINE_KINDS:
                continue                       # said per port below
            out.append((lev, msg))
    if pred.get("f3"):
        out.append(("ok", ("Plays down to" if "woofer" not in ws else "Bass extends to")
                    + f" about {pred['f3']:.0f} Hz (−3 dB)."))
    ports = of_role(c, "port")
    if info and ports and info.get("port_lengths") is not None and base_kind(c) not in LINE_KINDS:
        for e, ln, ok in zip(ports, info["port_lengths"], info.get("ports_fit", [])):
            if not np.isfinite(ln):
                out.append(("error", f"{names[e['uid']]}: no length tunes the box to {c.fb:.0f} Hz with the other "
                                     "ports as they are. Give it a set length, a smaller size or remove a port."))
            elif not ok:
                out.append(("error", f"{names[e['uid']]} ({ln * 1e3:.0f} mm) is longer than the box is deep there."))
        fb = info.get("fb")
        if fb and np.isfinite(fb) and abs(fb / c.fb - 1) > 0.04:
            out.append(("warn", f"The ports tune the box to {fb:.0f} Hz (target {c.fb:.0f} Hz): change a port's "
                                "length or size, or let it tune automatically."))
        elif fb and np.isfinite(fb):
            out.append(("ok", f"Ports tune the box to {fb:.1f} Hz."))
    for e in of_role(c, "radiator"):
        pr = _drv(lib, e)
        m = radiator_mass(c, e, lib, (info or {}).get("net_volume"))
        fbx = float(e.get("fb") or c.fb)
        if m < 0:
            out.append(("error", f"{names[e['uid']]}: it already tunes the box below {fbx:.0f} Hz with no added "
                                 "mass. Use a lighter radiator, a smaller box or a lower tuning."))
        elif pr.max_added_mass is not None and m > pr.max_added_mass:
            out.append(("warn", f"{names[e['uid']]} needs {m * 1e3:.0f} g added for {fbx:.0f} Hz, more than its "
                                f"maker allows ({pr.max_added_mass * 1e3:.0f} g)."))
    nv = (info or {}).get("net_volume")
    if nv and base_kind(c) in wd.MULTI_KINDS and nv > 1.05 * c.volume and not c.fixed_dims:
        faces = {e.get("face", "front") for e in c.elements if e["role"] in ("woofer", "mid", "tweeter", "radiator")}
        lens = [x for x in (info or {}).get("port_lengths") or [] if np.isfinite(x)]
        mins = (info or {}).get("min_inner") or [0.0]
        if of_role(c, "port") and (not lens or max(lens) > 0.5 * max(mins)):   # a long port set the size
            why = ("the tuned ports are long and the box grew so they fit: a higher Box tuning or narrower ports "
                   "let it shrink")
        elif len(faces) > 1:
            why = "move drivers so they don't reach in from opposite panels"
        elif sum(e["role"] in ("woofer", "mid", "tweeter", "radiator") for e in c.elements) == 1 \
                and not any(e.get("horn") for e in c.elements):
            why = ("the baffle has to be wide and deep enough for the driver" + (" and its port" if of_role(c, "port")
                                                                              else "") + ", so the box can't be smaller")
        else:           # one baffle: it must be wide enough for every driver and horn, deep enough for the deepest
            why = ("the baffle has to fit every driver" + (" and port" if of_role(c, "port") else "")
                   + (" and horn" if any(e.get("horn") for e in c.elements)
                                                           else "") + (" and the midrange's own chamber"
                                                                       if any(has_chamber(e) for e in of_role(c, "mid"))
                                                                       else "")
                   + ": smaller parts, or fewer on this panel, let it shrink")
        out.append(("warn", f"The parts need a bigger box than the {_vol(c.volume)} asked for: it holds "
                            f"{_vol(nv)} of air ({why})."))
    for e in of_role(c, "mid"):
        d = _drv(lib, e)
        if has_chamber(e):
            out.append(("ok", f"{names[e['uid']]} has its own sealed chamber of "
                              f"{_vol(mid_chamber_volume(e, d))}."))
        elif of_role(c, "woofer") or of_role(c, "port") or of_role(c, "radiator"):
            src = " and ".join(w for w, r in (("woofers'", "woofer"), ("port's", "port"), ("radiators'", "radiator"))
                               if of_role(c, r))
            out.append(("warn", f"{names[e['uid']]} shares the main box: the {src} bass pressure moves its cone "
                                "too, which adds excursion and intermodulation. Its own chamber (Tuning tab, or "
                                "Edit on the Drivers step) keeps the bass out."))
        else:
            out.append(("ok", f"{names[e['uid']]} works into the main box."))
    return out


# ------------------------------------------------------------------ project crossover
CH_NAMES = {"woofer": ("low", "Low (woofer)", "Low (woofers)"), "mid": ("mid", "Mid", "Mid"),
            "tweeter": ("high", "High (tweeter)", "High (tweeters)")}


def crossover(c: Choice, insts) -> dict | None:
    """The project crossover for an element design: one channel per way with the wizard's filters, level and
    polarity (None: a single driver that needs no filter)."""
    ws = ways(c)
    spec = band_spec(c)
    g = gains(c)
    ids = {getattr(i, "id", None) if not isinstance(i, dict) else i.get("id") for i in insts}
    chans = []
    for r in ws:
        members = [e["uid"] for e in of_role(c, r) if e["uid"] in ids]
        if not members:
            continue
        role, one, many = CH_NAMES[r]
        hp, lp = spec[r]
        chans.append({"name": many if len(members) > 1 else one, "role": role, "drivers": members,
                      "wiring": c.woofer_wiring if r == "woofer" else "parallel", "hp": hp, "lp": lp,
                      "gain_db": g[r][0], "delay_s": 0.0, "polarity": g[r][1]})
    if len(chans) == 1 and chans[0]["hp"] is None and chans[0]["lp"] is None and len(chans[0]["drivers"]) == 1:
        return None
    return {"enabled": True, "voltage": 2.83, "channels": chans} if chans else None


XO_KEYS = ("xo_freq", "xo_freq2", "xo_type", "top_hp", "tweeter_level_db", "tweeter_polarity", "mid_level_db",
           "mid_polarity", "woofer_wiring")


def apply_edit(p, result: dict, lib) -> list[str]:
    """Apply an element-design edit to project p: driver instances keep their identity (and their drive, delay,
    anything set elsewhere) by element; the crossover is rebuilt from the wizard when its ways or settings changed,
    otherwise only its driver lists follow."""
    from ..project.model import DriverInstance
    old = wd.choice_from_dict(p.enclosure.wizard_choice) if p.enclosure.wizard_choice else None
    c = wd.choice_from_dict(result["choice"])
    p.enclosure.params = result["params"]
    p.enclosure.wizard_choice = result["choice"]
    if result.get("name"):
        p.name = result["name"]
    if result.get("damping"):
        p.sweep.damping = dict(result["damping"])
    olds = {o.id: o for o in p.drivers}
    out = []
    for d in result["insts"]:
        o = olds.get(d.get("id"))
        ni = DriverInstance(**d)
        if o is not None:
            for f in ("label", "driver_id", "center", "axis", "seal_radius", "thickness", "cut_hole", "hole_depth",
                      "horn", "cover", "device", "added_mass"):
                setattr(o, f, getattr(ni, f))
            out.append(o)
        else:
            out.append(ni)
    p.drivers = out
    notes = []
    same_ways = old is not None and getattr(old, "elements", None) and ways(old) == ways(c)
    # a setting never stored (a design saved before it existed) that the wizard now fills with its default is no
    # change: an old passive design lost its whole network to a plain tweeter swap that way
    same_xo = same_ways and all(getattr(old, k, None) is None or getattr(old, k, None) == getattr(c, k, None)
                                for k in XO_KEYS)
    xo = p.crossover or {}
    passive = xo.get("type") == "passive" and bool(xo.get("channels"))
    if passive and same_ways and not same_xo:
        notes.append("passive crossover kept (its parts don't follow the wizard's crossover settings: apply its "
                     "template again under Filters & crossover)")
    if (same_xo or (passive and same_ways)) and xo.get("channels"):
        ids = {i.id for i in p.drivers}
        role_of = {e["uid"]: e["role"] for e in c.elements}
        by = {CH_NAMES[r][0]: r for r in WAYS}
        for ch in xo["channels"]:
            ch["drivers"] = [d for d in ch.get("drivers", []) if d in ids]
        have = {d for ch in xo["channels"] for d in ch["drivers"]}
        for i in p.drivers:
            r = role_of.get(i.id)
            if i.id in have or r not in WAYS:
                continue
            for ch in xo["channels"]:
                if by.get(ch.get("role")) == r:
                    ch["drivers"].append(i.id)
                    notes.append(f"{i.label} joined the {ch['name']} channel")
                    break
        xo["channels"] = [ch for ch in xo["channels"] if ch["drivers"]]
        p.crossover = xo
    else:
        new = crossover(c, p.drivers)
        p.crossover = new or {}
        notes.append(("passive crossover replaced by the wizard's filters (the ways changed: pick a passive "
                      "template again under Filters & crossover)" if passive else "crossover set from the wizard")
                     if new else "crossover removed (one driver)")
    return notes
