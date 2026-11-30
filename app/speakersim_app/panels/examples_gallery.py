"""Examples gallery: ready-to-explore projects with results, 3D renders and CAD files."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from speakersim.project.examples import EXAMPLES

from .. import theme

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def example_path(ex_id: str) -> Path:
    return EXAMPLES_DIR / ex_id / f"{ex_id}.ssim"


class _Card(QFrame):
    def __init__(self, ex, on_open):
        super().__init__()
        t = theme.current()
        self.setObjectName("excard")
        self.setStyleSheet(f"QFrame#excard {{ background: {t.panel}; border: 1px solid {t.border}; border-radius: 10px; }}"
                           f"QFrame#excard:hover {{ border-color: {t.text_dim}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 12)
        v.setSpacing(6)
        img = QLabel()
        img.setAlignment(Qt.AlignCenter)
        img.setFixedHeight(200)
        thumb = EXAMPLES_DIR / ex.id / "thumb.png"
        if thumb.exists():
            img.setPixmap(QPixmap(str(thumb)).scaled(340, 200, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        else:
            img.setText("(not built yet)")
        img.setStyleSheet("border-top-left-radius: 10px; border-top-right-radius: 10px; background: #050506;")
        v.addWidget(img)
        body = QVBoxLayout(); body.setContentsMargins(14, 4, 14, 0); body.setSpacing(4)
        level = "●" * ex.level + "○" * (5 - ex.level)
        lv = QLabel(f'<span style="color:{t.accent};letter-spacing:2px">{level}</span>  '
                    f'<span style="color:{t.text_dim}">{["", "beginner", "easy", "intermediate", "advanced", "expert"][ex.level]}</span>')
        lv.setTextFormat(Qt.RichText)
        title = QLabel(ex.title); title.setFont(theme.display_font(13)); title.setWordWrap(True)
        summ = QLabel(ex.summary); summ.setWordWrap(True)
        idea = QLabel(ex.idea); idea.setObjectName("dim"); idea.setWordWrap(True)
        for w in (lv, title, summ, idea):
            body.addWidget(w)
        body.addStretch(1)
        row = QHBoxLayout()
        ok = example_path(ex.id).exists()
        b_open = QPushButton("Open with results" if ok else "Not built"); b_open.setObjectName("primary")
        b_open.setEnabled(ok)
        b_open.clicked.connect(lambda: on_open(ex.id))
        b_cad = QPushButton("CAD files (STEP / STL)")
        b_cad.setToolTip("STEP and STL files")
        b_cad.setEnabled((EXAMPLES_DIR / ex.id).exists())
        b_cad.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(EXAMPLES_DIR / ex.id))))
        for b in (b_open, b_cad):
            b.setAutoDefault(False)
        row.addWidget(b_open); row.addWidget(b_cad)
        body.addLayout(row)
        v.addLayout(body, 1)
        self.setMinimumWidth(340)


class ExamplesGallery(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Example projects")
        from .. import theme as _th
        _th.fit_to_screen(self, 1180, 860)
        self.chosen = None
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 16, 22, 14)
        h = QLabel("Example projects"); h.setObjectName("h1"); v.addWidget(h)
        sub = QLabel("Ready-to-explore designs, from a simple sealed enclosure to para-flex quarter-wave bandpass "
                     "systems. Each opens with its simulation results, and its enclosure is also provided as "
                     "STEP and STL 3D models.")
        sub.setObjectName("dim"); sub.setWordWrap(True); v.addWidget(sub)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QScrollArea.NoFrame)
        host = QWidget(); g = QGridLayout(host); g.setSpacing(14); g.setContentsMargins(0, 10, 0, 10)
        for i, ex in enumerate(EXAMPLES):
            g.addWidget(_Card(ex, self._open), i // 3, i % 3)
        sc.setWidget(host)
        v.addWidget(sc, 1)
        row = QHBoxLayout(); row.addStretch(1)
        close = QPushButton("Close"); close.setAutoDefault(False); close.clicked.connect(self.reject)
        row.addWidget(close)
        v.addLayout(row)

    def _open(self, ex_id):
        self.chosen = ex_id
        self.accept()
