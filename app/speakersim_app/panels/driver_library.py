"""Driver library manager: browse, add, edit, duplicate, import/export drivers.

Values are entered in datasheet units (the JSON record format of drivers/library.py).
Every edit is validated live through Driver.complete(): derived parameters,
consistency warnings and errors are shown before saving. Built-in drivers are
read-only (duplicate one to change it); user drivers live in the per-user file.
"""
from __future__ import annotations

import json
import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFileDialog, QFormLayout, QGridLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QScrollArea, QSplitter, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from speakersim.drivers import DriverLibrary
from speakersim.drivers.library import TYPICAL_ROLES, record_to_driver, typical_role

from .. import theme

GROUPS = [
    ("Identity", [("manufacturer", "Manufacturer", None), ("model", "Model", None), ("id", "Library id", None),
                  ("kind", "Type", None), ("typical_role", "Typical role", None)]),
    ("Thiele-Small", [("Fs_Hz", "Fs", "Hz"), ("Re_ohm", "Re", "Ω"), ("Le_mH", "Le", "mH"), ("L2_mH", "L2", "mH"),
                      ("R2_ohm", "R2", "Ω"), ("Qms", "Qms", ""),
                      ("Qes", "Qes", ""), ("Qts", "Qts", ""), ("Vas_L", "Vas", "L"), ("Sd_cm2", "Sd", "cm²"),
                      ("Mms_g", "Mms", "g"), ("Cms_mm_per_N", "Cms", "mm/N"), ("Bl_Tm", "Bl", "T·m"),
                      ("Rms_kg_s", "Rms", "kg/s"), ("nominal_impedance_ohm", "Nominal Z", "Ω")]),
    ("Physical and limits", [("nominal_diameter_mm", "Nominal diameter", "mm"), ("cutout_diameter_mm", "Cutout", "mm"),
                           ("mounting_depth_mm", "Mounting depth", "mm"), ("displacement_volume_L", "Displacement", "L"),
                           ("Xmax_mm", "Xmax (one-way)", "mm"), ("Xmech_mm", "Xmech", "mm"),
                           ("max_added_mass_g", "Max add-on mass", "g"),
                           ("power_aes_W", "Power (AES)", "W"), ("sensitivity_dB", "Sensitivity", "dB")]),
    ("Compression driver", [("throat_diameter_mm", "Throat diameter", "mm"),
                            ("pwt_sensitivity_dB", "PWT sensitivity", "dB/1mW"), ("f_low_Hz", "Low corner", "Hz"),
                            ("f_high_Hz", "High corner", "Hz"), ("front_chamber_cm3", "Front chamber", "cm³"),
                            ("rear_chamber_cm3", "Rear chamber", "cm³"), ("plug_length_mm", "Plug channel length", "mm"),
                            ("chamber_exit_radius_mm", "Central exit radius", "mm")]),
]
TEXT_FIELDS = {"manufacturer", "model", "id", "kind", "typical_role"}
# cone shape (geometry/cone.py ConeShape, stored as the record's "cone" dict in mm; radii shown as diameters)
CONE_FIELDS = [("depth_mm", "Cone depth", "mm", 1.0), ("cap_radius_mm", "Dust cap diameter", "mm", 2.0),
               ("cap_height_mm", "Dust cap height", "mm", 1.0), ("surround_width_mm", "Surround width", "mm", 1.0),
               ("roll_mm", "Surround roll height", "mm", 1.0), ("vc_radius_mm", "Voice coil diameter", "mm", 2.0)]
CONE_CHOICES = [("cap", "Dust cap", ["dome", "inverted", "flat", "none"]),
                ("profile", "Cone profile", ["straight", "curved"]),
                ("source", "Shape data", ["measured", "datasheet", "estimated"])]
KINDS = ["woofer", "tweeter", "passive", "compression"]      # Driver.kind values (drivers/model.py)


def nominal_size_mm(rec: dict):
    """The size a driver is known by (mm): the cone's nominal diameter, a tweeter's dome (not its faceplate), a
    compression driver's throat; None if the record doesn't say."""
    size = rec.get("nominal_diameter_mm")
    if rec.get("kind") == "tweeter" and rec.get("Sd_cm2"):
        size = 20 * (rec["Sd_cm2"] / 3.1416) ** 0.5
    elif rec.get("kind") == "compression" and rec.get("throat_diameter_mm"):
        size = rec["throat_diameter_mm"]
    return size


