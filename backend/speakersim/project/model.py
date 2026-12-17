"""Project model: everything needed to rebuild and re-run a design, as plain data.

Serialised to JSON inside a .ssim file (see project/io.py). All lengths are SI
(meters); `units` is only the user's display preference.
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from typing import Optional

from ..geometry.scene import MeshSettings

FORMAT_VERSION = 1


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


@dataclass
class EnclosureSpec:
    """Where the enclosure geometry comes from.

    kind = "wizard": `params` holds a wizard description (see geometry/wizard.py).
    kind = "step" / "stl": `asset` is a file name inside the project's assets/
        folder; `units` are the CAD file's units.
    """
    kind: str = "wizard"
    params: dict = field(default_factory=dict)
    # the design wizard's choices behind `params` (wizard_design.Choice as a dict): lets "Edit design" reopen the
    # same wizard pages with this design loaded. Empty for imported CAD and for designs made before it existed.
    wizard_choice: dict = field(default_factory=dict)
    asset: str = ""
    units: str = "mm"
    # STL voxel route options
    voxel_pitch: Optional[float] = None
    max_wall_thickness: float = 0.03
    # orientation of imported CAD (geometry/orient.py): [[axis, degrees], ...] then optional
    # move of the bounding-box corner to the origin
    rotations: list = field(default_factory=list)
    recenter: bool = True


@dataclass
class DriveSpec:
    """Electrical drive of one driver (mirrors post.response.Drive)."""
    voltage: float = 2.83
    polarity: int = 1
    gain_db: float = 0.0
    delay_s: float = 0.0
    hp: Optional[list] = None  # ["bw"|"lr", order, fc]
    lp: Optional[list] = None
    enabled: bool = True
    dsp: Optional[list] = None  # active DSP blocks (crossover/dsp.py), from the crossover channel

    def to_drive(self):
        from ..post.response import Drive
        return Drive(self.voltage, self.polarity, self.gain_db, self.delay_s,
                     tuple(self.hp) if self.hp else None, tuple(self.lp) if self.lp else None, self.enabled,
                     dsp=list(self.dsp) if self.dsp else None)


@dataclass
class DriverInstance:
    """One physical driver placed in the enclosure.

    center: center of the piston disc (m); for a front-mounted woofer this is
        the middle of the mounting panel. axis: direction the cone pushes air
        forward. seal_radius: outer radius of the sealing frame (default: piston
        radius + 15 mm). cut_hole: cut a mounting hole through the panel (wizard
        boxes and CAD without cutouts); hole_depth: length of that cut (m).
        mount (imported STL models): "wall" = the driver sits in the wall and fills its own opening; "behind" = it
        is mounted behind a panel and fires through the panel's slots or holes, its frame face at
        center + thickness / 2 along the axis.
    """
    label: str
    driver_id: str
    center: list
    axis: list
    seal_radius: Optional[float] = None
    thickness: float = 0.01
    cut_hole: bool = True
    hole_depth: float = 0.06
    mount: str = "wall"
    # loading device in front of the driver (geometry/device.py record, mm), e.g. a phase plug; None = none
    device: Optional[dict] = None
    # round horn / waveguide on the baffle in front of the driver (geometry/horn.py record, mm); None = none
    horn: Optional[dict] = None
    # slotted cover (slot loading) on the baffle in front of the driver (geometry/cover.py record, mm); None = none
    cover: Optional[dict] = None
    # passive radiators: add-on mass on the cone (kg), the tuning weights; 0 for drivers
    added_mass: float = 0.0
    drive: DriveSpec = field(default_factory=DriveSpec)
    id: str = field(default_factory=_new_id)


@dataclass
class SweepSettings:
    f_min: float = 15.0
    f_max: float = 300.0
    points_per_octave: int = 12
    snap_freqs: list = field(default_factory=list)  # for the 3D field view
    # observation frame; None -> derived from the drivers
    ref: Optional[list] = None
    forward: Optional[list] = None
    up: Optional[list] = None
    order: int = 2  # FEM element order
    sphere_points: int = 256
    boundary_losses: bool = True  # viscothermal wall losses (fem/solver.boundary_layer_terms)
    # room placement: rigid boundaries by the image method (fem/simulation.image_planes).
    # {"preset": "free"|"floor"|"floor_back"|"corner", "floor": gap m, "back": m, "side": m, "side_dir": "left"|"right"}
    placement: dict = field(default_factory=lambda: {"preset": "free", "floor": 0.0, "back": 0.0, "side": 0.0,
                                                     "side_dir": "left"})  # full-sphere far field for sound power / DI / balloon (0 = off)
    # box damping (materials/damping.py): {"lining": "none"|"foam1"|"foam2"|"fibre1",
    #   "fill": "none"|"loose"|"medium"|"tight", "fill_extent": 1/3|0.5|1.0 (lines only)}
    damping: dict = field(default_factory=lambda: {"lining": "none", "fill": "none", "fill_extent": 0.5})
    probes: list = field(default_factory=list)  # user ProbeSpec dicts (fem/probes.py); wizard adds its own
    # hybrid solver: the 3D FEM up to fem_fmax; above it each driver is modelled analytically as a piston on its
    # baffle with edge diffraction (fem/analytic.py). Raise it to run the 3D FEM solver higher (slow).
    fem_fmax: float = 250.0
    # outside air for the 3D FEM (fem/exterior.py): "auto" | "sphere" | "dtn" (exact boundary) | "pml"
    exterior: str = "auto"      # auto = the exact boundary (fewest unknowns)
    # size of the 3D air ball: clearance (m) between the cabinet's bounding sphere and the ball's edge;
    # 0 = automatic for the outside-air treatment (fem/exterior.margins: 5 cm exact boundary, 30 cm absorbing sphere)
    air_clearance: float = 0.0
    # solver configuration (project/engines.py PRESETS): "preset": fast | lines | detail | all3d decides which
    #   engines run above the 3D FEM range (1D box & line model, BEM radiation; their tops are automatic);
    #   modes: box resonances (eigenmodes) from the 3D model, {"on", "fmax" (0 = the 3D FEM range), "count"}
    engines: dict = field(default_factory=lambda: {"preset": "fast",
                                                   "modes": {"on": False, "fmax": 0.0, "count": 12}})


@dataclass
class RunRecord:
    """A finished simulation stored under results/<id>/ in the project."""
    id: str
    name: str
    created: str
    mesh_summary: dict = field(default_factory=dict)
    timings: dict = field(default_factory=dict)
    # snapshot of the project at run time, so old runs stay interpretable
    snapshot: dict = field(default_factory=dict)


@dataclass
class Project:
    name: str = "Untitled"
    units: str = "in"
    enclosure: EnclosureSpec = field(default_factory=EnclosureSpec)
    drivers: list = field(default_factory=list)  # [DriverInstance]
    mesh: MeshSettings = field(default_factory=lambda: MeshSettings(f_max=300.0))
    sweep: SweepSettings = field(default_factory=SweepSettings)
    runs: list = field(default_factory=list)  # [RunRecord]
    notes: str = ""
    # crossover (ideal filters, like an active/DSP crossover). Empty = off: each driver uses its own DriveSpec.
    # {"enabled": bool, "voltage": V rms, "channels": [{"name", "drivers": [instance ids], "wiring": "parallel"|
    #   "series", "hp": [type, order, fc] | None, "lp": [...] | None, "gain_db", "delay_s", "polarity",
    #   "dsp": [DSP blocks, crossover/dsp.py] (active crossovers only)}]}
    crossover: dict = field(default_factory=dict)
    # what the speaker is for (project/role.py): "auto" (worked out from the drivers and filters) or one of
    # "sub", "full", "bassmid", "mid", "top". It picks the key metrics, graphs and default frequency range.
    role: str = "auto"
    # the band the speaker is meant to cover [low Hz, high Hz]; None = from the crossover / filters (or open)
    band: list = field(default_factory=lambda: [None, None])
    # measured / datasheet curves (FRD, ZMA) drawn over the simulated SPL and impedance: post/reference.py records
    references: list = field(default_factory=list)
    # the measurement setup the reference curves were taken under (post/measurement.Setup record), {} = endless baffle
    measurement: dict = field(default_factory=dict)
    # data from features this version no longer has (the measurements of SimCaste 0.3 and older), kept as it was
    # so opening and saving an old project never throws it away
    legacy: dict = field(default_factory=dict)
    version: int = FORMAT_VERSION

    # ------------------------------------------------------------ JSON
    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Project":
        d = dict(d)
        if d.get("version", 1) > FORMAT_VERSION:
            raise ValueError(f"project format v{d['version']} is newer than this app (v{FORMAT_VERSION})")
        p = Project(
            name=d.get("name", "Untitled"),
            units=d.get("units", "in"),
            enclosure=_build(EnclosureSpec, d.get("enclosure", {})),
            drivers=[_driver_from(x) for x in d.get("drivers", [])],
            mesh=_build(MeshSettings, _mesh_dict(d.get("mesh") or {})),
            sweep=_build(SweepSettings, d.get("sweep", {})),
            runs=[_build(RunRecord, x) for x in d.get("runs", [])],
            notes=d.get("notes", ""),
            crossover=dict(d.get("crossover") or {}),
            role=str(d.get("role") or "auto"),
            band=_band(d.get("band")),
            references=_references(d.get("references")),
            measurement=_measurement(d.get("measurement")),
            legacy=_legacy(d),
            version=FORMAT_VERSION,
        )
        if "fem_fmax" not in (d.get("sweep") or {}):   # saved before the cut-over existed: automatic by box type
            from .estimate import auto_fem_fmax
            p.sweep.fem_fmax = auto_fem_fmax(p)
        return p

    def new_run(self, name: str | None = None) -> RunRecord:
        n = len(self.runs) + 1
        return RunRecord(id=_new_id(), name=name or f"Run {n}",
                         created=datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def driver(self, instance_id: str) -> DriverInstance:
        for d in self.drivers:
            if d.id == instance_id:
                return d
        raise KeyError(instance_id)


def _band(b) -> list:
    """[low, high] in Hz, each None (open) or a positive number."""
    b = list(b or [])[:2] + [None, None]
    out = []
    for v in b[:2]:
        try:
            out.append(float(v) if v is not None and float(v) > 0 else None)
        except (TypeError, ValueError):
            out.append(None)
    return out


def _mesh_dict(m: dict) -> dict:
    """Mesh settings saved before cone_model existed: real_cones on -> "real", else automatic."""
    m = dict(m)
    if "cone_model" not in m:
        m["cone_model"] = "real" if m.get("real_cones") else "auto"
    if m["cone_model"] not in ("auto", "real", "flat"):
        m["cone_model"] = "auto"
    return m


def _measurement(rec) -> dict:
    """A saved measurement setup, or {} when missing or unreadable (the endless baffle)."""
    if not isinstance(rec, dict) or not rec:
        return {}
    try:
        from ..post.measurement import Setup
        s = Setup.from_record(rec)
        s.check()
        return s.to_record()
    except (TypeError, ValueError):
        return {}


def _references(refs) -> list:
    from ..post.reference import check
    return [r for r in (check(x) for x in (refs or [])) if r is not None]


def _legacy(d: dict) -> dict:
    out = dict(d.get("legacy") or {})
    for k in ("measurements", "measure_settings"):
        if d.get(k):
            out[k] = d[k]
    return out


def _build(cls, d: dict):
    """Construct a dataclass from a dict, ignoring unknown keys (forward compat)."""
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in (d or {}).items() if k in names})


def _driver_from(d: dict) -> DriverInstance:
    d = dict(d)
    d["drive"] = _build(DriveSpec, d.get("drive", {}))
    return _build(DriverInstance, d)
