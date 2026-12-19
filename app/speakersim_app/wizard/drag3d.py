"""Drag drivers and ports across their panel in the wizard's 3D view.

A press on an element's actor starts a drag (anything else orbits the camera as usual); the element follows the
mouse on its panel's outer plane and `dropped(uid, u, v)` fires on release with its new panel coordinates (the
wizard's outer-panel u, v, see wizard_design._face_frame). A group's face can also be a plane at any angle, a dict
{c, u, v} (a point on it, two in-plane unit vectors). `clicked(x, y)`: the left button went down and up in place."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QObject, Signal

from speakersim.geometry import wizard_design as wd


def _addr(a) -> str:
    try:
        return a.GetAddressAsString("vtkObject")
    except Exception:  # noqa: BLE001
        return str(id(a))


class Drag3D(QObject):
    dropped = Signal(str, float, float)
    started = Signal(str)
    clicked = Signal(int, int)

    def __init__(self, plotter):
        super().__init__()
        self.pl = plotter
        self.targets = {}         # actor address -> uid
        self.groups = {}          # uid -> (face, outer (W, H, D), [actors], (u, v))
        self.drag = None          # (uid, start point on the plane, (u0, v0))
        self._installed = None
        self._down = None         # where the button went down
        self.install()

    def install(self):
        try:
            style = self.pl.iren.interactor.GetInteractorStyle()
        except Exception:  # noqa: BLE001
            return
        if style is None or style is self._installed:
            return
        self._installed = style
        style.AddObserver("LeftButtonPressEvent", self._press, 10.0)
        style.AddObserver("MouseMoveEvent", self._move, 10.0)
        style.AddObserver("LeftButtonReleaseEvent", self._release, 10.0)

    def set_targets(self, groups: dict):
        """groups: uid -> (face, outer dims, [actors], (u, v))."""
        self.groups = groups
        self.targets = {_addr(a): uid for uid, (_f, _o, acts, _uv) in groups.items() for a in acts}
        self.install()

    # ------------------------------------------------------------ geometry
    def _ray(self, x, y):
        ren = self.pl.renderer
        pts = []
        for z in (0.0, 1.0):
            ren.SetDisplayPoint(x, y, z)
            ren.DisplayToWorld()
            w = ren.GetWorldPoint()
            pts.append(np.array(w[:3], float) / (w[3] if w[3] else 1.0))
        return pts

    def _on_plane(self, uid, x, y):
        face, outer, _a, _uv = self.groups[uid]
        if isinstance(face, dict):
            p0, p1 = self._ray(x, y)
            n = np.cross(face["u"], face["v"])
            den = (p1 - p0) @ n
            return None if abs(den) < 1e-12 else p0 + ((face["c"] - p0) @ n) / den * (p1 - p0)
        W, H, D = outer
        ax, val = {"front": (2, D), "back": (2, 0.0), "left": (0, 0.0), "right": (0, W), "top": (1, H),
                   "bottom": (1, 0.0)}[face]
        p0, p1 = self._ray(x, y)
        den = p1[ax] - p0[ax]
        if abs(den) < 1e-12:
            return None
        s = (val - p0[ax]) / den
        return p0 + s * (p1 - p0)

    @staticmethod
    def _uv(face, P):
        if isinstance(face, dict):
            return float(P @ face["u"]), float(P @ face["v"])
        iu, iv = wd.FACE_AXES[face]
        return float(P[iu]), float(P[iv])

    # ------------------------------------------------------------ events
    def _press(self, style, _ev):
        iren = self.pl.iren.interactor
        x, y = iren.GetEventPosition()
        self._down = (x, y)
        import vtk
        picker = vtk.vtkPropPicker()
        picker.Pick(x, y, 0, self.pl.renderer)
        a = picker.GetActor()
        uid = self.targets.get(_addr(a)) if a is not None else None
        if uid is None:
            style.OnLeftButtonDown()
            return
        P = self._on_plane(uid, x, y)
        if P is None:
            style.OnLeftButtonDown()
            return
        self.drag = (uid, P, self.groups[uid][3])
        self.started.emit(uid)

    def _move(self, style, _ev):
        if self.drag is None:
            style.OnMouseMove()
            return
        uid, P0, _uv0 = self.drag
        x, y = self.pl.iren.interactor.GetEventPosition()
        P = self._on_plane(uid, x, y)
        if P is None:
            return
        for a in self.groups[uid][2]:
            a.SetPosition(*(P - P0))
        self.pl.render()

    def _release(self, style, _ev):
        x, y = self.pl.iren.interactor.GetEventPosition()
        down, self._down = self._down, None
        if down is not None and abs(x - down[0]) + abs(y - down[1]) <= 4:
            if self.drag is None:
                style.OnLeftButtonUp()
            self.drag = None
            self.clicked.emit(x, y)
            return
        if self.drag is None:
            style.OnLeftButtonUp()
            return
        uid, P0, (u0, v0) = self.drag
        self.drag = None
        x, y = self.pl.iren.interactor.GetEventPosition()
        P = self._on_plane(uid, x, y)
        if P is None:
            return
        face = self.groups[uid][0]
        du, dv = np.subtract(self._uv(face, P), self._uv(face, P0))
        if abs(du) < 1e-4 and abs(dv) < 1e-4:
            return
        self.dropped.emit(uid, float(u0 + du), float(v0 + dv))
