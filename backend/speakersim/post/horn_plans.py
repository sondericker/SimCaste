"""Build plans for round horns / waveguides (geometry/horn.py): a dimensioned section with a profile table (for a
lathe or CNC), a disc-stack cut list (rings cut from boards and shaped to the line) and a 1:1 template of the half
profile, tiled over as many pages as it needs. Matplotlib only (Qt-free).

    from speakersim.post.horn_plans import horn_pages, profile_csv
"""
from __future__ import annotations

import math

import numpy as np

from .plans import BRAND, DIM, INK, LINE, WOOD, WOOD_EDGE, dim_h, dim_v, fmt_len

PROFILE_NAMES = {"os": "OS waveguide", "exponential": "Exponential horn", "tractrix": "Tractrix horn",
                 "conical": "Conical horn"}
BOARD = {"in": 0.0254 * 0.75, "mm": 0.018, "cm": 0.018}         # default disc-stack board thickness
MARGIN = 0.012                                                    # printable margin on the template pages (m)


def board_for(units: str) -> float:
    return BOARD.get(units, 0.018)


def profile_table(horn, n: int = 16) -> list[tuple[float, float]]:
    """[(z, diameter)] from throat to mouth, n rows (m)."""
    z = np.linspace(0.0, horn.depth, n)
    return [(float(a), float(2 * b)) for a, b in zip(z, horn.radius_at(z))]


def profile_csv(horn, units: str = "mm", step: float = 0.001) -> str:
    """The inner profile as CSV (z from the baffle, radius, diameter) every `step` metres, in mm or inches: input
    for a CNC lathe or a CAM revolve. Rectangular waveguides: z, half width, half height and the superellipse
    exponent of the opening |x / w|^n + |y / h|^n = 1."""
    f, u = (1000.0, "mm") if units != "in" else (1 / 0.0254, "in")
    n = max(int(math.ceil(horn.depth / step)), 2) + 1
    z = np.linspace(0.0, horn.depth, n)
    from ..geometry.horn import is_rect
    if is_rect(horn):
        w, h = horn.half_widths(z)
        e = horn.exponent(z)
        lines = [f"z_{u},half_width_{u},half_height_{u},exponent"]
        lines += [f"{a * f:.4f},{b * f:.4f},{c * f:.4f},{d:.4f}" for a, b, c, d in zip(z, w, h, e)]
        return "\n".join(lines) + "\n"
    r = horn.radius_at(z)
    lines = [f"z_{u},radius_{u},diameter_{u}"]
    lines += [f"{a * f:.4f},{b * f:.4f},{2 * b * f:.4f}" for a, b in zip(z, r)]
    return "\n".join(lines) + "\n"


def disc_stack(horn, board: float) -> list[dict]:
    """Rings cut from boards of this thickness, stacked from the baffle (layer 1) to the mouth. Each: z0, z1,
    hole at the back (small) and front (large) face, outer diameter. The last board may stand proud of the mouth
    (trim or sand it flush)."""
    from ..geometry.horn import outer_radius
    n = max(int(math.ceil(horn.depth / board - 1e-6)), 1)
    out = []
    for i in range(n):
        z0, z1 = i * board, min((i + 1) * board, horn.depth)
        r0, r1 = horn.radius_at(np.array([z0, z1]))
        out.append(dict(layer=i + 1, z0=z0, z1=z1, back=2 * float(r0), front=2 * float(r1),
                        outer=2 * outer_radius(horn), proud=(i + 1) * board - z1))
    return out


# ------------------------------------------------------------------ drawing helpers
def _section(ax, horn, color_fill=WOOD):
    """Full section (both halves) with the throat at the bottom (z up), in metres."""
    from matplotlib.patches import Polygon
    P = np.asarray(horn.polygon(), float)
    for s in (1, -1):
        ax.add_patch(Polygon(np.c_[s * P[:, 0], P[:, 1]], closed=True, fc=color_fill, ec=WOOD_EDGE, lw=0.9,
                             hatch="////", zorder=2))
    ax.plot([0, 0], [-0.01 * horn.depth, 1.05 * horn.depth], color=BRAND, lw=0.6, ls="-.", zorder=3)


