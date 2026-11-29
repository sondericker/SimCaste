"""Display units. The engine is SI; the UI converts only for display and input."""
from __future__ import annotations

LENGTH = {"in": (0.0254, "in", 2), "mm": (0.001, "mm", 1), "cm": (0.01, "cm", 1), "m": (1.0, "m", 3)}
VOLUME = {"in": (1e-3, "L", 1), "mm": (1e-3, "L", 1), "cm": (1e-3, "L", 1), "m": (1e-3, "L", 1)}


def to_display(value_m: float, units: str) -> float:
    return value_m / LENGTH[units][0]


def from_display(value: float, units: str) -> float:
    return value * LENGTH[units][0]


def fmt_len(value_m: float | None, units: str) -> str:
    if value_m is None:
        return "—"
    s, lab, dec = LENGTH[units]
    return f"{value_m / s:.{dec}f} {lab}"


def fmt_vec(v, units: str) -> str:
    s, lab, dec = LENGTH[units]
    return "(" + ", ".join(f"{x / s:.{dec}f}" for x in v) + f") {lab}"


def fmt_vol(value_m3: float | None, units: str) -> str:
    if value_m3 is None:
        return "—"
    s, lab, dec = VOLUME[units]
    return f"{value_m3 / s:.{dec}f} {lab}"
