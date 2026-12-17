"""Display units. The engine is SI; the UI converts only for display and input."""
from __future__ import annotations

LENGTH = {"in": (0.0254, "in", 2), "mm": (0.001, "mm", 1), "cm": (0.01, "cm", 1), "m": (1.0, "m", 3)}
# box volumes follow the length units: imperial (in) in cubic feet, metric in litres. Driver data (Vas) stays in
# litres either way, as datasheets print it.
FT3 = 0.0283168466
VOLUME = {"in": (FT3, "ft³", 2), "mm": (1e-3, "L", 1), "cm": (1e-3, "L", 1), "m": (1e-3, "L", 1)}


def vol_unit(units: str) -> tuple[float, str, int]:
    """(m³ per display unit, label, decimals) for a box-volume input."""
    s, lab, dec = VOLUME.get(units, VOLUME["mm"])
    return s, lab, dec + 1 if lab == "ft³" else dec


def plural(n: int, word: str, many: str | None = None) -> str:
    """'1 driver', '3 drivers' (many: an irregular plural)."""
    return f"{n} {word if n == 1 else (many or word + 's')}"


def fmt_hz(f: float, short: bool = False) -> str:
    """The app's one frequency format: 3 significant figures, Hz below 1 kHz, kHz above ('33.5 Hz', '2.1 kHz')."""
    f = float(f)
    if abs(f) >= 1000:
        return f"{f / 1000:.3g}k" if short else f"{f / 1000:.3g} kHz"
    return f"{f:.3g}" if short else f"{f:.3g} Hz"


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
    s, lab, dec = VOLUME.get(units, VOLUME["mm"])
    x = value_m3 / s
    if abs(x) < 1 and x != 0:       # small boxes (tweeter / mid chambers): one more digit, as the input boxes show
        dec += 1
    return f"{x:.{dec}f} {lab}"


# ---------------------------------------------------------------- temperatures
# The engine works in kelvin rises above ambient (voice-coil heating). Shown as K with Celsius (a rise of 1 K is a
# rise of 1 °C) or as °F with Fahrenheit (x 9/5). Absolute temperatures (°C / °F) convert with the offset.
TEMP_UNITS = {"C": "Celsius (°C)", "F": "Fahrenheit (°F)"}


def temp_unit() -> str:
    """'C' or 'F' (Settings ▸ General ▸ Temperature)."""
    try:
        from PySide6.QtCore import QSettings
        from .theme import COMPANY, PRODUCT
        u = str(QSettings(COMPANY, PRODUCT).value("units/temperature", "C") or "C")
    except Exception:  # noqa: BLE001  (no Qt: the engine default)
        u = "C"
    return u if u in TEMP_UNITS else "C"


def to_temp(c_deg, unit: str | None = None):
    """An absolute temperature from °C to the display unit (works on arrays)."""
    return c_deg * 9 / 5 + 32 if (unit or temp_unit()) == "F" else c_deg


def fmt_temp(c_deg: float, unit: str | None = None, dec: int = 0) -> str:
    u = unit or temp_unit()
    return f"{to_temp(float(c_deg), u):.{dec}f} °{u}"


def to_temp_rise(k, unit: str | None = None):
    """A temperature rise from K to the display unit (works on arrays)."""
    return k * 9 / 5 if (unit or temp_unit()) == "F" else k


def temp_rise_label(unit: str | None = None) -> str:
    """'K' (Celsius) or '°F' for a rise."""
    return "°F" if (unit or temp_unit()) == "F" else "K"


def fmt_temp_rise(k: float, unit: str | None = None, dec: int = 0) -> str:
    u = unit or temp_unit()
    return f"{to_temp_rise(float(k), u):.{dec}f} " + ("°F rise" if u == "F" else "K rise")
