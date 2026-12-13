"""Plain-words summary of a loading device for the inspector."""
from ..units import LENGTH


def describe(p, units: str) -> str:
    s, lab, dec = LENGTH[units]
    shape = {"ogive": "Bullet", "ellipse": "Rounded", "cone": "Pointed"}.get(p.profile, p.profile)
    where = "on the pole" if p.mount == "pole" else "in front of the cap"
    return f"{shape}, {where}, {p.length / s:.{dec}f} {lab} long, {2 * p.base_radius / s:.{dec}f} {lab} across"


HORN_NAMES = {"os": "Waveguide", "exponential": "Exponential horn", "tractrix": "Tractrix horn",
              "conical": "Conical horn"}


def describe_horn(h, units: str) -> str:
    """One line for the inspector: kind, mouth and depth, coverage."""
    from ..units import LENGTH
    s, lab, dec = LENGTH[units]
    if getattr(h, "kind", "") == "rect":
        ch, cv = h.coverage()
        return (f"Rectangular waveguide, mouth {h.mouth_width / s:.{dec}f} × {h.mouth_height / s:.{dec}f} {lab}, "
                f"{h.depth / s:.{dec}f} {lab} deep, about {ch:.0f}° × {cv:.0f}°")
    return (f"{HORN_NAMES.get(h.profile, 'Horn')}, mouth {2 * h.mouth_radius / s:.{dec}f} {lab}, "
            f"{h.depth / s:.{dec}f} {lab} deep, about {h.coverage():.0f}°")
