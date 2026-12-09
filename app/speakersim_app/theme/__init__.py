"""Subcaste Sound visual identity: palette, typography, stylesheet.

Brand: pink / white / black. The accent (#F2449A) started as the logo red (#E60D0B) and was
shifted toward pink twice at the user's request (less red, more pink). The logo, monogram and
app icons are recoloured to the same pink by tools/make_brand_assets.py (the master artwork is red).
Colours are defined once here and reused by the 3D viewport and the plots so
the whole app reads as one system. Dark is the primary (brand) theme.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle

COMPANY = "Subcaste Sound"
PRODUCT = "SimCaste"
TAGLINE = "Loudspeaker Design · Simulation · Analysis"
BRAND_RED = "#f2449a"  # primary accent (Subcaste pink; name kept for compatibility)
BRAND_HOVER = "#ff6db3"
BRAND_DEEP = "#7d1a4f"  # gradients, pressed states
BRAND_DARK = "#2b0a1c"  # tinted backgrounds
BRAND_DIR = Path(__file__).with_name("brand")

SERIF = "Georgia"  # display face: echoes the logo's serif letterforms (on Windows + macOS)
SANS = "Segoe UI"  # UI face (macOS falls back to the system font)


def brand_path(name: str) -> str:
    return str(BRAND_DIR / name)


@dataclass(frozen=True)
class Theme:
    name: str
    bg: str  # window background
    panel: str  # docks, inputs
    raised: str  # headers, hovered rows
    border: str
    text: str
    text_dim: str
    accent: str  # brand red: primary action, selection marker, key curves
    accent_hover: str
    accent_text: str
    warn: str
    error: str
    ok: str
    brand_bar: str  # toolbar strip (always black, carries the logo)
    view_top: str  # 3D background gradient
    view_bottom: str
    enclosure: str  # 3D cabinet
    edge: str  # 3D feature lines
    cone: str  # 3D driver cone
    plot_bg: str
    plot_grid: str
    series: tuple  # categorical plot colours (first = brand red)


DARK = Theme(
    name="dark", bg="#0b0b0c", panel="#121214", raised="#1c1c1f", border="#29292d",
    text="#f4f4f5", text_dim="#8f8f96", accent=BRAND_RED, accent_hover=BRAND_HOVER, accent_text="#ffffff",
    warn="#e0a43a", error="#ff5a52", ok="#4cc38a",
    brand_bar="#000000", view_top="#26262a", view_bottom="#050506",
    enclosure="#7c7c85", edge="#b9b9c1", cone="#151517",
    plot_bg="#0f0f11", plot_grid="#2a2a2e",
    series=(BRAND_RED, "#f4f4f5", "#9a9aa2", "#ff8fa8", "#6fa3e0", "#e0b44a", "#5fc7a5", "#c58af0"),
)

LIGHT = Theme(
    name="light", bg="#f4f4f5", panel="#ffffff", raised="#ececee", border="#d6d6da",
    text="#111113", text_dim="#62626a", accent="#d81f50", accent_hover=BRAND_RED, accent_text="#ffffff",
    warn="#b7791f", error="#c53030", ok="#2f855a",
    brand_bar="#000000", view_top="#fbfbfc", view_bottom="#d9d9de",
    enclosure="#8a8a93", edge="#3a3a40", cone="#1a1a1c",
    plot_bg="#ffffff", plot_grid="#e1e1e5",
    series=("#d81f50", "#111113", "#7a7a82", "#e8664f", "#2f6fbf", "#b7791f", "#2f9e7a", "#8a4fc9"),
)

THEMES = {"dark": DARK, "light": LIGHT}
_current = DARK


TITLE_BAR = 34   # window title bar height (macOS ~28-32 px, Windows ~31 px): resize() sizes only the inside
BOTTOM_ROOM = 56  # keep clear of an auto-hidden Dock / taskbar, which availableGeometry() does not exclude


def fit_to_screen(widget, width: int, height: int, frac: float = 0.94, center: bool = True):
    """Size a window to (width, height) but never larger than its screen allows, and place it there.
    High-DPI laptops (e.g. 4K at 225 % = 1820 x 912 logical pixels) are much smaller than the fixed sizes a
    desktop monitor would allow. The title bar and room for an auto-hidden Dock/taskbar are accounted for, and
    tall windows open near the top of the screen so their bottom buttons (Next, Close) are always reachable."""
    from PySide6.QtGui import QGuiApplication
    par = widget.parentWidget()
    scr = (par.screen() if par is not None else None) or widget.screen() or QGuiApplication.primaryScreen()
    g = scr.availableGeometry()
    w = int(min(width, g.width() * frac))
    h = int(min(height, g.height() * frac - TITLE_BAR, g.height() - TITLE_BAR - BOTTOM_ROOM))
    widget.resize(w, h)
    if center:
        spare = g.height() - (h + TITLE_BAR)
        top = g.y() + max(6, min(spare // 3, 60))   # biased upward: a third of the spare room, at most 60 px
        left = g.x() + (g.width() - w) // 2
        widget.move(left, top)
        # Qt re-centres a dialog over its parent when it is first shown, overriding the move above: place the
        # window frame again once it is on screen
        _PlaceOnShow(widget, left, top)
    return w, h


def align_with(widget, other, width_frac: float = 0.6, max_width: int = 1240):
    """Open `widget` left-justified with `other`: same left edge and top, the same height, about 60 % of its
    width (so the other window stays visible beside it). Used for the Help Center next to the main window."""
    try:
        fg = other.frameGeometry()
    except RuntimeError:
        return
    w = int(min(max_width, max(560, fg.width() * width_frac)))
    h = max(300, fg.height() - TITLE_BAR)
    widget.resize(w, h)
    widget.move(fg.left(), fg.top())
    _PlaceOnShow(widget, fg.left(), fg.top())


class _PlaceOnShow(QObject):
    """One-shot: when the widget is first shown, put its frame's top-left at (x, y)."""

    def __init__(self, widget, x, y):
        super().__init__(widget)
        self.x, self.y = x, y
        old = getattr(widget, "_placer", None)
        if old is not None:
            try:
                widget.removeEventFilter(old)
                old.deleteLater()
            except RuntimeError:
                pass
        widget._placer = self
        widget.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show:
            obj.removeEventFilter(self)
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self._place(obj))
        return False

    def _place(self, obj):
        try:
            fg, geo = obj.frameGeometry(), obj.geometry()
            # move() positions the frame on some platforms and the inside on others: correct by what we see
            dx, dy = self.x - fg.x(), self.y - fg.y()
            obj.move(geo.x() + dx - (geo.x() - obj.pos().x()), geo.y() + dy - (geo.y() - obj.pos().y()))
        except RuntimeError:  # closed before the timer fired
            pass
        self.deleteLater()


