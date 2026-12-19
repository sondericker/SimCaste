"""Placing drivers on an imported model: where each one can go, the controls for it, clicks and drags in 3D.

Every hole of the model has a number and every usable flat panel (outside or inside, at any angle) a letter, both
shown on the model. A driver goes on one of them, or anywhere a wall is clicked, and can then be moved across and up
on that wall (typed or dragged), turned to fire the other way, and (STL) set in the wall or behind it.

An element's `mount_at`:
    None                 not decided: the wizard finds it a place
    {"kind": "panel"}    on a face of the model's outline, with the box wizard's own position controls
    {"kind": "place"}    key: "h3" hole, "p0" panel, "click", "fixed" (where the project has it); at: the place
                         (geometry.openings); across, up (m), flip, mount ("wall" / "behind")"""
from __future__ import annotations

import logging

import numpy as np
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QWidget

from speakersim.geometry import openings as op
from speakersim.geometry import placement
from speakersim.geometry import wizard_design as wd
from speakersim.geometry import wizard_elements as we
from speakersim.geometry.orient import direction_text

from .. import theme
from ..explain import tag
from ..units import fmt_len
from .design_wizard import LENGTH, _clear_form, _dim

log = logging.getLogger(__name__)
FIELDS = ("center", "fire", "u", "v")


def pack(place) -> dict:
    """A place as plain numbers (it is stored with the design)."""
    d = {k: [float(x) for x in place[k]] for k in FIELDS}
    d["wall"] = float(place["wall"])
    return d


def unpack(at) -> dict:
    d = {k: np.asarray(at[k], float) for k in FIELDS}
    d["wall"] = float(at["wall"])
    d["front"] = d["center"] + d["fire"] * d["wall"] / 2
    d["back"] = d["center"] - d["fire"] * d["wall"] / 2
    return d


def best_mount(place, drv, stl=True) -> str:
    """'behind' (against the back of the wall, firing through it) when the place is a real opening the driver doesn't
    fit in: slots, or a hole smaller than its cone. Everything else is set in the wall. STL models only."""
    if not stl or place.get("kind") != "hole" or not place["through"]:
        return "wall"
    return "wall" if place["round"] and place["diameter"] >= 2.05 * drv.piston_radius else "behind"


def key_name(key) -> str:
    return f"hole {int(key[1:]) + 1}" if key[0] == "h" else f"panel {chr(65 + int(key[1:]))}"


def way_text(fire) -> str:
    """A direction in plain words: "to the front", "45° to the left", "to the back, 20° up"."""
    x, y, z = (float(c) for c in fire)
    tilt = round(float(np.degrees(np.arcsin(np.clip(y, -1, 1)))))
    if abs(tilt) >= 88:
        return "straight up" if tilt > 0 else "straight down"
    turn = round(float(np.degrees(np.arctan2(x, z))))
    side = "right" if turn > 0 else "left"
    way = {0: "to the front", 90: f"to the {side}", 180: "to the back"}.get(abs(turn))
    way = way or (f"{abs(turn)}° to the {side}" if abs(turn) < 90 else f"to the back, {180 - abs(turn)}° to the {side}")
    return way + (f", {abs(tilt)}° {'up' if tilt > 0 else 'down'}" if tilt else "")


