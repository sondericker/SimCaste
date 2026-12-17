"""A frequency input that reads and writes the app's one frequency format ('18 Hz', '33.5 Hz', '2.1 kHz', '18 kHz').

Typing accepts '2100', '2100 Hz', '2.1k' or '2.1 kHz'. The arrows step by 1/12 octave, as measurement software does.
"""
from __future__ import annotations

import math
import re

from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QDoubleSpinBox

from .units import fmt_hz

_RX = re.compile(r"^\s*([0-9]*[.,]?[0-9]*)\s*(k|khz|hz)?\s*$", re.I)


def parse_hz(text: str) -> float | None:
    m = _RX.match(text or "")
    if not m or not m.group(1) or m.group(1) in (".", ","):
        return None
    v = float(m.group(1).replace(",", "."))
    return v * 1000 if (m.group(2) or "").lower().startswith("k") else v


class FreqSpin(QDoubleSpinBox):
    def __init__(self, lo=20.0, hi=20000.0, value=1000.0, parent=None):
        super().__init__(parent)
        self.setDecimals(2)
        self.setRange(lo, hi)
        self.setKeyboardTracking(False)
        self.setValue(value)

    def setSuffix(self, _s):        # noqa: N802 (Qt name) the unit is part of the text
        super().setSuffix("")

    def textFromValue(self, v):     # noqa: N802
        return fmt_hz(v)

    def valueFromText(self, text):  # noqa: N802
        v = parse_hz(text)
        return self.value() if v is None else v

    def validate(self, text, pos):
        if parse_hz(text) is not None:
            return QValidator.Acceptable, text, pos
        if _RX.match(text or "") or re.match(r"^\s*[0-9.,]*\s*[kKhHzZ]*\s*$", text or ""):
            return QValidator.Intermediate, text, pos
        return QValidator.Invalid, text, pos

    def stepBy(self, steps):        # noqa: N802  1/12 octave per step, rounded to 3 significant figures
        v = max(self.value(), max(self.minimum(), 1.0))
        nv = v * 2 ** (steps / 12)
        nv = float(f"{nv:.3g}")
        if nv == float(f"{v:.3g}"):
            nv = v + math.copysign(10 ** (math.floor(math.log10(v)) - 2), steps)
        self.setValue(min(max(nv, self.minimum()), self.maximum()))