def _page(pdf, size, title, subtitle, page_no, project):
    from .plans import _page as page
    return page(pdf, size, title, subtitle, page_no, project)


def section_page(pdf, size, project, horn, name, units, page_no):
    import matplotlib.pyplot as plt
    from ..geometry.horn import outer_radius
    fig = _page(pdf, size, f"Horn: {name}", f"{PROFILE_NAMES.get(horn.profile, 'Horn')}, section through the "
                "axis (throat at the bottom, on the baffle)", page_no, project)
    R, L = outer_radius(horn), horn.depth
    ax = fig.add_axes([0.04, 0.10, 0.52, 0.74])
    ax.set_aspect("equal"); ax.axis("off")
    _section(ax, horn)
    a0, am = horn.throat_radius, horn.mouth_radius
    pad = 0.12 * max(R, L)
    dim_h(ax, -a0, a0, 0, -0.35 * pad, f"throat Ø {fmt_len(2 * a0, units)}")
    dim_h(ax, -am, am, L, L + 0.35 * pad, f"mouth Ø {fmt_len(2 * am, units)}")
    dim_h(ax, -R, R, L, L + 0.8 * pad, f"outside Ø {fmt_len(2 * R, units)}")
    dim_v(ax, 0, L, R, R + 0.35 * pad, f"depth {fmt_len(L, units)}")
    ax.plot([-R * 1.25, R * 1.25], [0, 0], color=LINE, lw=1.2)
    ax.text(-R * 1.22, -0.02 * max(R, L), "baffle (front face)", fontsize=7, color=DIM, va="top")
    ax.set_xlim(-R - pad, R + 1.6 * pad); ax.set_ylim(-pad, L + 1.4 * pad)

    # facts + profile table
    rows = [("Profile", PROFILE_NAMES.get(horn.profile, horn.profile)),
            ("Coverage at the mouth", f"about {horn.coverage():.0f}°"),
            ("Directivity control from", f"about {horn.mouth_frequency():.0f} Hz")]
    if horn.cutoff() > 0:
        rows.append(("Flare cut-off", f"{horn.cutoff():.0f} Hz"))
    rows += [("Flange (rim) width", fmt_len(horn.rim, units)),
             ("Mouth roundover radius", fmt_len(horn.roundover, units) if horn.roundover > 0 else "none")]
    y = 0.83
    for k, v in rows:
        fig.text(0.60, y, k, fontsize=8.5, color=DIM)
        fig.text(0.80, y, v, fontsize=8.5, color=INK)
        y -= 0.03
    y -= 0.015
    fig.text(0.60, y, "PROFILE (from the baffle)", fontsize=8, color=BRAND, fontweight="bold")
    y -= 0.03
    fig.text(0.60, y, "distance", fontsize=8, color=DIM); fig.text(0.72, y, "inside Ø", fontsize=8, color=DIM)
    fig.text(0.84, y, "(mm)", fontsize=8, color=DIM)
    y -= 0.025
    for z, d in profile_table(horn, 14):
        fig.text(0.60, y, fmt_len(z, units) if units != "in" else f'{z / 0.0254:.3f}"', fontsize=8, color=INK)
        fig.text(0.72, y, fmt_len(d, units) if units != "in" else f'{d / 0.0254:.3f}"', fontsize=8, color=INK)
        fig.text(0.84, y, f"{z * 1000:.1f} / {d * 1000:.1f}", fontsize=7.5, color=DIM)
        y -= 0.024
    fig.text(0.60, y - 0.01, "The full profile at 1 mm steps is in the CSV saved next to this PDF\n(for a CNC lathe "
             "or a CAM revolve).", fontsize=7.5, color=DIM, va="top")
    pdf.savefig(fig)
    plt.close(fig)
    return page_no + 1