class ModelPlacement:
    """Mixed into the imported-model wizard (needs self.c, lib, units, lo, stl, surface, drag, view3d, f_place)."""

    def _init_places(self, surface):
        self.surface = surface
        self.holes, self.panels, self.rays = [], [], None
        self._pick_uid, self._pick_last = None, None
        if getattr(surface, "face_id", None) is None:
            return
        try:
            self.rays = op._Rays(surface)
            self.holes = op.holes(surface)
            self.panels = op.panels(surface, skip=self.holes)
        except Exception as e:  # noqa: BLE001
            log.warning("places on the model: %s", e)

    # ------------------------------------------------------------ the places
    def _drivers(self):
        return [e for e in self.c.elements if e["role"] != "port"]

    def _drv(self, e):
        try:
            return self.lib.get(e["driver_id"])
        except KeyError:
            return None

    def _seal(self, e) -> float:
        d = self._drv(e)
        return wd.seal_radius(d) if d is not None else 0.05

    def _place_of(self, key):
        if key and key[0] in "hp" and key[1:].isdigit():
            lst = self.holes if key[0] == "h" else self.panels
            i = int(key[1:])
            return lst[i] if i < len(lst) else None
        return None

    def _put(self, e, key, place):
        """Put a driver on a place (the middle of it, firing its usual way)."""
        d = self._drv(e)
        e["mount_at"] = {"kind": "place", "key": key, "at": pack(place), "across": 0.0, "up": 0.0, "flip": False,
                         "mount": best_mount(place, d, self.stl) if d is not None else "wall"}

    @staticmethod
    def _is_placed(e) -> bool:
        return bool(e) and (e.get("mount_at") or {}).get("kind") == "place"

    def _now(self, m) -> dict:
        """The place a driver is at, with its shift and flip."""
        return op.moved(unpack(m["at"]), m.get("across", 0.0), m.get("up", 0.0), m.get("flip", False))

    def _placed(self, e, ins):
        """(center, axis, mount) of a driver on a place, else None (it is on a face of the outline)."""
        if not self._is_placed(e):
            return None
        m = e["mount_at"]
        pl = self._now(m)
        if m.get("mount") == "behind" and m.get("key") != "fixed":
            c, a = placement.mount_on_surface(pl["back"], -pl["fire"], "behind", float(ins.get("thickness", 0.01)))
            return np.asarray(c, float), np.asarray(a, float), "behind"
        return pl["center"], pl["fire"], m.get("mount", "wall")

    def _clash(self, place, r, skip=None):
        """The driver already at a place (frames overlapping on the same wall), or None."""
        for e in self._drivers():
            if e is skip or not self._is_placed(e):
                continue
            q = self._now(e["mount_at"])
            d = place["center"] - q["center"]
            along = abs(d @ q["fire"])
            if abs(place["fire"] @ q["fire"]) > 0.9 and along < 0.03 \
                    and np.linalg.norm(d - (d @ q["fire"]) * q["fire"]) < 0.98 * (r + self._seal(e)):
                return e
        return None

    def _support(self, place, r) -> float:
        """How much of a driver's frame (radius r) lies on the flat wall around it, 0-1."""
        if self.rays is None:
            return 1.0
        u, v = place["u"], place["v"]
        ok = 0
        for t in np.arange(0.1, 6.28, 0.5236):
            p = place["front"] + 0.97 * r * (np.cos(t) * u + np.sin(t) * v) + 0.005 * place["fire"]
            h = np.asarray(self.rays.hits(p, -place["fire"]), float)
            h = h[h > 0]
            ok += bool(len(h) and h.min() < 0.0085)
        return ok / 12

    def _suits(self, hole, e, fire=None):
        d = self._drv(e)
        if d is None:
            return None
        cost = op.match(hole, op.hole_for(d), fire)
        if cost is not None and not hole["outside"] and hole["round"] and d.kind in ("tweeter", "compression"):
            return None                        # line passages and wire holes, not tweeter cut-outs
        return cost

    def _main_fire(self):
        """The way the speaker's (largest) placed driver fires; None before there is one."""
        p = [e for e in self._drivers() if self._is_placed(e)]
        return self._now(max(p, key=self._seal)["mount_at"])["fire"] if p else None

    def _assign_places(self):
        """Give every driver without a place the free hole that suits it best; else room on a panel that faces the
        same way. True when any driver needed one."""
        todo = sorted([e for e in self._drivers() if not e.get("mount_at")], key=lambda e: -self._seal(e))
        if not todo:
            return False
        fire = self._main_fire()
        for e in todo:                               # the largest driver with a hole sets the way the speaker fires
            costs = [(c, i) for i, h in enumerate(self.holes) if (c := self._suits(h, e)) is not None]
            if fire is None and costs:
                fire = self.holes[min(costs)[1]]["fire"]
        while True:                                  # the best-matching pair first, so nobody takes another's hole
            best = None
            for k, e in enumerate(todo):
                r = self._seal(e)
                for i, h in enumerate(self.holes):
                    cost = self._suits(h, e, fire)
                    if cost is not None and (best is None or (cost, k, i) < best) and self._clash(h, r, e) is None:
                        best = (cost, k, i)
            if best is None:
                break
            e = todo.pop(best[1])
            self._put(e, f"h{best[2]}", self.holes[best[2]])
        for e in todo:
            got = self._free_panel(self._seal(e), fire if fire is not None else self._main_fire(), e)
            if got is None:
                e["mount_at"] = {"kind": "panel"}
                continue
            i, across, up = got
            self._put(e, f"p{i}", self.panels[i])
            e["mount_at"].update(across=across, up=up)
        return True

    def _free_panel(self, r, fire, e):
        """(panel index, across, up) with room for a frame of radius r: facing `fire` (or the front) first."""
        want = fire if fire is not None else np.array([0.0, 0.0, 1.0])
        order = sorted(range(len(self.panels)), key=lambda i: (
            not self.panels[i]["outside"], -round(float(self.panels[i]["fire"] @ want), 1), -self.panels[i]["clear"]))
        for i in order:
            p = self.panels[i]
            if p["clear"] < 0.9 * r:
                continue
            w, h = p["size"]
            step = max(0.5 * r, 0.02)
            offs = [(0.0, 0.0)] + [o for k in range(1, 9) for o in ((0, k * step), (0, -k * step), (k * step, 0),
                                                                    (-k * step, 0)) if abs(o[0]) < w and abs(o[1]) < h]
            for du, dv in offs:
                q = op.moved(p, du, dv)
                if self._clash(q, r + 0.003, skip=e) is None and self._support(q, r) == 1.0:
                    return i, float(du), float(dv)
        return None

    # ------------------------------------------------------------ names
    def _hole_name(self, i, e=None) -> str:
        h = self.holes[i]
        d = fmt_len(h["diameter"], self.units)
        what = f"{h['count']} slots, {d} in all" if h["slots"] else f"{d} hole" if h["round"] else f"opening, about {d}"
        cost = self._suits(h, e) if e is not None else None
        fits = cost is not None and cost < 0.45
        return f"{i + 1} · {what}{'' if h['outside'] else ', inside'}{'  ✓ fits' if fits else ''}"

    def _panel_name(self, i) -> str:
        p = self.panels[i]
        side = direction_text(p["fire"])
        side = side.removeprefix("straight to the ").removeprefix("straight ")
        size = " × ".join(fmt_len(x, self.units) for x in p["size"])
        return f"{chr(65 + i)} · panel {size}, {side if side.isalpha() else 'angled'}" \
               f"{'' if p['outside'] else ', inside'}"

    def _letters(self):
        """Panels worth a letter: big enough for the smallest driver of the design."""
        r = min((self._seal(e) for e in self._drivers()), default=0.03)
        return [i for i, p in enumerate(self.panels) if p["clear"] >= 0.75 * r]

    # ------------------------------------------------------------ actions
    def _go(self, e, data):
        """A choice in the "On" list."""
        if data == "panel":
            e["mount_at"] = {"kind": "panel"}
        elif data == "fixed":
            e["mount_at"] = dict(e["_fixed"])
        elif self._place_of(data) is not None:
            self._put(e, data, self._place_of(data))
        else:
            return
        self._moved()

    def _moved(self):
        self._build_place_controls()
        self._refresh_enclosure()

    def _shift(self, e, sx, sy):
        s = LENGTH[self.units][0]
        e["mount_at"]["across"], e["mount_at"]["up"] = sx.value() * s, sy.value() * s
        self._debounce.start()

    def _flip(self, e):
        m = e["mount_at"]
        if m.get("key") == "fixed" and m.get("mount") == "behind" and self.rays is not None:
            self._settle(m)
        m["flip"] = not m.get("flip", False)
        self._moved()

    def _settle(self, m):
        """A driver kept where the project had it gets the wall it is on, so it can change sides or mounting."""
        pl = self._now(m)
        hole = next((h for h in self.holes if abs(h["fire"] @ pl["fire"]) > 0.97
                     and abs((pl["center"] - h["center"]) @ h["fire"]) < 0.04
                     and np.linalg.norm(pl["center"] - h["center"]) < h["rim"] / 2), None)
        c, n = pl["center"], pl["fire"]
        if hole is not None:                              # over an opening there is no wall to measure: use the rim's
            mid, wall = (hole["center"] - c) @ n, hole["wall"]
        else:
            mid, wall = op._wall_at(self.rays, c, n, 0.01)
        m.update(key="click", at=pack({**pl, "center": c + mid * n, "wall": wall}), across=0.0, up=0.0, flip=False)

    def _how(self, e, how):
        m = e["mount_at"]
        if m.get("key") == "fixed" and self.rays is not None:
            self._settle(m)
        m["mount"] = how
        self._moved()

    def _pick(self, uid, on):
        self._pick_uid, self._pick_last = (uid if on else None), None
        self._say()
        for u, b in getattr(self, "pick_buttons", {}).items():
            b.blockSignals(True)
            b.setChecked(u == self._pick_uid)
            b.blockSignals(False)

    def _say(self, text=None):
        cap = getattr(self, "cap3d", None)
        if cap is None:
            return
        e = self._el(self._pick_uid) if self._pick_uid else None
        if text is None and e is not None:
            text = f"Click where {we.labels(self.c)[e['uid']]} goes: a number, a letter or any wall. Drag to turn the view."
        cap.setText(text or "3D · numbers are holes, letters are panels · drag a driver along its wall · drag elsewhere "
                            "to turn the view")

    def _label_at(self, x, y):
        """Key of the number or letter drawn at a screen point, or None."""
        ren = self.view3d.renderer
        best = None
        for key, p in getattr(self, "_label_pts", []):
            ren.SetWorldPoint(*[float(c) for c in p], 1.0)
            ren.WorldToDisplay()
            q = ren.GetDisplayPoint()
            d = np.hypot(q[0] - x, q[1] - y)
            if d < 16 * self.devicePixelRatioF() and (best is None or d < best[0]):
                best = (d, key)
        return best[1] if best else None

    def _clicked3d(self, x, y):
        """A click (not a drag) in the 3D view. A number or letter takes the driver being placed (or the only one);
        with "Click to place" on, any wall does; the same spot again reaches the wall behind it."""
        e = self._el(self._pick_uid) if self._pick_uid else None
        last, again = self._pick_last, 0
        if last is not None and np.hypot(x - last[0], y - last[1]) <= 6 * self.devicePixelRatioF():
            again = last[2] + 1
        key = None if again else self._label_at(x, y)
        if key is not None:
            e = e or (self._drivers()[0] if len(self._drivers()) == 1 else None)
            if e is not None:
                self._put(e, key, self._place_of(key))
                self._moved()
                self._say(f"{we.labels(self.c)[e['uid']]} is on {key_name(key)}.")
            else:
                self._say("Press Click to place on a driver first, then click a number, a letter or a wall.")
            return
        if e is None:
            return
        p0, p1 = self.drag._ray(x, y)
        try:
            got = op.click(self.surface, p0 + self.lo, p1 - p0, self.holes, again)
        except Exception as ex:  # noqa: BLE001
            log.warning("click on the model: %s", ex)
            return
        if got is None:
            self._pick_last = None                        # past the last wall: the next click starts at the front again
            self._say("No more walls there: click again to start from the front." if again
                      else "No wall there. Click on the model.")
            return
        self._pick_last = (x, y, again)
        i = next((i for i, h in enumerate(self.holes) if h is got), None)
        self._put(e, f"h{i}" if i is not None else "click", got)
        self._moved()
        self._say(f"{we.labels(self.c)[e['uid']]} is on {f'hole {i + 1}' if i is not None else 'the wall you clicked'}. "
                  "Click the same spot again for the wall behind it.")

    def _dropped(self, uid, u, v):
        e = self._el(uid)
        if self._is_placed(e):
            e["mount_at"]["across"], e["mount_at"]["up"] = float(u), float(v)
            self._moved()
            return
        super()._dropped(uid, u, v)

    def _pos_auto(self, e):
        e["mount_at"] = None
        e["pos"] = None
        self._refresh_enclosure()
        self._build_place_controls()

    def _pos_all_auto(self):
        for e in self._drivers():
            e["mount_at"], e["pos"] = None, None
        self._refresh_enclosure()
        self._build_place_controls()

    # ------------------------------------------------------------ checks
    def _place_checks(self) -> tuple[list, list]:
        """(errors, warnings) about where the drivers are on the model."""
        errors, warns = [], []
        names = we.labels(self.c)
        seen = set()
        for e in self._drivers():
            if not self._is_placed(e):
                continue
            m, r, name = e["mount_at"], self._seal(e), names[e["uid"]]
            pl = self._now(m)
            o = self._clash(pl, r, skip=e)
            if o is not None and frozenset((e["uid"], o["uid"])) not in seen:
                seen.add(frozenset((e["uid"], o["uid"])))
                errors.append(f"{name} and {names[o['uid']]} overlap on the same wall: move one of them.")
            shifted = np.hypot(m.get("across", 0.0), m.get("up", 0.0)) > 1e-4
            key = m.get("key") or ""
            hole = self._place_of(key) if key.startswith("h") and not shifted else None
            if hole is not None:
                gap = hole["diameter"] - 2 * r
                if hole["through"] and hole["round"] and m["mount"] == "wall" and gap > 0.004:
                    warns.append(f"{name}: the hole is {fmt_len(gap, self.units)} wider than the driver needs.")
            elif key != "fixed" and m["mount"] == "wall" and self._support(pl, r) < 0.99:
                warns.append(f"{name}: its frame reaches past the edge of the wall, or over an opening.")
        return errors, warns

    # ------------------------------------------------------------ the Placement tab
    def _build_place_controls(self):
        f = self.f_place
        _clear_form(f)
        u = self.units
        names = we.labels(self.c)
        self.place_ctl, self.pick_buttons = {}, {}
        f.addRow(_dim("On the model, numbers are holes and letters are panels. Pick one from the list, or press "
                      "Click to place and click the model. Then drag the driver, or shift it here."))
        s, lab, dec = LENGTH[u]
        for e in self._drivers():
            m = e.get("mount_at") or {"kind": "panel"}
            if m.get("key") == "fixed" and not e.get("_fixed"):
                e["_fixed"] = dict(m)
            pick = QPushButton("Click to place")
            pick.setCheckable(True)
            pick.setAutoDefault(False)
            pick.setToolTip("Then click a number, a letter or any wall")
            pick.setChecked(e["uid"] == self._pick_uid)
            pick.toggled.connect(lambda on, e=e: self._pick(e["uid"], on))
            auto = QPushButton("Auto")
            auto.setAutoDefault(False)
            auto.setToolTip("Find the best free place")
            auto.clicked.connect(lambda _=False, e=e: self._pos_auto(e))
            self.pick_buttons[e["uid"]] = pick
            head = QWidget()
            hh = QHBoxLayout(head)
            hh.setContentsMargins(0, 8, 0, 0)
            hh.addWidget(QLabel(f"<b>{names[e['uid']]}</b>"), 1)
            hh.addWidget(pick)
            hh.addWidget(auto)
            f.addRow(head)
            on = QComboBox()
            on.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            on.setMinimumContentsLength(18)
            on.setMaxVisibleItems(24)
            if e.get("_fixed"):
                on.addItem("Where it is on your model now", "fixed")
            if m.get("key") == "click":
                on.addItem("Where you clicked", "click")
            for i in range(len(self.holes)):
                on.addItem(self._hole_name(i, e), f"h{i}")
            for i, p in enumerate(self.panels):
                if p["clear"] >= 0.75 * self._seal(e) or m.get("key") == f"p{i}":
                    on.addItem(self._panel_name(i), f"p{i}")
            if m.get("kind") == "panel" or not self.panels:
                on.addItem("On an outside face (place it below)", "panel")
            on.setCurrentIndex(max(0, on.findData(m.get("key") if m.get("kind") == "place" else "panel")))
            on.currentIndexChanged.connect(lambda i, e=e, w=on: self._go(e, w.itemData(i)))
            on.setToolTip("Where this driver goes on your model")
            f.addRow("On", on)
            for w in (pick, auto, on):
                tag(w, "wiz:placement")
            if m.get("kind") != "place":
                self._face_row(f, e, s, lab, dec)
                continue
            sx, sy = QDoubleSpinBox(), QDoubleSpinBox()
            for sp, key, tip in ((sx, "across", "Across the wall, + to its right"), (sy, "up", "Up the wall, - is down")):
                sp.setDecimals(dec)
                sp.setRange(-3 / s, 3 / s)
                sp.setSuffix(f" {lab}")
                sp.setKeyboardTracking(False)
                sp.setSingleStep(0.25 if u == "in" else 5)
                sp.setToolTip(tip)
                sp.setValue(m.get(key, 0.0) / s)
                tag(sp, "wiz:placement")
            for sp in (sx, sy):
                sp.valueChanged.connect(lambda _v, e=e, a=sx, b=sy: self._shift(e, a, b))
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(sx, 1)
            hl.addWidget(QLabel("up"))
            hl.addWidget(sy, 1)
            f.addRow("Shift across", row)
            flip = QPushButton("Flip")
            flip.setAutoDefault(False)
            flip.setToolTip("Fire out of the other side")
            flip.clicked.connect(lambda _=False, e=e: self._flip(e))
            tag(flip, "wiz:placement")
            way = QLabel(way_text(self._now(m)["fire"]))
            way.setWordWrap(True)
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(way, 1)
            hl.addWidget(flip)
            f.addRow("Fires", row)
            if self.stl:
                how = QComboBox()
                how.addItem("In the wall", "wall")
                how.addItem("Behind the wall, firing through it", "behind")
                how.setCurrentIndex(max(0, how.findData(m.get("mount") or "wall")))
                how.currentIndexChanged.connect(lambda i, e=e, w=how: self._how(e, w.itemData(i)))
                how.setToolTip("Behind: for slots, or a hole smaller than the cone")
                tag(how, "wiz:placement")
                f.addRow("Mounted", how)
        rb = QPushButton("Place everything automatically")
        rb.setAutoDefault(False)
        rb.setToolTip("Holes that fit first, then free panels")
        rb.clicked.connect(self._pos_all_auto)
        f.addRow(rb)
        tag(rb, "wiz:placement")

    def _face_row(self, f, e, s, lab, dec):
        """The box wizard's position controls, for a driver on a face of the model's outline."""
        row = QWidget()
        hl = QHBoxLayout(row)
        hl.setContentsMargins(0, 0, 0, 0)
        face = QComboBox()
        for f_ in wd.FACES:
            face.addItem(wd.FACE_NAMES[f_], f_)
        face.setCurrentIndex(max(0, face.findData(e["face"])))
        face.currentIndexChanged.connect(lambda i, e=e, w=face: self._face(e, w.itemData(i)))
        sx, sy = QDoubleSpinBox(), QDoubleSpinBox()
        for sp, tip in ((sx, "Across"), (sy, "Up")):
            sp.setDecimals(dec)
            sp.setRange(0, 5 / s)
            sp.setSuffix(f" {lab}")
            sp.setKeyboardTracking(False)
            sp.setToolTip(tip)
            sp.setSingleStep(0.25 if self.units == "in" else 5)
            sp.valueChanged.connect(lambda _v, e=e: self._pos_typed(e))
        for w in (face, sx, sy):
            hl.addWidget(w)
            tag(w, "wiz:placement")
        f.addRow(row)
        self.place_ctl[e["uid"]] = (sx, sy)

    # ------------------------------------------------------------ 3D marks
    def _draw_marks(self, v, t):
        """The rims of the holes; their numbers and the panels' letters."""
        import pyvista as pv
        self._label_pts = []
        groups = {"hole": ([], []), "panel": ([], [])}
        for i, h in enumerate(self.holes):
            c = h["front"] - self.lo
            for P in h["outlines"]:                  # the rim itself, on the wall face the hole fires out of
                P = P + ((h["front"] - P) @ h["fire"] + 0.001)[:, None] * h["fire"] - self.lo
                v.add_mesh(pv.lines_from_points(np.vstack([P, P[:1]])), color=t.text, line_width=2, opacity=0.6,
                           pickable=False)
            at = c + h["fire"] * 0.01
            groups["hole"][0].append(at)
            groups["hole"][1].append(str(i + 1))
            self._label_pts.append((f"h{i}", at))
        for i in self._letters():
            p = self.panels[i]
            at = p["front"] - self.lo + p["fire"] * 0.004
            # a panel's middle can be a hole's middle too: keep the two names apart
            if any(np.linalg.norm(at - q) < 0.025 for _k, q in self._label_pts):
                at = at + p["v"] * 0.45 * p["clear"]
            groups["panel"][0].append(at)
            groups["panel"][1].append(chr(65 + i))
            self._label_pts.append((f"p{i}", at))
        for kind, size, col in (("hole", 17, "#ffffff"), ("panel", 13, t.text_dim)):
            pts, txt = groups[kind]
            if pts:
                v.add_point_labels(np.array(pts), txt, font_size=size, text_color=col, shape_color="#000000",
                                   shape_opacity=0.45 if kind == "hole" else 0.25, margin=3, show_points=False,
                                   always_visible=True, pickable=False)
