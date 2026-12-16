"""Air load of a real (curved) cone, so the moving mass stays consistent with the datasheet.

A datasheet's Mms includes the air the cone carries on both sides. The library removes the flat-piston estimate
(2 x 8/3 rho a^3, `Driver.air_load_mass`) to get the bare diaphragm mass Mmd, and the 3D model then adds back the
air load it computes itself. With a flat disc in the model the two describe the same thing. A real cone carries more
air: the air in its cavity, and the air squeezed between its back and the motor. If Mmd were still taken from the
flat estimate, that extra air would be counted twice (in Mms and again in the 3D model) and the resonance would come
out low.

So for each real cone we compute, at a low frequency, the air mass on each side of the actual geometry and of a flat
disc of the same Sd, each mounted in an infinite baffle (the flat formula's own assumption), with the same 3D FEM solver.
Their difference dM corrects the diaphragm mass: Mmd = Mms - M_flat - dM (`post/response.evaluate` adds -j w dM to
the mechanical impedance). Both sides are solved as "front" problems: the back side is mirrored through the frame
plane, so the same weighted cone load applies.
"""
from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np

from ..constants import C0


def _side_mass_axi(pieces, taper, Sd, r_plane, extra=None, fixed=(), ka=0.06):
    """The same air mass from the axisymmetric solver (fem/axisym.py): ~0.1 s instead of seconds, and agrees with
    the 3D one (_side_mass) to ~0.3 % (test_cone). extra: the fixed motor polygon, cut out of the air."""
    import netgen.occ as occ

    from . import axisym
    a = math.sqrt(Sd / math.pi)
    R = 7.0 * max(r_plane, a)
    face = axisym.profile_in_baffle(pieces, R, 0, fixed)
    if extra is not None:
        mp = occ.WorkPlane()
        mp.MoveTo(*extra[0])
        for q in extra[1:]:
            mp.LineTo(*q, name="wall")
        mp.Close(name="wall")
        cut = mp.Face()
        if cut.mass < 0:
            cut = cut.Reversed()
        face = face - cut
    d = axisym.AxiDesign(face, R, True, [axisym.AxiSource(0, taper=taper)],
                         edge_maxh={"wall": 0.08 * a, "cone_front_0": 0.06 * a, "baffle": 0.3 * a})
    f = ka * C0 / (2 * math.pi * a)
    m = d.model(f)                                    # fine at the driver, graded out to R / 8
    P = m.solve(f)
    return float(m.forces(P)[0, 0].imag / (2 * math.pi * f))


def _side_mass(pieces, taper, Sd, r_plane, extra=None, ka=0.06, h_surf=None):
    """Air mass (kg) on one side of a moving surface in an infinite rigid baffle at z = 0 (air above).

    pieces: the moving surface's profile [(r, z) lists] from the axis outward, ending on the plane (z = 0) at
    r_plane; taper(r): its velocity weight; extra: a fixed solid in the air (the motor, mirrored), as (r, z) polygon
    points of a revolved region. The solve is a low-frequency 3D FEM (ka ~ 0.06): mass = Im(Za) / w."""
    import netgen.occ as occ

    from ..geometry.scene import DriverPlacement, MeshSettings
    from ..mesh.acoustic_mesh import from_netgen
    from .solver import FEMModel, Source

    a = math.sqrt(Sd / math.pi)
    R = 7.0 * max(r_plane, a)
    zlo = -1.5 * R                      # the baffle half-space reaches below the ball (one air region above)
    wp = occ.WorkPlane()
    wp.MoveTo(*pieces[0][0])
    for p in pieces:
        for q in p[1:]:
            wp.LineTo(*q, name="cone_front_0")
    wp.LineTo(1.5 * R, 0.0, name="wall").LineTo(1.5 * R, zlo, name="wall").LineTo(0.0, zlo, name="wall")
    wp.Close(name="wall")
    behind = wp.Face().Revolve(occ.Axis(occ.Pnt(0, 0, 0), occ.Dir(0, 1, 0)), 360)
    if behind.mass < 0:
        behind = behind.Reversed()
    ball = occ.Sphere(occ.Pnt(0, 0, 0), R)
    ball.faces.name = "outer"
    air = ball - behind
    if extra is not None:
        mp = occ.WorkPlane()
        mp.MoveTo(*extra[0])
        for q in extra[1:]:
            mp.LineTo(*q, name="motor")
        mp.Close(name="motor")
        ex = mp.Face().Revolve(occ.Axis(occ.Pnt(0, 0, 0), occ.Dir(0, 1, 0)), 360)
        if ex.mass < 0:
            ex = ex.Reversed()
        air = air - ex
    hs = h_surf or 0.2 * a
    for f in air.faces:
        if f.name in ("cone_front_0", "motor"):
            f.maxh = hs
        if f.name not in ("cone_front_0", "outer"):
            f.name = "wall"
    ngmesh = occ.OCCGeometry(air).GenerateMesh(maxh=R / 3, grading=0.3)
    mesh = from_netgen(ngmesh, np.zeros(3), R, info={"route": "occ"}, curved=True)
    # the local frame: profile y = axial -> global y (revolved about the y axis); the placement looks along +y
    g = SimpleNamespace(taper=taper)
    pl = DriverPlacement("airload", "x", np.zeros(3), np.array([0.0, 1.0, 0.0]), a, a, 0.0, one_sided=True)
    pl.cone = g
    drv = SimpleNamespace(kind="woofer")
    fem = FEMModel(mesh, [Source(pl, drv, 0)], exterior="sphere")
    f = ka * C0 / (2 * math.pi * a)
    P, _ = fem.solve_unit_fields(f)
    Za = fem.piston_forces(P)[0, 0]
    return float(Za.imag / (2 * math.pi * f))