def stack_page(pdf, size, project, horn, name, units, page_no, board):
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon, Rectangle
    layers = disc_stack(horn, board)
    fig = _page(pdf, size, f"Horn: {name}: disc stack", f"{len(layers)} rings from {fmt_len(board, units)} board, "
                "glued in order from the baffle; cut each hole to the small size, then shape the bevel to the "
                "template", page_no, project)
    ax = fig.add_axes([0.04, 0.10, 0.46, 0.74])
    ax.set_aspect("equal"); ax.axis("off")
    R = layers[0]["outer"] / 2
    top = len(layers) * board
    for L in layers:                                   # stepped boards (right half), true profile over them
        ax.add_patch(Rectangle((L["back"] / 2, L["z0"]), R - L["back"] / 2, board, fc=WOOD, ec=WOOD_EDGE,
                               lw=0.8, zorder=2))
        ax.text(R + 0.03 * R, L["z0"] + board / 2, str(L["layer"]), fontsize=7.5, color=DIM, va="center")
    P = np.asarray(horn.polygon(), float)
    ax.add_patch(Polygon(P, closed=True, fc="none", ec=BRAND, lw=1.1, zorder=3))
    ax.plot([0, 0], [0, top * 1.05], color=BRAND, lw=0.6, ls="-.")
    ax.plot([0, R * 1.15], [0, 0], color=LINE, lw=1.2)
    ax.set_xlim(-0.1 * R, R * 1.3); ax.set_ylim(-0.08 * top, top * 1.08)
    ax.text(0, -0.05 * top, "axis", fontsize=7, color=DIM, ha="center", va="top")
    fig.text(0.04, 0.075, "Pink: the finished shape. Wood: the boards before shaping (the step inside each ring is "
             "the material to remove).", fontsize=7.5, color=DIM)

    x0, y = 0.55, 0.83
    cols = [("ring", 0.0), ("hole, back", 0.06), ("hole, front", 0.17), ("outside Ø", 0.28)]
    for t, dx in cols:
        fig.text(x0 + dx, y, t, fontsize=8, color=DIM)
    y -= 0.028
    step = min(0.026, 0.62 / max(len(layers), 1))
    fs = 8 if step >= 0.02 else 6.5
    for L in layers:
        vals = [str(L["layer"]), fmt_len(L["back"], units), fmt_len(L["front"], units), fmt_len(L["outer"], units)]
        for (t, dx), v in zip(cols, vals):
            fig.text(x0 + dx, y, v, fontsize=fs, color=INK)
        y -= step
    notes = ["Ring 1 sits on the baffle, its small hole over the driver.",
             "The front ring may stand proud of the mouth: sand it flush to the depth on page 1."]
    if layers[-1]["proud"] > 1e-4:
        notes[-1] = (f"The front ring stands {fmt_len(layers[-1]['proud'], units)} proud of the mouth: sand it "
                     "flush to the depth on page 1.")
    if horn.roundover > 0:
        notes.append(f"Round over the mouth edge with a {fmt_len(horn.roundover, units)} radius after glue-up.")
    notes.append("Seal the inside smooth (filler + sanding): steps and gaps act as small reflections.")
    y -= 0.01
    for t in notes:
        fig.text(x0, y, "•  " + t, fontsize=7.5, color=INK, wrap=True)
        y -= 0.028
    pdf.savefig(fig)
    plt.close(fig)
    return page_no + 1


