"""Log + progress panel. Also captures Python logging from the app process."""
from __future__ import annotations

import html
import logging
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QVBoxLayout, QWidget

from .. import theme


class _Bridge(QObject):
    record = Signal(str, str)


class _Handler(logging.Handler):
    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.setFormatter(logging.Formatter("%(name)s: %(message)s"))

    def emit(self, r):
        try:
            self.bridge.record.emit(r.levelname, self.format(r))
        except RuntimeError:
            pass


class LogPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        top = QHBoxLayout()
        self.status = QLabel("Ready"); self.status.setObjectName("dim")
        self.bar = QProgressBar(); self.bar.setRange(0, 1000); self.bar.setTextVisible(False); self.bar.setFixedWidth(260)
        self.bar.hide()
        top.addWidget(self.status, 1); top.addWidget(self.bar)
        lay.addLayout(top)
        self.text = QPlainTextEdit(); self.text.setReadOnly(True); self.text.setMaximumBlockCount(5000)
        f = self.text.font(); f.setFamily("Consolas"); f.setPointSize(9); self.text.setFont(f)
        lay.addWidget(self.text)
        self._bridge = _Bridge()
        self._bridge.record.connect(self.append)
        self.handler = _Handler(self._bridge)
        logging.getLogger().addHandler(self.handler)

    def append(self, level: str, msg: str):
        t = theme.current()
        col = {"WARNING": t.warn, "ERROR": t.error, "CRITICAL": t.error, "OK": t.ok}.get(level, t.text_dim)
        stamp = time.strftime("%H:%M:%S")
        self.text.appendHtml(f'<span style="color:{t.text_dim}">{stamp}</span> '
                             f'<span style="color:{col}">{html.escape(msg)}</span>')

    def set_progress(self, frac: float | None, msg: str = ""):
        if frac is None:
            self.bar.hide()
        else:
            self.bar.show()
            self.bar.setValue(int(frac * 1000))
        if msg:
            self.status.setText(msg)
