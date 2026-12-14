"""DSP blocks on an active crossover channel (crossover/dsp.py): the block list in the channel card, the Add menu,
FIR loading, and the biquad export dialog."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPlainTextEdit,
                               QPushButton, QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from speakersim.crossover import dsp

from .. import theme

ADDABLE = ["peq", "low_shelf", "high_shelf", "xover", "lp2", "hp2", "lp1", "hp1", "notch", "ap2", "ap1", "lt",
           "delay", "gain", "polarity", "fir"]
# value ranges per parameter (display units)
RANGES = {"fc": (10.0, 30000.0, 0, 10.0), "f0": (5.0, 1000.0, 1, 1.0), "fp": (5.0, 1000.0, 1, 1.0),
          "gain_db": (-40.0, 24.0, 1, 0.5), "q": (0.1, 30.0, 2, 0.05), "q0": (0.2, 5.0, 2, 0.05),
          "qp": (0.2, 5.0, 2, 0.05), "delay_s": (0.0, 100.0, 3, 0.01)}


def _tag(w, key):
    from ..explain import tag
    tag(w, key)


def _spin(lo, hi, val, suffix, dec, step):
    s = QDoubleSpinBox()
    s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setSuffix(suffix)
    s.setValue(val); s.setKeyboardTracking(False); s.setMinimumWidth(80)
    s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return s


def _dim(text):
    lab = QLabel(text)
    lab.setObjectName("dim")
    lab.setWordWrap(True)
    return lab


class DspSection(QWidget):
    """The channel's DSP chain: one compact row per block, in signal order."""
    edited = Signal()          # a value changed: recompute
    structure = Signal()       # blocks added / removed / moved: rebuild

    def __init__(self, ch: dict, parent=None):
        super().__init__(parent)
        self.ch = ch
        v = QVBoxLayout(self); v.setContentsMargins(0, 4, 0, 0); v.setSpacing(6)
        blocks = ch.get("dsp") or []
        v.addWidget(_dim("DSP blocks, in signal order (before the amplifier):" if blocks else
                         "DSP blocks: none. Add EQ, shelves, a Linkwitz transform, all-passes, steeper filters "
                         "or an FIR."))
        for i, b in enumerate(blocks):
            v.addWidget(self._row(i, b))
        row = QHBoxLayout(); row.setSpacing(6)
        add = QToolButton(); add.setText("Add DSP block ▾"); add.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(add)
        for t in ADDABLE:
            m.addAction(dsp.BLOCKS[t][0], lambda t=t: self._add(t))
        add.setMenu(m)
        add.setToolTip("Add a filter, EQ, delay or FIR to this way")
        _tag(add, "xo:dsp")
        row.addWidget(add)
        exp = QPushButton("Export for a DSP…")
        exp.setAutoDefault(False)
        exp.setEnabled(bool(blocks) or bool(ch.get("hp") or ch.get("lp")))
        exp.setToolTip("Biquad coefficients for a DSP (48 / 96 kHz)")
        exp.clicked.connect(self._export)
        _tag(exp, "xo:dsp_export")
        row.addWidget(exp)
        row.addStretch(1)
        v.addLayout(row)

    # ---------------------------------------------------------------- rows
    def _row(self, i, b):
        t = b["type"]
        box = QFrame(); box.setObjectName("xopart")
        g = QGridLayout(box); g.setContentsMargins(10, 6, 6, 6); g.setHorizontalSpacing(8); g.setVerticalSpacing(4)
        on = QCheckBox(f"{i + 1}. {dsp.BLOCKS[t][0]}"); on.setChecked(b.get("on", True))
        on.setToolTip("Untick to bypass this block")
        on.toggled.connect(lambda val, b=b: (b.__setitem__("on", bool(val)), self.edited.emit()))
        g.addWidget(on, 0, 0, 1, 3)
        up = QToolButton(); up.setText("▲"); up.setToolTip("Move earlier in the chain"); up.setEnabled(i > 0)
        up.clicked.connect(lambda _=False, i=i: self._move(i, -1))
        rm = QToolButton(); rm.setText("✕"); rm.setToolTip("Remove this block")
        rm.clicked.connect(lambda _=False, i=i: self._remove(i))
        g.addWidget(up, 0, 3); g.addWidget(rm, 0, 4)
        r, col = 1, 0

        def place(label, w):
            nonlocal r, col
            g.addWidget(QLabel(label), r, col * 2); g.addWidget(w, r, col * 2 + 1)
            col += 1
            if col == 2:
                r, col = r + 1, 0
        if t == "xover":
            kind = QComboBox()
            for k, name in dsp.XOVER_KINDS.items():
                kind.addItem(name, k)
            kind.setCurrentIndex(max(kind.findData(b.get("kind", "lr")), 0))
            order = QSpinBox(); order.setRange(1, 8); order.setValue(int(b.get("order", 4)))
            side = QComboBox(); side.addItem("Low pass", False); side.addItem("High pass", True)
            side.setCurrentIndex(1 if b.get("high") else 0)

            def kind_changed(*_):
                b["kind"] = kind.currentData()
                if b["kind"] == "lr" and order.value() % 2:      # Linkwitz-Riley comes in even orders
                    order.setValue(order.value() + 1 if order.value() < 8 else 8)
                self.edited.emit()

            def order_changed(n):
                if kind.currentData() == "lr" and n % 2:
                    order.setValue(n + 1 if n < 8 else 8)
                    return
                b["order"] = int(n)
                self.edited.emit()
            kind.currentIndexChanged.connect(kind_changed)
            order.valueChanged.connect(order_changed)
            side.currentIndexChanged.connect(lambda *_: (b.__setitem__("high", bool(side.currentData())),
                                                         self.edited.emit()))
            kind.setToolTip("Butterworth, Linkwitz-Riley or Bessel")
            order.setToolTip("Order: 6 dB per octave per order")
            place("Type", kind); place("Order", order); place("Side", side)
        if t == "fir":
            n = len(b.get("taps") or [])
            info = _dim(f"{b.get('name') or 'no file'} · {n} taps at {float(b.get('fs', 48000)) / 1e3:g} kHz")
            load = QPushButton("Load…"); load.setAutoDefault(False)
            load.setToolTip("Read the taps from a WAV or text file")
            load.clicked.connect(lambda _=False, b=b: self._load_fir(b))
            g.addWidget(info, r, 0, 1, 3); g.addWidget(load, r, 3, 1, 2)
            return box
        if t == "polarity":
            g.addWidget(_dim("Swaps + and − for everything after this point."), r, 0, 1, 5)
            return box
        for key, (lab, unit, k, _d) in dsp.BLOCKS[t][1].items():
            if key == "order":
                continue
            lo, hi, dec, step = RANGES.get(key, (0.0, 1e6, 2, 0.1))
            s = _spin(lo, hi, float(b.get(key, _d)) * k, f" {unit}" if unit else "", dec, step)
            s.valueChanged.connect(lambda val, b=b, key=key, k=k: (b.__setitem__(key, float(val) / k),
                                                                   self.edited.emit()))
            place(lab, s)
        return box

    # ---------------------------------------------------------------- edits
    def _add(self, t):
        b = dsp.new_block(t)
        if t == "fir" and not self._load_fir(b, quiet=True):
            return
        self.ch.setdefault("dsp", []).append(b)
        self.structure.emit()

    def _remove(self, i):
        self.ch["dsp"].pop(i)
        if not self.ch["dsp"]:
            self.ch.pop("dsp")
        self.structure.emit()

    def _move(self, i, d):
        blocks = self.ch.get("dsp") or []
        j = i + d
        if 0 <= j < len(blocks):
            blocks[i], blocks[j] = blocks[j], blocks[i]
            self.structure.emit()

    def _load_fir(self, b, quiet=False) -> bool:
        path, _ = QFileDialog.getOpenFileName(self, "Load FIR filter", "", "FIR taps (*.wav *.txt *.csv *.dat);;"
                                                                             "All files (*)")
        if not path:
            return False
        try:
            b.update(dsp.read_fir(path))
        except Exception as e:   # noqa: BLE001
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "Load FIR filter", f"Could not read the filter: {e}")
            return False
        if not quiet:
            self.structure.emit()
        return True

    def _export(self):
        DspExportDialog(self.ch, self).exec()


