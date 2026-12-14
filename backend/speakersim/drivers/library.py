"""Driver library: built-in JSON + a per-user JSON file the user can add to.

JSON records use datasheet units so they are easy to read and edit by hand:
    Re_ohm, Le_mH, L2_mH, R2_ohm, Bl_Tm, Mms_g, Mmd_g, Cms_mm_per_N, Rms_kg_s,
    Sd_cm2, Fs_Hz, Qms, Qes, Qts, Vas_L, Xmax_mm, Xmech_mm,
    nominal_diameter_mm, cutout_diameter_mm, mounting_depth_mm,
    displacement_volume_L, power_aes_W, sensitivity_dB,
    throat_diameter_mm, pwt_sensitivity_dB, f_low_Hz, f_high_Hz, front_chamber_cm3, rear_chamber_cm3,
    pwt_curve ({"f": [Hz], "db": [dB SPL], "watts": W into the nominal impedance}: a datasheet plane-wave-tube curve),
    vc_fit (Le/L2/R2 fitted to an impedance curve: the curve's name, the error and the datasheet values; see vc_fit.py)
"""
from __future__ import annotations

import json
import os
import platform
from pathlib import Path

from .model import Driver

# json key -> (dataclass field, multiplier to SI)
UNIT_MAP = {
    "nominal_impedance_ohm": ("nominal_impedance", 1.0),
    "Re_ohm": ("Re", 1.0),
    "Le_mH": ("Le", 1e-3),
    "L2_mH": ("L2", 1e-3),
    "R2_ohm": ("R2", 1.0),
    "Bl_Tm": ("Bl", 1.0),
    "Mms_g": ("Mms", 1e-3),
    "Mmd_g": ("Mmd", 1e-3),
    "Cms_mm_per_N": ("Cms", 1e-3),
    "Rms_kg_s": ("Rms", 1.0),
    "Sd_cm2": ("Sd", 1e-4),
    "Fs_Hz": ("Fs", 1.0),
    "Qms": ("Qms", 1.0),
    "Qes": ("Qes", 1.0),
    "Qts": ("Qts", 1.0),
    "Vas_L": ("Vas", 1e-3),
    "Xmax_mm": ("Xmax", 1e-3),
    "Xmech_mm": ("Xmech", 1e-3),
    "max_added_mass_g": ("max_added_mass", 1e-3),
    "nominal_diameter_mm": ("nominal_diameter", 1e-3),
    "cutout_diameter_mm": ("cutout_diameter", 1e-3),
    "mounting_depth_mm": ("mounting_depth", 1e-3),
    "displacement_volume_L": ("displacement_volume", 1e-3),
    "power_aes_W": ("power_aes", 1.0),
    "sensitivity_dB": ("sensitivity_db", 1.0),
    "throat_diameter_mm": ("throat_diameter", 1e-3),
    "pwt_sensitivity_dB": ("pwt_sensitivity_db", 1.0),
    "f_low_Hz": ("f_low", 1.0),
    "f_high_Hz": ("f_high", 1.0),
    "front_chamber_cm3": ("front_chamber", 1e-6),
    "rear_chamber_cm3": ("rear_chamber", 1e-6),
    "plug_length_mm": ("plug_length", 1e-3),
    "chamber_exit_radius_mm": ("chamber_exit_radius", 1e-3),
}
PLAIN = ("id", "manufacturer", "model", "kind", "source", "verified", "generic", "notes", "cone", "pwt_curve",
         "vc_fit", "cd_twoport", "cd_design", "large_signal")
OPTIONAL_PLAIN = ("cone", "pwt_curve", "vc_fit", "cd_twoport", "cd_design", "large_signal")          # left out of a record when not set

BUILTIN_PATH = Path(__file__).with_name("data") / "builtin_drivers.json"


def user_data_dir() -> Path:
    if platform.system() == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif platform.system() == "Darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    new, old = base / "SimCaste", base / "SpeakerSim"
    # one-time migration from the product's former name
    if not new.exists() and old.exists():
        import shutil
        try:
            shutil.copytree(old, new)
        except OSError:
            return old
    return new


def record_to_driver(rec: dict) -> Driver:
    kw = {k: rec[k] for k in PLAIN if k in rec}
    for key, (fld, mult) in UNIT_MAP.items():
        if rec.get(key) is not None:
            kw[fld] = rec[key] * mult
    return Driver(**kw)


def driver_to_record(d: Driver) -> dict:
    rec = {k: getattr(d, k) for k in PLAIN if not (k in OPTIONAL_PLAIN and getattr(d, k) is None)}
    for key, (fld, mult) in UNIT_MAP.items():
        v = getattr(d, fld)
        if v is not None:
            rec[key] = round(v / mult, 6)
    return rec


class DriverLibrary:
    def __init__(self, user_path: Path | None = None):
        self.user_path = Path(user_path) if user_path else user_data_dir() / "drivers.json"
        self._builtin = self._load(BUILTIN_PATH)
        self._user = self._load(self.user_path)

    @staticmethod
    def _load(path: Path) -> list[dict]:
        if not path.exists():
            return []
        return json.loads(path.read_text(encoding="utf-8"))["drivers"]

    def _save_user(self):
        self.user_path.parent.mkdir(parents=True, exist_ok=True)
        self.user_path.write_text(json.dumps({"drivers": self._user}, indent=2), encoding="utf-8")

    def records(self) -> list[dict]:
        """All records; user entries override built-ins with the same id."""
        merged = {r["id"]: dict(r, builtin=True) for r in self._builtin}
        merged.update({r["id"]: dict(r, builtin=False) for r in self._user})
        return list(merged.values())

    def get(self, driver_id: str) -> Driver:
        for r in self.records():
            if r["id"] == driver_id:
                return record_to_driver(r).complete()
        raise KeyError(driver_id)

    def for_instance(self, inst) -> Driver:
        """The driver of a placed instance as it is used: a passive radiator with its add-on mass."""
        d = self.get(inst.driver_id)
        m = float(getattr(inst, "added_mass", 0.0) or 0.0)
        return d.with_added_mass(m) if m and d.kind == "passive" else d

    def add(self, rec: dict) -> Driver:
        """Validate and store a user driver record (datasheet units)."""
        drv = record_to_driver(rec).complete()  # raises if inconsistent/incomplete
        self._user = [r for r in self._user if r["id"] != rec["id"]] + [rec]
        self._save_user()
        return drv

    def remove(self, driver_id: str):
        self._user = [r for r in self._user if r["id"] != driver_id]
        self._save_user()
