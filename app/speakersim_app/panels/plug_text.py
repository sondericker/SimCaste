"""Plain-words summary of a loading device for the inspector."""
from ..units import LENGTH


def describe(p, units: str) -> str:
    s, lab, dec = LENGTH[units]
    shape = {"ogive": "Bullet", "ellipse": "Rounded", "cone": "Pointed"}.get(p.profile, p.profile)
    where = "on the pole" if p.mount == "pole" else "in front of the cap"
    return f"{shape}, {where}, {p.length / s:.{dec}f} {lab} long, {2 * p.base_radius / s:.{dec}f} {lab} across"
