"""Real cone shapes: the moving surface of a cone driver as a curved, rigidly moving surface.

The default driver model is a flat disc of area Sd in its mounting hole (scene.DriverPlacement). That is fine for
boxes, but a phase plug sits inside the cone's cavity, a few millimeters from the cone and dust cap, so the cavity,
path lengths and front-chamber volume must be real. This module turns a driver's cone description (or an estimate
from its size, always labeled as such) into:

* a 2D profile in the (r, z) half-plane of the driver: r = distance from the driver axis, z = position along the
  axis measured from the driver's FRONT PLANE (the frame face / top of the surround roll, = DriverPlacement
  .front_center), negative behind it. The profile runs dust cap -> cone -> surround roll;
* the velocity taper of the surround: the cone and cap move with the voice coil (weight 1), the surround from 1 at
  the cone edge to 0 at the frame, linearly. The cone radius is solved so that the projected, weighted area is
  exactly the datasheet Sd, so the volume velocity (and with it all bass behavior) matches the flat-disc model;
* an OpenCASCADE solid of revolution of the driver body behind the profile (front faces named cone_front_<i>, the
  flat back face cone_back_<i>), for the exact-geometry mesher.

Rigid axial motion with velocity u gives the air a normal velocity u (axis . nu) on the moving surface (nu = unit
normal into the air), times the taper. The same weight turns the surface pressure into the force on the cone
(reciprocity), so the solver's driver coupling (Za, D) keeps its form; only the surface changes.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

CAP_TYPES = ("dome", "inverted", "flat", "none")
# Cone flex (break-up). A point of a cone moves with the voice coil only below its local ring frequency
# f_R = c cos(alpha) / (2 pi r) (Kaizer 1979, as quoted by Ni, Elliott & Langley, ISVR: c = longitudinal wave speed
# of the cone material, r = radius, alpha = local semi-apex angle, so r / cos(alpha) is the distance from the cone to
# the axis perpendicular to the cone). Above it the region is in bending: the edge flexes first and the rigid
# centre shrinks as the frequency rises (Adams, "Measuring speaker motion with a laser", Audio, Sept. 1981).
# Longitudinal wave speeds sqrt(E / (rho (1 - nu^2))): paper from E = 2 GPa (Adams) and rho ~680 kg/m^3, which
# reproduces Adams's ~1.8 kHz for a 16 cm, 60 deg paper cone; aluminium from E = 70 GPa, rho = 2700 kg/m^3
# (Adams: ~5 kHz, this gives 5.4 kHz); polypropylene from E ~1.5 GPa, rho ~905 kg/m^3 (typical handbook values).
MATERIALS = {"paper": 1800.0, "polypropylene": 1400.0, "aluminium": 5400.0}
FLEX_RIGID = 0.35   # share of the moving mass that never decouples (voice coil, former, dust cap): a model
#                     assumption until calibrated against measurements
FLEX_ZETA = 0.707   # damping of each ring's roll-off (Butterworth: flat, no peak; the real fine structure of
#                     break-up peaks is averaged out; an assumption to calibrate)
SUR_ZETA = 0.25     # damping of the surround's own resonance when only its frequency is given
# The surround (half roll) has a resonance of its own: its roll moves on the cone edge like a mass on a spring
# (base excitation), with more motion than the edge around its frequency and less above it, and the response shows
# a bump (or a dip where the roll radiates out of phase) there. Off unless fitted (sur_freq), as it depends on the
# surround's material and build, which the T/S data don't give.
FLEX_SOURCES = ("", "datasheet", "measurement")
PROFILES = ("straight", "curved")
SOURCES = ("measured", "datasheet", "estimated")
CURVED_BEND = 0.6         # curvilinear cone: recess = depth (1 - t)(1 - 0.6 t): 1.6 x the chord's slope at the
#                           coil, 0.4 x at the rim. Not flat at the rim: a real curvilinear cone still meets its
#                           surround at an angle, and a flat rim would give the outer ring no ring stiffness at all.


@dataclass
class ConeShape:
    """A cone driver's moving-surface shape (SI). `source` says where the numbers came from."""

    depth: float                # recess of the cone's inner edge (cap edge) behind its outer edge
    cap_radius: float           # dust cap radius (with cap="none": the voice-coil radius, the open centre)
    cap_height: float           # dome height above (dome) or below (inverted) the cap edge
    cap: str = "dome"           # dome | inverted | flat | none (open centre: a fixed pole piece / stock plug)
    profile: str = "straight"   # straight | curved
    surround_width: float = 0.0
    roll: float = 0.0           # surround roll height (up-roll), the cone edge sits this far behind the front plane
    vc_radius: float = 0.0
    source: str = "estimated"   # measured | datasheet | estimated
    material: str = "paper"     # cone material (MATERIALS), sets the wave speed for cone flex
    wave_speed: float = 0.0     # m/s; 0 = from the material
    flex_zeta: float = 0.0      # damping of the rings' roll-off; 0 = FLEX_ZETA
    flex_rigid: float = 0.0     # share of the moving mass that never decouples; 0 = FLEX_RIGID
    sur_freq: float = 0.0       # Hz, the surround's own resonance (0 = none: the roll follows the cone edge)
    sur_zeta: float = 0.0       # its damping; 0 = SUR_ZETA
    flex_source: str = ""       # "" physics only | "datasheet" | "measurement": what the flex was calibrated to
    flex_note: str = ""         # the curve it was calibrated to, and the fit's error

    # JSON records keep millimeters, like the rest of the driver library
    _MM = ("depth", "cap_radius", "cap_height", "surround_width", "roll", "vc_radius")

    def to_record(self) -> dict:
        d = asdict(self)
        return {(k + "_mm" if k in self._MM else k): (round(v * 1e3, 3) if k in self._MM else v) for k, v in d.items()}

    @classmethod
    def from_record(cls, rec: dict) -> "ConeShape":
        kw = {}
        for k in cls.__dataclass_fields__:
            if k in cls._MM and rec.get(k + "_mm") is not None:
                kw[k] = float(rec[k + "_mm"]) * 1e-3
            elif k not in cls._MM and k in rec:
                kw[k] = rec[k]
        s = cls(**{"depth": 0.0, "cap_radius": 0.0, "cap_height": 0.0, **kw})
        s.check()
        return s

    def check(self):
        if self.cap not in CAP_TYPES:
            raise ValueError(f"cone cap must be one of {CAP_TYPES}, not '{self.cap}'")
        if self.profile not in PROFILES:
            raise ValueError(f"cone profile must be one of {PROFILES}, not '{self.profile}'")
        if self.source not in SOURCES:
            raise ValueError(f"cone shape source must be one of {SOURCES}, not '{self.source}'")
        if self.material not in MATERIALS:
            raise ValueError(f"cone material must be one of {tuple(MATERIALS)}, not '{self.material}'")
        if self.wave_speed < 0:
            raise ValueError("cone wave speed must not be negative")
        if self.flex_zeta < 0 or self.flex_zeta > 5:
            raise ValueError("cone flex damping must be between 0 and 5")
        if not 0 <= self.flex_rigid < 1:
            raise ValueError("cone rigid share must be from 0 to below 1")
        if self.sur_freq < 0 or self.sur_zeta < 0 or self.sur_zeta > 5:
            raise ValueError("surround resonance: frequency must not be negative, damping from 0 to 5")
        if self.flex_source not in FLEX_SOURCES:
            raise ValueError(f"cone flex calibration must be one of {FLEX_SOURCES}")
        for k in self._MM:
            if getattr(self, k) < 0:
                raise ValueError(f"cone {k} must not be negative")


