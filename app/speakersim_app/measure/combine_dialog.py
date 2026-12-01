"""Dialogs that combine measurements into a new one: spatial average and near-field / far-field merge."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QRadioButton, QVBoxLayout)

from .. import theme


class AverageDialog(QDialog):
    """Pick measurements and the averaging method. .ids, .method ("vector" | "rms"), .use_gated, .name."""

    def __init__(self, records, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Average measurements")
        self.setProperty("eli5", "meas:average")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Measurements to average (for example several microphone positions):"))
        self.lst = QListWidget()
        for r in records:
            it = QListWidgetItem(f"{r.name}  ·  {r.fs / 1000:g} kHz")
            it.setData(Qt.UserRole, r.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            self.lst.addItem(it)
        v.addWidget(self.lst, 1)
        self.rb_rms = QRadioButton("RMS (power) average: the usual spatial average for a listening area")
        self.rb_vec = QRadioButton("Vector average: aligns the impulse responses at their arrival, then averages")
        self.rb_rms.setChecked(True)
        v.addWidget(self.rb_rms); v.addWidget(self.rb_vec)
        self.gated = QCheckBox("Average the gated responses (otherwise the in-room responses)")
        self.gated.setChecked(True)
        v.addWidget(self.gated)
        self.rb_vec.toggled.connect(lambda on: self.gated.setEnabled(not on))
        f = QFormLayout()
        self.name_edit = QLineEdit("Average")
        f.addRow("Name", self.name_edit)
        v.addLayout(f)
        self.err = QLabel(""); self.err.setStyleSheet(f"color:{theme.current().error}")
        v.addWidget(self.err)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Create average")
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        from ..explain import tag
        for w in (self.lst, self.rb_rms, self.rb_vec, self.gated):
            tag(w, "meas:average")

    def _ok(self):
        self.ids = [self.lst.item(i).data(Qt.UserRole) for i in range(self.lst.count())
                    if self.lst.item(i).checkState() == Qt.Checked]
        if len(self.ids) < 2:
            self.err.setText("Tick at least two measurements.")
            return
        self.method = "vector" if self.rb_vec.isChecked() else "rms"
        self.use_gated = self.gated.isChecked()
        self.name = self.name_edit.text().strip() or "Average"
        self.accept()


class MergeDialog(QDialog):
    """Choose the near-field and far-field measurements and the splice. .near, .far, .splice, .name."""

    def __init__(self, records, default_splice=300.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Merge near-field and far-field")
        self.setProperty("eli5", "meas:merge")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        intro = QLabel("The near-field measurement (microphone close to the cone, or port) supplies the bass; the "
                       "gated far-field one everything above the splice. The near field is level-matched to the far "
                       "field around the splice.")
        intro.setWordWrap(True); intro.setObjectName("dim")
        v.addWidget(intro)
        f = QFormLayout()
        self.near, self.far = QComboBox(), QComboBox()
        for r in records:
            self.near.addItem(r.name, r.id)
            self.far.addItem(r.name, r.id)
        if len(records) > 1:
            self.far.setCurrentIndex(len(records) - 1)
            self.near.setCurrentIndex(len(records) - 2)
        self.splice = QDoubleSpinBox(); self.splice.setRange(20, 2000); self.splice.setDecimals(0)
        self.splice.setSuffix(" Hz"); self.splice.setValue(default_splice)
        self.name_edit = QLineEdit("Merged (near + far)")
        f.addRow("Near field", self.near)
        f.addRow("Far field (gated)", self.far)
        f.addRow("Splice at", self.splice)
        f.addRow("Name", self.name_edit)
        v.addLayout(f)
        self.err = QLabel(""); self.err.setStyleSheet(f"color:{theme.current().error}")
        v.addWidget(self.err)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Create merged response")
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        from ..explain import tag
        for w in (self.near, self.far, self.splice):
            tag(w, "meas:merge")

    def _ok(self):
        if self.near.currentData() == self.far.currentData():
            self.err.setText("Choose two different measurements.")
            return
        self.near_id, self.far_id = self.near.currentData(), self.far.currentData()
        self.splice_hz = float(self.splice.value())
        self.name = self.name_edit.text().strip() or "Merged"
        self.accept()
