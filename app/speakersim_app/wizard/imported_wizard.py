"""The design wizard on an imported model (STL / STEP / IGES): the same Drivers, Placement and Review steps as for a
wizard box, with your model as the enclosure.

The model's shape is fixed (it comes from the file). Each driver goes either on one of the model's openings (a
cut-out or a group of slots in any wall, at any angle: `tessellate.opening_spots`; a driver larger than the opening
sits behind the wall and fires through it) or on a panel of its bounding box with the wizard's own controls (panel,
across / up, drag in 3D, Auto), then seated on the model's real surface. Drivers already on the model stay exactly
where they are until moved. New drivers take the largest free opening that suits them. The live prediction treats
the model as a closed box of its outside size, and says so: the real response comes from a simulation. Ports and
passive radiators are part of the model, so they aren't added here."""
from __future__ import annotations

import copy
import logging

import numpy as np
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from speakersim.geometry import placement
from speakersim.geometry import wizard_design as wd
from speakersim.geometry import wizard_elements as we

from .. import theme
from ..units import fmt_len
from ..explain import tag
from .design_wizard import DEFAULT_WOOFER, DesignWizard, TypeCard, _clear_form, _dim

log = logging.getLogger(__name__)

MIN_SPOT = 0.06                  # openings smaller than this (bolt holes, wiring) aren't offered for drivers
WALL = 0.019                     # a panel's thickness where the model doesn't say (a driver's default seat)
ROLE_OF_KIND = {"woofer": "woofer", "subwoofer": "woofer", "fullrange": "woofer", "midrange": "mid", "mid": "mid",
                "tweeter": "tweeter", "compression": "tweeter", "passive": "radiator"}


def model_frame(points) -> tuple[np.ndarray, np.ndarray]:
    """(lowest corner, outside size) of the model's bounding box (m)."""
    p = np.asarray(points, float)
    lo, hi = p.min(0), p.max(0)
    return lo, np.maximum(hi - lo, 0.05)


def face_of(axis) -> str:
    """The bounding-box panel a driver firing along `axis` sits on."""
    a = np.asarray(axis, float)
    best, face = -2.0, "front"
    for f in wd.FACES:
        d = float(np.dot(a, wd._face_frame(f, 1, 1, 1, 0)[3]))
        if d > best:
            best, face = d, f
    return face


def seat(points, tris, center_box, axis, lo, size):
    """(centre on the model (m, model coordinates), on_panel). The driver comes in from outside the model's
    bounding box along its axis; on_panel is False where the first surface is well inside the outline (an opening
    in the panel, or no panel there). None when the ray meets nothing at all."""
    a = np.asarray(axis, float)
    c = np.asarray(center_box, float) + lo
    outside = c + a * 0.10                       # 10 cm out in front of the bounding-box panel
    try:
        got = placement.seat_from_outside(points, tris, outside, a, default_wall=WALL)
    except Exception as e:  # noqa: BLE001
        log.info("seat: %s", e)
        got = None
    if got is None:
        return None, False
    cen, depth = got
    return np.asarray(cen, float), depth < 0.10 + WALL + 0.03


def spot_mount(spot, piston_radius, stl=True) -> str:
    """'wall' when the driver fits in the opening (it fills the hole), else 'behind' (against the wall, firing
    through the opening). Only STL models can take a driver behind a wall."""
    if not stl:
        return "wall"
    return "wall" if spot["largest"] >= 2 * piston_radius * 1.05 else "behind"


def spot_place(spot, mount, thickness=0.01):
    """(center, axis) of a driver on an opening."""
    f = np.asarray(spot["fire"], float)
    if mount == "behind":                       # frame face on the back of the wall, firing through it
        c, a = placement.mount_on_surface(spot["back"], -f, "behind", thickness)
        return np.asarray(c, float), np.asarray(a, float)
    return np.asarray(spot["center"], float), f


def spot_name(i, spot, units) -> str:
    face = face_of(spot["fire"])
    off = float(np.degrees(np.arccos(np.clip(np.dot(spot["fire"], wd._face_frame(face, 1, 1, 1, 0)[3]), -1, 1))))
    where = wd.FACE_NAMES[face] if off < 8 else f"{off:.0f}° off {wd.FACE_NAMES[face].lower()}"
    what = "slots" if spot["slots"] and spot["count"] > 1 else "opening"
    return f"Opening {i + 1}: {fmt_len(spot['diameter'], units)} {what}, fires {where}"


