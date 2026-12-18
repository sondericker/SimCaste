"""Add or edit one element of a wizard design: a driver (woofer, midrange, tweeter, passive radiator) with its
panel and loading device, or a port (round or slot) with its panel."""
from __future__ import annotations

import copy
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from speakersim.geometry import wizard_design as wd
from speakersim.geometry import wizard_elements as we

from .. import theme
from ..explain import tag
from ..units import LENGTH


def driver_name(d) -> str:
    return f"{d.manufacturer} {d.model}".strip() + (" (placeholder)" if d.generic else "")


class ElementDialog(QDialog):
    """mode "driver", "radiator" (a driver dialog that starts on a passive radiator) or "port". element: the one
    to edit (a copy is edited); None adds new ones (result() returns a list: "How many" identical copies)."""

    def __init__(self, lib, c, units: str, parent=None, mode: str = "driver", element: dict | None = None):
        super().__init__(parent)
        self.lib, self.c, self.units = lib, c, units
        self.adding = element is None
        self.radiator = mode == "radiator"
        mode = "driver" if mode == "radiator" else mode
        self.mode = mode
        if element is None:
            if mode == "port":
                element = we.new_element("port", diameter=0.075, face="front")
            elif self.radiator:
                element = we.new_element("radiator", self._default_radiator(), face="front")
            else:
                element = we.new_element("woofer", self._default_driver(), face="front")
        self.e = copy.deepcopy(element)
        self._role_picked = False
        what = "port" if mode == "port" else ("passive radiator" if self.radiator else "driver")
        self.setWindowTitle(("Add a " if self.adding else "Edit the ") + what)
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        self.form = QFormLayout(); self.form.setHorizontalSpacing(14); self.form.setVerticalSpacing(10)
        v.addLayout(self.form)
        s, lab, dec = LENGTH[units]
        self._s, self._lab, self._dec = s, lab, dec
        locked = bool(self.e.get("locked"))
        if mode == "port":
            self.shape = QComboBox(); self.shape.addItem("Round tube", "round"); self.shape.addItem("Slot", "slot")
            self.shape.setCurrentIndex(0 if self.e.get("shape", "round") == "round" else 1)
            self.shape.currentIndexChanged.connect(self._sync)
            self.form.addRow("Shape", self.shape)
            self.diam = self._len_spin(self.e.get("diameter", 0.075), 0.01, 0.4)
            self.form.addRow("Diameter", self.diam)
            self.sw = self._len_spin(self.e.get("slot_w", 0.2), 0.01, 1.5)
            self.sh = self._len_spin(self.e.get("slot_h", 0.03), 0.005, 0.5)
            self.form.addRow("Slot width", self.sw)
            self.form.addRow("Slot height", self.sh)
            self.rot = QCheckBox("Turn the slot 90° (width runs up and down)")
            self.rot.setChecked(bool(self.e.get("rot90")))
            self.form.addRow("", self.rot)
            for w_ in (self.shape, self.diam, self.sw, self.sh, self.rot):
                tag(w_, "wiz:add_port")
            if locked:                       # the bandpass port: only its size
                self.shape.setEnabled(False)
        else:
            row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0)
            self.name = QLabel(""); self.name.setWordWrap(True)
            b = QPushButton("Choose from the library…"); b.setAutoDefault(False)
            b.clicked.connect(self._choose)
            tag(b, "wiz:add_driver")
            h.addWidget(self.name, 1); h.addWidget(b)
            self.form.addRow("Driver", row)
            self.role = QComboBox()
            self.role.currentIndexChanged.connect(self._role_changed)
            self.form.addRow("Role", self.role)
            tag(self.role, "wiz:roles")
            self.mount = QComboBox()
            self.mount.addItem("In its own sealed chamber (recommended)", True)
            self.mount.addItem("Open to the main box (no chamber)", False)
            self.mount.setToolTip("A chamber keeps the woofers' bass off the mid's cone")
            self.mount.currentIndexChanged.connect(self._mount_changed)
            self.mount_label = QLabel("Chamber")
            self.form.addRow(self.mount_label, self.mount)
            tag(self.mount, "wiz:mid_chamber")
            dev = QWidget(); hd = QHBoxLayout(dev); hd.setContentsMargins(0, 0, 0, 0)
            self.dev_text = QLabel(""); self.dev_text.setObjectName("dim"); self.dev_text.setWordWrap(True)
            self.dev_btn = QPushButton("Change…"); self.dev_btn.setAutoDefault(False)
            self.dev_btn.setToolTip("Horn, waveguide, slots or phase plug")
            self.dev_btn.clicked.connect(self._device)
            hd.addWidget(self.dev_text, 1); hd.addWidget(self.dev_btn)
            self.dev_label = QLabel("Loading device")
            self.form.addRow(self.dev_label, dev)
            tag(self.dev_btn, "device:horn")
            self.note = QLabel(""); self.note.setWordWrap(True); self.note.setObjectName("dim")
            self.form.addRow("", self.note)
        self.face = QComboBox()
        for f_ in wd.FACES:
            self.face.addItem(wd.FACE_NAMES[f_], f_)
        self.face.setCurrentIndex(max(0, self.face.findData(self.e.get("face", "front"))))
        self.face.setEnabled(not locked)
        self.form.addRow("Panel", self.face)
        tag(self.face, "wiz:faces")
        self.count = QSpinBox(); self.count.setRange(1, 12); self.count.setValue(1)
        self.count.setToolTip("Add several identical ones at once")
        self.count.valueChanged.connect(self._sync)
        if self.adding:
            self.form.addRow("How many", self.count)
        if locked:
            v.addWidget(QLabel("Part of the enclosure type: it stays, but you can change its model and what is in "
                               "front of it." if mode != "port" else "Part of the enclosure type: its size can "
                               "change, its place can't."))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Add" if self.adding else "OK")
        bb.accepted.connect(self._accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._sync()

    # ------------------------------------------------------------ helpers
    def _default_driver(self) -> str:
        for r in self.lib.records():
            if r["id"] == "generic-12-woofer":
                return r["id"]
        return next(r["id"] for r in self.lib.records() if r.get("kind") == "woofer")

    def _default_radiator(self) -> str:
        """The radiator the wizard recommends for this design's woofer (else the first one in the library)."""
        try:
            pid, _n = wd.recommended_radiator(self.lib.get(self.c.driver_id), self.lib, self.c.volume, self.c.fb)
            if pid:
                return pid
        except Exception:  # noqa: BLE001
            pass
        return next((r["id"] for r in self.lib.records() if r.get("kind") == "passive"), self._default_driver())

    def _len_spin(self, val, lo, hi):
        sp = QDoubleSpinBox(); sp.setDecimals(self._dec + 1); sp.setSuffix(f" {self._lab}")
        sp.setRange(lo / self._s, hi / self._s); sp.setValue(float(val) / self._s)
        sp.setKeyboardTracking(False)
        return sp

    def _drv(self):
        try:
            return self.lib.get(self.e["driver_id"])
        except Exception:  # noqa: BLE001
            return None

    def _sync(self, *_):
        if self.mode == "port":
            slot = self.shape.currentData() == "slot"
            for w_, show in ((self.diam, not slot), (self.sw, slot), (self.sh, slot), (self.rot, slot)):
                w_.setVisible(show)
                lb = self.form.labelForField(w_)
                if lb is not None:
                    lb.setVisible(show)
            return
        d = self._drv()
        self.name.setText(f"<b>{driver_name(d)}</b>" if d else "—")
        allowed = [r for r in we.roles_for(d) if r in we.allowed_roles(self.c) or self.e.get("locked")] if d else []
        if self.e.get("locked"):
            allowed = [self.e["role"]] if self.e["role"] in we.roles_for(d) else list(we.roles_for(d))[:1]
        self.role.blockSignals(True)
        self.role.clear()
        for r in allowed:
            self.role.addItem({"mid": "Midrange", "radiator": "Passive radiator (tunes the box)"}
                              .get(r, we.ROLE_NAMES[r]), r)
        if self.e["role"] not in allowed and allowed:
            self.e["role"] = allowed[0]
        self.role.setCurrentIndex(max(0, self.role.findData(self.e["role"])))
        self.role.setEnabled(len(allowed) > 1 and not self.e.get("locked"))
        self.role.blockSignals(False)
        rad = self.e["role"] == "radiator"
        cone_mid = self.e["role"] == "mid" and d is not None and d.kind not in ("tweeter", "compression")
        self.mount.setVisible(cone_mid)
        self.mount_label.setVisible(cone_mid)
        self.mount.blockSignals(True)
        self.mount.setCurrentIndex(0 if we.has_chamber(self.e) or self.e["role"] != "mid" else 1)
        self.mount.blockSignals(False)
        self.dev_label.setVisible(not rad)
        self.dev_text.parentWidget().setVisible(not rad)
        from ..devices.loading_dialog import summary
        self.dev_text.setText(summary(SimpleNamespace(horn=self.e.get("horn"), cover=self.e.get("cover"),
                                                      device=self.e.get("device"))))
        t = theme.current()
        msg = ""
        if d is None:
            msg = "Choose a driver."
        elif not allowed:
            msg = f"<span style='color:{t.warn}'>This driver can't be added to this enclosure type.</span>"
        elif d.kind == "compression":
            msg = "A compression driver needs a horn or waveguide: one is fitted, change it under Loading device."
        elif d.generic:
            msg = (f"<span style='color:{t.warn}'>Placeholder: typical values for a driver of this size, not a "
                   "real model. Fine for exploring; choose a real driver from the library before you build.</span>")
        if rad and d is not None:
            n = self.count.value() if self.adding and hasattr(self, "count") else 0
            extra = [self.e] * n
            pr = we.radiator_area_note(we.radiator_area_ratio(self.c, self.lib, extra))
            if pr:
                msg = (msg + "<br>" if msg else "") + pr
        self.note.setText(msg)
        self.note.setTextFormat(Qt.RichText)

    def _mount_changed(self, *_):
        self.e["own_chamber"] = bool(self.mount.currentData())
        self._sync()

    def _role_changed(self, *_):
        r = self.role.currentData()
        if r:
            self._role_picked = True
            self.e["role"] = r
            if r == "radiator":
                self.e.update(horn=None, cover=None, device=None)
            self.e.setdefault("chamber", None)
            if r == "mid":
                self.e.setdefault("own_chamber", True)
            self.e.setdefault("fb", None)
        self._sync()

    def _choose(self):
        from ..panels.driver_library import DriverLibraryDialog
        # open on the kind of driver this element plays (a new element starts on every type until a role is picked)
        cat = 6 if self.radiator else (0 if self.adding and not self._role_picked else
                                       {"tweeter": 5, "radiator": 6, "mid": 3}.get(self.e["role"], 0))
        d0 = self._drv()
        if cat == 5 and d0 is not None and d0.kind == "compression":
            cat = 4
        dlg = DriverLibraryDialog(self, select_id=self.e.get("driver_id"), category=cat)
        if dlg.exec() and dlg.chosen_id:
            from speakersim.drivers import DriverLibrary
            self.lib = DriverLibrary()
            d = self.lib.get(dlg.chosen_id)
            self.e["driver_id"] = d.id
            # keep a role the user picked under Role if the new driver can play it
            fresh = self.adding and not self._role_picked and not (self.radiator and d.kind == "passive")
            if fresh or self.e["role"] not in we.roles_for(d):
                self.e["role"] = we.default_role(d)
            if d.kind == "passive":
                self.e.update(horn=None, cover=None, device=None)
            self._ensure_horn()
            self._sync()

    def _ensure_horn(self):
        d = self._drv()
        if d is not None and d.kind == "compression" and not self.e.get("horn"):
            self.e["horn"] = wd.tweeter_horn_preset("rect", d)

    def _device(self):
        from ..devices.loading_dialog import LoadingDialog
        d = self._drv()
        if d is None:
            return
        inst = SimpleNamespace(label=we.ROLE_NAMES[self.e["role"]], driver_id=d.id, center=[0, 0, 0],
                               axis=[0, 0, 1], horn=self.e.get("horn"), device=self.e.get("device"),
                               cover=self.e.get("cover"))
        f_low = self.c.xo_freq if self.e["role"] in ("tweeter", "mid") else None
        dlg = LoadingDialog(d, inst, self.units, self, f_low=f_low, need_front=d.kind == "compression")
        if not dlg.exec():
            return
        r = dlg.records()
        if r.get("driver_id"):                     # a compression driver designed in the dialog
            from speakersim.drivers import DriverLibrary
            self.lib = DriverLibrary()
            self.e["driver_id"] = r["driver_id"]
        self.e["horn"], self.e["cover"], self.e["device"] = r["horn"], r["cover"], r["device"]
        self._ensure_horn()
        self._sync()

    # ------------------------------------------------------------ result
    def _accept(self):
        self.e["face"] = self.face.currentData()
        if self.mode == "port":
            self.e["shape"] = self.shape.currentData()
            self.e["diameter"] = self.diam.value() * self._s
            self.e["slot_w"] = self.sw.value() * self._s
            self.e["slot_h"] = self.sh.value() * self._s
            self.e["rot90"] = self.rot.isChecked()
        else:
            d = self._drv()
            if d is None or self.role.count() == 0:
                return
            self._ensure_horn()
        self.accept()

    def result_elements(self) -> list:
        """The edited element ([one]) or the new ones (identical copies, each with its own id)."""
        if not self.adding:
            return [self.e]
        out = []
        for _ in range(self.count.value()):
            e = copy.deepcopy(self.e)
            e["uid"] = we._uid()
            e["pos"] = None
            out.append(e)
        return out