# (header, tooltip, number format; None: text, "small": a volume that can be tiny). Sizes in the datasheet's units.
COLUMNS = [("Maker", "Manufacturer", None), ("Model", "Model", None),
           ("Size", "Inches: cone, dome (tweeter) or throat (horn driver)", "{:.1f}\""),
           ("Role", "What the driver is usually used for", None),
           ("Z", "Nominal impedance (Ω)", "{:.0f} Ω"),
           ("Re", "Voice coil DC resistance (Ω)", "{:.2f}"), ("Fs", "Free-air resonance (Hz)", "{:.1f}"),
           ("Qts", "Total Q at Fs", "{:.2f}"), ("Qes", "Electrical Q at Fs", "{:.2f}"),
           ("Vas L", "Equivalent compliance volume (liters)", "small"),
           ("Sd cm²", "Effective piston area (cm²)", "{:.0f}"), ("Xmax mm", "Linear excursion, one way (mm)", "{:.1f}"),
           ("Bl T·m", "Force factor (T·m)", "{:.1f}"), ("Mms g", "Moving mass incl. air load (g)", "{:.1f}"),
           ("SPL dB", "Sensitivity from the datasheet (2.83 V or 1 W, 1 m)", "{:.1f}"),
           ("Pe W", "Rated power, AES / IEC (W)", "{:.0f}"), ("Data", "Where the data comes from", None)]


class _NumItem(QTableWidgetItem):
    """Sorts by the number behind the text when there is one."""

    def __lt__(self, other):
        a, b = self.data(Qt.UserRole + 1), other.data(Qt.UserRole + 1)
        if a is not None and b is not None:
            return float(a) < float(b)
        if (a is None) != (b is None):
            return a is not None
        return self.text().lower() < other.text().lower()


def _fmt_small(v) -> str:
    """A volume in liters that can be tiny (a tweeter's Vas is a few hundredths of a liter)."""
    v = float(v)
    return f"{v:.0f}" if abs(v) >= 10 else (f"{v:.1f}" if abs(v) >= 0.1 else f"{v:.2f}")