def estimate(Sd: float) -> ConeShape:
    """A typical cone for this size, from proportions of common woofers and midranges (6.5": 38 mm coil, ~30 mm
    cone depth, 12 mm surround). Always marked 'estimated': measure the real driver for plug work."""
    a = math.sqrt(Sd / math.pi)
    vc = 0.29 * a
    return ConeShape(depth=0.46 * a, cap_radius=1.25 * vc, cap_height=0.35 * 1.25 * vc, cap="dome",
                     profile="straight", surround_width=0.18 * a, roll=0.075 * a, vc_radius=vc, source="estimated")



def estimate_dome(Sd: float) -> ConeShape:
    """A dome tweeter's moving surface (for placing a phase plug in front of it): almost all dome, a shallow rim and a
    narrow roll surround (1in: 13 mm radius, ~5 mm high). Always 'estimated'."""
    a = math.sqrt(Sd / math.pi)
    return ConeShape(depth=0.02 * a, cap_radius=0.82 * a, cap_height=0.38 * a, cap="dome", profile="straight",
                     surround_width=0.15 * a, roll=0.05 * a, vc_radius=0.82 * a, source="estimated", material="aluminium")

@dataclass
class ConeGeometry:
    """A ConeShape resolved for one placement: exact radii (Sd-preserving) and the profile, in the driver's (r, z)."""

    shape: ConeShape
    Sd: float
    r_hole: float               # open centre (cap="none"), else 0
    r_cap: float
    r_cone: float               # cone outer edge = surround inner edge
    r_sur: float                # surround outer edge (frame)
    z_edge: float               # z of the cone edge / surround attachment (= -roll)
    z_inner: float              # z of the cone's inner edge (cap edge)
    thickness: float            # cone shell thickness (the back surface is the front one moved back by this)
    r_pole: float               # pole piece / voice-coil region (fixed), from the magnet up to under the cap
    z_pole_top: float
    r_mag: float                # magnet + plates (fixed), at the back
    z_mag_top: float
    z_back: float               # back of the magnet (= -mounting depth)
    r_frame_in: float = 0.0     # inner radius of the frame flange (= r_sur)

    @property
    def depth_total(self) -> float:
        return -self.z_back

    @property
    def r_seal(self) -> float:
        """Outer radius of the motor's top. An open centre: a little past the cone's inner rim, under it, so the fixed
        pole closes the opening (a real driver leaks there only through the narrow, lossy voice-coil gap; an open
        annulus between pole and cone made a 'sealed' box behave like a ported one). Else the pole radius."""
        if self.r_hole <= 0:
            return self.r_pole
        tau = self.thickness
        for k in (0.5, 0.35, 0.2):            # the seal's outer top corner must lie inside the cone shell
            r = self.r_hole + k * tau
            if self.z_front(r) - tau < self.z_pole_top - 0.1 * tau:
                return r
        return self.r_hole + 0.2 * tau

    def motor_profile(self) -> list:
        """The fixed motor as a closed (r, z) polygon (counter-clockwise from the back on the axis): magnet, then the
        pole up to z_pole_top, widened to r_seal under an open centre's inner rim."""
        rt = self.r_seal
        return [(0.0, self.z_back), (self.r_mag, self.z_back), (self.r_mag, self.z_mag_top),
                (rt, self.z_mag_top), (rt, self.z_pole_top), (0.0, self.z_pole_top)]

    # ------------------------------------------------------------------ taper
    def taper(self, r):
        """Velocity weight at radius r: 1 on cone and cap, linear 1 -> 0 across the surround, 0 outside and in an
        open center (the fixed pole)."""
        r = np.asarray(r, float)
        w = max(self.r_sur - self.r_cone, 1e-12)
        t = np.clip(1.0 - (r - self.r_cone) / w, 0.0, 1.0)
        t = np.where(r <= self.r_cone, 1.0, t)
        return np.where(r < self.r_hole - 1e-9, 0.0, t)

    def weighted_area(self) -> float:
        """Projected, taper-weighted area of the moving surface (= Sd by construction)."""
        w = self.r_sur - self.r_cone
        return math.pi * (self.r_cone**2 - self.r_hole**2) + math.pi * (self.r_cone * w + w * w / 3.0)

    # ------------------------------------------------------------------ profile
    def segments(self, n_cone: int = 9, n_roll: int = 9, n_cap: int = 7):
        """The front profile as named pieces [(name, [(r, z), ...]), ...] from the axis (or the open center) out to
        the frame. name is 'cap' | 'pole' | 'cone' | 'roll'; consecutive pieces share their end points."""
        s = self.shape
        out = []
        zi, ze = self.z_inner, self.z_edge
        if s.cap == "none":
            out.append(("pole", [(0.0, zi), (self.r_hole, zi)]))
        elif s.cap == "flat" or s.cap_height <= 1e-6:
            out.append(("cap", [(0.0, zi), (self.r_cap, zi)]))
        else:
            # spherical cap through (r_cap, zi) with apex height h
            h = s.cap_height * (1 if s.cap == "dome" else -1)
            R = (self.r_cap**2 + h * h) / (2 * abs(h))
            pts = []
            for k in range(n_cap):
                r = self.r_cap * k / (n_cap - 1)
                dz = math.sqrt(max(R * R - r * r, 0.0)) - (R - abs(h))
                pts.append((r, zi + math.copysign(dz, h)))
            pts[-1] = (self.r_cap, zi)
            out.append(("cap", pts))
        r_in = self.r_hole if s.cap == "none" else self.r_cap
        cone = []
        for k in range(n_cone if s.profile == "curved" else 2):
            t = k / ((n_cone if s.profile == "curved" else 2) - 1)
            r = r_in + t * (self.r_cone - r_in)
            rec = (1 - t) * (1 - CURVED_BEND * t) if s.profile == "curved" else 1 - t
            cone.append((r, ze - (ze - zi) * rec))
        out.append(("cone", cone))
        if self.r_sur - self.r_cone > 1e-6:
            roll = []
            for k in range(n_roll):
                t = k / (n_roll - 1)
                roll.append((self.r_cone + t * (self.r_sur - self.r_cone), ze + s.roll * math.sin(math.pi * t)))
            out.append(("roll", roll))
        return out

    def z_front(self, r: float) -> float:
        """z of the front surface at radius r (linear between profile points)."""
        pts = [p for _n, seg in self.segments(n_cone=41, n_roll=41, n_cap=41) for p in seg]
        rs = np.array([p[0] for p in pts]); zs = np.array([p[1] for p in pts])
        return float(np.interp(r, rs, zs))

    # ------------------------------------------------------------------ flex (break-up)
    def wave_speed(self) -> float:
        return float(self.shape.wave_speed or MATERIALS[self.shape.material])

    def flex_zeta(self) -> float:
        return float(self.shape.flex_zeta or FLEX_ZETA)

    def flex_rigid(self) -> float:
        return float(self.shape.flex_rigid or FLEX_RIGID)

    def surround(self):
        """(frequency Hz, damping) of the surround's own resonance, or None."""
        return [float(self.shape.sur_freq), float(self.shape.sur_zeta or SUR_ZETA)] if self.shape.sur_freq else None

    def _cone_slope(self, r):
        """cos(alpha) of the cone profile at radius r (alpha = angle between the cone surface and the axis)."""
        pts = dict(self.segments(n_cone=41))["cone"]
        rs = np.array([p[0] for p in pts]); zs = np.array([p[1] for p in pts])
        mid = 0.5 * (rs[1:] + rs[:-1])
        dr, dz = np.diff(rs), np.diff(zs)
        cos_a = np.abs(dz) / np.hypot(dr, dz)
        return np.interp(r, mid, cos_a) if len(mid) > 1 else np.full_like(np.asarray(r, float), cos_a[0])

    def ring_frequency(self, r):
        """Local ring frequency (Hz) at radius r: inf where the surface moves with the coil whatever the frequency
        (dust cap, open center), the cone edge's value across the surround (it follows the cone edge)."""
        r = np.atleast_1d(np.asarray(r, float))
        r_in = self.r_hole if self.shape.cap == "none" else self.r_cap
        rr = np.clip(r, r_in, self.r_cone)
        f = self.wave_speed() * self._cone_slope(rr) / (2 * np.pi * np.maximum(rr, 1e-6))
        return np.where(r <= r_in + 1e-9, np.inf, np.maximum(f, 1.0))

    def flex_onset(self) -> float:
        """Frequency (Hz) where the cone's outer edge starts to flex."""
        return float(self.ring_frequency([self.r_cone])[0])

    def flex_full(self) -> float:
        """Frequency (Hz) above which the whole cone is in bending (ring frequency at its inner edge)."""
        r_in = self.r_hole if self.shape.cap == "none" else self.r_cap
        return float(self.ring_frequency([r_in + 1e-6])[0])

    def ring_nodes(self, n: int = 8):
        """Radii of the flex rings: the inner edge of the cone (cap and open center move with the coil), n points
        across the cone, and the frame. The motion between nodes is interpolated linearly (hat functions)."""
        r_in = self.r_hole if self.shape.cap == "none" else self.r_cap
        nodes = list(np.linspace(r_in, self.r_cone, n + 1)) + [self.r_sur]
        if r_in > 1e-9:
            nodes = [0.0] + nodes
        return np.array(nodes)

    def ring_shapes(self, r, nodes=None):
        """(len(r), K) hat functions of the ring nodes at radii r: they sum to one."""
        nodes = self.ring_nodes() if nodes is None else nodes
        r = np.atleast_1d(np.asarray(r, float))
        out = np.zeros((len(r), len(nodes)))
        for k in range(len(nodes)):
            e = np.zeros(len(nodes)); e[k] = 1.0
            out[:, k] = np.interp(r, nodes, e)
        return out

    def ring_areas(self, nodes=None):
        """Taper-weighted projected area of each ring (m^2); they add up to Sd."""
        nodes = self.ring_nodes() if nodes is None else nodes
        r = np.linspace(0.0, self.r_sur, 4001)
        dA = self.taper(r) * 2 * np.pi * r
        sh = self.ring_shapes(r, nodes)
        A = np.trapezoid(sh * dA[:, None], r, axis=0)
        return A * (self.Sd / A.sum())

    def ring_weights(self, f, nodes=None):
        """Complex velocity of each ring per unit voice-coil velocity at frequency f (Hz): a second-order roll-off at
        the ring's ring frequency, 1 / (1 - x^2 + 2 j z x), x = f / f_R, z = FLEX_ZETA: 1 below (membrane-stiff),
        decoupling at -12 dB/octave above (Adams: the region beyond the transition stops radiating), always
        lagging. Passive with the matching complex mass on the coil (flex_mass_factor) and the conjugate weights
        for the force on the coil (power-consistent)."""
        return flex_weights({"fr": [None if not np.isfinite(x) else x
                                    for x in self.ring_frequency(self.ring_nodes() if nodes is None else nodes)],
                             "zeta": self.flex_zeta(), "sur": self.surround()}, [f])[0]

    def flex_record(self, n: int = 8) -> dict:
        """What the post-processing needs to account for flex: ring frequencies, ring areas, the rigid share."""
        nodes = self.ring_nodes(n)
        fr = self.ring_frequency(nodes)
        return {"fr": [float(x) if np.isfinite(x) else None for x in fr], "area": self.ring_areas(nodes).tolist(),
                "rigid": self.flex_rigid(), "zeta": self.flex_zeta(), "onset": self.flex_onset(),
                "sur": self.surround()}

    def displaced_volume(self) -> float:
        """Box air the driver takes up compared with a flat disc in the panel: the cone's cavity (that air is in
        front of the cone, outside the box) plus the motor."""
        motor = math.pi * self.r_mag ** 2 * max(self.z_mag_top - self.z_back, 0.0) + \
            math.pi * self.r_seal ** 2 * max(self.z_pole_top - self.z_mag_top, 0.0)
        return self.cavity_volume() + motor

    def cavity_volume(self) -> float:
        """Air volume between the profile and the front plane (the cone's cavity), by the shell rule."""
        vol = 0.0
        for _name, pts in self.segments(n_cone=41, n_roll=41, n_cap=41):
            for (r0, z0), (r1, z1) in zip(pts[:-1], pts[1:]):
                vol += math.pi * (r1 * r1 - r0 * r0) * -(z0 + z1) / 2
        return vol