def keep_on_screen(widget):
    """After restoring a saved geometry: shrink/move the window back onto its screen."""
    from PySide6.QtGui import QGuiApplication
    scr = widget.screen() or QGuiApplication.primaryScreen()
    g = scr.availableGeometry()
    fg = widget.frameGeometry()
    if fg.width() > g.width() or fg.height() > g.height() - BOTTOM_ROOM or not g.intersects(fg):
        fit_to_screen(widget, widget.width(), widget.height())
        return
    # the right size but partly off screen (e.g. saved lower down, or the Dock is now auto-hidden): slide it back
    dx = min(0, g.right() - fg.right()) + max(0, g.left() - fg.left())
    dy = min(0, g.bottom() - BOTTOM_ROOM - fg.bottom()) + max(0, g.top() - fg.top())
    if dx or dy:
        widget.move(widget.x() + dx, widget.y() + dy)


def current() -> Theme:
    return _current


def display_font(size_pt: float, bold: bool = False) -> QFont:
    f = QFont(SERIF)
    f.setPointSizeF(size_pt)
    f.setBold(bold)
    return f


class _CalmStyle(QProxyStyle):
    """Fusion with unobtrusive tooltips: they wait until the pointer rests (~1.1 s) and do not linger.
    Tooltips stay brief labels; full explanations live in the ELI5 card (F1)."""

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.SH_ToolTip_WakeUpDelay:
            return 1100
        if hint == QStyle.SH_ToolTip_FallAsleepDelay:
            return 400
        return super().styleHint(hint, option, widget, returnData)

    def drawPrimitive(self, element, option, painter, widget=None):
        """Tick boxes with a visible box: Fusion draws its box in the panel colour, so an unticked box (in a
        list of runs, a display option) is invisible on the dark theme and nobody knows it can be ticked."""
        if element in (QStyle.PE_IndicatorCheckBox, QStyle.PE_IndicatorItemViewItemCheck):
            draw_check_box(painter, option.rect, bool(option.state & QStyle.State_On),
                           enabled=bool(option.state & QStyle.State_Enabled),
                           hover=bool(option.state & QStyle.State_MouseOver),
                           partial=bool(option.state & QStyle.State_NoChange))
            return
        super().drawPrimitive(element, option, painter, widget)


