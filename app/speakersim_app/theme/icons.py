"""Small line icons drawn from inline SVG, tinted with the theme's text color."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_P = {
    "new": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
    "open": '<path d="M3 7h6l2 2h10v10H3z"/>',
    "save": '<path d="M5 3h11l3 3v15H5z"/><path d="M8 3v5h7V3"/><rect x="8" y="13" width="8" height="6"/>',
    "run": '<path d="M7 4l13 8-13 8z" fill="currentColor"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1" fill="currentColor"/>',
    "box": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
    "driver": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
    "iso": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/>',
    "front": '<rect x="5" y="5" width="14" height="14"/>',
    "top": '<rect x="5" y="8" width="14" height="8"/>',
    "side": '<rect x="8" y="5" width="8" height="14"/>',
    "xray": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z" stroke-dasharray="2 2"/>',
    "clip": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M3 12h18" stroke-width="2.2"/>',
    "fit": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "chart": '<path d="M4 20V4M4 20h16"/><path d="M6 16l4-6 4 3 5-8"/>',
    "import": '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 17v4h16v-4"/>',
    "wizard": '<path d="M4 20L16 8"/><path d="M15 3v3M19 5l-2 2M21 9h-3"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "unlock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.6-1.7"/>',
}


def icon(name: str, color: str, size: int = 20) -> QIcon:
    body = _P[name].replace("currentColor", color)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    ic = QIcon()
    for scale in (1, 2):
        pm = QPixmap(QSize(size * scale, size * scale))
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        r.render(p)
        p.end()
        pm.setDevicePixelRatio(scale)
        ic.addPixmap(pm)
    return ic
