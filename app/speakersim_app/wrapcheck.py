"""A QCheckBox whose label wraps onto several lines instead of forcing its panel wider.

Qt's own QCheckBox can't wrap, so a long label sets a large minimum width; on Windows (wider fonts
than macOS) that pushed side panels past their docks. This is still a real QCheckBox (same signals,
setChecked/isChecked/blockSignals), the text is drawn by a word-wrapping child label, and a click
anywhere on the text toggles it."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QCheckBox, QLabel, QSizePolicy, QStyle


class WrapCheckBox(QCheckBox):
    PREFERRED = 260  # widest the hint asks for; narrower panels wrap the text

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._lab = QLabel(text, self)
        self._lab.setWordWrap(True)
        self._lab.setAttribute(Qt.WA_TransparentForMouseEvents)  # clicks reach the check box
        sp = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    # ---------------------------------------------------------------- text
    def text(self):
        return self._lab.text()

    def setText(self, text):
        self._lab.setText(text)
        self.updateGeometry()

    # ---------------------------------------------------------------- geometry
    def _indent(self):
        st = self.style()
        return st.pixelMetric(QStyle.PM_IndicatorWidth, None, self) + st.pixelMetric(QStyle.PM_CheckBoxLabelSpacing, None, self) + 2

    def _ind_h(self):
        return self.style().pixelMetric(QStyle.PM_IndicatorHeight, None, self) + 4

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return max(self._ind_h(), self._lab.heightForWidth(max(w - self._indent(), 20)))

    def sizeHint(self):
        w = min(self._indent() + self._lab.sizeHint().width(), self.PREFERRED)
        return QSize(w, self.heightForWidth(w))

    def minimumSizeHint(self):
        w = self._indent() + 60
        return QSize(w, self.heightForWidth(w))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        ind = self._indent()
        self._lab.setGeometry(ind, 0, max(self.width() - ind, 1), self.height())

    def hitButton(self, pos):
        return self.rect().contains(pos)
