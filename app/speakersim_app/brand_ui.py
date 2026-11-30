"""Subcaste Sound branded surfaces: splash screen, welcome page, About dialog."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QSplashScreen, QVBoxLayout,
                               QWidget)

from . import __version__, theme
from .theme import BRAND_RED, COMPANY, PRODUCT, SERIF, TAGLINE, brand_path


def _logo(width: int) -> QPixmap:
    pm = QPixmap(brand_path("logo_full.png"))
    return pm.scaledToWidth(width, Qt.SmoothTransformation)


# ---------------------------------------------------------------------- splash
class Splash(QSplashScreen):
    W, H = 760, 430

    def __init__(self):
        ratio = 2.0
        pm = QPixmap(int(self.W * ratio), int(self.H * ratio))
        pm.setDevicePixelRatio(ratio)
        pm.fill(Qt.black)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        g = QRadialGradient(self.W * 0.3, self.H * 0.35, self.W * 0.75)
        g.setColorAt(0, QColor("#1a1a1d")); g.setColorAt(1, QColor("#000000"))
        p.fillRect(QRectF(0, 0, self.W, self.H), g)
        logo = QPixmap(brand_path("logo_full.png"))
        lw = 430
        lh = lw * logo.height() / logo.width()
        p.drawPixmap(QRectF(44, 46, lw, lh), logo, QRectF(logo.rect()))
        y = 46 + lh + 26
        p.setPen(QColor("#ffffff"))
        p.setFont(QFont(SERIF, 30))
        p.drawText(QRectF(48, y, 600, 50), Qt.AlignLeft | Qt.AlignVCenter, PRODUCT)
        p.setPen(QColor("#9a9aa2"))
        f = QFont(theme.SANS, 10); f.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
        p.setFont(f)
        p.drawText(QRectF(50, y + 50, 600, 24), Qt.AlignLeft | Qt.AlignVCenter, TAGLINE.upper())
        lg = QLinearGradient(0, 0, self.W, 0)
        lg.setColorAt(0, QColor(BRAND_RED)); lg.setColorAt(0.6, QColor(theme.BRAND_DEEP)); lg.setColorAt(1, QColor("#000"))
        p.fillRect(QRectF(0, self.H - 3, self.W, 3), lg)
        p.setPen(QColor("#5f5f66"))
        p.setFont(QFont(theme.SANS, 8))
        p.drawText(QRectF(0, self.H - 30, self.W - 20, 20), Qt.AlignRight | Qt.AlignVCenter,
                   f"Version {__version__}   ·   © 2026 {COMPANY}")
        p.end()
        super().__init__(pm)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

    def status(self, text: str):
        self.showMessage("   " + text, Qt.AlignLeft | Qt.AlignBottom, QColor("#8f8f96"))


# ---------------------------------------------------------------------- welcome page
class WelcomePage(QWidget):
    exampleRequested = Signal()
    wizardRequested = Signal()
    openRequested = Signal()
    recentRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAutoFillBackground(False)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(60, 40, 60, 40)
        col = QVBoxLayout()
        col.addStretch(2)
        logo = QLabel(); logo.setPixmap(_logo(360)); logo.setAttribute(Qt.WA_TranslucentBackground)
        col.addWidget(logo)
        col.addSpacing(22)
        h = QLabel(PRODUCT); h.setObjectName("h1"); col.addWidget(h)
        sub = QLabel(TAGLINE); sub.setObjectName("dim"); col.addWidget(sub)
        col.addSpacing(10)
        rule = QFrame(); rule.setObjectName("rule"); col.addWidget(rule)
        col.addSpacing(26)
        eb = QLabel("START"); eb.setObjectName("eyebrow"); col.addWidget(eb)
        col.addSpacing(6)
        self.b_wizard = self._action("Design a new speaker…",
                                     "Step-by-step wizard: pick an enclosure type and driver, tune it with live predictions")
        self.b_wizard.clicked.connect(self.wizardRequested)
        col.addWidget(self.b_wizard)
        self.b_example = self._action("Explore example projects",
                                      "Sealed, ported, bandpass, transmission line and para-flex designs, with results")
        self.b_example.clicked.connect(self.exampleRequested)
        self.b_open = self._action("Open project…", "Open a .ssim design file")
        self.b_open.clicked.connect(self.openRequested)
        col.addWidget(self.b_example); col.addWidget(self.b_open)
        col.addSpacing(18)
        self.recent_label = QLabel("RECENT"); self.recent_label.setObjectName("eyebrow"); col.addWidget(self.recent_label)
        col.addSpacing(4)
        self.recent_box = QVBoxLayout(); self.recent_box.setSpacing(2); col.addLayout(self.recent_box)
        col.addStretch(3)
        outer.addLayout(col, 0)
        outer.addStretch(1)

    def _action(self, title, detail):
        b = QPushButton()
        b.setObjectName("ghost")
        b.setCursor(Qt.PointingHandCursor)
        b.setMinimumSize(440, 64)
        b.setMaximumWidth(560)
        lay = QVBoxLayout(b)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(2)
        t = QLabel(title)
        f = t.font(); f.setPointSizeF(10.5); f.setBold(True); t.setFont(f)
        d = QLabel(detail); d.setObjectName("dim")
        for w in (t, d):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w)
        return b

    def set_recent(self, paths):
        while self.recent_box.count():
            w = self.recent_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        paths = [p for p in paths if Path(p).exists()][:5]
        self.recent_label.setVisible(bool(paths))
        for p in paths:
            b = QPushButton(f"{Path(p).stem}    —    {Path(p).parent}")
            b.setFlat(True); b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ text-align: left; border: none; padding: 4px 2px; color: {theme.current().text_dim}; }}"
                            f"QPushButton:hover {{ color: {theme.current().text}; }}")
            b.clicked.connect(lambda _=False, p=p: self.recentRequested.emit(p))
            self.recent_box.addWidget(b)

    def paintEvent(self, e):
        t = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = QRadialGradient(self.width() * 0.85, self.height() * 0.5, max(self.width(), self.height()) * 0.8)
        g.setColorAt(0, QColor(t.view_top)); g.setColorAt(1, QColor(t.view_bottom))
        p.fillRect(self.rect(), g)
        # oversized monogram as a watermark on the right
        mono = QPixmap(brand_path("monogram.png"))
        s = min(self.height() * 0.95, self.width() * 0.5)
        p.setOpacity(0.045 if t.name == "dark" else 0.08)
        p.drawPixmap(QRectF(self.width() - s * 0.92, (self.height() - s) / 2, s, s), mono, QRectF(mono.rect()))
        p.end()


# ---------------------------------------------------------------------- about
class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"About {PRODUCT}")
        self.setStyleSheet("QDialog { background: #000000; } QLabel { color: #f4f4f5; } QLabel#dim { color: #8f8f96; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(36, 32, 36, 24)
        logo = QLabel(); logo.setPixmap(_logo(340)); lay.addWidget(logo)
        lay.addSpacing(16)
        t = QLabel(f"{PRODUCT}  <span style='color:#8f8f96;font-size:11pt'>{__version__}</span>")
        t.setFont(QFont(SERIF, 20)); lay.addWidget(t)
        s = QLabel(TAGLINE); s.setObjectName("dim"); lay.addWidget(s)
        rule = QFrame(); rule.setObjectName("rule"); rule.setStyleSheet(f"background:{BRAND_RED};"); rule.setFixedSize(48, 2)
        lay.addSpacing(8); lay.addWidget(rule); lay.addSpacing(12)
        body = QLabel(
            f"© 2026 {COMPANY}. All rights reserved.<br><br>"
            "<span style='color:#8f8f96'>Built on open-source software: scikit-fem, netgen, SciPy, NumPy, "
            "VTK / PyVista, pyqtgraph, trimesh, and Qt for Python (PySide6, LGPL-3.0).</span>")
        body.setWordWrap(True); body.setTextFormat(Qt.RichText); body.setMinimumWidth(420)
        lay.addWidget(body)
        lay.addSpacing(16)
        row = QHBoxLayout(); row.addStretch(1)
        ok = QPushButton("Close"); ok.setObjectName("primary"); ok.clicked.connect(self.accept); ok.setDefault(True)
        row.addWidget(ok); lay.addLayout(row)
