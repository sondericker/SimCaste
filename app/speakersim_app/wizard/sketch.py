"""To-scale side cross-section of a wizard enclosure (QPainter), used on the wizard cards
(with example geometry) and on the dimensions page (with the user's design)."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from speakersim.geometry import wizard

from .. import theme

EXAMPLES = {
    "sealed": {"type": "sealed", "inner": [0.3, 0.42, 0.3], "wall": 0.019},
    "ported": {"type": "ported", "inner": [0.32, 0.5, 0.34], "wall": 0.019,
               "port": {"shape": "round", "radius": 0.035, "length": 0.18, "fb": 40, "x": 0.18, "y": 0.44}},
    "passive": {"type": "sealed", "inner": [0.3, 0.46, 0.3], "wall": 0.019, "sketch_radiator": True},
    "tl": {"type": "tl", "inner": [0.3, 0.75, 0.32], "wall": 0.018, "tl": {"folds": 2, "panel": 0.018}},
    "paraflex": {"type": "paraflex", "inner": [0.55, 1.00, 0.95], "wall": 0.019,
                 "paraflex": {"front_depth": 0.38, "panel": 0.019, "folds": 3, "junction_height": 0.22,
                              "htr_length": 0.48}},
    "bandpass4": {"type": "bandpass4", "inner": [0.32, 0.42, 0.46], "wall": 0.019,
                  "bandpass": {"rear_fraction": 0.42, "panel": 0.019,
                               "port": {"shape": "round", "radius": 0.035, "length": 0.12, "fb": 60, "x": 0.18,
                                        "y": 0.36}}},
}


def draw_section(p: QPainter, rect: QRectF, params: dict, driver_radius: float | None = None,
                 dims_units: str | None = None, compact=False, drivers=None):
    """drivers: [(center xyz, axis xyz, piston radius, is_tweeter)] at their real positions (wizard designs); without
    it the generic mount position is used (the small example sketches)."""
    t_ = theme.current()
    par = params
    w, h, d = par["inner"]
    t = par.get("wall", 0.019)
    H, D = h + 2 * t, d + 2 * t
    margin = 26 if dims_units else 8
    sc = min((rect.width() - 2 * margin) / D, (rect.height() - 2 * margin) / H)
    ox = rect.left() + (rect.width() - D * sc) / 2
    oy = rect.top() + (rect.height() + H * sc) / 2

    def P(z, y):  # model (depth z, height y) -> screen; front (+z) on the right
        return QPointF(ox + z * sc, oy - y * sc)

    def R(z0, y0, z1, y1):
        a, b = P(z0, y1), P(z1, y0)
        return QRectF(a, b).normalized()

    p.setRenderHint(QPainter.Antialiasing)
    wall_c = QColor("#5b5b62")
    air_c = QColor(t_.panel).darker(115)
    p.setPen(Qt.NoPen)
    p.setBrush(wall_c)
    p.drawRect(R(0, 0, D, H))
    p.setBrush(air_c)
    p.drawRect(R(t, t, t + d, t + h))
    p.setBrush(wall_c)
    kind = par["type"]
    accent = QColor(theme.BRAND_RED)
    # internal structure
    try:
        info = wizard.describe(par)
    except Exception:
        info = {}
    if kind == "tl":
        lay = wizard._tl_layout(par)
        for i in range(lay["N"]):
            y_hi = lay["chans"][i][0]
            y_lo = y_hi - lay["tp"]
            z0, z1 = ((t + lay["gap"], t + d) if i % 2 == 0 else (t, t + d - lay["gap"]))
            p.drawRect(R(z0, y_lo, z1, y_hi))
        lo, hi = lay["chans"][-1]
        p.setBrush(air_c)
        zz = (t + d, D) if lay["mouth_front"] else (0, t)
        p.drawRect(R(zz[0] - 0.001, lo + 0.005, zz[1] + 0.001, hi - 0.005))
        # flow path
        path = wizard._tl_path(par)
        pen = QPen(accent, 1.6 if compact else 2.0, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        poly = QPolygonF([P(q[2], q[1]) for q in path])
        p.drawPolyline(poly)
        a, b = poly[len(poly) - 2], poly[len(poly) - 1]
        _arrow(p, a, b, accent)
        p.setPen(Qt.NoPen)
    elif kind == "bandpass4":
        bp = par["bandpass"]
        tp = bp.get("panel", t)
        dr = d * bp.get("rear_fraction", 0.4)
        p.drawRect(R(t + dr, t, t + dr + tp, t + h))
    elif kind == "paraflex":
        G = wizard._pf_geom(par)
        for lo, hi in G["boxes"]:
            p.drawRect(R(lo[2], lo[1], hi[2], hi[1]))
        p.setBrush(air_c)
        mlo, mhi = G["mouth"]
        p.drawRect(R(mlo[2], mlo[1], D + 0.001, mhi[1]))  # mouth
        ltr, htr = G["ltr"], G["htr"]
        p.setPen(QPen(accent, 1.6 if compact else 2.0, Qt.DashLine)); p.setBrush(Qt.NoBrush)
        poly = QPolygonF([P(q[2], q[1]) for q in ltr])
        p.drawPolyline(poly)
        _arrow(p, poly[len(poly) - 2], poly[len(poly) - 1], accent)
        white = QColor("#f4f4f5")
        p.setPen(QPen(white, 1.4 if compact else 1.8, Qt.DotLine))
        p.drawPolyline(QPolygonF([P(q[2], q[1]) for q in htr[:-1]]))
        p.setPen(Qt.NoPen)
    if kind in ("ported", "bandpass4"):
        port = par["port"] if kind == "ported" else par["bandpass"]["port"]
        L = info.get("port_length") or port.get("length") or 0.1
        if not np.isfinite(L):          # a port that doesn't fit: draw it the full depth
            L = D
        back = port.get("face") == "back" and port.get("shape", "round") == "round"
        if port.get("shape", "round") == "slot":
            hs = port["slot_height"]
            p.setBrush(air_c)
            p.drawRect(R(t + d - 0.001, t, D + 0.001, t + hs))
            p.setBrush(wall_c)
            p.drawRect(R(D - L, t + hs, D - t, t + hs + t))
        elif back:   # round port through the back panel: the tube runs forward from the rear wall
            r, y = port["radius"], port["y"]
            p.setBrush(air_c)
            p.drawRect(R(-0.001, y - r, L, y + r))
            p.setBrush(QColor("#7a7a82"))
            p.drawRect(R(t, y + r, L, y + r + 0.004))
            p.drawRect(R(t, y - r - 0.004, L, y - r))
        else:
            r, y = port["radius"], port["y"]
            p.setBrush(air_c)
            p.drawRect(R(D - L, y - r, D + 0.001, y + r))
            p.setBrush(QColor("#7a7a82"))
            p.drawRect(R(D - L, y + r, D - t, y + r + 0.004))
            p.drawRect(R(D - L, y - r - 0.004, D - t, y - r))
        # airflow hint
        yy = (port["y"] if port.get("shape", "round") == "round" else t + port["slot_height"] / 2)
        if back:
            _arrow(p, P(L * 0.4, yy), P(-0.05, yy), accent, dashed=True)
        else:
            _arrow(p, P(D - L * 0.4, yy), P(D + 0.05, yy), accent, dashed=True)
    # drivers
    if drivers:
        for c, ax, rr, dome, *rest in drivers:
            if rest and rest[0]:
                _draw_radiator(p, P, R, c[2], c[1], ax, rr, accent)
            else:
                _draw_driver(p, P, R, c[2], c[1], ax, rr, accent, dome)
    else:
        try:
            m = wizard.mounts(par)[0]
            rr = driver_radius or min(m["max_radius"], 0.12)
            if par.get("sketch_radiator"):   # example card: woofer high, radiator below it on the same baffle
                rr = min(rr, h * 0.2)
                _draw_driver(p, P, R, m["center"][2], t + h * 0.72, m["axis"], rr, accent, False)
                _draw_radiator(p, P, R, m["center"][2], t + h * 0.27, m["axis"], rr * 1.1, accent)
            else:
                _draw_driver(p, P, R, m["center"][2], m["center"][1], m["axis"], rr, accent, False)
        except Exception:  # noqa: BLE001
            pass
    if dims_units:
        from ..units import fmt_len
        p.setPen(QColor(t_.text_dim))
        f = QFont(theme.SANS, 8)
        p.setFont(f)
        p.drawText(QRectF(P(0, 0).x(), P(0, 0).y() + 4, D * sc, 16), Qt.AlignCenter,
                   f"depth {fmt_len(D, dims_units)}")
        p.save()
        c = P(0, H / 2)
        p.translate(c.x() - 8, c.y())
        p.rotate(-90)
        p.drawText(QRectF(-H * sc / 2, -12, H * sc, 14), Qt.AlignCenter, f"height {fmt_len(H, dims_units)}")
        p.restore()
        p.drawText(QRectF(P(D, H).x() - 80, P(D, H).y() - 18, 80, 14), Qt.AlignRight, "front ▸")


def _draw_driver(p, P, R, zc, yc, axis, rr, accent, dome=False):
    """A driver seen from the side: cone (or a small dome for a tweeter) plus magnet, at its real height."""
    p.setPen(Qt.NoPen)
    if abs(axis[2]) < 0.5:  # driver on a horizontal panel (fires up/down)
        sgn = 1 if axis[1] > 0 else -1
        cone = QPolygonF([P(zc - rr, yc + sgn * 0.004), P(zc + rr, yc + sgn * 0.004),
                          P(zc + rr * 0.35, yc - sgn * rr * 0.55), P(zc - rr * 0.35, yc - sgn * rr * 0.55)])
        p.setBrush(accent); p.drawPolygon(cone)
        p.setBrush(QColor("#1b1b1e"))
        p.drawRect(R(zc - rr * 0.3, yc - sgn * rr * 0.95, zc + rr * 0.3, yc - sgn * rr * 0.55))
        return
    if dome:   # tweeter: faceplate + dome, sealed back
        p.setBrush(accent)
        p.drawRect(R(zc - 0.004, yc - rr * 1.6, zc + 0.004, yc + rr * 1.6))
        p.setBrush(QColor("#1b1b1e"))
        p.drawRect(R(zc - rr * 1.4, yc - rr * 0.9, zc - 0.004, yc + rr * 0.9))
        return
    cone = QPolygonF([P(zc + 0.004, yc - rr), P(zc + 0.004, yc + rr), P(zc - rr * 0.55, yc + rr * 0.35),
                      P(zc - rr * 0.55, yc - rr * 0.35)])
    p.setBrush(accent)
    p.drawPolygon(cone)
    p.setBrush(QColor("#1b1b1e"))
    p.drawRect(R(zc - rr * 0.95, yc - rr * 0.3, zc - rr * 0.55, yc + rr * 0.3))  # magnet


def _draw_radiator(p, P, R, zc, yc, axis, rr, accent):
    """A passive radiator from the side: a flat diaphragm in its surround, no magnet (outlined, not filled)."""
    sgn = 1 if axis[2] >= 0 else -1
    p.setPen(QPen(accent, 1.6))
    p.setBrush(Qt.NoBrush)
    p.drawRect(R(zc - sgn * 0.012 - 0.003, yc - rr * 0.85, zc - sgn * 0.012 + 0.003, yc + rr * 0.85))
    p.setPen(QPen(accent, 1.2, Qt.DotLine))
    p.drawLine(P(zc, yc - rr), P(zc - sgn * 0.012, yc - rr * 0.85))
    p.drawLine(P(zc, yc + rr), P(zc - sgn * 0.012, yc + rr * 0.85))
    p.setPen(Qt.NoPen)


def _arrow(p, a: QPointF, b: QPointF, color, dashed=False):
    pen = QPen(color, 2.0, Qt.DashLine if dashed else Qt.SolidLine)
    p.setPen(pen)
    p.drawLine(a, b)
    v = np.array([b.x() - a.x(), b.y() - a.y()])
    n = np.linalg.norm(v) or 1
    v /= n
    s = 8
    left = QPointF(b.x() - s * v[0] + s * 0.5 * v[1], b.y() - s * v[1] - s * 0.5 * v[0])
    right = QPointF(b.x() - s * v[0] - s * 0.5 * v[1], b.y() - s * v[1] + s * 0.5 * v[0])
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPolygon(QPolygonF([b, left, right]))


class SectionView(QWidget):
    def __init__(self, params=None, compact=False, parent=None):
        super().__init__(parent)
        self.params = params
        self.driver_radius = None
        self.units = None
        self.compact = compact
        self.message = ""
        self.drivers = None
        self.setMinimumSize(120, 110)

    def set(self, params, driver_radius=None, units=None, drivers=None):
        self.params, self.driver_radius, self.units, self.drivers = params, driver_radius, units, drivers
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        if self.params:
            try:
                draw_section(p, QRectF(self.rect()), self.params, self.driver_radius, self.units, self.compact,
                             self.drivers)
            except Exception as ex:  # noqa: BLE001
                p.setPen(QColor(theme.current().text_dim))
                p.drawText(self.rect(), Qt.AlignCenter, f"(cannot draw: {ex})")
        p.end()