def resolve(shape: ConeShape, Sd: float, max_outer: float | None = None, min_depth: float = 0.0,
            mounting_depth: float | None = None) -> ConeGeometry:
    """Fit the shape to the datasheet Sd: the cone radius solves pi (rc^2 - rh^2) + pi (rc w + w^2/3) = Sd, so the
    weighted projected area is Sd exactly. max_outer (m): the frame's inner radius; a surround that would reach past
    it is narrowed. The driver behind the cone is a thin cone shell (air on both sides: real baskets are open) and a
    fixed motor: a pole up to a few mm under the dust cap (the air under the cap stays connected, as through a real
    voice-coil gap and pole vent, so the back of the cone still moves Sd of air) and a magnet at the back
    (mounting_depth when known)."""
    shape.check()
    w = shape.surround_width
    rh = (shape.cap_radius or shape.vc_radius) if shape.cap == "none" else 0.0
    for _ in range(40):
        disc = w * w - 4 * (w * w / 3 - rh * rh - Sd / math.pi)
        rc = (-w + math.sqrt(max(disc, 0.0))) / 2
        if max_outer is None or rc + w <= max_outer or w < 1e-4:
            break
        w *= 0.8
    if rc <= max(rh, shape.cap_radius if shape.cap != "none" else 0.0) + 1e-4:
        raise ValueError("cone shape: the dust cap / open center is as large as the whole cone (check the sizes)")
    s = ConeShape(**{**asdict(shape), "surround_width": w})
    a = math.sqrt(Sd / math.pi)
    z_edge = -s.roll
    z_inner = z_edge - s.depth
    tau = max(0.0015, 0.025 * a)
    g = ConeGeometry(shape=s, Sd=Sd, r_hole=rh, r_cap=(0.0 if s.cap == "none" else s.cap_radius), r_cone=rc,
                     r_sur=rc + w, z_edge=z_edge, z_inner=z_inner, thickness=tau, r_pole=0.0, z_pole_top=0.0,
                     r_mag=0.0, z_mag_top=0.0, z_back=0.0, r_frame_in=rc + w)
    vc = s.vc_radius or 0.29 * a
    if s.cap == "none":
        g.r_pole = max(rh - max(0.0015, 0.02 * a), 0.3 * rh)      # the pole face shows in the open centre
        g.z_pole_top = z_inner - 0.4 * tau     # just under the inner rim: the seal (r_seal) cuts the rim cleanly
    else:
        g.r_pole = min(vc, 0.8 * g.r_cap)
        under = min(g.z_front(r) for r in np.linspace(0.0, 1.15 * g.r_pole, 13)) - tau
        g.z_pole_top = under - max(0.003, 0.15 * g.r_cap)           # air under the dust cap
    g.r_mag = min(0.72 * a, 0.95 * g.r_sur)
    g.z_mag_top = min(g.z_pole_top - 0.005, g.z_front(g.r_mag) - tau - max(0.006, 0.12 * a))  # room for the spider
    back = g.z_mag_top - max(0.01, 0.3 * a)
    if mounting_depth:
        back = min(back, -float(mounting_depth))
    g.z_back = min(back, -min_depth)
    return g