def mass_correction(geom) -> float:
    """dM (kg): air mass of the real cone (both sides, each in an infinite baffle) minus that of a flat disc of the
    same Sd computed the same way. Cached per geometry."""
    key = (round(geom.Sd, 9),) + tuple(round(float(v), 6) for v in (
        geom.r_hole, geom.r_cap, geom.r_cone, geom.r_sur, geom.z_edge, geom.z_inner, geom.thickness, geom.r_pole,
        geom.z_pole_top, geom.r_mag, geom.z_mag_top, geom.z_back, geom.shape.cap_height, geom.shape.roll)) + \
        (geom.shape.cap, geom.shape.profile)
    return _mass_correction(key, geom)


_CACHE: dict = {}


def _mass_correction(key, geom) -> float:
    if key in _CACHE:
        return _CACHE[key]
    Sd = geom.Sd
    a = math.sqrt(Sd / math.pi)
    tau = geom.thickness
    ze = geom.z_edge
    segs = [p for n, p in geom.segments(n_roll=5) if n != "pole"]
    # front: the profile relative to the frame plane (z_edge -> 0); the roll stands above it
    front = [[(r, z - ze) for r, z in p] for p in segs]
    if geom.r_hole > 0:          # open centre: the fixed pole face closes it (a wall at the cone's inner edge)
        front = [[(0.0, geom.z_inner - ze), (geom.r_hole, geom.z_inner - ze)]] + front
    # back: mirrored through the back of the frame plane (z_edge - tau): z' = -(z - tau - (ze - tau))
    back = [[(r, -(z - ze)) for r, z in p] for p in segs]
    if geom.r_hole > 0:
        back = [[(0.0, -(geom.z_inner - ze)), (geom.r_hole, -(geom.z_inner - ze))]] + back
    zp = lambda z: -(z - (ze - tau))          # noqa: E731 - motor coordinates, mirrored like the back surface
    motor = [(0.0, zp(geom.z_back)), (geom.r_mag, zp(geom.z_back)), (geom.r_mag, zp(geom.z_mag_top)),
             (geom.r_pole, zp(geom.z_mag_top)), (geom.r_pole, zp(geom.z_pole_top)), (0.0, zp(geom.z_pole_top))]
    taper = geom.taper
    flat = [[(0.0, 0.0), (a, 0.0)]]
    flat_taper = lambda r: np.where(np.asarray(r) <= a * (1 + 1e-6), 1.0, 0.0)   # noqa: E731
    fixed = (0,) if geom.r_hole > 0 else ()          # the pole face of an open centre does not move
    m_front = _side_mass_axi(front, taper, Sd, geom.r_sur, fixed=fixed)
    m_back = _side_mass_axi(back, taper, Sd, geom.r_sur, extra=motor, fixed=fixed)
    m_flat = _side_mass_axi(flat, flat_taper, Sd, a)
    dM = m_front + m_back - 2 * m_flat
    _CACHE[key] = dM
    return dM
