"""Navigation cube in the corner of the 3D view (like CAD programs).

Click a face for a straight view (Front, Top, ...), an edge or a corner for the view between them. The arrows
around the cube turn the view 45 degrees left/right/up/down, and the two curved arrows roll it. The cube is drawn
by a second VTK renderer on top of the scene (so it works over the native OpenGL widget); its camera follows the
main camera, so the cube always shows how the box is turned.

Speaker convention: +y is up, the front baffle faces +z (towards the listener), +x is to the listener's right.
"""
from __future__ import annotations

import numpy as np
import pyvista as pv
import vtk
from vtkmodules.util import numpy_support

from .. import theme

CHAMFER = 0.17          # edge/corner bevel, in cube widths
SIZE_PX = 150           # cube viewport, logical pixels (scaled for high-DPI screens)
MARGIN_PX = 10

FACES = {  # direction: (label, text up)
    (0, 0, 1): ("FRONT", (0, 1, 0)), (0, 0, -1): ("BACK", (0, 1, 0)),
    (0, 1, 0): ("TOP", (0, 0, -1)), (0, -1, 0): ("BOTTOM", (0, 0, 1)),
    (1, 0, 0): ("RIGHT", (0, 1, 0)), (-1, 0, 0): ("LEFT", (0, 1, 0)),
}


def _regions():
    """Polygons of a chamfered unit cube, one region per view direction d in {-1, 0, 1}^3 (6 faces, 12 edges,
    8 corners). Returns [(d, [polygon points])]."""
    h, k = 0.5, 0.5 - CHAMFER
    out = []
    for d in [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) != (0, 0, 0)]:
        nz = [i for i in range(3) if d[i]]
        if len(nz) == 1:                          # face: square at |coord| = 0.5
            i = nz[0]
            a, b = [j for j in range(3) if j != i]
            pts = []
            for ua, ub in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0.0, 0.0, 0.0]
                p[i], p[a], p[b] = d[i] * h, ua * k, ub * k
                pts.append(p)
        elif len(nz) == 2:                        # edge: bevel quad along the third axis
            i, j = nz
            m = 3 - i - j
            pts = []
            for um, (ci, cj) in ((-1, (h, k)), (-1, (k, h)), (1, (k, h)), (1, (h, k))):
                p = [0.0, 0.0, 0.0]
                p[i], p[j], p[m] = d[i] * ci, d[j] * cj, um * k
                pts.append(p)
        else:                                     # corner: bevel triangle
            pts = []
            for i in range(3):
                p = [d[0] * k, d[1] * k, d[2] * k]
                p[i] = d[i] * h
                pts.append(p)
        pts = np.array(pts, float)
        # wind counter-clockwise seen from outside
        n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        if n @ np.array(d, float) < 0:
            pts = pts[::-1]
        out.append((d, pts))
    return out