# ---------------------------------------------------------------------- OpenCASCADE body
def occ_body(geom: ConeGeometry, front_center, axis, index: int, maxh_cone: float, h_min: float):
    """The driver as OpenCASCADE solids at the placement: the cone shell (front faces cone_front_<index>, back faces
    cone_back_<index>, the rim 'wall') fused with the fixed motor ('wall'). Curved pieces are exact splines, the
    surround roll is 4 straight pieces (see below). Faces get mesh sizes."""
    import netgen.occ as occ

    axis = np.asarray(axis, float)
    axis = axis / np.linalg.norm(axis)
    tau = geom.thickness
    front, back, rim = f"cone_front_{index}", f"cone_back_{index}", "wall"
    # the surround roll as 4 straight (conical) pieces: a smooth half-roll of ~12 mm makes netgen refine to ~1.5 mm
    # by curvature (5x the elements of the whole model); the polygon is within ~1 mm, far below a wavelength
    segs = [(n, p) for n, p in geom.segments(n_roll=5) if n != "pole"]
    # profile in the local x-y plane: x = r, y = z (axial); revolved about the local y axis
    r0 = segs[0][1][0][0]
    wp = occ.WorkPlane()
    wp.MoveTo(*segs[0][1][0])
    for name, p in segs:                         # front: from the axis (or the open centre) out to the frame
        nm = front + ("#roll" if name == "roll" else "")
        if len(p) == 2 or name == "roll":
            for q in p[1:]:
                wp.LineTo(*q, name=nm)
        elif p[0][0] < 1e-9 and len(p) >= 4:    # dust cap from the axis: a straight first piece (a spline
            wp.LineTo(*p[1], name=nm)             # leaving the axis gives a pole the symmetric cut can't mesh)
            wp.Spline([occ.gp_Pnt2d(*q) for q in p[2:]], name=nm)
        else:
            wp.Spline([occ.gp_Pnt2d(*q) for q in p[1:]], name=nm)
    wp.LineTo(geom.r_sur, geom.z_edge - tau, name=rim)
    for name, p in reversed(segs):               # back: the same surface moved back by the shell thickness
        q = [(r, z - tau) for r, z in reversed(p)]
        nm = back + ("#roll" if name == "roll" else "")
        if len(q) == 2 or name == "roll":
            for x in q[1:]:
                wp.LineTo(*x, name=nm)
        elif q[-1][0] < 1e-9 and len(q) >= 4:    # back of the dust cap, ending on the axis: same
            wp.Spline([occ.gp_Pnt2d(*x) for x in q[1:-1]], name=nm)
            wp.LineTo(*q[-1], name=nm)
        else:
            wp.Spline([occ.gp_Pnt2d(*x) for x in q[1:]], name=nm)
    if r0 > 1e-9:
        wp.LineTo(*segs[0][1][0], name=rim)       # inner rim of an open centre
    else:
        wp.Close(name=rim)                        # along the axis (no face)
    shell = wp.Face().Revolve(occ.Axis(occ.Pnt(0, 0, 0), occ.Dir(0, 1, 0)), 360)
    if shell.mass < 0:                            # the profile winds clockwise: turn the solid right side out
        shell = shell.Reversed()
    # motor: pole + magnet (fixed)
    mp = occ.WorkPlane()
    mpts = geom.motor_profile()
    mp.MoveTo(*mpts[0])
    for q in mpts[1:]:
        mp.LineTo(*q, name="wall")
    mp.Close(name="wall")
    motor = mp.Face().Revolve(occ.Axis(occ.Pnt(0, 0, 0), occ.Dir(0, 1, 0)), 360)
    if motor.mass < 0:
        motor = motor.Reversed()
    w = geom.r_sur - geom.r_cone
    h_roll = max(min(h_min, maxh_cone), min(maxh_cone, w / 2)) if w > 0 else maxh_cone
    h_wall = max(h_min, 2 * maxh_cone)
    for f in list(shell.faces) + list(motor.faces):
        nm = f.name or "wall"
        if nm.endswith("#roll"):
            f.name = nm[:-5]
            f.maxh = h_roll
        elif nm.startswith("cone_"):
            f.name = nm
            f.maxh = maxh_cone
        else:
            f.name = "wall"
            f.maxh = max(h_wall, tau)
    return _place(shell, occ, np.asarray(front_center, float), axis), \
        _place(motor, occ, np.asarray(front_center, float), axis)


