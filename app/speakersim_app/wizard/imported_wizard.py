"""The design wizard on an imported model (STL / STEP / IGES): the same Drivers, Placement and Review steps as for a
wizard box, with your model as the enclosure.

The model's shape is fixed (it comes from the file). Where its drivers go is `imported_place.ModelPlacement`: on the
model's holes and panels, or anywhere a wall is clicked. Drivers already on the model stay exactly where they are
until moved. The live prediction treats the model as a closed box of its outside size, and says so: the real response
comes from a simulation. Ports and passive radiators are part of the model, so they aren't added here."""
from __future__ import annotations

import copy
import logging

import numpy as np
from PySide6.QtWidgets import QLabel, QMessageBox

from speakersim.geometry import openings, placement
from speakersim.geometry import wizard_design as wd
from speakersim.geometry import wizard_elements as we

from .. import theme
from ..units import fmt_len
from .design_wizard import DEFAULT_WOOFER, DesignWizard, TypeCard, _clear_form, _dim
from .imported_place import ModelPlacement, pack

log = logging.getLogger(__name__)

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


class ImportedDesignWizard(ModelPlacement, DesignWizard):
    """Edit the drivers of an imported model with the design wizard. `surface`: the model as shown (points in m,
    triangles), in the project's coordinates."""

    def __init__(self, project, surface, units="in", parent=None, start="driver"):
        self.model_pts = np.asarray(surface.points, float)
        self.model_tris = np.asarray(surface.tris, int)
        self.lo, self.size = model_frame(self.model_pts)
        self.stl = getattr(getattr(project, "enclosure", None), "kind", "stl") == "stl"
        self._init_places(surface)
        self._unseated = []
        self.real_insts = []
        super().__init__(units=units, parent=parent, edit=project, start=start)
        self.setWindowTitle("Drivers for your model")
        for lab in self.findChildren(QLabel):
            if "(in the auto-sized box)" in lab.text():
                lab.setText(lab.text().replace("(in the auto-sized box)", "(as a closed box of your model's size)"))
            elif lab.text() == "Enclosure":
                lab.setText("Placement")
        self.enc_hint.setText("Put each driver on one of your model's holes, or on any wall. Your model itself stays as "
                              "imported.")
        self.cap3d = next((w for w in self.findChildren(QLabel) if w.text().startswith("3D · drag a driver")), None)
        self._say()
        self.drag.clicked.connect(self._clicked3d)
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
            u, v = openings.plane_axes(d.axis)
            e["mount_at"] = {"kind": "place", "key": "fixed", "across": 0.0, "up": 0.0, "flip": False,
                             "mount": getattr(d, "mount", "wall") or "wall",
                             "at": pack({"center": d.center, "fire": d.axis, "u": u, "v": v, "wall": WALL})}
            e.pop("_fixed", None)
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
        n = len(self.holes)
        self.el_note.setText(("Add the drivers that go on your model. " if not self.c.elements else "")
                             + (f"Your model has {n} hole{'s' if n != 1 else ''}: a new driver takes the free one "
                                "that fits it best. " if n else "New drivers go on a panel of your model. ")
                             + "Change that on the next step. Ports and openings come from your model.")

    def _dup_el(self):
        before = [id(e) for e in self.c.elements]
        super()._dup_el()
        for e in self.c.elements:
            if id(e) not in before:
                e["mount_at"] = None          # a copy needs a place of its own
                e.pop("_fixed", None)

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
        if self._assign_places():
            self._build_place_controls()          # they were built before the drivers had places
        super()._refresh_enclosure()
        self._seat_all()

    def _seat_all(self):
        """Seat every driver of the stand-in box on the model; flag the ones with nothing to mount on."""
        out, bad = [], []
        for ins in self.insts or []:
            fixed = self._placed(self._el(ins.get("id")), ins)
            if fixed is not None:
                r = dict(ins)
                r["center"], r["axis"] = [float(x) for x in fixed[0]], [float(x) for x in fixed[1]]
                r["mount"] = fixed[2] if self.stl else "wall"
                m = self._el(ins.get("id"))["mount_at"]
                hole = self._place_of(m.get("key")) if not (m.get("across") or m.get("up")) else None
                old = next((d for d in self.editing.drivers if d.id == ins.get("id")), None)
                # a STEP model's solid is cut for the driver unless it has the hole already; STL models are not cut
                if self.stl:
                    r["cut_hole"] = False
                elif m["key"] == "fixed" and old is not None:
                    r["cut_hole"] = bool(old.cut_hole)
                else:
                    r["cut_hole"] = not (hole is not None and hole.get("through"))
                    if r["cut_hole"]:
                        r["hole_depth"] = max(0.03, m["at"]["wall"] + 0.012)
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
        errors, warns = self._place_checks()
        warns += [f"{n}: no panel of your model there (an opening?). Move it onto a panel." for n in bad]
        self._errors = list(getattr(self, "_errors", None) or []) + errors
        t = theme.current()
        mine = [f"<span style='color:{col};font-weight:700'>!</span>&nbsp; {m}"
                for col, msgs in ((t.error, errors), (t.warn, warns)) for m in msgs]
        if mine:                                   # first: this step is about where the drivers go
            self.checks.setText("<br>".join(mine + [self.checks.text()]))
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
                     and self._is_placed(e)]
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
        if getattr(self, "_pd", None) is None:       # drawn in the stand-in box's frame (the drag planes)
            faces = np.hstack([np.full((len(self.model_tris), 1), 3), self.model_tris]).ravel()
            self._pd = pv.PolyData(self.model_pts - self.lo, faces).compute_normals(split_vertices=True,
                                                                                    feature_angle=30)
            self._edges = self._pd.extract_feature_edges(35, boundary_edges=True, manifold_edges=False,
                                                         non_manifold_edges=False)
        pd, fe = self._pd, self._edges
        from ..viewport.lighting import CABINET
        v.add_mesh(pd, color=t.enclosure, opacity=0.6, smooth_shading=True, pickable=False, **CABINET)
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
            uid = ins.get("id")
            e = self._el(uid)
            wall = e["mount_at"]["at"]["wall"] if self._is_placed(e) else WALL
            lift = float(ins.get("thickness", 0.01)) / 2 if ins.get("mount") == "behind" else 0.5 * wall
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
            if self._is_placed(e):
                m = e["mount_at"]
                pl = self._now(m)
                groups[uid] = ({"c": front, "u": pl["u"], "v": pl["v"]}, None, acts,
                               (m.get("across", 0.0), m.get("up", 0.0)))
            elif e is not None and uid in pos:
                groups[uid] = (e["face"], outer, acts, tuple(pos[uid]))
        self.drag.set_targets(groups)
        self._draw_marks(v, t)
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
