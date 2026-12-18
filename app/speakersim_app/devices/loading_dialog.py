"""What sits in front of one driver, in one place: a horn, a waveguide, a slotted horn (a horn with a slotted
phase plug in its throat) or a slotted cover (slot loading) on the baffle, and a phase plug picked by name.

The combinations follow what can be built:
- horn or waveguide + phase plug: the plug sits in front of the cone or dome, the horn's throat over it;
- slotted horn: a horn (rectangular to start with) whose throat holds a phase plug that leaves slots around it,
  as on pro mid horns; it always has a plug (ring slots unless another is picked);
- slotted cover: its plate and chamber already squeeze the sound into the slots, so it takes no plug and no horn;
- phase plug types by driver: cone drivers (woofers, mid-woofers) take a bullet, dust-cap, conformal or ring-slot
  plug; a dome tweeter a center plug or a ring-slot plug over the dome; a compression driver's plug is inside it:
  the one it was bought with, or a central exit / ring slots at Smith's radii in a driver you design (the compression
  driver designer saves it to the library and the placement switches to it).

The detailed designers (HornDialog, CoverDialog, PlugDialog, CDDialog) are opened from here; this dialog holds the
choice and returns the records (horn, device = phase plug, cover, and driver_id when a new compression driver was
designed)."""
from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QLabel,
                               QMessageBox, QPushButton, QRadioButton, QVBoxLayout)

FRONT = [("none", "Nothing in front", "The driver radiates straight from the baffle."),
         ("horn", "Horn", "A flared horn (exponential, tractrix, conical): loads the driver for more level and "
                          "controls the beam from where its mouth takes over."),
         ("waveguide", "Waveguide", "A shallow constant-directivity waveguide (oblate spheroid, R-OSSE or "
                                    "rectangular): smooth, even coverage with a little gain."),
         ("slotted", "Slotted horn", "A horn with a phase plug in its throat, as on pro mid horns: the plug "
                                     "leaves slots that bring the sound from the whole cone or dome into the horn "
                                     "in step, then it flares out. Pick the plug below."),
         ("cover", "Slotted cover", "A flat plate with slots over the cone and a small chamber behind it (slot "
                                    "loading, as on some pro loudspeakers): no horn, the slots are the outlet.")]

# the slotted phase plug a slotted horn carries, by driver family
SLOT_PLUG = {"woofer": "rings", "tweeter": "dome_ring"}

HORNS = ("horn", "waveguide", "slotted")     # front choices designed in the horn designer

# a compression driver's own phase plug, by name: (key, name, slots); "builtin" keeps the driver as bought
CD_PLUGS = [("builtin", "Built in (the driver as bought)", None),
            ("cd0", "Central exit (designed driver)", 0),
            ("cd1", "One ring slot at Smith's radius (designed driver)", 1),
            ("cd2", "Two ring slots at Smith's radii (designed driver)", 2),
            ("cd3", "Three ring slots at Smith's radii (designed driver)", 3)]
CD_TEXT = {"builtin": "The phase plug inside the driver you picked: the datasheet's driver, unchanged.",
           "cd0": "One round exit in the middle: simple, but the paths from the diaphragm's edge are longer, so the "
                  "top octave cancels earlier.",
           "cd1": "One annular slot where the chamber's first radial mode has no pressure (Smith 1953): the first "
                  "chamber mode is not excited.",
           "cd2": "Two annular slots at Smith's radii: the first two chamber modes stay quiet, the usual 1in design.",
           "cd3": "Three annular slots: smoother to the top on larger diaphragms (1.4in and up)."}


def horn_family(rec: dict | None) -> str | None:
    """'horn', 'waveguide' or 'slotted' for a horn record (None: no horn)."""
    if not rec:
        return None
    if rec.get("family") in ("horn", "waveguide", "slotted"):     # the family the user picked
        return rec["family"]
    if rec.get("kind") == "rect" or rec.get("profile") in ("os", "rosse"):
        return "waveguide"
    return "horn"


def plug_kind(drv) -> str:
    """Which plug family fits the driver: 'woofer' (cone), 'tweeter' (dome) or 'compression' (inside it)."""
    return {"woofer": "woofer", "tweeter": "tweeter", "compression": "compression"}.get(drv.kind, "")