def _place(shape, occ, origin, axis):
    """Rotate local +y onto axis and move the local origin to origin."""
    y = np.array([0.0, 1.0, 0.0])
    v = np.cross(y, axis)
    s = np.linalg.norm(v)
    c = float(np.dot(y, axis))
    if s > 1e-12:
        shape = shape.Rotate(occ.Axis(occ.Pnt(0, 0, 0), occ.Dir(*(v / s))), math.degrees(math.atan2(s, c)))
    elif c < 0:
        shape = shape.Rotate(occ.Axis(occ.Pnt(0, 0, 0), occ.Dir(1, 0, 0)), 180)
    return shape.Move(occ.Vec(*origin))


# ------------------------------------------------------------------ mesh route (STL models)
def _resample(p, step):
    """The points of one profile piece with no segment longer than step."""
    out = [p[0]]
    for a, b in zip(p[:-1], p[1:]):
        n = max(1, int(math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / step)))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
    return out


def profile_polygons(geom: ConeGeometry, step: float, rim_overlap: float = 0.0):
    """Closed (r, z) polygons, counter-clockwise, of the cone shell and the motor (the same shapes occ_body
    revolves). The shell's rim reaches rim_overlap past r_sur (into the frame ring, so the two fuse)."""
    tau = geom.thickness
    segs = [(n, p) for n, p in geom.segments(n_roll=5) if n != "pole"]
    front = [segs[0][1][0]]
    for _n, p in segs:
        front += _resample(p, step)[1:]
    back = [(r, z - tau) for r, z in reversed(front)]
    shell = front + [(geom.r_sur + rim_overlap, geom.z_edge), (geom.r_sur + rim_overlap, geom.z_edge - tau)] + back
    motor = geom.motor_profile()

    def ccw(P):
        P = [(float(r), float(z)) for r, z in P]
        a = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(P, P[1:] + P[:1]))
        return P if a > 0 else P[::-1]
    return ccw(shell), ccw(motor)


