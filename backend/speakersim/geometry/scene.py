"""Scene description shared by all geometry routes (SI units, metres)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np


@dataclass
class DriverPlacement:
    """Where a driver's radiating surface sits in the enclosure.

    center: centre of the piston disc (m). For a woofer this is the cone plane in
        the mounting hole; for a compression driver, the centre of the throat
        entrance.
    axis: unit vector of the driver's FRONT (the direction the cone pushes air
        when moving forward). For a compression driver it points into the horn.
    radius: piston radius (m). Woofer: sqrt(Sd/pi). CD: throat radius.
    seal_radius: outer radius of the solid frame ring that seals the mounting
        hole around the piston (m). Should be >= hole radius.
    thickness: thickness of the modelled piston plug (m).
    one_sided: True for compression drivers (back face is the sealed driver body).
    behind: imported STL models only: the driver is mounted behind a panel and fires through its openings (slots,
        holes). Its frame face lies at center + thickness / 2 along the axis, against the panel, and the panel is
        left as modelled (stl_repair._layout).
    """

    label: str
    driver_id: str
    center: np.ndarray
    axis: np.ndarray
    radius: float
    seal_radius: float
    thickness: float = 0.01
    one_sided: bool = False
    behind: bool = False
    device: Optional["object"] = None    # geometry.device.PhasePlug in front of the cone, None = none
    front_plug: Optional["object"] = None  # geometry.front_plug.FrontPlug: a plug in front of a dome tweeter
    horn: Optional["object"] = None      # geometry.horn.Horn on the baffle in front of the driver
    cover: Optional["object"] = None     # geometry.cover.Cover (slotted cover) on the baffle in front of the driver
    cone: Optional["object"] = None   # geometry.cone.ConeGeometry: real curved cone (None = flat disc)
    # electrical drive
    voltage: float = 2.83
    polarity: int = 1
    delay_s: float = 0.0
    gain_db: float = 0.0
    enabled: bool = True

    def __post_init__(self):
        self.center = np.asarray(self.center, dtype=float)
        a = np.asarray(self.axis, dtype=float)
        self.axis = a / np.linalg.norm(a)

    @property
    def front_center(self):
        return self.center + 0.5 * self.thickness * self.axis

    @property
    def back_center(self):
        return self.center - 0.5 * self.thickness * self.axis


@dataclass
class FoamRegion:
    """Porous fill region: either an axis-aligned box (m) or a closed STL body."""

    material_id: str
    box_min: Optional[np.ndarray] = None
    box_max: Optional[np.ndarray] = None
    stl_path: Optional[str] = None
    units: str = "m"
    label: str = ""


@dataclass
class Domain:
    """Spherical computational air domain around the enclosure."""

    center: np.ndarray
    radius: float

    @staticmethod
    def around(bounds_min, bounds_max, margin: float = 0.3) -> "Domain":
        bmin, bmax = np.asarray(bounds_min), np.asarray(bounds_max)
        c = 0.5 * (bmin + bmax)
        r = 0.5 * np.linalg.norm(bmax - bmin) + margin
        return Domain(c, r)


@dataclass
class MeshSettings:
    f_max: float = 1000.0  # highest frequency the mesh must resolve
    elements_per_wavelength: float = 5.0  # with P2 elements
    h_min: float = 0.004
    h_cone_factor: float = 0.25  # cone face size = factor * piston radius
    grading: float = 0.3
    voxel_pitch: Optional[float] = None  # STL route only; default from wall thickness
    max_wall_thickness: float = 0.03  # STL route: enclosed regions thinner than this are solid
    # outside air (fem/exterior.py): clearance of the air ball around the cabinet, and a PML shell beyond it
    domain_margin: float = 0.3
    pml_thickness: float = 0.0
    # cone drivers as their real shape (geometry/cone.py: cap + cone + surround) or as a flat disc of area Sd:
    # "auto" (project/pipeline.cone_choice: real where the shape changes the answer), "real" or "flat".
    # A loading device (phase plug) always uses the real shape for its driver.
    cone_model: str = "auto"
    curved: bool = False         # second-order (curved) elements on the exact-geometry route; on with real cones

    @property
    def h_max(self) -> float:
        from ..constants import C0
        return C0 / self.f_max / self.elements_per_wavelength