def _label(text, normal, up):
    """Flat text lying on a cube face (reads upright when the face is viewed straight on)."""
    t = pv.Text3D(text, depth=0.0)
    b = t.bounds
    w, hgt = b[1] - b[0], b[3] - b[2]
    s = min(0.54 / max(w, 1e-9), 0.2 / max(hgt, 1e-9))
    t.points = (t.points - [(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, 0.0]) * s
    n, u = np.array(normal, float), np.array(up, float)
    r = np.cross(u, n)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, u, n, n * 0.503
    return t.transform(M, inplace=False)


def _arrow(kind):
    """Arrow glyphs in camera space (x right, y up, cube radius ~0.87). kind: left/right/up/down/roll_l/roll_r."""
    if kind in ("left", "right", "up", "down"):
        tri = np.array([[0.0, 0.11, 0.0], [0.0, -0.11, 0.0], [0.13, 0.0, 0.0]])
        ang = {"right": 0, "up": 90, "left": 180, "down": 270}[kind]
        c, s = np.cos(np.radians(ang)), np.sin(np.radians(ang))
        R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        off = R @ np.array([1.02, 0.0, 0.0])
        return pv.PolyData(tri @ R.T + off, faces=[3, 0, 1, 2])
    # curved arrows at the top corners (roll_l top left, roll_r top right): an arc band plus a head
    sgn = 1 if kind == "roll_l" else -1
    cen = np.array([0.0, 0.0, 0.0])
    a0, a1 = np.radians(118 if sgn > 0 else 62), np.radians(152 if sgn > 0 else 28)
    angs = np.linspace(a0, a1, 10)
    r0, r1 = 1.0, 1.08
    pts, faces = [], []
    for k, a in enumerate(angs):
        pts += [cen + [r0 * np.cos(a), r0 * np.sin(a), 0], cen + [r1 * np.cos(a), r1 * np.sin(a), 0]]
        if k:
            i = 2 * k
            faces += [4, i - 2, i - 1, i + 1, i]
    a = angs[-1]
    t = np.array([-np.sin(a), np.cos(a), 0.0]) * (1 if sgn > 0 else -1)   # direction of travel
    rad = np.array([np.cos(a), np.sin(a), 0.0])
    base = len(pts)
    pts += [rad * (r0 - 0.06), rad * (r1 + 0.06), rad * (r0 + r1) / 2 + t * 0.12]
    faces += [3, base, base + 1, base + 2]
    return pv.PolyData(np.array(pts), faces=faces)


class ViewCube:
    """The cube and its arrows, drawn over the plotter's top-right corner. on_view(direction, up) sets a view."""

    def __init__(self, plotter, on_view, on_turn):
        self.plotter = plotter
        self.on_view = on_view
        self.on_turn = on_turn
        self.hover = None
        t = theme.current()
        self.col_face, self.col_bevel, self.col_hover = "#3a3a40", "#2b2b30", theme.BRAND_RED
        self.ren = vtk.vtkRenderer()
        self.ren.SetLayer(1)
        self.ren.InteractiveOff()
        rw = plotter.ren_win
        rw.SetNumberOfLayers(max(2, rw.GetNumberOfLayers()))
        rw.AddRenderer(self.ren)
        cam = self.ren.GetActiveCamera()
        cam.ParallelProjectionOn()
        cam.SetParallelScale(1.32)
        self.ren.LightFollowCameraOn()
        # regions
        self.regions = {}       # vtkActor -> direction
        for d, pts in _regions():
            pd = pv.PolyData(pts, faces=[len(pts)] + list(range(len(pts))))
            a = self._actor(pd, self.col_face if sum(map(abs, d)) == 1 else self.col_bevel)
            a.GetProperty().SetAmbient(0.35)
            a.GetProperty().SetDiffuse(0.75)
            self.regions[a] = d
        # outline of the faces
        lines = pv.PolyData()
        for d, pts in _regions():
            lines = lines.merge(pv.lines_from_points(np.vstack([pts, pts[:1]])))
        self.outline = self._actor(lines, t.edge, pickable=False)
        self.outline.GetProperty().SetLineWidth(1.0)
        for d, (text, up) in FACES.items():
            a = self._actor(_label(text, d, up), "#f4f4f5", pickable=False)
            a.GetProperty().SetAmbient(1.0)
            a.GetProperty().SetDiffuse(0.0)
        # arrows (placed in camera space before every render)
        self.arrows = {}
        self._arrow_pd = {}
        for kind in ("left", "right", "up", "down", "roll_l", "roll_r"):
            pd = _arrow(kind)
            self._arrow_pd[kind] = pd.points.copy()
            a = self._actor(pd, "#c8c8ce")
            a.GetProperty().SetAmbient(1.0)
            a.GetProperty().SetDiffuse(0.0)
            self.arrows[a] = kind
        self.picker = vtk.vtkCellPicker()
        self.picker.SetTolerance(0.002)
        self._resize()
        rw.AddObserver("StartEvent", lambda *_: self.sync())
        iren = plotter.iren.interactor
        self._press_tag = iren.AddObserver("LeftButtonPressEvent", self._on_press, 10.0)
        iren.AddObserver("MouseMoveEvent", self._on_move, 10.0)
        iren.AddObserver("ConfigureEvent", lambda *_: self._resize())

    def _actor(self, pd, color, pickable=True):
        m = vtk.vtkPolyDataMapper()
        m.SetInputData(pd)
        a = vtk.vtkActor()
        a.SetMapper(m)
        a.GetProperty().SetColor(pv.Color(color).float_rgb)
        a.SetPickable(pickable)
        self.ren.AddActor(a)
        return a

    # ------------------------------------------------------------------ layout / camera
    def _resize(self):
        w, h = self.plotter.ren_win.GetSize()
        if w <= 0 or h <= 0:
            return
        try:
            dpr = float(self.plotter.interactor.devicePixelRatioF())
        except Exception:  # noqa: BLE001
            dpr = 1.0
        side = min(SIZE_PX * dpr, max(80 * dpr, 0.4 * min(w, h)))    # smaller in small analysis panels
        sx, sy = side / w, side / h
        mx, my = MARGIN_PX * dpr / w, MARGIN_PX * dpr / h
        self.ren.SetViewport(1 - mx - sx, 1 - my - sy, 1 - mx, 1 - my)

    def sync(self):
        """Point the cube's camera like the main camera and keep the arrows fixed on screen."""
        main = self.plotter.renderer.GetActiveCamera()
        dop = np.array(main.GetDirectionOfProjection(), float)
        up = np.array(main.GetViewUp(), float)
        cam = self.ren.GetActiveCamera()
        cam.SetFocalPoint(0, 0, 0)
        cam.SetPosition(*(-dop * 5))
        cam.SetViewUp(*up)
        cam.SetClippingRange(0.1, 20)
        right = np.cross(dop, up)
        right /= np.linalg.norm(right) or 1
        up = np.cross(right, dop)
        toward = -dop
        R = np.column_stack([right, up, toward])
        for a, kind in self.arrows.items():
            P = self._arrow_pd[kind]
            if kind.startswith("roll"):
                P = P * 1.0
            pd = a.GetMapper().GetInput()
            pd.GetPoints().SetData(numpy_support.numpy_to_vtk(P @ R.T + toward * 1.2, deep=True))
            pd.GetPoints().Modified()
            pd.Modified()

    # ------------------------------------------------------------------ interaction
    def _pick(self):
        x, y = self.plotter.iren.interactor.GetEventPosition()
        if not self.ren.IsInViewport(x, y):
            return None, False
        if self.picker.Pick(x, y, 0, self.ren):
            a = self.picker.GetActor()
            if a in self.regions:
                return ("view", self.regions[a]), True
            if a in self.arrows:
                return ("turn", self.arrows[a]), True
        return None, True

    def _on_move(self, *_):
        hit, inside = self._pick()
        key = hit[1] if hit else None
        if key == self.hover:
            return
        self.hover = key
        for a, d in self.regions.items():
            base = self.col_face if sum(map(abs, d)) == 1 else self.col_bevel
            a.GetProperty().SetColor(pv.Color(self.col_hover if d == key else base).float_rgb)
        for a, kind in self.arrows.items():
            a.GetProperty().SetColor(pv.Color(self.col_hover if kind == key else "#c8c8ce").float_rgb)
        self.plotter.render()

    def _on_press(self, obj, _ev):
        hit, inside = self._pick()
        if not inside:
            return
        cmd = obj.GetCommand(self._press_tag)
        if cmd is not None:
            cmd.SetAbortFlag(1)          # the click belongs to the cube: don't rotate the scene
        if hit is None:
            return
        what, key = hit
        if what == "view":
            d = np.array(key, float)
            if key in ((0, 1, 0),):
                up = (0, 0, -1)
            elif key in ((0, -1, 0),):
                up = (0, 0, 1)
            else:
                up = (0, 1, 0)
            self.on_view(d, up)
        else:
            self.on_turn(key)


def turn_camera(cam, kind, deg=45.0):
    """Turn the view about the screen axes: left/right swing around the box, up/down tilt over it, roll_l/roll_r
    spin it on screen."""
    if kind == "left":
        cam.Azimuth(-deg)
    elif kind == "right":
        cam.Azimuth(deg)
    elif kind == "up":
        cam.Elevation(deg)
        cam.OrthogonalizeViewUp()
    elif kind == "down":
        cam.Elevation(-deg)
        cam.OrthogonalizeViewUp()
    elif kind == "roll_l":
        cam.Roll(deg)
    elif kind == "roll_r":
        cam.Roll(-deg)