def manifold_body(geom: ConeGeometry, front_center, axis, segments: int, step: float, rim_overlap: float = 0.0):
    """The cone shell and the motor as manifold3d solids at the placement (local z along the axis, front plane at
    front_center), revolved in `segments` pieces round the axis."""
    import manifold3d as mf
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    t = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(a, t)
    u /= np.linalg.norm(u)
    v = np.cross(a, u)
    M = np.column_stack([u, v, a, np.asarray(front_center, float)])
    shell, motor = profile_polygons(geom, step, rim_overlap)
    return tuple(mf.Manifold.revolve(mf.CrossSection([P]), int(segments)).transform(M) for P in (shell, motor))


def manifold_revolve(polygon, front_center, axis, segments: int):
    """A closed (r, z) polygon revolved round the placement's axis (manifold3d), z = 0 at front_center."""
    import manifold3d as mf
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    t = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(a, t)
    u /= np.linalg.norm(u)
    M = np.column_stack([u, np.cross(a, u), a, np.asarray(front_center, float)])
    P = [(float(r), float(z)) for r, z in polygon]
    if sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(P, P[1:] + P[:1])) < 0:
        P = P[::-1]
    return mf.Manifold.revolve(mf.CrossSection([P]), int(segments)).transform(M)


def classify_faces(geom: ConeGeometry, front_center, axis, centers, normals):
    """For triangles (centers, unit outward normals of the solid): +1 on the cone's front surface, -1 on its back
    surface, 0 elsewhere (rim, motor, walls)."""
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    d = np.asarray(centers, float) - np.asarray(front_center, float)
    z = d @ a
    r = np.linalg.norm(d - z[:, None] * a, axis=1)
    pts = [p for _n, seg in geom.segments(n_roll=5) if _n != "pole" for p in seg]
    zf = np.interp(r, [p[0] for p in pts], [p[1] for p in pts])
    na = np.asarray(normals, float) @ a
    tol = max(0.3 * geom.thickness, 2e-4)
    r0 = pts[0][0]
    inside = (r < geom.r_sur - 1e-5) & (r > r0 + 1e-5)
    out = np.zeros(len(z), int)
    out[inside & (np.abs(z - zf) < tol) & (na > 0.02)] = 1
    out[inside & (np.abs(z - (zf - geom.thickness)) < tol) & (na < -0.02)] = -1
    return out