class DriverLibraryDialog(QDialog):
    def __init__(self, parent=None, select_id=None, category: int = 0):
        super().__init__(parent)
        self.setWindowTitle("Driver library")
        from .. import theme as _th
        _th.fit_to_screen(self, 1480, 880)
        self.lib = DriverLibrary()
        self.current = None  # record dict being edited
        self.read_only = True
        self.chosen_id = None
        root = QHBoxLayout(self)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split)
        # ---- list
        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 6, 0)
        frow = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search model or maker…")
        self.cat = QComboBox(); self.cat.addItems(["All types", "Subwoofers", "Woofers and mid-bass", "Midrange",
                                                    "Compression drivers", "Tweeters", "Passive radiators"])
        self.maker = QComboBox()
        self.quality = QComboBox(); self.quality.addItems(["Any data", "Datasheet (verified)", "Unverified", "Placeholder"])
        for w in (self.search,):
            w.textChanged.connect(lambda *_: self._fill())
        for w in (self.cat, self.maker, self.quality):
            w.currentIndexChanged.connect(lambda *_: self._fill())
        frow.addWidget(self.search, 2); frow.addWidget(self.cat, 1)
        lv.addLayout(frow)
        frow2 = QHBoxLayout(); frow2.addWidget(self.maker, 1); frow2.addWidget(self.quality, 1)
        lv.addLayout(frow2)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([c[0] for c in COLUMNS])
        for i, c in enumerate(COLUMNS):
            self.table.horizontalHeaderItem(i).setToolTip(c[1])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(True)
        self.table.itemSelectionChanged.connect(self._select)
        from ..explain import tag
        tag(self.table, "panel:driver_table")
        lv.addWidget(self.table, 1)
        self.count = QLabel(""); self.count.setObjectName("dim"); lv.addWidget(self.count)
        row = QHBoxLayout()
        for txt, fn in (("New", self._new), ("Duplicate", self._duplicate), ("Delete", self._delete)):
            b = QPushButton(txt); b.clicked.connect(fn); b.setAutoDefault(False); row.addWidget(b)
            setattr(self, f"b_{txt.lower()}", b)
        lv.addLayout(row)
        row2 = QHBoxLayout()
        b = QPushButton("Import datasheet PDF…"); b.setObjectName("primary"); b.setAutoDefault(False)
        b.clicked.connect(self._import_pdf); row2.addWidget(b)
        self.b_import_pdf = b
        for txt, fn in (("Import JSON…", self._import), ("Export…", self._export)):
            b = QPushButton(txt); b.clicked.connect(fn); b.setAutoDefault(False); row2.addWidget(b)
            setattr(self, "b_import_json" if txt.startswith("Import") else "b_export", b)
        lv.addLayout(row2)
        self.b_design_cd = QPushButton("Design a compression driver…"); self.b_design_cd.setAutoDefault(False)
        self.b_design_cd.setToolTip("Chamber, phase plug and motor, solved in 2D")
        self.b_design_cd.clicked.connect(self._design_cd)
        lv.addWidget(self.b_design_cd)
        split.addWidget(left)
        # ---- editor
        right = QWidget(); rv = QVBoxLayout(right)
        self.title = QLabel(""); self.title.setObjectName("h1")
        rv.addWidget(self.title)
        self.badge = QLabel(""); self.badge.setObjectName("dim")
        rv.addWidget(self.badge)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QScrollArea.NoFrame)
        host = QWidget(); grid = QGridLayout(host); grid.setSpacing(12)
        self.fields = {}
        for gi, (gname, items) in enumerate(GROUPS):
            box = QGroupBox(gname); form = QFormLayout(box)
            for key, label, unit in items:
                if key == "kind":
                    w = QComboBox(); w.addItems(KINDS)
                    w.currentTextChanged.connect(self._changed)
                elif key == "typical_role":
                    w = QComboBox(); w.addItem("Automatic (from type, size and Fs)", "")
                    for rk, rname in TYPICAL_ROLES.items():
                        w.addItem(rname, rk)
                    w.currentTextChanged.connect(self._changed)
                else:
                    w = QLineEdit()
                    if key not in TEXT_FIELDS:
                        w.setPlaceholderText("—")
                    w.textEdited.connect(self._changed)
                self.fields[key] = w
                from ..explain import tag
                tag(w, f"param:{key}")

                form.addRow(f"{label}" + (f" ({unit})" if unit else ""), w)
                tag(form.labelForField(w), f"param:{key}")
            grid.addWidget(box, gi // 2, gi % 2)
        # compression drivers: a datasheet plane-wave-tube curve (FRD) for the source model
        prow = QHBoxLayout()
        self.b_pwt = QPushButton("PWT curve…"); self.b_pwt.setAutoDefault(False)
        self.b_pwt.clicked.connect(self._load_pwt)
        self.b_pwt_clear = QPushButton("Remove curve"); self.b_pwt_clear.setAutoDefault(False)
        self.b_pwt_clear.clicked.connect(self._clear_pwt)
        self.pwt_note = QLabel(""); self.pwt_note.setObjectName("dim"); self.pwt_note.setWordWrap(True)
        prow.addWidget(self.b_pwt); prow.addWidget(self.b_pwt_clear); prow.addWidget(self.pwt_note, 1)
        self.pwt_box = QWidget(); self.pwt_box.setLayout(prow)
        tag(self.b_pwt, "param:pwt_curve"); tag(self.b_pwt_clear, "param:pwt_curve")
        grid.addWidget(self.pwt_box, 4, 0, 1, 2)
        self._pwt = None
        # cone drivers and domes: the voice coil fitted to a measured impedance curve
        vrow = QHBoxLayout()
        self.b_vc = QPushButton("Fit the coil to a ZMA…"); self.b_vc.setAutoDefault(False)
        self.b_vc.setToolTip("Fit Le, L2 and R2 to a measured impedance curve")
        self.b_vc.clicked.connect(self._fit_vc)
        self.vc_note = QLabel(""); self.vc_note.setObjectName("dim"); self.vc_note.setWordWrap(True)
        vrow.addWidget(self.b_vc); vrow.addWidget(self.vc_note, 1)
        self.vc_box = QWidget(); self.vc_box.setLayout(vrow)
        tag(self.b_vc, "param:vc_fit"); tag(self.vc_note, "param:vc_fit")
        grid.addWidget(self.vc_box, 5, 0, 1, 2)
        self._vcfit = None
        # cone drivers and passive radiators: large-signal curves (Bl(x), Kms(x), Le(x)) and heating
        lrow = QHBoxLayout()
        self.b_ls = QPushButton("Large-signal data…"); self.b_ls.setAutoDefault(False)
        self.b_ls.setToolTip("Bl(x), Kms(x), Le(x) and heating")
        self.b_ls.clicked.connect(self._edit_ls)
        self.ls_note = QLabel(""); self.ls_note.setObjectName("dim"); self.ls_note.setWordWrap(True)
        lrow.addWidget(self.b_ls); lrow.addWidget(self.ls_note, 1)
        self.ls_box = QWidget(); self.ls_box.setLayout(lrow)
        tag(self.b_ls, "ls:data"); tag(self.ls_note, "ls:data")
        grid.addWidget(self.ls_box, 6, 0, 1, 2)
        self._ls = None
        cbox = QGroupBox("Cone shape (for real cones and phase plugs)"); cf = QFormLayout(cbox)
        self.cone_fields = {}
        for key, label, unit, _k in CONE_FIELDS:
            w = QLineEdit(); w.setPlaceholderText("estimated from Sd"); w.textEdited.connect(self._changed)
            self.cone_fields[key] = w
            cf.addRow(f"{label} ({unit})", w)
            tag(w, "param:cone_shape")
        for key, label, items in CONE_CHOICES:
            w = QComboBox(); w.addItems(items); w.currentTextChanged.connect(self._changed)
            self.cone_fields[key] = w
            cf.addRow(label, w)
            tag(w, "param:cone_shape")
        grid.addWidget(cbox, 2, 0, 1, 2)
        notes = QGroupBox("Source && notes"); nf = QFormLayout(notes)
        self.source = QLineEdit(); self.source.setPlaceholderText("Datasheet URL or reference")
        self.notes = QLineEdit()
        for w in (self.source, self.notes):
            w.textEdited.connect(self._changed)
        nf.addRow("Source", self.source); nf.addRow("Notes", self.notes)
        grid.addWidget(notes, 3, 0, 1, 2)
        sc.setWidget(host)
        rv.addWidget(sc, 1)
        self.derived = QLabel(""); self.derived.setTextFormat(Qt.RichText); self.derived.setWordWrap(True)
        self.derived.setObjectName("card"); self.derived.setMargin(12)
        rv.addWidget(self.derived)
        bot = QHBoxLayout()
        hint = QLabel("Enter what the datasheet gives; minimum: Fs, Re, Qes, Qms (or Qts), Vas (or Mms) and Sd.")
        hint.setObjectName("dim"); hint.setWordWrap(True)
        rv.addWidget(hint)                 # its own line: beside four buttons it wrapped to one word per line
        bot.addStretch(1)
        self.b_save = QPushButton("Save to my library"); self.b_save.setObjectName("primary")
        self.b_save.clicked.connect(self._save)
        self.b_use = QPushButton("Use this driver"); self.b_use.setObjectName("primary")
        self.b_use.clicked.connect(self._use)
        close = QPushButton("Close"); close.clicked.connect(self.reject)
        for b in (self.b_use, close):
            b.setAutoDefault(False)
        self.b_sheet = QPushButton("Open datasheet"); self.b_sheet.setAutoDefault(False)
        self.b_sheet.clicked.connect(self._open_sheet)
        bot.addWidget(self.b_sheet)
        bot.addWidget(self.b_save); bot.addWidget(self.b_use); bot.addWidget(close)
        self.setProperty("eli5", "panel:driver_library")   # anything untagged in this window explains the library
        for w, k in ((self.search, "lib:search"), (self.cat, "lib:filter_type"), (self.maker, "lib:filter_maker"),
                     (self.quality, "lib:filter_data"), (self.b_new, "lib:new"), (self.b_duplicate, "lib:duplicate"),
                     (self.b_delete, "lib:delete"), (self.b_import_pdf, "lib:import_pdf"),
                     (self.b_import_json, "lib:import_json"), (self.b_export, "lib:export"),
                     (self.b_design_cd, "device:compression_driver"),
                     (self.b_sheet, "lib:open_datasheet"), (self.b_save, "lib:save"), (self.b_use, "lib:use"),
                     (self.source, "param:source"), (self.notes, "lib:notes")):
            tag(w, k)
        rv.addLayout(bot)
        split.addWidget(right)
        split.setSizes([780, 620])
        self._timer = QTimer(self); self._timer.setSingleShot(True); self._timer.setInterval(200)
        self._timer.timeout.connect(self._validate)
        if category:
            self.cat.blockSignals(True); self.cat.setCurrentIndex(int(category)); self.cat.blockSignals(False)
        self._fill(select_id=select_id)

    # ------------------------------------------------------------------ list
    @staticmethod
    def _category(rec):
        if rec.get("kind") == "compression":
            return 4
        if rec.get("kind") == "tweeter":
            return 5
        if rec.get("kind") == "passive":
            return 6
        return {"sub": 1, "mid": 3}.get(typical_role(rec), 2)

    @staticmethod
    def _quality(rec):
        return 3 if rec.get("generic") else (1 if rec.get("verified") else 2)

    def _fill(self, *_, select_id=None):
        q = self.search.text().lower()
        cur = select_id or (self.current or {}).get("id")
        recs = self.lib.records()
        makers = sorted({r.get("manufacturer", "") for r in recs if r.get("manufacturer")})
        if self.maker.count() != len(makers) + 1:
            self.maker.blockSignals(True)
            keep = self.maker.currentText()
            self.maker.clear(); self.maker.addItem("All makers"); self.maker.addItems(makers)
            i = self.maker.findText(keep); self.maker.setCurrentIndex(max(i, 0))
            self.maker.blockSignals(False)
        cat, mk, qual = self.cat.currentIndex(), self.maker.currentIndex(), self.quality.currentIndex()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        shown = 0
        for rec in recs:
            name = f"{rec.get('manufacturer', '')} {rec.get('model', '')}".strip()
            if q and q not in name.lower() and q not in rec["id"]:
                continue
            if cat and self._category(rec) != cat:
                continue
            if mk and rec.get("manufacturer") != self.maker.currentText():
                continue
            if qual and self._quality(rec) != qual:
                continue
            try:
                d = record_to_driver(dict(rec)).complete()
            except Exception:
                d = None
            r = self.table.rowCount()
            self.table.insertRow(r)
            size = nominal_size_mm(rec)
            g = (lambda a, k=1.0: (getattr(d, a) * k if d is not None and getattr(d, a, None) else None))  # noqa: E731
            vals = [rec.get("manufacturer", ""), rec.get("model", ""),
                    (size / 25.4 if size else None), TYPICAL_ROLES[typical_role(rec)], rec.get("nominal_impedance_ohm") or g("nominal_impedance"),
                    g("Re"), g("Fs"), g("Qts"), g("Qes"), g("Vas", 1e3), rec.get("Sd_cm2") or g("Sd", 1e4),
                    rec.get("Xmax_mm") or g("Xmax", 1e3), g("Bl"), g("Mms", 1e3),
                    rec.get("sensitivity_db") or g("sensitivity_db"), rec.get("power_aes_W") or g("power_aes"),
                    ["", "datasheet", "unverified", "placeholder"][self._quality(rec)] + ("" if rec.get("builtin") else " · mine")]
            tq = theme.current()
            for col, (v, (_h, _tip, fm)) in enumerate(zip(vals, COLUMNS)):
                if fm and v is not None:
                    it = _NumItem(_fmt_small(v) if fm == "small" else fm.format(float(v)))
                    it.setData(Qt.UserRole + 1, float(v))
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                else:
                    it = _NumItem("" if v is None else str(v))
                it.setData(Qt.UserRole, rec["id"])
                if col == len(COLUMNS) - 1:
                    it.setForeground(QColor({1: tq.ok, 2: tq.warn, 3: tq.text_dim}.get(self._quality(rec), tq.text)))
                self.table.setItem(r, col, it)
            shown += 1
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(1, min(max(self.table.columnWidth(1), 150), 230))
        self.table.setColumnWidth(0, min(self.table.columnWidth(0), 120))
        self.count.setText(f"{shown} of {len(recs)} drivers")
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).data(Qt.UserRole) == cur:
                self.table.selectRow(r)
                return
        if self.table.rowCount():
            self.table.selectRow(0)

    def _select(self, *_):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        rid = self.table.item(rows[0].row(), 0).data(Qt.UserRole)
        rec = next(r for r in self.lib.records() if r["id"] == rid)
        self._load(dict(rec), read_only=rec.get("builtin", True))

    def _load(self, rec, read_only):
        self.current = rec
        self.read_only = read_only
        for key, w in self.fields.items():
            v = rec.get(key)
            if key == "typical_role":
                w.blockSignals(True)
                w.setCurrentIndex(max(0, w.findData(v or "")))
                w.blockSignals(False)
                w.setEnabled(not read_only)
            elif isinstance(w, QComboBox):
                w.blockSignals(True)
                if (v or "woofer") not in KINDS:          # an unknown kind from an imported file: keep it as is
                    w.addItem(v)
                w.setCurrentText(v or "woofer")
                w.blockSignals(False)
                w.setEnabled(not read_only)
            else:
                w.setText("" if v is None else (f"{v:g}" if isinstance(v, (int, float)) else str(v)))
                w.setCursorPosition(0)              # show a long name from its start ("DE250…", not "E250…")
                w.setReadOnly(read_only)
        cone = rec.get("cone") or {}
        for key, label, unit, k in CONE_FIELDS:
            w = self.cone_fields[key]
            v = cone.get(key)
            w.setText("" if v is None else f"{v * k:g}")
            w.setReadOnly(read_only)
        for key, _l, items in CONE_CHOICES:
            w = self.cone_fields[key]
            w.blockSignals(True)
            w.setCurrentText(cone.get(key) or {"cap": "dome", "profile": "straight", "source": "measured"}[key])
            w.blockSignals(False)
            w.setEnabled(not read_only)
        self.source.setText(rec.get("source", "")); self.notes.setText(rec.get("notes", ""))
        self.source.setCursorPosition(0); self.notes.setCursorPosition(0)
        self.source.setReadOnly(read_only); self.notes.setReadOnly(read_only)
        self._pwt = rec.get("pwt_curve")
        self.b_pwt.setEnabled(not read_only)
        self._pwt_shown()
        self._vcfit = rec.get("vc_fit")
        self._vc_shown()
        self._ls = rec.get("large_signal")
        self._ls_shown()
        self.title.setText(f"{rec.get('manufacturer', '')} {rec.get('model', '')}".strip() or "New driver")
        t = theme.current()
        self.badge.setText(("Built-in (read-only): duplicate it to make changes." if read_only else "Your driver: editable.")
                           + (f"  <span style='color:{t.warn}'>Placeholder data, not a real product.</span>"
                              if rec.get("generic") else ""))
        self.badge.setTextFormat(Qt.RichText)
        self.b_save.setEnabled(not read_only)
        self.b_delete.setEnabled(not read_only)
        self.b_sheet.setEnabled("http" in rec.get("source", ""))
        self._validate()

    # ------------------------------------------------------------------ editing
    def _record_from_form(self):
        rec = {}
        for key, w in self.fields.items():
            if key == "typical_role":
                if w.currentData():
                    rec[key] = w.currentData()
                continue
            if isinstance(w, QComboBox):
                rec[key] = w.currentText()
                continue
            txt = w.text().strip()
            if not txt:
                continue
            if key in TEXT_FIELDS:
                rec[key] = txt
            else:
                try:
                    rec[key] = float(txt.replace(",", "."))
                except ValueError:
                    raise ValueError(f"'{txt}' is not a number")
        cone = {}
        for key, label, unit, k in CONE_FIELDS:
            txt = self.cone_fields[key].text().strip()
            if txt:
                try:
                    cone[key] = float(txt.replace(",", ".")) / k
                except ValueError:
                    raise ValueError(f"'{txt}' is not a number")
        if cone:
            if "depth_mm" not in cone:
                raise ValueError("Cone shape: give at least the cone depth (or leave the cone sizes empty)")
            # sizes not given are filled from the size estimate, and the record says the shape is partly estimated
            from speakersim.geometry import cone as _cone
            sd = rec.get("Sd_cm2")
            if sd:
                est = _cone.estimate(sd * 1e-4).to_record()
                for key, *_ in CONE_FIELDS:
                    cone.setdefault(key, est[key])
            for key, _l, _i in CONE_CHOICES:
                cone[key] = self.cone_fields[key].currentText()
            _cone.ConeShape.from_record(cone)          # raises on bad values
            rec["cone"] = cone
        if self._pwt and rec.get("kind") == "compression":
            rec["pwt_curve"] = self._pwt
        if self._vcfit:
            rec["vc_fit"] = self._vcfit
            from speakersim.drivers import vc_fit as vf
            if not vf.still_fitted(rec):           # the coil values were edited by hand: no longer the fit
                rec.pop("vc_fit")
        if self._ls:
            rec["large_signal"] = self._ls
        if self.source.text().strip():
            rec["source"] = self.source.text().strip()
        if self.notes.text().strip():
            rec["notes"] = self.notes.text().strip()
        if not rec.get("id"):
            base = f"{rec.get('manufacturer', 'user')}-{rec.get('model', 'driver')}".lower()
            rec["id"] = re.sub(r"[^a-z0-9.]+", "-", base).strip("-")
        # placeholder data stays marked as placeholder in copies too (never presented as a real product)
        rec["generic"] = bool((self.current or {}).get("generic", False))
        rec["verified"] = False
        return rec

    def _changed(self, *_):
        self._timer.start()

    def _validate(self):
        t = theme.current()
        try:
            rec = self._record_from_form()
            d = record_to_driver(rec).complete()
        except Exception as e:  # noqa: BLE001
            self.derived.setText(f"<span style='color:{t.error}'><b>Not valid yet:</b> {e}</span>")
            self.b_use.setEnabled(False)
            return None
        self.b_use.setEnabled(True)
        self.pwt_box.setVisible(d.kind == "compression")
        self.vc_box.setVisible(d.kind not in ("compression", "passive"))
        self.ls_box.setVisible(d.kind != "compression")
        self._vc_shown(rec.get("vc_fit"))
        if d.kind == "compression":
            from speakersim.drivers import compression as cdm
            txt = f"Throat {d.throat_diameter * 1e3:.1f} mm"
            if cdm.model_name(d) == "generic":
                txt += f" · PWT {d.pwt_sensitivity_db:.0f} dB/1mW · band {d.f_low:.0f}–{d.f_high:.0f} Hz"
            txt += "<br><b>Source model:</b> " + {
                "motor": "the motor and chambers (T/S data + front chamber)",
                "motor + PWT curve": "the motor and chambers, level from the PWT curve",
                "PWT curve": "the PWT curve (matched source)",
                "generic": "PWT sensitivity with roll-offs (matched source); add T/S data and the front chamber, "
                           "or a PWT curve, for a better one"}[cdm.model_name(d)]
            if cdm.has_motor(d):
                St = cdm.throat_area(d)
                txt += (f" · compression {d.Sd / St:.1f}:1 · chamber corner "
                        f"{343.0 * St / (2 * 3.14159 * d.front_chamber) / 1000:.1f} kHz")
        elif d.kind == "passive":
            txt = (f"<b>Passive radiator</b> (no motor): Fs {d.Fs:.1f} Hz · Vas {_fmt_small(d.Vas * 1e3)} L · "
                   f"Mms {d.Mms * 1e3:.1f} g (cone {d.Mmd * 1e3:.1f} g + air) · Cms {d.Cms * 1e3:.3f} mm/N · "
                   f"Rms {d.Rms:.2f} kg/s · Qms {d.Qms:.1f} · piston radius {d.piston_radius * 1e3:.0f} mm"
                   "<br>Its add-on mass is set per design (Design ▸ the radiator, or the box wizard's "
                   "\"Sealed + passive radiator\"), which tunes the box.")
        else:
            eb = d.Fs / d.Qes
            fit = "sealed" if eb < 50 else ("ported" if eb > 90 else "sealed or ported")
            txt = (f"<b>Derived:</b> Qts {d.Qts:.3f} · Vas {_fmt_small(d.Vas * 1e3)} L · Mms {d.Mms * 1e3:.1f} g · "
                   f"Cms {d.Cms * 1e3:.3f} mm/N · Bl {d.Bl:.2f} T·m · Rms {d.Rms:.2f} kg/s · "
                   f"piston radius {d.piston_radius * 1e3:.0f} mm")
            if d.kind == "woofer":     # box alignment only means something for a cone in a box (not a sealed dome)
                txt += f" · EBP {eb:.0f} (suits {fit})"
        if d.kind == "woofer":
            try:
                from speakersim.lumped import preview as pv
                sb, pb = pv.suggest("sealed", d), pv.suggest("ported", d)
                rs = pv.predict("sealed", d, {"volume": sb["volume"]})
                f3s, _ = pv.f3(rs["f"], rs["spl"], d.Fs)
                txt += (f"<br><b>Suggested enclosures:</b> sealed {sb['volume'] * 1e3:.0f} L (Qtc {sb['qtc']:.2f}"
                        + (f", F3 ≈ {f3s:.0f} Hz" if f3s else "") + f") · ported {pb['volume'] * 1e3:.0f} L tuned to "
                        f"{pb['fb']:.0f} Hz · quarter-wave line {343.2 / (4 * d.Fs) * 100:.0f} cm")
            except Exception:
                pass
        if d.warnings:
            txt += "<br>" + "<br>".join(f"<span style='color:{t.warn}'>! {w}</span>" for w in d.warnings)
        else:
            txt += f"<br><span style='color:{t.ok}'>✓ Parameters are consistent.</span>"
        self.derived.setText(txt)
        return rec

    def _pwt_shown(self):
        c = self._pwt
        if c:
            f = c.get("f") or [0]
            self.pwt_note.setText(f"PWT curve: {len(f)} points, {f[0]:.0f} Hz – {f[-1] / 1000:.1f} kHz at "
                                  f"{float(c.get('watts') or 1):g} W")
        else:
            self.pwt_note.setText("No PWT curve (an FRD file of the datasheet's plane-wave-tube response).")
        self.b_pwt_clear.setEnabled(bool(c) and not self.read_only)

    def _vc_shown(self, vc="keep"):
        from speakersim.drivers import vc_fit as vf
        vc = self._vcfit if vc == "keep" else vc
        if vc:
            self.vc_note.setText(vf.describe(vc))
        elif self._vcfit:
            self.vc_note.setText("Coil values edited by hand: no longer the fit (save to keep them as your own).")
        else:
            self.vc_note.setText("Coil from the datasheet. Fit it to a measured impedance curve for accurate "
                                 "response above 1 kHz.")

    def _fit_vc(self):
        from speakersim.drivers import vc_fit as vf
        from .vc_fit_dialog import VcFitDialog
        try:
            rec = self._record_from_form()
            drv = record_to_driver(rec).complete()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Fit the voice coil", f"Complete the driver's data first: {e}")
            return
        dlg = VcFitDialog(drv, fitted=bool(rec.get("vc_fit")), parent=self)
        if not dlg.exec():
            return
        if self.read_only:
            # a built-in driver: the fitted copy is stored as your own version of it (same id, marked "mine")
            base = {k: v for k, v in (self.current or {}).items() if k != "builtin"}
            new = vf.revert(base) if dlg.reset else vf.apply(base, dlg.result, dlg.curve_name())
            if dlg.reset and not base.get("vc_fit"):
                return
            try:
                self.lib.add(new)
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, "Fit the voice coil", str(e))
                return
            self._fill(select_id=new["id"])
            self._select()
            return
        new = vf.revert(rec) if dlg.reset else vf.apply(rec, dlg.result, dlg.curve_name())
        for k in vf.KEYS:
            v = new.get(k)
            self.fields[k].setText("" if v is None else f"{v:g}")
        self._vcfit = new.get("vc_fit")
        self._vc_shown()
        self._changed()

    def _ls_shown(self):
        from speakersim.drivers import large_signal as dls
        from types import SimpleNamespace
        self.ls_note.setText("Large signal: " + dls.describe(SimpleNamespace(large_signal=self._ls)))

    def _edit_ls(self):
        from .large_signal_data_dialog import LargeSignalDataDialog
        try:
            rec = self._record_from_form()
            drv = record_to_driver(rec).complete()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Large-signal data", f"Complete the driver's data first: {e}")
            return
        dlg = LargeSignalDataDialog(drv, self._ls, read_only=self.read_only, parent=self)
        if not dlg.exec():
            return
        if self.read_only:
            # a built-in driver: stored as your own version of it (same id, marked "mine"), like a coil fit
            base = {k: v for k, v in (self.current or {}).items() if k != "builtin"}
            if dlg.record:
                base["large_signal"] = dlg.record
            else:
                base.pop("large_signal", None)
            try:
                self.lib.add(base)
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, "Large-signal data", str(e))
                return
            self._fill(select_id=base["id"])
            self._select()
            return
        self._ls = dlg.record
        self._ls_shown()
        self._changed()

    def _load_pwt(self):
        from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox
        from speakersim.post import reference
        path, _ = QFileDialog.getOpenFileName(self, "Plane-wave-tube curve", "",
                                              "Frequency response (*.frd *.txt *.csv);;All files (*)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                f, mag, _ph = reference.parse(fh.read())
            f, mag, _ = reference.thin(f, mag, None, 400)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "PWT curve", str(e))
            return
        w, ok = QInputDialog.getDouble(self, "PWT curve", "Input power the curve is for (W):", 1.0, 0.001, 1000, 3)
        if not ok:
            return
        self._pwt = {"f": [float(x) for x in f], "db": [float(x) for x in mag], "watts": float(w)}
        self._pwt_shown()
        self._changed()

    def _clear_pwt(self):
        self._pwt = None
        self._pwt_shown()
        self._changed()

    def _open_sheet(self):
        src = (self.current or {}).get("source", "")
        import re as _re
        m = _re.search(r"https?://\S+", src)
        if m:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(m.group(0).rstrip(").,")))

    def _import_pdf(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import driver datasheet", "", "Datasheet (*.pdf *.txt)")
        if not path:
            return
        from speakersim.drivers.pdf_import import import_datasheet
        try:
            rec, ev = import_datasheet(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Could not read the datasheet", str(e))
            return
        found = [k for k in rec if k.endswith(("_Hz", "_ohm", "_mH", "_L", "_cm2", "_g", "_N", "_Tm", "_mm", "_dB", "_W"))
                 or k in ("Qms", "Qes", "Qts")]
        self._load(rec, read_only=False)
        self.title.setText(f"Imported: {rec.get('manufacturer', '')} {rec.get('model', '')}".strip())
        t = theme.current()
        self.badge.setText(f"<span style='color:{t.warn}'>Read {len(found)} values from the datasheet. Check every value "
                           "against the PDF, fill in the model name and anything missing, then Save.</span>")
        self.badge.setTextFormat(Qt.RichText)

    def _design_cd(self):
        """The compression driver designer; with a designed driver selected, edit that design."""
        from ..devices.cd_dialog import CDDialog
        rec = self.current if (self.current or {}).get("cd_design") else None
        units, w = "in", self.parent()
        while w is not None:                       # the open project's units (inches by default)
            u = getattr(getattr(getattr(w, "doc", None), "project", None), "units", None)
            if isinstance(u, str):
                units = u
                break
            w = w.parent()
        dlg = CDDialog(units, self, record=rec)
        if not dlg.exec() or not dlg.saved:
            return
        new_id = dlg.saved["id"]
        clash = next((r for r in self.lib.records() if r.get("id") == new_id), None)
        if clash is not None and (rec is None or rec.get("id") != new_id):
            if clash.get("builtin"):
                QMessageBox.warning(self, "Compression driver designer",
                                    f"“{clash.get('model', new_id)}” is a built-in entry: pick another name.")
                return
            if QMessageBox.question(self, "Compression driver designer",
                                    f"Your library already has “{clash.get('model', new_id)}”. Replace it?") \
                    != QMessageBox.Yes:
                return
        try:
            self.lib.add(dlg.saved)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Compression driver designer", str(e))
            return
        self._fill(select_id=dlg.saved["id"])

    def _new(self):
        self._load({"kind": "woofer", "manufacturer": "", "model": "New driver"}, read_only=False)
        self.title.setText("New driver")

    def _duplicate(self):
        if not self.current:
            return
        rec = dict(self.current)
        rec.pop("builtin", None)
        rec["model"] = rec.get("model", "") + " (copy)"
        rec["id"] = rec["id"] + "-copy"
        self._load(rec, read_only=False)

    def _save(self):
        rec = self._validate()
        if rec is None:
            QMessageBox.warning(self, "Cannot save", "Fix the highlighted problems first.")
            return
        rec.pop("generic", None) if not rec.get("generic") else None
        try:
            self.lib.add(rec)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Cannot save", str(e))
            return
        self.current = rec
        self._fill(select_id=rec["id"])

    def _delete(self):
        if not self.current or self.read_only:
            return
        if QMessageBox.question(self, "Delete driver", f"Delete '{self.current.get('model')}' from your library?") \
                == QMessageBox.Yes:
            self.lib.remove(self.current["id"])
            self.current = None
            self._fill()

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import drivers", "", "Driver JSON (*.json)")
        if not path:
            return
        try:
            data = json.loads(open(path, encoding="utf-8").read())
            recs = data["drivers"] if isinstance(data, dict) else data
            n = 0
            for r in recs:
                self.lib.add(r)
                n += 1
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Import failed", str(e))
            return
        QMessageBox.information(self, "Imported", f"Imported {n} driver(s).")
        self._fill()

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export my drivers", "my_drivers.json", "Driver JSON (*.json)")
        if path:
            recs = [{k: v for k, v in r.items() if k != "builtin"} for r in self.lib.records() if not r.get("builtin")]
            open(path, "w", encoding="utf-8").write(json.dumps({"drivers": recs}, indent=2))

    def _use(self):
        rec = self._validate()
        if rec is None:
            return
        if not self.read_only:
            self._save()
        self.chosen_id = rec["id"] if not self.read_only else self.current["id"]
        self.accept()
