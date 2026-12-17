"""Welcome tour: a short, illustrated walk through SimCaste, shown at start-up until the user ticks
"Don't show this again" (Help ▸ Welcome tour brings it back). Illustrations are real screenshots
made by tools/make_tour_images.py."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout,
                               QWidget)

from . import theme

TOUR_DIR = Path(__file__).parent / "theme" / "tour"
BRAND_DIR = Path(__file__).parent / "theme" / "brand"
SETTING = "tour/hide"

# (image, eyebrow, title, body html)
PAGES = [
    ("__logo__", "WELCOME", "Welcome to SimCaste",
     "SimCaste is a loudspeaker <b>design, simulation and analysis</b> suite. It designs enclosures, then <b>simulates the real acoustics</b>: the air inside and around "
     "the enclosure is solved in 3D, so ports, folded quarter-wave lines, para-flex designs, baffle edges and "
     "directivity all come out of the physics. No guessing.<br><br>"
     "This tour takes about a minute. You can open it again any time from <b>Help ▸ Welcome tour</b>."),
    ("wizard", "STEP 1 · START A DESIGN", "Let the wizard design an enclosure",
     "<b>File ▸ New design wizard</b> (or the wand in the toolbar). Pick an enclosure type: sealed, ported, "
     "transmission line, bandpass or para-flex. Each card shows what it is good at and what it costs you."),
    ("wizard_tune", "STEP 1 · START A DESIGN", "Tune it with live predictions",
     "Choose a driver from the library (real datasheet data), then move the sliders. The response, cone "
     "excursion, port air speed and impedance update instantly, and plain-language checks warn you about "
     "port noise or a cone hitting its limits. SimCaste then sizes the enclosure exactly."),
    ("examples", "OR", "Start from an example",
     "<b>File ▸ Examples</b> opens ready-made projects, from a simple sealed enclosure to three different "
     "para-flex designs based on the TU Graz thesis, each with 3D models and finished simulations. "
     "You can also <b>import your own CAD</b> (STEP, IGES or STL)."),
    ("setup", "STEP 2 · SET IT UP", "Fine-tune it in the Design panel",
     "The <b>Design</b> panel on the left lists everything in your speaker. <b>Edit design…</b> reopens the "
     "wizard pages to change the driver or box sizes; <b>Filters &amp; crossover</b> adds filters (the controls "
     "appear in Properties on the right); <b>Room placement</b> puts it on the floor, a wall or in a corner. "
     "When it looks right, press <b>Next: Simulation</b>."),
    ("design", "STEP 2 · SET IT UP", "Look around in 3D",
     "Drag to orbit, scroll to zoom, right-drag to pan. Keys <b>0 1 3 7</b> jump to the iso, front, side and "
     "top views; <b>X</b> makes the enclosure see-through and <b>C</b> cuts it in half so you can see folds and lines."),
    ("topbar", "STEP 3 · SIMULATE", "Open Simulation and press Run",
     "<b>Design → Simulation → Analysis</b> (top right). The crossover is part of the design: select "
     "<b>Filters &amp; crossover</b> in the Design panel. In <b>Simulation</b> set the frequency range, pick a <b>Solver</b>, check the "
     "estimated size and time, choose CPU or GPU and press <b>Run simulation</b> (F5). The console shows every "
     "step; simple enclosures take seconds, big folded designs a minute or two."),
    ("analysis", "STEP 4 · Analyze", "Dive into the results",
     "<b>Analysis</b> opens on each finished run. Pick the run, compare it with others, rename or delete runs on "
     "the left. It has more than 35 graphs, chosen to suit the speaker's role: response, phase, impedance, "
     "excursion, port air "
     "speed, polar maps, spinorama, waterfall and more. Every graph has cursors, peak finding and band "
     "statistics. Change levels, delays and crossovers and the graphs update instantly, with no re-simulation."),
    ("field", "STEP 5 · SEE IT", "Watch the air move",
     "Back in <b>Design</b>, press <b>Show pressure</b> under the 3D view to animate the pressure inside and "
     "around the box. Pink is compression, blue is suction. Slide the frequency to watch standing waves form "
     "in lines and ports."),
    ("eli5", "ANY TIME", "Not sure what something means?",
     "Hover anything for a short hint. For the full story, click it and press <b>F1</b> or the <b>Explain</b> "
     "button in the top bar: the <b>Help Center</b> opens on that topic, with pictures, examples and things "
     "to try. <b>Help ▸ Help Center</b> also has the theory of operation, how the FEM works, and a glossary."),
    ("__logo__", "READY", "You're set",
     "Start a design, open an example, or close this and explore. Have fun building something loud."),
]


class WelcomeTour(QDialog):
    wizardRequested = Signal()
    examplesRequested = Signal()

    def __init__(self, settings=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Welcome to SimCaste")
        self.setModal(True)
        from . import theme as _th
        _th.fit_to_screen(self, 860, 760)
        t = theme.current()
        self.setStyleSheet(f"""
            QLabel#eyebrow {{ color: {t.accent}; font-size: 8.5pt; font-weight: 700; letter-spacing: 2px; }}
            QLabel#title {{ font-family: "{theme.SERIF}"; font-size: 22pt; color: {t.text}; }}
            QLabel#body {{ font-size: 11pt; color: {t.text}; }}
            QLabel#shot {{ background: {t.bg}; border: 1px solid {t.border}; border-radius: 10px; padding: 6px; }}
        """)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 22, 28, 18)
        v.setSpacing(10)
        self.pages = QStackedWidget()
        for img, eyebrow, title, body in PAGES:
            self.pages.addWidget(self._page(img, eyebrow, title, body))
        v.addWidget(self.pages, 1)
        # dots
        self.dots = QLabel(""); self.dots.setAlignment(Qt.AlignCenter); self.dots.setTextFormat(Qt.RichText)
        v.addWidget(self.dots)
        nav = QHBoxLayout()
        self.hide_cb = QCheckBox("Don't show this again")
        if settings is not None:
            self.hide_cb.setChecked(_truthy(settings.value(SETTING, False)))
        self.hide_cb.toggled.connect(self._remember)
        nav.addWidget(self.hide_cb)
        nav.addStretch(1)
        self.b_skip = QPushButton("Skip tour"); self.b_skip.clicked.connect(self.reject)
        self.b_back = QPushButton("Back"); self.b_back.clicked.connect(lambda: self._go(self.pages.currentIndex() - 1))
        self.b_wizard = QPushButton("Start the wizard"); self.b_wizard.clicked.connect(self._wizard)
        self.b_examples = QPushButton("Open an example"); self.b_examples.clicked.connect(self._examples)
        self.b_next = QPushButton("Next"); self.b_next.setObjectName("primary"); self.b_next.setDefault(True)
        self.b_next.clicked.connect(self._next)
        for b in (self.b_skip, self.b_back, self.b_wizard, self.b_examples, self.b_next):
            nav.addWidget(b)
        v.addLayout(nav)
        self._go(0)

    def _page(self, img, eyebrow, title, body):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        shot = QLabel(); shot.setObjectName("shot"); shot.setAlignment(Qt.AlignCenter)
        path = BRAND_DIR / "logo_full.png" if img == "__logo__" else TOUR_DIR / f"{img}.png"
        pm = QPixmap(str(path)) if path.exists() else QPixmap()
        if not pm.isNull():
            maxw, maxh = (520, 300) if img == "__logo__" else (790, 420)
            shot.setPixmap(pm.scaled(maxw, maxh, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        shot.setMinimumHeight(180)
        lay.addWidget(shot, 1)
        e = QLabel(eyebrow); e.setObjectName("eyebrow"); lay.addWidget(e)
        h = QLabel(title); h.setObjectName("title"); h.setWordWrap(True); lay.addWidget(h)
        b = QLabel(body); b.setObjectName("body"); b.setWordWrap(True); b.setTextFormat(Qt.RichText)
        lay.addWidget(b)
        return w

    def _go(self, i):
        n = self.pages.count()
        i = max(0, min(i, n - 1))
        self.pages.setCurrentIndex(i)
        t = theme.current()
        self.dots.setText("  ".join(f'<span style="color:{t.accent if k == i else t.border};font-size:14pt">●</span>'
                                    for k in range(n)))
        last = i == n - 1
        self.b_back.setVisible(i > 0)
        self.b_skip.setVisible(not last)
        self.b_wizard.setVisible(last)
        self.b_examples.setVisible(last)
        self.b_next.setText("Close" if last else ("Show me around" if i == 0 else "Next"))

    def _next(self):
        if self.pages.currentIndex() == self.pages.count() - 1:
            self.accept()
        else:
            self._go(self.pages.currentIndex() + 1)

    def _remember(self, on):
        if self.settings is not None:
            self.settings.setValue(SETTING, bool(on))

    def _wizard(self):
        self.accept()
        self.wizardRequested.emit()

    def _examples(self):
        self.accept()
        self.examplesRequested.emit()


def _truthy(v) -> bool:
    return v is True or str(v).lower() in ("true", "1", "yes")


def should_show(settings) -> bool:
    return not _truthy(settings.value(SETTING, False))