def flex_weights(rec: dict, f) -> np.ndarray:
    """Ring weights (as ConeGeometry.ring_weights) from a flex_record, at frequencies f: (len(f), K)."""
    f = np.atleast_1d(np.asarray(f, float))
    fr = np.array([np.inf if x is None else float(x) for x in rec["fr"]])
    x = np.where(np.isfinite(fr)[None, :], f[:, None] / np.where(np.isfinite(fr), fr, 1.0)[None, :], 0.0)
    w = 1.0 / (1.0 - x * x + 2j * float(rec.get("zeta") or FLEX_ZETA) * x)
    if rec.get("sur"):           # the last node (the frame side of the roll) rides on the edge: transmissibility
        w[:, -1] *= surround_transmissibility(f, *rec["sur"])
    return w


def surround_transmissibility(f, f_s: float, zeta: float) -> np.ndarray:
    """Motion of the surround's roll per unit motion of the cone edge it sits on: a base-excited resonator,
    (1 + 2 j z x) / (1 - x^2 + 2 j z x), x = f / f_s: 1 well below, about 1 / (2 z) at f_s, falling above. It
    always draws energy from the edge (Im of the matching mass <= 0), like the rings."""
    x = np.asarray(f, float) / float(f_s)
    z = float(zeta or SUR_ZETA)
    return (1.0 + 2j * z * x) / (1.0 - x * x + 2j * z * x)


def flex_mass_factor(rec: dict, f) -> np.ndarray:
    """Complex share of the moving mass the voice coil carries at f: rigid + (1 - rigid) * (area-weighted mean ring
    transmissibility). Its size falls as the edge decouples (Adams: the effective mass falls in proportion to the
    effective radiating area); its phase is the energy the flexing cone absorbs (j w M m has a positive real part,
    Im <= 0), small well below the onset (a few % of a typical Rms at Fs)."""
    A = np.asarray(rec["area"], float)
    a = flex_weights(rec, f) @ A / A.sum()
    return rec["rigid"] + (1.0 - rec["rigid"]) * a