def channel_blocks(ch: dict) -> list:
    """The channel's whole active chain as DSP blocks: its high- / low-pass filters (crossover templates set those)
    then its DSP blocks, then its level, polarity and delay."""
    out = []
    for key, high in (("hp", True), ("lp", False)):
        spec = ch.get(key)
        if spec:
            out.append(dict(dsp.new_block("xover"), kind=spec[0], order=int(spec[1]), fc=float(spec[2]), high=high))
    out += [dict(b) for b in ch.get("dsp") or []]
    if float(ch.get("gain_db", 0.0)):
        out.append(dict(dsp.new_block("gain"), gain_db=float(ch["gain_db"])))
    if int(ch.get("polarity", 1)) < 0:
        out.append(dsp.new_block("polarity"))
    if float(ch.get("delay_s", 0.0)):
        out.append(dict(dsp.new_block("delay"), delay_s=float(ch["delay_s"])))
    return out


class DspExportDialog(QDialog):
    """The channel's chain as biquads for a DSP, in a generic or miniDSP layout, with the check against the
    simulated (analog) filters."""

    def __init__(self, ch: dict, parent=None):
        super().__init__(parent)
        self.ch = ch
        self.blocks = channel_blocks(ch)
        self.setWindowTitle(f"Export for a DSP: {ch.get('name', 'channel')}")
        self.resize(640, 560)
        v = QVBoxLayout(self)
        v.addWidget(_dim("The way's filters as second-order sections (biquads) for a digital crossover. Each section "
                         "is matched to the filter SimCaste simulates, so the DSP plays what you see here. Gain, "
                         "polarity and delay go on the DSP's own controls; they are listed in the header."))
        f = QFormLayout()
        self.fs = QComboBox()
        for r in (48000, 96000, 44100, 192000):
            self.fs.addItem(f"{r / 1000:g} kHz", r)
        self.fmt = QComboBox()
        self.fmt.addItem("Generic text (b0 b1 b2 a0 a1 a2)", "text")
        self.fmt.addItem("miniDSP (biquad1, b0=…, a1 negated)", "minidsp")
        f.addRow("DSP sample rate", self.fs)
        f.addRow("Format", self.fmt)
        v.addLayout(f)
        self.check = QLabel(); self.check.setWordWrap(True); self.check.setTextFormat(Qt.RichText)
        v.addWidget(self.check)
        self.text = QPlainTextEdit(); self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        v.addWidget(self.text, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        cp = bb.addButton("Copy", QDialogButtonBox.ActionRole)
        sv = bb.addButton("Save…", QDialogButtonBox.ActionRole)
        cp.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.text.toPlainText()))
        sv.clicked.connect(self._save)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.fs.currentIndexChanged.connect(self._update)
        self.fmt.currentIndexChanged.connect(self._update)
        _tag(self, "xo:dsp_export")
        self._update()

    def _update(self, *_):
        t = theme.current()
        fs = float(self.fs.currentData())
        exp = dsp.export_biquads(self.blocks, fs)
        self.exp = exp
        if self.fmt.currentData() == "minidsp":
            head = (f"# {self.ch.get('name', '')}: {len(exp['biquads'])} biquads at {fs / 1e3:g} kHz; gain "
                    f"{exp['gain_db']:+.2f} dB, polarity {'inverted' if exp['invert'] else 'normal'}, delay "
                    f"{exp['delay_s'] * 1e3:.4f} ms\n")
            body = dsp.format_minidsp(exp)
            self.text.setPlainText(body if not exp["biquads"] else head + body)
        else:
            self.text.setPlainText(dsp.format_text(exp, self.ch.get("name", "")))
        if not exp["biquads"]:
            self.check.setText("No filters to export: only level, polarity or delay.")
            return
        c = dsp.biquad_check(self.blocks, exp)
        col = t.text if c["ok"] else t.error
        msg = (f"<span style='color:{col}'>{len(exp['biquads'])} biquads. They match the simulated filters within "
               f"<b>{c['max_db']:.3f} dB</b> up to {c['f_top'] / 1e3:.1f} kHz (phase within "
               f"{c['max_phase_deg']:.1f}° to 20 kHz).</span>")
        if not c["ok"]:
            msg += f" The largest difference is at {c['f_at']:.0f} Hz: try the higher sample rate."
        if exp["fir"]:
            msg += " FIR blocks are not biquads: load the same FIR file into the DSP."
        self.check.setText(msg)

    def _save(self):
        ext = "txt"
        path, _ = QFileDialog.getSaveFileName(self, "Save biquads", f"{self.ch.get('name', 'channel')} biquads."
                                                                     f"{ext}", "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.text.toPlainText())
