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
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea,
                               QSplitter, QVBoxLayout, QWidget)

from speakersim.drivers import DriverLibrary
from speakersim.drivers.library import record_to_driver

from .. import theme

GROUPS = [
    ("Identity", [("manufacturer", "Manufacturer", None), ("model", "Model", None), ("id", "Library id", None),
                  ("kind", "Type", None)]),
    ("Thiele-Small", [("Fs_Hz", "Fs", "Hz"), ("Re_ohm", "Re", "Ω"), ("Le_mH", "Le", "mH"), ("Qms", "Qms", ""),
                      ("Qes", "Qes", ""), ("Qts", "Qts", ""), ("Vas_L", "Vas", "L"), ("Sd_cm2", "Sd", "cm²"),
                      ("Mms_g", "Mms", "g"), ("Cms_mm_per_N", "Cms", "mm/N"), ("Bl_Tm", "BL", "T·m"),
                      ("Rms_kg_s", "Rms", "kg/s"), ("nominal_impedance_ohm", "Nominal Z", "Ω")]),
    ("Physical and limits", [("nominal_diameter_mm", "Nominal diameter", "mm"), ("cutout_diameter_mm", "Cutout", "mm"),
                           ("mounting_depth_mm", "Mounting depth", "mm"), ("displacement_volume_L", "Displacement", "L"),
                           ("Xmax_mm", "Xmax (one-way)", "mm"), ("Xmech_mm", "Xmech", "mm"),
                           ("power_aes_W", "Power (AES)", "W"), ("sensitivity_dB", "Sensitivity", "dB")]),
    ("Compression driver", [("throat_diameter_mm", "Throat diameter", "mm"),
                            ("pwt_sensitivity_dB", "PWT sensitivity", "dB/1mW"), ("f_low_Hz", "Low corner", "Hz"),
                            ("f_high_Hz", "High corner", "Hz")]),
]
TEXT_FIELDS = {"manufacturer", "model", "id", "kind"}


