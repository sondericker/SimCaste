"""Plain-words summary of a loading device for the inspector."""
from ..units import LENGTH


def describe(p, units: str) -> str:
    s, lab, dec = LENGTH[units]
    shape = {"ogive": "Bullet", "ellipse": "Rounded", "cone": "Pointed"}.get(p.profile, p.profile)
    where = "on the pole" if p.mount == "pole" else "in front of the cap"
    return f"{shape}, {where}, {p.length / s:.{dec}f} {lab} long, {2 * p.base_radius / s:.{dec}f} {lab} across"


HORN_NAMES = {"os": "Waveguide", "exponential": "Exponential horn", "tractrix": "Tractrix horn",
              "conical": "Conical horn"}


def describe_cover(c, units: str) -> str:
    """One line for the inspector: pattern, open area squeeze, gap and resonance."""
    from speakersim.geometry.cover import PATTERN_NAMES
    from ..units import LENGTH
    s, lab, dec = LENGTH[units]
    L = lambda x: f"{x / s:.{dec + 1}f} {lab}"                  # noqa: E731
    f = c.resonance()
    k = f"{f / 1000:.1f} kHz" if f >= 1000 else f"{f:.0f} Hz"
    what = (f"Central hole {L(2 * c.open_radius)}" if c.pattern == "center" else
            f"{c.count} {PATTERN_NAMES[c.pattern].lower()} {L(c.slot_width)} wide")
    return f"{what}, {L(c.chamber_depth)} chamber, resonance about {k}"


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