class LoadingDialog(QDialog):
    """Choose and design what is in front of one driver. records(): {"horn", "device", "cover"[, "driver_id"]}."""

    def __init__(self, drv, inst, units: str, parent=None, f_low: float | None = None, references=None,
                 measurement=None, need_front: bool = False):
        super().__init__(parent)
        self.setWindowTitle(f"Horn, waveguide, slots and phase plug · {inst.label}")
        self.drv, self.units, self.f_low = drv, units, f_low
        self.refs, self.meas = references, measurement
        self.need_front = need_front            # a compression driver always needs a horn or waveguide
        self.inst = inst
        self.new_driver_id = None
        self.rec = {"horn": getattr(inst, "horn", None), "device": getattr(inst, "device", None),
                    "cover": getattr(inst, "cover", None)}
        self.setMinimumWidth(640)
        root = QVBoxLayout(self)
        intro = QLabel("Pick what sits in front of the driver on the baffle, design it, and pick a phase plug by "
                       "name. Only combinations that can be built are offered.")
        intro.setWordWrap(True); intro.setObjectName("dim")
        root.addWidget(intro)

        box = QFrame(); box.setObjectName("card")
        g = QGridLayout(box); g.setContentsMargins(14, 10, 14, 10); g.setVerticalSpacing(6)
        self.group = QButtonGroup(self)
        self.radios = {}
        for i, (k, name, why) in enumerate(FRONT):
            rb = QRadioButton(name)
            rb.setToolTip(why[:60])
            self.group.addButton(rb, i)
            self.radios[k] = rb
            g.addWidget(rb, 2 * i, 0)
            lab = QLabel(why); lab.setWordWrap(True); lab.setObjectName("dim")
            g.addWidget(lab, 2 * i + 1, 0, 1, 2)
        self.front_sum = QLabel(""); self.front_sum.setWordWrap(True)
        self.front_btn = QPushButton("Design…"); self.front_btn.setAutoDefault(False)
        self.front_btn.clicked.connect(self._design_front)
        g.addWidget(self.front_sum, 2 * len(FRONT), 0)
        g.addWidget(self.front_btn, 2 * len(FRONT), 1)
        g.setColumnStretch(0, 1)
        root.addWidget(box)

        pbox = QFrame(); pbox.setObjectName("card")
        pg_ = QGridLayout(pbox); pg_.setContentsMargins(14, 10, 14, 10)
        pg_.addWidget(QLabel("Phase plug"), 0, 0)
        self.plug = QComboBox()
        self.plug.setToolTip("Phase plug type, by name")
        self.kind = plug_kind(drv)
        if self.kind == "compression":
            for k, name, _n in CD_PLUGS:
                self.plug.addItem(name, k)
        else:
            from speakersim.geometry import device as devmod
            self.plug.addItem("No phase plug", "none")
            for k, name, _w in devmod.plug_types(self.kind):
                self.plug.addItem(name, k)
        self.plug_btn = QPushButton("Fine-tune…"); self.plug_btn.setAutoDefault(False)
        self.plug_btn.setToolTip("Shape the plug in the phase plug designer")
        self.plug_btn.clicked.connect(self._design_plug)
        pg_.addWidget(self.plug, 0, 1); pg_.addWidget(self.plug_btn, 0, 2)
        self.plug_sum = QLabel(""); self.plug_sum.setWordWrap(True); self.plug_sum.setObjectName("dim")
        pg_.addWidget(self.plug_sum, 1, 0, 1, 3)
        pg_.setColumnStretch(1, 1)
        root.addWidget(pbox)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        root.addWidget(bb)

        cur = "cover" if self.rec["cover"] else (horn_family(self.rec["horn"]) or "none")
        if need_front and cur in ("none", "cover"):
            cur = "waveguide"
        self.radios[cur].setChecked(True)
        self._select_plug_item()
        if need_front:
            self.radios["none"].setEnabled(False)
            self.radios["cover"].setEnabled(False)
        if self.kind not in SLOT_PLUG:              # a compression driver's slots are inside it
            self.radios["slotted"].setEnabled(False)
            self.radios["slotted"].setToolTip("Its own phase plug is already slotted: pick Horn")
        self.group.idToggled.connect(lambda *_: self._sync())
        self.plug.currentIndexChanged.connect(self._plug_chosen)
        from ..explain import tag
        for k, key in (("horn", "device:horn"), ("waveguide", "device:horn"), ("slotted", "device:horn"),
                       ("cover", "device:cover")):
            tag(self.radios[k], key)
        tag(self.plug, "device:phase_plug"); tag(self.plug_btn, "device:phase_plug")
        self._sync()

    # ------------------------------------------------------------------ state
    def front(self) -> str:
        return next(k for k, rb in self.radios.items() if rb.isChecked())

    def _select_plug_item(self):
        self.plug.blockSignals(True)
        if self.kind == "compression":
            self.plug.setCurrentIndex(0)
        elif self.rec["device"]:
            from speakersim.geometry import device as devmod
            try:
                k = devmod.plug_type_of(devmod.from_record(self.rec["device"]), self.kind)
            except ValueError:
                k = None
            self.plug.setCurrentIndex(max(1, self.plug.findData(k)))
        else:
            self.plug.setCurrentIndex(0)
        self.plug.blockSignals(False)

    def _geom(self):
        """The cone (woofer) or estimated dome (tweeter) a plug is fitted to; None if there is none."""
        try:
            if self.kind == "woofer":
                from .plug_dialog import driver_cone
                return driver_cone(self.drv, self._inst())
            if self.kind == "tweeter":
                from speakersim.geometry import front_plug as fpm
                fp = fpm.for_driver(self.drv, None, getattr(self.inst, "seal_radius", None))
                return fp.geom if fp else None
        except (ValueError, KeyError):
            return None
        return None

    def _sync(self):
        from speakersim.geometry import horn as hornmod, cover as covmod
        from ..panels import plug_text as pt
        f = self.front()
        if f in HORNS and horn_family(self.rec["horn"]) not in (f, None):
            self.rec["horn"] = None                 # switching horn <-> waveguide starts a fresh design
        if f == "slotted":
            self._ensure_slot_plug()
        txt = "Nothing is fitted."
        try:
            if f in HORNS:
                txt = (pt.describe_horn(hornmod.from_record(self.rec["horn"]), self.units) if self.rec["horn"]
                       else f"No {'slotted horn' if f == 'slotted' else f} designed yet: press Design.")
            elif f == "cover":
                txt = (pt.describe_cover(covmod.from_record(self.rec["cover"]), self.units) if self.rec["cover"]
                       else "No slotted cover designed yet: press Design.")
        except (ValueError, KeyError):
            txt = "Unreadable: open the designer."
        self.front_sum.setText(txt)
        self.front_btn.setEnabled(f != "none")
        slotted = f == "cover"
        self.plug.setEnabled(not slotted and self.plug.count() > 1)
        key = self.plug.currentData()
        if slotted:
            self.plug_sum.setText("A slotted cover's plate and slots already do the phase plug's job.")
        elif f == "slotted" and key in (None, "none"):
            self.plug_sum.setText("A slotted horn needs its plug: pick one.")
        elif self.kind == "compression":
            self.plug_sum.setText(CD_TEXT.get(key, ""))
        elif key == "none":
            self.plug_sum.setText("The " + ("cone" if self.kind == "woofer" else "dome") + " radiates into the "
                                  + ("horn throat" if f in ("horn", "waveguide") else "room") + " directly.")
        else:
            from speakersim.geometry import device as devmod
            what = next((w for k, _n, w in devmod.plug_types(self.kind) if k == key), "")
            try:
                size = pt.describe(devmod.from_record(self.rec["device"]), self.units) if self.rec["device"] else ""
            except ValueError:
                size = ""
            note = (" The tweeter stays a flat piston in the simulation; the plug is placed over an estimated "
                    "dome." if self.kind == "tweeter" else "")
            self.plug_sum.setText(what + (f"<br><b>{size}.</b>" if size else "") + note)
        self.plug_btn.setVisible(self.kind == "woofer")
        self.plug_btn.setEnabled(self.kind == "woofer" and not slotted and key not in (None, "none"))
        if self.kind == "compression":
            self.plug_btn.setVisible(False)

    def _plug_chosen(self, *_):
        key = self.plug.currentData()
        if self.kind == "compression":
            if key != "builtin":
                self._design_cd(dict((k, n) for k, _t, n in CD_PLUGS)[key])
        elif key == "none":
            self.rec["device"] = None
        else:
            from speakersim.geometry import device as devmod
            g = self._geom()
            if g is None:
                QMessageBox.warning(self, "Phase plug", "This driver has no cone or dome shape to fit a plug to.")
                self._select_plug_item()
            else:
                self.rec["device"] = devmod.template(key, g, xmax=float(self.drv.Xmax or 0.0005)).to_record()
        self._sync()

    def _ensure_slot_plug(self):
        """A slotted horn always carries a plug fitted to this driver (ring slots unless one is already picked)."""
        want = SLOT_PLUG.get(self.kind)
        if want is None:
            return
        from speakersim.geometry import device as devmod
        if self.rec["device"]:
            try:
                want = devmod.plug_type_of(devmod.from_record(self.rec["device"]), self.kind) or want
            except ValueError:
                pass
        else:
            g = self._geom()
            if g is None:
                return
            self.rec["device"] = devmod.template(want, g, xmax=float(self.drv.Xmax or 0.0005)).to_record()
        self.plug.blockSignals(True)
        self.plug.setCurrentIndex(max(0, self.plug.findData(want)))
        self.plug.blockSignals(False)

    def _inst(self, **over):
        d = dict(label=self.inst.label, driver_id=self.drv.id, center=list(getattr(self.inst, "center", [0, 0, 0])),
                 axis=list(getattr(self.inst, "axis", [0, 0, 1])), horn=self.rec["horn"], device=self.rec["device"],
                 cover=self.rec["cover"], seal_radius=getattr(self.inst, "seal_radius", None),
                 thickness=getattr(self.inst, "thickness", 0.01), mount=getattr(self.inst, "mount", "wall"))
        for k in ("cone", "rotation", "id"):
            if hasattr(self.inst, k):
                d[k] = getattr(self.inst, k)
        d.update(over)
        return SimpleNamespace(**d)

    def _design_front(self):
        f = self.front()
        if f in HORNS:
            from .horn_dialog import HornDialog
            dlg = HornDialog(self.drv, self._inst(), self.units, self, f_low=self.f_low, references=self.refs,
                             measurement=self.meas, family=f)
            if dlg.exec():
                self.rec["horn"] = dict(dlg.result_record(), family=f)
                if self.rec["horn"] is None and not self.need_front:
                    self.radios["none"].setChecked(True)
        elif f == "cover":
            from .cover_dialog import CoverDialog
            dlg = CoverDialog(self.drv, self._inst(), self.units, self, references=self.refs, measurement=self.meas)
            if dlg.exec():
                self.rec["cover"] = dlg.result_record()
                if self.rec["cover"] is None:
                    self.radios["none"].setChecked(True)
        self._sync()

    def _design_plug(self):
        from .plug_dialog import PlugDialog
        dlg = PlugDialog(self.drv, self._inst(), self.units, self, references=self.refs, measurement=self.meas)
        if dlg.exec():
            self.rec["device"] = dlg.result_record()
            self._select_plug_item()
        self._sync()

    def _design_cd(self, slots: int):
        """A compression driver with this phase plug, in the designer; saved to the library, the placement uses it."""
        from .cd_dialog import CDDialog
        from speakersim.drivers import DriverLibrary
        rec = {"cd_design": {"slots": int(slots)}}
        if getattr(self.drv, "throat_diameter", None):
            rec["cd_design"]["throat_radius_mm"] = round(self.drv.throat_diameter * 500.0, 3)
        dlg = CDDialog(self.units, self, record=rec)
        if dlg.exec() and dlg.saved:
            lib = DriverLibrary()
            clash = next((r for r in lib.records() if r.get("id") == dlg.saved["id"]), None)
            if clash is not None and clash.get("builtin"):
                QMessageBox.warning(self, "Compression driver designer",
                                    f"“{clash.get('model', dlg.saved['id'])}” is a built-in entry: pick another name.")
            else:
                try:
                    lib.add(dlg.saved)
                    self.new_driver_id = dlg.saved["id"]
                    self.plug_sum.setText("")
                except Exception as e:  # noqa: BLE001
                    QMessageBox.warning(self, "Compression driver designer", str(e))
        if not self.new_driver_id:
            self.plug.blockSignals(True); self.plug.setCurrentIndex(0); self.plug.blockSignals(False)

    def accept(self):
        f = self.front()
        if f in HORNS and not self.rec["horn"]:
            self._design_front()
            if not self.rec["horn"]:
                return
        if f == "slotted" and (not self.rec["device"] or self.plug.currentData() == "none"):
            QMessageBox.warning(self, "Slotted horn", "This driver has no cone or dome shape to fit the slotted "
                                                      "plug to: pick Horn instead.")
            return
        if f == "cover" and not self.rec["cover"]:
            self._design_front()
            if not self.rec["cover"]:
                return
        super().accept()

    def records(self) -> dict:
        f = self.front()
        plug_on = self.kind in ("woofer", "tweeter") and f != "cover" and self.plug.currentData() != "none"
        out = {"horn": self.rec["horn"] if f in HORNS else None,
               "cover": self.rec["cover"] if f == "cover" else None,
               "device": self.rec["device"] if plug_on else None}
        if self.new_driver_id:
            out["driver_id"] = self.new_driver_id
        return out


def summary(inst) -> str:
    """One line: what is in front of a driver."""
    parts = []
    fam = horn_family(getattr(inst, "horn", None))
    if fam:
        parts.append("Slotted horn" if fam == "slotted" else fam.capitalize())
    if getattr(inst, "cover", None):
        parts.append("Slotted cover")
    if getattr(inst, "device", None) and fam != "slotted":
        parts.append("phase plug")
    txt = " + ".join(parts) if parts else "Nothing in front"
    return txt[:1].upper() + txt[1:]