class DriverLibraryDialog(QDialog):
    def __init__(self, parent=None, select_id=None):
        super().__init__(parent)
        self.setWindowTitle("Driver library")
        self.resize(1180, 820)
        self.lib = DriverLibrary()
        self.current = None  # record dict being edited
        self.read_only = True
        self.chosen_id = None
        root = QHBoxLayout(self)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split)
        # ---- list
        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 6, 0)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search drivers…")
        self.search.textChanged.connect(self._fill)
        lv.addWidget(self.search)
        self.list = QListWidget(); self.list.currentItemChanged.connect(self._select)
        lv.addWidget(self.list, 1)
        row = QHBoxLayout()
        for txt, fn in (("New", self._new), ("Duplicate", self._duplicate), ("Delete", self._delete)):
            b = QPushButton(txt); b.clicked.connect(fn); b.setAutoDefault(False); row.addWidget(b)
            setattr(self, f"b_{txt.lower()}", b)
        lv.addLayout(row)
        row2 = QHBoxLayout()
        for txt, fn in (("Import…", self._import), ("Export…", self._export)):
            b = QPushButton(txt); b.clicked.connect(fn); b.setAutoDefault(False); row2.addWidget(b)
        lv.addLayout(row2)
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
                    w = QComboBox(); w.addItems(["woofer", "compression"])
                    w.currentTextChanged.connect(self._changed)
                else:
                    w = QLineEdit()
                    if key not in TEXT_FIELDS:
                        w.setPlaceholderText("—")
                    w.textEdited.connect(self._changed)
                self.fields[key] = w
                form.addRow(f"{label}" + (f" ({unit})" if unit else ""), w)
            grid.addWidget(box, gi // 2, gi % 2)
        notes = QGroupBox("Source & notes"); nf = QFormLayout(notes)
        self.source = QLineEdit(); self.source.setPlaceholderText("Datasheet URL or reference")
        self.notes = QLineEdit()
        for w in (self.source, self.notes):
            w.textEdited.connect(self._changed)
        nf.addRow("Source", self.source); nf.addRow("Notes", self.notes)
        grid.addWidget(notes, 2, 0, 1, 2)
        sc.setWidget(host)
        rv.addWidget(sc, 1)
        self.derived = QLabel(""); self.derived.setTextFormat(Qt.RichText); self.derived.setWordWrap(True)
        self.derived.setObjectName("card"); self.derived.setMargin(12)
        rv.addWidget(self.derived)
        bot = QHBoxLayout()
        hint = QLabel("Enter what the datasheet gives; minimum: Fs, Re, Qes, Qms (or Qts), Vas (or Mms) and Sd.")
        hint.setObjectName("dim"); hint.setWordWrap(True)
        bot.addWidget(hint, 1)
        self.b_save = QPushButton("Save to my library"); self.b_save.setObjectName("primary")
        self.b_save.clicked.connect(self._save)
        self.b_use = QPushButton("Use this driver"); self.b_use.clicked.connect(self._use)
        close = QPushButton("Close"); close.clicked.connect(self.reject)
        for b in (self.b_use, close):
            b.setAutoDefault(False)
        bot.addWidget(self.b_save); bot.addWidget(self.b_use); bot.addWidget(close)
        rv.addLayout(bot)
        split.addWidget(right)
        split.setSizes([300, 880])
        self._timer = QTimer(self); self._timer.setSingleShot(True); self._timer.setInterval(200)
        self._timer.timeout.connect(self._validate)
        self._fill(select_id=select_id)

    # ------------------------------------------------------------------ list
    def _fill(self, *_, select_id=None):
        q = self.search.text().lower()
        cur = select_id or (self.current or {}).get("id")
        self.list.blockSignals(True)
        self.list.clear()
        for rec in sorted(self.lib.records(), key=lambda r: (r.get("builtin", True), r.get("manufacturer", ""), r.get("model", ""))):
            name = f"{rec.get('manufacturer', '')} {rec.get('model', '')}".strip()
            if q and q not in name.lower() and q not in rec["id"]:
                continue
            tag = "built-in" if rec.get("builtin") else "my driver"
            if rec.get("generic"):
                tag += " · placeholder"
            it = QListWidgetItem(f"{name}\n{tag}")
            it.setData(Qt.UserRole, rec["id"])
            self.list.addItem(it)
        self.list.blockSignals(False)
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == cur:
                self.list.setCurrentRow(i)
                return
        if self.list.count():
            self.list.setCurrentRow(0)

    def _select(self, item, *_):
        if item is None:
            return
        rec = next(r for r in self.lib.records() if r["id"] == item.data(Qt.UserRole))
        self._load(dict(rec), read_only=rec.get("builtin", True))

    def _load(self, rec, read_only):
        self.current = rec
        self.read_only = read_only
        for key, w in self.fields.items():
            v = rec.get(key)
            if isinstance(w, QComboBox):
                w.blockSignals(True); w.setCurrentText(v or "woofer"); w.blockSignals(False)
                w.setEnabled(not read_only)
            else:
                w.setText("" if v is None else (f"{v:g}" if isinstance(v, (int, float)) else str(v)))
                w.setReadOnly(read_only)
        self.source.setText(rec.get("source", "")); self.notes.setText(rec.get("notes", ""))
        self.source.setReadOnly(read_only); self.notes.setReadOnly(read_only)
        self.title.setText(f"{rec.get('manufacturer', '')} {rec.get('model', '')}".strip() or "New driver")
        t = theme.current()
        self.badge.setText(("Built-in (read-only): duplicate it to make changes." if read_only else "Your driver: editable.")
                           + (f"  <span style='color:{t.warn}'>Placeholder data, not a real product.</span>"
                              if rec.get("generic") else ""))
        self.badge.setTextFormat(Qt.RichText)
        self.b_save.setEnabled(not read_only)
        self.b_delete.setEnabled(not read_only)
        self._validate()

    # ------------------------------------------------------------------ editing
    def _record_from_form(self):
        rec = {}
        for key, w in self.fields.items():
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
        if self.source.text().strip():
            rec["source"] = self.source.text().strip()
        if self.notes.text().strip():
            rec["notes"] = self.notes.text().strip()
        if not rec.get("id"):
            base = f"{rec.get('manufacturer', 'user')}-{rec.get('model', 'driver')}".lower()
            rec["id"] = re.sub(r"[^a-z0-9.]+", "-", base).strip("-")
        rec["generic"] = bool((self.current or {}).get("generic", False)) and self.read_only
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
        if d.kind == "compression":
            txt = (f"Throat {d.throat_diameter * 1e3:.1f} mm · PWT {d.pwt_sensitivity_db:.0f} dB/1mW · "
                   f"band {d.f_low:.0f}–{d.f_high:.0f} Hz")
        else:
            eb = d.Fs / d.Qes
            fit = "sealed" if eb < 50 else ("ported" if eb > 90 else "sealed or ported")
            txt = (f"<b>Derived:</b> Qts {d.Qts:.3f} · Vas {d.Vas * 1e3:.1f} L · Mms {d.Mms * 1e3:.1f} g · "
                   f"Cms {d.Cms * 1e3:.3f} mm/N · BL {d.Bl:.2f} T·m · Rms {d.Rms:.2f} kg/s · "
                   f"piston radius {d.piston_radius * 1e3:.0f} mm · EBP {eb:.0f} (suits {fit})")
        if d.warnings:
            txt += "<br>" + "<br>".join(f"<span style='color:{t.warn}'>! {w}</span>" for w in d.warnings)
        else:
            txt += f"<br><span style='color:{t.ok}'>✓ Parameters are consistent.</span>"
        self.derived.setText(txt)
        return rec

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