def template_layout(horn, size):
    """How the 1:1 template is laid out: (sideways, nx, ny, lo, (ww, wh), window) with paper coordinates
    x, y in metres. Upright: x = r, y = z (baffle at the bottom); sideways: x = z, y = r (baffle on the left).
    Picks the orientation that needs fewer sheets and centres the drawing on the tiles."""
    W, H = size[0] * 0.0254, size[1] * 0.0254
    wx0, wx1 = MARGIN + 0.005, W - MARGIN - 0.005
    wy0, wy1 = 0.04, H - 0.03
    ww, wh = wx1 - wx0, wy1 - wy0
    P = np.asarray(horn.polygon(), float)
    best = None
    for sideways in (False, True):
        Q = P[:, ::-1] if sideways else P
        lo = Q.min(axis=0) - 0.01
        hi = Q.max(axis=0) + 0.01
        lo[1] -= 0.03                                     # strip for the check bar and the labels
        nx = max(int(math.ceil((hi[0] - lo[0]) / ww - 1e-9)), 1)
        ny = max(int(math.ceil((hi[1] - lo[1]) / wh - 1e-9)), 1)
        lo = lo - 0.5 * (np.array([nx * ww, ny * wh]) - (hi - lo))      # centre on the tiles
        lo[1] = min(lo[1], Q[:, 1].min() - 0.04)
        if best is None or nx * ny < best[1] * best[2]:
            best = (sideways, nx, ny, lo, (ww, wh), (wx0 / W, wy0 / H, ww / W, wh / H))
    return best