def draw_check_box(p, rect, checked: bool, enabled: bool = True, hover: bool = False, partial: bool = False):
    """The app's tick box in `rect` (QRect/QRectF): an outlined rounded square, filled with the accent and a
    white tick when on. Shared by Qt check boxes, list items and the graph legends."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QPainterPath, QPen
    t = current()
    r = QRectF(rect)
    s = min(r.width(), r.height(), 16.0)
    box = QRectF(r.center().x() - s / 2 + 0.5, r.center().y() - s / 2 + 0.5, s - 1, s - 1)
    p.save()
    p.setRenderHint(p.RenderHint.Antialiasing)
    on = checked or partial
    edge = QColor(t.accent if (on or hover) and enabled else (t.text_dim if enabled else t.border))
    p.setPen(QPen(edge, 1.3))
    p.setBrush(QColor(t.accent) if on and enabled else (QColor(t.raised) if on else Qt.NoBrush))
    p.drawRoundedRect(box, 3, 3)
    if on:
        pen = QPen(QColor(t.accent_text if enabled else t.text_dim), max(1.6, s / 8))
        pen.setCapStyle(Qt.RoundCap); pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen); p.setBrush(Qt.NoBrush)
        x, y, w = box.x(), box.y(), box.width()
        if partial and not checked:
            p.drawLine(QPointF(x + w * .25, y + w * .5), QPointF(x + w * .75, y + w * .5))
        else:
            path = QPainterPath(QPointF(x + w * .22, y + w * .52))
            path.lineTo(QPointF(x + w * .42, y + w * .72))
            path.lineTo(QPointF(x + w * .78, y + w * .30))
            p.drawPath(path)
    p.restore()


def apply(app: QApplication, name: str = "dark") -> Theme:
    global _current
    t = THEMES.get(name, DARK)
    _current = t
    app.setStyle(_CalmStyle("Fusion"))
    f = QFont(SANS)
    f.setPointSizeF(9.5)
    app.setFont(f)
    pal = QPalette()
    c = QColor
    for role, col in ((QPalette.Window, t.bg), (QPalette.WindowText, t.text), (QPalette.Base, t.panel),
                      (QPalette.AlternateBase, t.raised), (QPalette.Text, t.text),
                      (QPalette.PlaceholderText, t.text_dim), (QPalette.Button, t.raised),
                      (QPalette.ButtonText, t.text), (QPalette.Highlight, t.accent),
                      (QPalette.HighlightedText, t.accent_text), (QPalette.ToolTipBase, t.raised),
                      (QPalette.ToolTipText, t.text), (QPalette.Link, t.accent)):
        pal.setColor(role, c(col))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, c(t.text_dim))
    app.setPalette(pal)
    app.setStyleSheet(_qss(t))
    return t


def _qss(t: Theme) -> str:
    return f"""
    QMainWindow, QDialog {{ background: {t.bg}; }}
    QToolTip {{ background: {t.raised}; color: {t.text_dim}; border: 1px solid {t.border}; padding: 3px 6px;
                font-size: 8.5pt; }}

    /* ---- docks: small-caps section labels with a red tick ---- */
    QDockWidget {{ color: {t.text_dim}; }}
    QDockWidget::title {{ background: {t.panel}; padding: 7px 12px; border-bottom: 1px solid {t.border};
                          border-left: 2px solid {t.accent}; }}
    QDockWidget > QWidget {{ background: {t.panel}; }}

    /* ---- menu + brand toolbar (always black: carries the logo) ---- */
    QMenuBar {{ background: {t.brand_bar}; color: #d8d8dc; border: none; padding: 2px 4px; }}
    QMenuBar::item {{ padding: 4px 10px; background: transparent; border-radius: 3px; }}
    QMenuBar::item:selected {{ background: #1e1e21; color: #ffffff; }}
    QMenu {{ background: {t.panel}; border: 1px solid {t.border}; padding: 4px; }}
    QMenu::item {{ padding: 6px 26px 6px 22px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {t.raised}; color: {t.text}; }}
    QMenu::separator {{ height: 1px; background: {t.border}; margin: 4px 8px; }}
    QToolBar#BrandBar {{ background: {t.brand_bar}; spacing: 2px; padding: 6px 10px;
        border: none; border-bottom: 2px solid qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 {BRAND_RED}, stop:0.45 {BRAND_DEEP}, stop:1 #000000); }}
    QToolBar#BrandBar QToolButton {{ padding: 6px; border-radius: 5px; color: #e8e8ea; }}
    QToolBar#BrandBar QToolButton:hover {{ background: #1c1c1f; }}
    QToolBar#BrandBar QToolButton:checked {{ background: {BRAND_DARK}; border: 1px solid {BRAND_DEEP}; }}
    QToolBar#BrandBar::separator {{ background: #2a2a2e; width: 1px; margin: 6px 8px; }}
    QToolButton#primary {{ background: {t.accent}; color: {t.accent_text}; font-weight: 600;
                           padding: 6px 16px; border-radius: 5px; letter-spacing: 0.5px; }}
    QToolButton#primary:hover {{ background: {t.accent_hover}; }}
    QToolButton#primary:disabled {{ background: {BRAND_DARK}; color: #a7707f; }}
    QToolBar#BrandBar QToolButton#segment {{ padding: 6px 16px; border: 1px solid #2a2a2e; border-radius: 0;
                                             color: #b8b8bd; font-weight: 600; }}
    QToolBar#BrandBar QToolButton#segment:checked {{ background: #1c1c1f; color: #ffffff;
                                                     border-bottom: 2px solid {BRAND_RED}; }}
    QToolBar#BrandBar QToolButton#segment:disabled {{ color: #4a4a50; }}
    QLabel#brandTitle {{ color: #ffffff; }}
    QLabel#brandSub {{ color: #8f8f96; }}

    QStatusBar {{ background: {t.brand_bar}; border-top: 1px solid #1e1e21; color: #8f8f96; }}
    QStatusBar QLabel {{ color: #8f8f96; }}
    QStatusBar QComboBox {{ background: #121214; color: #e8e8ea; border-color: #2a2a2e; }}

    /* ---- views ---- */
    QTreeView, QTableView, QListView, QPlainTextEdit, QTextEdit {{
        background: {t.panel}; border: none; outline: 0; }}
    QTreeView::item {{ padding: 4px 2px; border-left: 2px solid transparent; }}
    QTreeView::item:hover {{ background: {t.raised}; }}
    QTreeView::item:selected {{ background: {t.raised}; color: {t.text}; border-left: 2px solid {t.accent}; }}
    QHeaderView::section {{ background: {t.raised}; border: none; border-right: 1px solid {t.border};
                            padding: 4px 6px; color: {t.text_dim}; }}

    /* ---- inputs ---- */
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background: {t.panel}; border: 1px solid {t.border}; border-radius: 4px; padding: 3px 6px; min-height: 20px; }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {t.accent}; }}
    QComboBox QAbstractItemView {{ background: {t.panel}; border: 1px solid {t.border};
                                   selection-background-color: {t.raised}; selection-color: {t.text}; }}
    QPushButton {{ background: {t.raised}; border: 1px solid {t.border}; border-radius: 5px; padding: 6px 16px; }}
    QPushButton:hover {{ border-color: {t.accent}; }}
    QPushButton:default, QPushButton#primary {{ background: {t.accent}; color: {t.accent_text}; border-color: {t.accent};
                                                font-weight: 600; }}
    QPushButton:default:hover, QPushButton#primary:hover {{ background: {t.accent_hover}; }}
    QPushButton:disabled, QPushButton#primary:disabled {{ background: {t.raised}; color: {t.text_dim};
                                                         border-color: {t.border}; }}
    QPushButton#ghost {{ background: transparent; border: 1px solid {t.border}; text-align: left; padding: 10px 14px; }}
    QPushButton#ghost:hover {{ border-color: {t.accent}; background: {t.raised}; }}

    QTabWidget::pane {{ border: none; border-top: 1px solid {t.border}; }}
    QTabBar::tab {{ background: transparent; padding: 7px 16px; color: {t.text_dim}; border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {t.text}; border-bottom: 2px solid {t.accent}; }}
    QTabBar::tab:hover {{ color: {t.text}; }}
    QProgressBar {{ background: {t.raised}; border: none; border-radius: 3px; min-height: 6px; max-height: 6px; }}
    QProgressBar::chunk {{ border-radius: 3px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                           stop:0 {BRAND_DEEP}, stop:1 {BRAND_RED}); }}
    QScrollBar:vertical {{ background: transparent; width: 10px; }}
    QScrollBar::handle:vertical {{ background: {t.border}; border-radius: 4px; min-height: 24px; }}
    QScrollBar::handle:hover {{ background: {t.text_dim}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; }}
    QScrollBar::handle:horizontal {{ background: {t.border}; border-radius: 4px; min-width: 24px; }}
    QMainWindow::separator {{ background: {t.bg}; width: 3px; height: 3px; }}
    QMainWindow::separator:hover {{ background: {t.accent}; }}

    QLabel#dim {{ color: {t.text_dim}; }}
    QLabel#h1 {{ font-family: "{SERIF}"; font-size: 20pt; color: {t.text}; }}
    QLabel#h2 {{ font-family: "{SERIF}"; font-size: 14pt; color: {t.text}; }}
    QLabel#eyebrow {{ color: {t.accent}; font-size: 8pt; font-weight: 600; letter-spacing: 2px; }}
    QFrame#card {{ background: {t.panel}; border: 1px solid {t.border}; border-radius: 8px; }}
    QFrame#rule {{ background: {t.accent}; max-height: 2px; min-height: 2px; max-width: 48px; }}
    """
