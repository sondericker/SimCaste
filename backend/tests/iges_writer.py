"""A minimal IGES 5.3 writer for tests: planar quadrilateral faces as untrimmed bilinear B-spline surfaces
(entity 128). Many CAD programs export IGES like this, as loose surfaces rather than a solid, which is the case the
importer has to sew. Coordinates in millimetres (global units flag 2)."""
from __future__ import annotations


def _fmt(v) -> str:
    if isinstance(v, int):
        return str(v)
    s = f"{float(v):.10G}"
    return s if ("." in s or "E" in s) else s + "."


def _lines(text: str, width: int) -> list[str]:
    """Split a parameter string on its commas so that no line exceeds width."""
    out, cur = [], ""
    for tok in text.split(","):
        piece = tok + ("," if not tok.endswith(";") else "")
        if len(cur) + len(piece) > width:
            out.append(cur)
            cur = ""
        cur += piece
    if cur:
        out.append(cur)
    return out


def quad_surface(p00, p10, p01, p11) -> str:
    """Entity 128 parameters for the bilinear patch through four corners (u along p00->p10, v along p00->p01)."""
    vals = [128, 1, 1, 1, 1, 0, 0, 1, 0, 0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
    for p in (p00, p10, p01, p11):
        vals += [float(c) for c in p]
    vals += [0.0, 1.0, 0.0, 1.0]
    return ",".join(_fmt(v) for v in vals) + ";"


def box_faces(x0, y0, z0, x1, y1, z1) -> list[tuple]:
    """The six faces of a box as corner quadruples (p00, p10, p01, p11)."""
    P = lambda x, y, z: (x, y, z)  # noqa: E731
    return [
        (P(x0, y0, z0), P(x1, y0, z0), P(x0, y1, z0), P(x1, y1, z0)),   # bottom z0
        (P(x0, y0, z1), P(x1, y0, z1), P(x0, y1, z1), P(x1, y1, z1)),   # top z1
        (P(x0, y0, z0), P(x1, y0, z0), P(x0, y0, z1), P(x1, y0, z1)),   # y0
        (P(x0, y1, z0), P(x1, y1, z0), P(x0, y1, z1), P(x1, y1, z1)),   # y1
        (P(x0, y0, z0), P(x0, y1, z0), P(x0, y0, z1), P(x0, y1, z1)),   # x0
        (P(x1, y0, z0), P(x1, y1, z0), P(x1, y0, z1), P(x1, y1, z1)),   # x1
    ]


def write_iges(path, quads, units: str = "mm") -> None:
    """Write the quadrilateral faces (each four corners, in `units`: "mm" or "in") as an IGES file."""
    start = ["SimCaste test geometry: planar faces as B-spline surfaces."]
    flag, name = {"mm": (2, "2HMM"), "in": (1, "4HINCH")}[units]
    # one continuous string cut every 72 columns (OCC misreads the units when each line is padded after a comma)
    glob = ("1H,,1H;,8HSimCaste,9Htest.iges,9HSystem ID,6H1.0.0 ,32,38,6,308,15,8HSimCaste,1.,"
            f"{flag},{name},1,0.1,15H20261213.000000,0.001,10000.,4Htest,8HSimCaste,11,0,15H20261213.000000;")
    S = [f"{s:<72}S{i + 1:7d}" for i, s in enumerate(start)]
    G = [f"{glob[i:i + 72]:<72}G{i // 72 + 1:7d}" for i in range(0, len(glob), 72)]
    D, P = [], []
    for k, q in enumerate(quads):
        de = 2 * k + 1
        plines = _lines(quad_surface(*q), 64)
        p0 = len(P) + 1
        for s in plines:
            P.append(f"{s:<64}{de:8d}P{len(P) + 1:7d}")
        D.append(f"{128:8d}{p0:8d}{0:8d}{0:8d}{0:8d}{0:8d}{0:8d}{0:8d}{'00000000':>8}D{de:7d}")
        D.append(f"{128:8d}{0:8d}{0:8d}{len(plines):8d}{0:8d}{'':8}{'':8}{'':8}{0:8d}D{de + 1:7d}")
    T = f"S{len(S):7d}G{len(G):7d}D{len(D):7d}P{len(P):7d}{'':40}T{1:7d}"
    with open(path, "w", encoding="ascii", newline="\n") as fh:
        fh.write("\n".join(S + G + D + P + [T]) + "\n")