def template_pages(pdf, size, project, horn, name, units, page_no):
    """1:1 half-profile template tiled over the pages. Returns the next page number."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon
    sideways, nx, ny, lo, (ww, wh), window = template_layout(horn, size)
    P = np.asarray(horn.polygon(), float)

    def T(r, z):
        return (z, r) if sideways else (r, z)

    Q = np.array([T(r, z) for r, z in P])
    bar = 0.1 if units != "in" else 0.1016
    g = 0.05 if units != "in" else 0.0508                # alignment crosses every 50 mm (2 in)
    a0, am, L = horn.throat_radius, horn.mouth_radius, horn.depth
    where = ("baffle on the left, axis below the sheet" if sideways
             else "baffle at the bottom, axis to the left")
    total = nx * ny
    k = 0
    for j in range(ny):
        for i in range(nx):
            k += 1
            fig = plt.figure(figsize=size)
            fig.text(0.04, 0.985, f"SUBCASTE SOUND  ·  SIMCASTE  ·  HORN TEMPLATE 1:1  ·  {name}", color=BRAND,
                     fontsize=7, fontweight="bold", va="top")
            fig.text(0.96, 0.985, f"sheet {k} of {total} (column {i + 1}, row {j + 1})  ·  page {page_no}",
                     color=DIM, fontsize=7, ha="right", va="top")
            fig.text(0.04, 0.03, "Print at 100 % / actual size (no 'fit to page'), then check the bar is exactly "
                     f"{'4 inches' if units == 'in' else '100 mm'} long. Half section of the horn body, {where}.",
                     color=DIM, fontsize=7, va="bottom")
            fig.text(0.04, 0.012, "Each cross is labelled (distance from the axis, height above the baffle"
                     f"{', in inches' if units == 'in' else ', mm'}). Trim each sheet on its frame and butt the frames together: "
                     "the crosses check the alignment.",
                     color=DIM, fontsize=7, va="bottom")
            ax = fig.add_axes(window)
            x0, y0 = lo[0] + i * ww, lo[1] + j * wh
            ax.set_xlim(x0, x0 + ww)
            ax.set_ylim(y0, y0 + wh)
            ax.set_aspect("auto")
            ax.set_xticks([]); ax.set_yticks([])
            for sp in ax.spines.values():                    # the trim frame
                sp.set_color(DIM); sp.set_linewidth(0.4); sp.set_linestyle((0, (4, 3)))
            ax.add_patch(Polygon(Q, closed=True, fc=WOOD, ec=LINE, lw=0.8, zorder=2))
            ax.plot(*zip(T(-1, 0), T(1, 0)), color=LINE, lw=0.5, ls="--", zorder=1)       # baffle line
            ax.plot(*zip(T(0, -1), T(0, 1)), color=BRAND, lw=0.6, ls="-.", zorder=1)      # axis
            for x in np.arange(math.ceil(x0 / g) * g, x0 + ww, g):
                for y in np.arange(math.ceil(y0 / g) * g, y0 + wh, g):
                    ax.plot([x - 0.003, x + 0.003], [y, y], color=DIM, lw=0.4, zorder=4)
                    ax.plot([x, x], [y - 0.003, y + 0.003], color=DIM, lw=0.4, zorder=4)
                    r, z = (y, x) if sideways else (x, y)
                    lab = (f"{r / 0.0254:.0f}, {z / 0.0254:.0f}" if units == "in"
                           else f"{r * 1000:.0f}, {z * 1000:.0f}")
                    ax.text(x + 0.0015, y + 0.0015, lab, fontsize=5, color=DIM, zorder=5, clip_on=True)
            for (r, z), txt, end in (((a0, 0.0), f"throat edge, {fmt_len(a0, units)} from the axis", 0),
                                     ((am, L), f"mouth edge, {fmt_len(am, units)} from the axis", 1)):
                x, y = T(r, z)
                ax.plot([x], [y], marker="o", ms=3, color=BRAND, zorder=6, clip_on=True)
                if sideways:      # below the wall line, running away from the sheet's edge
                    ax.text(x + (0.003 if end == 0 else -0.003), y - 0.004, txt, fontsize=6.5, color=INK, zorder=6,
                            ha="left" if end == 0 else "right", va="top", clip_on=True)
                else:
                    ax.text(x, y + (-0.004 if end == 0 else 0.004), txt, fontsize=6.5, color=INK, zorder=6,
                            ha="center", va="top" if end == 0 else "bottom", clip_on=True)
            if i == 0 and j == 0:
                yb, xb = y0 + 0.02, x0 + 0.03
                ax.plot([xb, xb + bar], [yb, yb], color=INK, lw=1.4)
                for xv in (xb, xb + bar):
                    ax.plot([xv, xv], [yb - 0.003, yb + 0.003], color=INK, lw=1.0)
                ax.text(xb + bar / 2, yb + 0.004, "4 in" if units == "in" else "100 mm", ha="center",
                        va="bottom", fontsize=7, color=INK)
            pdf.savefig(fig)
            plt.close(fig)
            page_no += 1
    return page_no


def rect_page(pdf, size, project, horn, name, units, page_no):
    """Rectangular waveguide: both plane sections dimensioned, the profile table and how to make it."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon
    ch, cv = horn.coverage()
    fig = _page(pdf, size, f"Horn: {name}", f"Rectangular waveguide, {ch:.0f}° × {cv:.0f}°: sections through the "
                "axis across the width and across the height (throat at the bottom, on the baffle)", page_no,
                project)
    L = horn.length
    X, Y = horn.outer
    z = np.linspace(0, L, 41)
    w, hh = horn.half_widths(z)
    for k, (half, R, lab, label) in enumerate(((w, X, horn.mouth_width, "ACROSS THE WIDTH"),
                                               (hh, Y, horn.mouth_height, "ACROSS THE HEIGHT"))):
        ax = fig.add_axes([0.04 + 0.27 * k, 0.12, 0.25, 0.68])
        ax.set_aspect("equal"); ax.axis("off")
        P = np.r_[np.c_[half, z], [[R, L], [R, 0.0]]]
        for sgn in (1, -1):
            ax.add_patch(Polygon(np.c_[sgn * P[:, 0], P[:, 1]], closed=True, fc=WOOD, ec=WOOD_EDGE, lw=0.9,
                                 hatch="////", zorder=2))
        sp = 2 * max(X, Y)                                # spacing from the drawing's width (fixed scale)
        ax.plot([0, 0], [-0.01 * L, L + 0.05 * sp], color=BRAND, lw=0.6, ls="-.")
        ax.plot([-1.15 * R, 1.15 * R], [0, 0], color=LINE, lw=1.2)
        dim_h(ax, -horn.throat_radius, horn.throat_radius, 0, -0.08 * sp,
              f"Ø {fmt_len(2 * horn.throat_radius, units)}")
        dim_h(ax, -lab / 2, lab / 2, L, L + 0.08 * sp, fmt_len(lab, units))
        dim_h(ax, -R, R, L, L + 0.18 * sp, f"outside {fmt_len(2 * R, units)}")
        if k == 0:
            dim_v(ax, 0, L, R, R + 0.06 * sp, f"depth {fmt_len(L, units)}")
        ax.set_xlim(-0.62 * sp, 0.62 * sp); ax.set_ylim(-0.16 * sp, L + 0.34 * sp)
        pad = sp / 4.8
        ax.text(0, L + 0.28 * sp, label, ha="center", fontsize=8, color=BRAND, fontweight="bold")
    x0, y = 0.60, 0.83
    for t, dx in (("from baffle", 0.0), ("width", 0.09), ("height", 0.18), ("corners n", 0.27)):
        fig.text(x0 + dx, y, t, fontsize=8, color=DIM)
    y -= 0.027
    zt = np.linspace(0, L, 14)
    wt, ht = horn.half_widths(zt)
    for a, b, c, e in zip(zt, wt, ht, horn.exponent(zt)):
        for v, dx in ((fmt_len(a, units), 0.0), (fmt_len(2 * b, units), 0.09), (fmt_len(2 * c, units), 0.18),
                      (f"{e:.1f}", 0.27)):
            fig.text(x0 + dx, y, v, fontsize=8, color=INK)
        y -= 0.024
    notes = ["The opening at each depth is a rounded rectangle |x/w|^n + |y/h|^n = 1 (n = 2: an oval; larger n: "
             "squarer corners), round at the throat.",
             "Not a turned shape: 3D print it or cut it on a CNC from the STL saved next to this PDF (millimetres, "
             "throat at the origin, axis +Z, width along X).",
             "The CSV next to the PDF gives width, height and n every 1 mm."]
    if abs(horn.rotation) >= 45:
        notes.append("Mounted turned 90°: the width runs up and down.")
    if horn.multicell:
        fr = ", ".join(f"{u:+.2f}" for d, u in horn.vanes() if d == 0) or "none"
        fv = ", ".join(f"{u:+.2f}" for d, u in horn.vanes() if d == 1) or "none"
        notes.append(f"{horn.cells_w} × {horn.cells_h} cells: vanes {fmt_len(horn.vane, units)} thick from "
                     f"{fmt_len(horn.vane_start, units)} to the mouth, each at a fixed fraction of the opening "
                     f"(across the width: {fr}; across the height: {fv}), so they fan out with the walls. "
                     "They are in the STL.")
    y -= 0.01
    for t in notes:
        fig.text(x0, y, "•  " + t, fontsize=7.5, color=INK, va="top", wrap=True)
        y -= 0.05
    pdf.savefig(fig)
    plt.close(fig)
    return page_no + 1