class ImportedDesignWizard(DesignWizard):
    """Edit the drivers of an imported model with the design wizard. `surface`: the model as shown (points in m,
    triangles), in the project's coordinates."""

    def __init__(self, project, surface, units="in", parent=None, start="driver"):
        self.model_pts = np.asarray(surface.points, float)
        self.model_tris = np.asarray(surface.tris, int)
        self.lo, self.size = model_frame(self.model_pts)
        self.stl = getattr(getattr(project, "enclosure", None), "kind", "stl") == "stl"
        try:
            from speakersim.geometry.tessellate import opening_spots
            self.spots = [sp for sp in (opening_spots(surface) if getattr(surface, "face_id", None) is not None
                                        else []) if sp["diameter"] >= MIN_SPOT]
        except Exception as e:  # noqa: BLE001
            log.info("openings: %s", e)
            self.spots = []
        self._unseated = []
        self.real_insts = []
        super().__init__(units=units, parent=parent, edit=project, start=start)
        self.setWindowTitle("Drivers for your model")
        for lab in self.findChildren(QLabel):
            if "(in the auto-sized box)" in lab.text():
                lab.setText(lab.text().replace("(in the auto-sized box)", "(as a closed box of your model's size)"))
            elif lab.text() == "Enclosure":
                lab.setText("Placement")
        self.enc_hint.setText("Put each driver on one of your model's openings, or on a panel: drag it on the model "
                              "or type where it goes. Your model itself stays as imported.")
        self.b_reset.setVisible(False)
        tabs = self.enc_tabs                    # Model · Placement · Damping (nothing to tune on a fixed model)
        tabs.setTabText(0, "Model")
        for i in range(tabs.count()):
            if tabs.tabText(i) == "Tuning":
                tabs.setTabVisible(i, False)
            if tabs.tabText(i) == "Placement":
                tabs.setCurrentIndex(i)

    # ---------------------------------------------------------------- setup
    def _stand_in(self, c):
        """The closed box the preview treats the model as: its outside size, fixed."""
        c.wall = WALL
        c.proportions = [float(x) - 2 * WALL for x in self.size]
        c.fixed_dims, c.prop_preset = True, None
        c.elements = [e for e in c.elements if e["role"] != "port"]
        for e in c.elements:
            if e["role"] == "mid":
                e["own_chamber"] = False          # the model decides what is behind a midrange
        return c

    def _load_for_edit(self, start):
        p = self.editing
        enc = p.enclosure
        c = None
        if enc.wizard_choice and enc.wizard_choice.get("elements"):
            try:
                c = wd.choice_from_dict(enc.wizard_choice)
            except Exception:  # noqa: BLE001
                c = None
        if c is None:
            first = next((d.driver_id for d in p.drivers), DEFAULT_WOOFER)
            try:
                drv = self.lib.get(first)
            except KeyError:
                drv = self.lib.get(DEFAULT_WOOFER)
            c = we.template("sealed", drv, self.lib)
            c.elements = []
        # the project's drivers are the truth: one element each, where they are now
        known = {e["uid"]: e for e in c.elements}
        els = []
        for d in p.drivers:
            try:
                kind = self.lib.get(d.driver_id).kind
            except KeyError:
                kind = "woofer"
            e = known.get(d.id) or we.new_element(ROLE_OF_KIND.get(kind, "woofer"), d.driver_id)
            e.update(uid=d.id, driver_id=d.driver_id, horn=d.horn, cover=d.cover, device=d.device, name=d.label)
            face = face_of(d.axis)
            cen = np.asarray(d.center, float) - self.lo
            iu, iv = wd.FACE_AXES[face]
            e["face"], e["pos"] = face, [float(cen[iu]), float(cen[iv])]
            e["mount_at"] = {"kind": "fixed", "center": [float(x) for x in d.center],
                             "axis": [float(x) for x in d.axis], "mount": getattr(d, "mount", "wall") or "wall",
                             "thickness": float(d.thickness)}
            els.append(e)
        c.elements = els
        c.template = "sealed"
        self._stand_in(c)
        we.sync(c, self.lib)
        self.kind = "sealed"
        self.c = c
        self._wsig = self._woofer_sig()
        self._box_set = True
        for card in self.findChildren(TypeCard):
            card.setEnabled(False)
        it = self.steps.item(0)
        if it is not None:
            it.setText("  1   Your model (fixed)")
            from PySide6.QtCore import Qt
            it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
        it = self.steps.item(2)
        if it is not None:
            it.setText("  3   Placement")
        self.name.setText(p.name)
        pred = None
        if we.ways(c):
            try:
                pp, _i, info = we.build(copy.deepcopy(c), self.lib)
                from speakersim.geometry import wizard
                fr = wizard.frame(pp)
                pred = we.predict(copy.deepcopy(c), self.lib, {**info, "outer_w": fr["outer"][0],
                                                               "inner_w": pp["inner"][0]})
            except Exception:  # noqa: BLE001
                pred = None
        self.before = {"c": copy.deepcopy(c), "pred": pred, "rows": self._model_rows(c, pred)}
        self.driver_title.setText("Drivers on your model")
        self.b_undo_edit.setVisible(True)
        self.review_title.setText("Review your drivers")
        self.review_hint.setText("Apply changes puts these drivers on your model. The model itself stays as "
                                 "imported; drive levels, room placement, probes and simulation settings stay too.")
        self._goto({"driver": 1}.get(start, 1 if not p.drivers else 2))

    def _ensure_design(self):
        if self.c is None:
            super()._ensure_design()

    def _rebox(self):
        """The model's size never changes: a woofer change only updates what the preview was made for."""
        sig = self._woofer_sig()
        changed = sig != self._wsig
        self._wsig = sig
        return changed

    def _fill_elements(self):
        super()._fill_elements()
        self.b_addp.setVisible(False)          # the model has its own ports and openings
        self.b_addr.setVisible(False)
        n = len(we.ways(self.c))
        spots = len(self.spots)
        self.el_note.setText(("Add the drivers that go on your model. " if not self.c.elements else "")
                             + (f"New drivers go on your model's openings ({spots} found), largest first; "
                                if spots else "New drivers go on a panel of your model; ")
                             + "change that on the next step. Ports and openings come from your model."
                             + ("" if n else ""))

    def _dup_el(self):
        before = [id(e) for e in self.c.elements]
        super()._dup_el()
        for e in self.c.elements:
            if id(e) not in before:
                e["mount_at"] = None          # a copy needs a place of its own

    # ---------------------------------------------------------------- the enclosure step: placement only
    def _build_box_controls(self):
        f = self.f_box
        _clear_form(f)
        self.ctl, self.dim_ctl, self.vol_note = {}, {}, None
        u = self.units
        f.addRow(_dim("Your model is the enclosure: its shape comes from the file. Change it in your CAD program "
                      "and import it again."))
        f.addRow("Outside (W × H × D)", QLabel(" × ".join(fmt_len(x, u) for x in self.size)))
        note = QLabel("The graphs here treat your model as a closed box of this size, to compare drivers and set "
                      "the crossover. Its real response, ports and lines included, comes from a simulation.")
        note.setObjectName("dim"); note.setWordWrap(True)
        f.addRow(note)
        self._slider(f, "power_w", "Amplifier power", 1, 5000, self.c.power_w, " W", 1,
                     "Continuous amplifier power into the rated impedance", dec=0)

    def _build_tune_controls(self):
        f = self.f_tune
        _clear_form(f)
        self.port_ctl, self.rad_ctl = {}, {}
        f.addRow(_dim("Ports, lines and chambers are part of your model: nothing to tune here."))

    def _refresh_enclosure(self):
        if self.c is None:
            return
        self._stand_in(self.c)
        self._assign_spots()
        super()._refresh_enclosure()
        self._seat_all()

    # ---------------------------------------------------------------- openings
    def _drivers(self):
        return [e for e in self.c.elements if e["role"] != "port"]

    def _radius(self, e):
        try:
            return float(self.lib.get(e["driver_id"]).piston_radius)
        except KeyError:
            return 0.05

    def _spot_taken(self, i, skip=None):
        """Is opening i used by another driver (on it, or fixed within its reach)?"""
        sp = self.spots[i]
        for e in self._drivers():
            if e is skip:
                continue
            m = e.get("mount_at") or {}
            if m.get("kind") == "spot" and m.get("spot") == i:
                return True
            if m.get("kind") == "fixed":
                d = np.asarray(m["center"], float) - sp["center"]
                if np.linalg.norm(d - (d @ sp["fire"]) * sp["fire"]) < max(sp["diameter"] / 2, 0.03):
                    return True
        return False

    def _assign_spots(self):
        """Drivers with no place yet take the largest free opening they suit (at least about half their cone);
        biggest drivers first. The rest go on a panel."""
        todo = sorted([e for e in self._drivers() if not e.get("mount_at")], key=lambda e: -self._radius(e))
        for e in todo:
            r = self._radius(e)
            for i, sp in enumerate(self.spots):
                if sp["diameter"] >= 0.9 * r and not self._spot_taken(i, skip=e):
                    e["mount_at"] = {"kind": "spot", "spot": i, "mount": spot_mount(sp, r, self.stl)}
                    break
            else:
                e["mount_at"] = {"kind": "panel"}

    def _placed(self, e, ins):
        """(center, axis, mount) for a driver that isn't on a panel, else None."""
        m = e.get("mount_at") if e is not None else None
        if not m or m.get("kind") == "panel":
            return None
        if m["kind"] == "fixed":
            return np.asarray(m["center"], float), np.asarray(m["axis"], float), m.get("mount", "wall")
        i = m.get("spot")
        if i is None or i >= len(self.spots):
            return None
        mount = m.get("mount") or "wall"
        c, a = spot_place(self.spots[i], mount, float(ins.get("thickness", 0.01)))
        return c, a, mount

    def _mount_on(self, e, data):
        """Placement combo: 'panel', 'fixed' or an opening's index."""
        if data == "panel":
            e["mount_at"] = {"kind": "panel"}
        elif data == "fixed":
            e["mount_at"] = dict(e.get("_fixed") or {"kind": "panel"})
        else:
            i = int(data)
            for o in self._drivers():          # an opening holds one driver: the one there now gets a panel
                m = o.get("mount_at") or {}
                if o is not e and m.get("kind") == "spot" and m.get("spot") == i:
                    o["mount_at"] = {"kind": "panel"}
            e["mount_at"] = {"kind": "spot", "spot": i, "mount": spot_mount(self.spots[i], self._radius(e), self.stl)}
        self._build_place_controls()
        self._refresh_enclosure()

    def _mount_how(self, e, how):
        m = e.get("mount_at") or {}
        if m.get("kind") in ("spot", "fixed"):
            m["mount"] = how
            self._refresh_enclosure()

    def _to_panel(self, e):
        m = e.get("mount_at") or {}
        if m.get("kind") != "panel":
            e["mount_at"] = {"kind": "panel"}
            self._build_place_controls()

    def _face(self, e, face):
        self._to_panel(e)
        super()._face(e, face)

    def _pos_typed(self, e):
        if (e.get("mount_at") or {}).get("kind") != "panel":
            return
        super()._pos_typed(e)

    def _pos_auto(self, e):
        e["mount_at"] = None
        self._build_place_controls()
        super()._pos_auto(e)

    def _pos_all_auto(self):
        for e in self._drivers():
            e["mount_at"] = None
        super()._pos_all_auto()
        self._build_place_controls()

    def _dropped(self, uid, u, v):
        e = self._el(uid)
        if e is not None:
            self._to_panel(e)
        super()._dropped(uid, u, v)

    def _build_place_controls(self):
        f = self.f_place
        _clear_form(f)
        c, u = self.c, self.units
        names = we.labels(c)
        self.place_ctl = {}
        f.addRow(_dim("Each driver goes on one of your model's openings (numbered on the model) or on a panel. "
                      "A driver larger than its opening sits behind the wall and fires through it."))
        from .design_wizard import LENGTH
        from PySide6.QtWidgets import QDoubleSpinBox
        s, lab, dec = LENGTH[u]
        for e in self._drivers():
            m = e.get("mount_at") or {"kind": "panel"}
            if m.get("kind") == "fixed":
                e["_fixed"] = dict(m)
            f.addRow(QLabel(f"<b>{names[e['uid']]}</b>"))
            where = QComboBox()
            if e.get("_fixed"):
                where.addItem("Where it is on your model now", "fixed")
            for i, sp in enumerate(self.spots):
                where.addItem(spot_name(i, sp, u), str(i))
            where.addItem("On a panel (place it below)", "panel")
            cur = {"fixed": "fixed", "panel": "panel"}.get(m.get("kind"), str(m.get("spot")))
            where.setCurrentIndex(max(0, where.findData(cur)))
            where.currentIndexChanged.connect(lambda i, e=e, w=where: self._mount_on(e, w.itemData(i)))
            where.setToolTip("Where this driver goes on your model")
            tag(where, "wiz:placement")
            f.addRow("Mounted on", where)
            if m.get("kind") in ("spot", "fixed") and self.stl:
                how = QComboBox()
                how.addItem("In the wall (fills its hole)", "wall")
                how.addItem("Behind the wall, firing through it", "behind")
                how.setCurrentIndex(max(0, how.findData(m.get("mount") or "wall")))
                how.currentIndexChanged.connect(lambda i, e=e, w=how: self._mount_how(e, w.itemData(i)))
                how.setToolTip("Seated in the wall, or behind it")
                tag(how, "wiz:placement")
                f.addRow("How", how)
                continue
            row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
            face = QComboBox()
            for f_ in wd.FACES:
                face.addItem(wd.FACE_NAMES[f_], f_)
            face.setCurrentIndex(max(0, face.findData(e["face"])))
            face.currentIndexChanged.connect(lambda i, e=e, w=face: self._face(e, w.itemData(i)))
            sx, sy = QDoubleSpinBox(), QDoubleSpinBox()
            for sp_, tip in ((sx, "Across"), (sy, "Up")):
                sp_.setDecimals(dec); sp_.setRange(0, 5 / s); sp_.setSuffix(f" {lab}"); sp_.setKeyboardTracking(False)
                sp_.setToolTip(tip); sp_.setSingleStep(0.25 if u == "in" else 5)
                sp_.valueChanged.connect(lambda _v, e=e: self._pos_typed(e))
            b = QPushButton("Auto"); b.setAutoDefault(False); b.setToolTip("Let the wizard place it")
            b.clicked.connect(lambda _=False, e=e: self._pos_auto(e))
            hl.addWidget(face); hl.addWidget(sx); hl.addWidget(sy); hl.addWidget(b)
            f.addRow(row)
            for w_ in (face, sx, sy, b):
                tag(w_, "wiz:placement")
            self.place_ctl[e["uid"]] = (sx, sy)
        rb = QPushButton("Place everything automatically"); rb.setAutoDefault(False)
        rb.setToolTip("Openings first, largest drivers first")
        rb.clicked.connect(self._pos_all_auto)
        f.addRow(rb)
        tag(rb, "wiz:placement")

    def _seat_all(self):
        """Seat every driver of the stand-in box on the model; flag the ones with nothing to mount on."""
        out, bad = [], []
        for ins in self.insts or []:
            fixed = self._placed(self._el(ins.get("id")), ins)
            if fixed is not None:
                r = dict(ins)
                r["center"], r["axis"] = [float(x) for x in fixed[0]], [float(x) for x in fixed[1]]
                r["mount"] = fixed[2] if self.stl else "wall"
                r["cut_hole"] = False
                out.append(r)
                continue
            got, on_panel = seat(self.model_pts, self.model_tris, ins["center"], ins["axis"], self.lo, self.size)
            r = dict(ins)
            if got is None or not on_panel:
                bad.append(ins.get("label", "A driver"))
                r["center"] = (np.asarray(ins["center"], float) + self.lo).tolist() if got is None else got.tolist()
            else:
                r["center"] = got.tolist()
            r["cut_hole"] = self.editing.enclosure.kind != "stl"
            r["mount"] = "wall"
            out.append(r)
        self.real_insts, self._unseated = out, bad
        if bad:
            t = theme.current()
            msg = (f"<br><span style='color:{t.warn};font-weight:700'>!</span>&nbsp; {', '.join(bad)}: no panel of "
                   "your model there (an opening?). Move it onto a panel.")
            self.checks.setText(self.checks.text() + msg)
        self._update_3d()

    def _update_dims_text(self, p, info, fr):
        u = self.units
        t = theme.current()
        rows = [("Your model (W × H × D)", " × ".join(fmt_len(x, u) for x in self.size)),
                ("Drivers", str(len([e for e in self.c.elements if e["role"] != "port"])))]
        self.dims.setText("<table cellspacing='4'>" + "".join(
            f"<tr><td style='color:{t.text_dim};padding-right:14px'>{a}</td><td><b>{b}</b></td></tr>" for a, b in rows)
            + "</table>")

    def _show_checks(self, items):
        names = we.labels(self.c) if self.c is not None else {}
        off_panel = [names[e["uid"]] for e in self._drivers() if e["uid"] in names
                     and (e.get("mount_at") or {}).get("kind") in ("spot", "fixed")]
        # the stand-in box's panel checks don't apply to a driver on an opening or kept where it is on the model
        keep = [(lv, m) for lv, m in items
                if not any(w in m for w in ("port", "Port", "tune", "Tuning", "net volume", "box is", "EBP",
                                            "Bass extends"))
                and not (any(n in m for n in off_panel) and any(w in m for w in ("panel", "edge", "overlap", "Inside the box")))]
        super()._show_checks(keep)

    def _update_graphs(self, pr):
        super()._update_graphs(pr)
        txt = self.big_numbers.text()       # the preview is a closed box of the model's size: say so on each number
        for a, b in (("F3 (−3 dB)", "F3 · AS A CLOSED BOX"), ("NET VOLUME", "CLOSED-BOX VOLUME")):
            txt = txt.replace(a, b)
        self.big_numbers.setText(txt)

    # ---------------------------------------------------------------- 3D: the model with its drivers
    def _update_3d(self):
        import pyvista as pv
        t = theme.current()
        v = self.view3d
        keep_cam = v.camera_position if self._cam is not None else None
        v.clear_actors()
        P = self.model_pts - self.lo                 # drawn in the stand-in box's frame (the drag planes)
        faces = np.hstack([np.full((len(self.model_tris), 1), 3), self.model_tris]).ravel()
        pd = pv.PolyData(P, faces).compute_normals(split_vertices=True, feature_angle=30)
        from ..viewport.lighting import CABINET
        v.add_mesh(pd, color=t.enclosure, opacity=0.6, smooth_shading=True, pickable=False, **CABINET)
        fe = pd.extract_feature_edges(35, boundary_edges=True, manifold_edges=False, non_manifold_edges=False)
        if fe.n_points:
            v.add_mesh(fe, color=t.edge, line_width=1.2, pickable=False)
        from speakersim.geometry import wizard
        outer = wizard.frame(self.params)["outer"] if self.params else list(self.size)
        pos = (self.info or {}).get("positions", {})
        groups = {}
        for ins in self.real_insts or []:
            try:
                dd = self.lib.get(ins["driver_id"])
            except KeyError:
                continue
            a = dd.piston_radius
            ax = np.array(ins["axis"], float)
            lift = float(ins.get("thickness", 0.01)) / 2 if ins.get("mount") == "behind" else 0.5 * WALL
            front = np.array(ins["center"], float) - self.lo + lift * ax + 0.002 * ax
            col = t.warn if ins.get("label") in self._unseated else theme.BRAND_RED
            acts = [v.add_mesh(pv.Disc(center=front, inner=a * 0.86, outer=a, normal=ax, c_res=64), color=col)]
            if ins.get("horn"):
                from speakersim.geometry import horn as hm
                V, F = hm.surface_mesh(hm.from_record(ins["horn"]), front - 0.002 * ax, ax, 96)
                acts.append(v.add_mesh(pv.PolyData(V, np.c_[np.full(len(F), 3), F].ravel()), color="#2b2b2f",
                                       specular=0.5))
            elif dd.kind in ("tweeter", "compression"):
                acts.append(v.add_mesh(pv.Sphere(radius=a * 0.86, center=front - ax * a * 0.55, phi_resolution=24,
                                                 theta_resolution=24), color=t.cone))
            else:
                acts.append(v.add_mesh(pv.Cone(center=front - ax * a * 0.1, direction=-ax, height=a * 0.2,
                                               radius=a * 0.86, resolution=64, capping=False), color=t.cone))
            uid = ins.get("id")
            e = self._el(uid)
            if e is not None and uid in pos and self._placed(e, ins) is None:
                groups[uid] = (e["face"], outer, acts, tuple(pos[uid]))
        self.drag.set_targets(groups)
        if self.spots:
            pts = np.array([sp["front"] + sp["fire"] * 0.01 for sp in self.spots]) - self.lo
            for sp in self.spots:
                v.add_mesh(pv.Disc(center=sp["front"] - self.lo + sp["fire"] * 0.001, inner=sp["diameter"] / 2 * 0.9,
                                   outer=sp["diameter"] / 2, normal=sp["fire"], c_res=48),
                           color=t.text_dim, opacity=0.7, pickable=False)
            v.add_point_labels(pts, [str(i + 1) for i in range(len(self.spots))], font_size=12, text_color=t.text,
                               shape_opacity=0, show_points=False, always_visible=True, pickable=False)
        if keep_cam is not None:
            v.camera_position = keep_cam
        else:
            ctr = self.size / 2
            v.camera_position = [tuple(ctr + np.array([0.75, 0.55, 1.25]) * max(1.0, self.size.max())), tuple(ctr),
                                 (0, 1, 0)]
            v.reset_camera()
            self._cam = True
        v.render()

    # ---------------------------------------------------------------- review and apply
    def _model_rows(self, c, pred):
        names = we.labels(c)
        drivers = ", ".join(names[e["uid"]] for e in c.elements if e["role"] != "port") or "none yet"
        rows = [("Drivers", drivers)]
        if pred is not None:
            rows.append(("Sensitivity (2.83 V / 1 m)", f"{pred.get('sens', pred['ref']):.1f} dB SPL"))
        if len(we.ways(c)) > 1:
            rows.append(("Crossover", f"{c.xo_type.upper()} at " + ", ".join(f"{x:.0f}" for x in we.xo_points(c))
                         + " Hz"))
        return rows

    def _key_numbers(self, c, params, info, pred) -> list:
        return self._model_rows(c, pred)

    def _enter_review(self):
        super()._enter_review()
        if self._unseated:
            t = theme.current()
            self.summary.setText(f"<p style='color:{t.warn}'>Not on a panel of your model: "
                                 f"{', '.join(self._unseated)}. They sit where you put them, in the open; move them "
                                 "onto a panel on the Placement step.</p>" + self.summary.text())

    def _create(self):
        if getattr(self, "_errors", None):
            return
        if not we.ways(self.c):
            QMessageBox.information(self, "Drivers for your model", "Add at least one driver first.")
            return
        self.edit_result = {"imported": True, "insts": [dict(i) for i in self.real_insts],
                            "name": self.name.text().strip(), "choice": wd.choice_to_dict(self.c),
                            "damping": dict(self.damping)}
        self.accept()


def apply_imported_edit(p, result: dict, lib) -> list[str]:
    """Put the wizard's drivers on an imported model: drivers keep their identity (drive, delay, anything set
    elsewhere) by id; the crossover follows the wizard where its ways or settings changed. The model stays."""
    params = p.enclosure.params
    labels = {d.id: d.label for d in p.drivers}       # your names for drivers already on the model stay
    insts = [dict(i, label=labels.get(i.get("id"), i.get("label"))) for i in result.get("insts", [])]
    res = dict(result, params=params, insts=insts)
    notes = we.apply_edit(p, res, lib)
    p.enclosure.params = params
    mounts = {i.get("id"): i.get("mount", "wall") for i in insts}
    for d in p.drivers:
        if d.id in mounts:
            d.mount = mounts[d.id] if p.enclosure.kind == "stl" else "wall"
    return notes