def horn_pages(pdf, size, project, horn, name, units, page_no, board=None) -> int:
    """All the pages for one horn (or slotted cover); returns the next page number."""
    from ..geometry.horn import is_rect
    if getattr(horn, "kind", "") == "cover":
        from .cover_plans import cover_pages
        return cover_pages(pdf, size, project, horn, name, units, page_no)
    if is_rect(horn):
        return rect_page(pdf, size, project, horn, name, units, page_no)
    board = board or board_for(units)
    page_no = section_page(pdf, size, project, horn, name, units, page_no)
    page_no = stack_page(pdf, size, project, horn, name, units, page_no, board)
    return template_pages(pdf, size, project, horn, name, units, page_no)


def project_horns(doc, lib=None) -> list[tuple[str, object]]:
    """[(label, Horn or Cover)] for every driver in the project that carries a horn or a slotted cover."""
    from ..drivers import DriverLibrary
    from ..geometry.cover import from_record as cover_from
    from ..geometry.horn import from_record
    lib = lib or DriverLibrary()
    out = []
    for i, inst in enumerate(doc.project.drivers):
        h = from_record(getattr(inst, "horn", None)) or cover_from(getattr(inst, "cover", None))
        if h is None:
            continue
        try:
            dv = lib.get(inst.driver_id)
            nm = f"{dv.manufacturer} {dv.model}".strip()
        except Exception:  # noqa: BLE001
            nm = inst.driver_id
        out.append((f"{inst.label} ({nm})" if inst.label else nm, h))
    return out
